"""The Mac app: a menu bar icon, and a window showing the settings page.

It runs the same server as main.py, on a second thread, because macOS insists
that windows and menus are handled by the main thread.
"""

import asyncio
import logging
import logging.handlers
import sys
import threading
import time
from pathlib import Path

import AppKit
import objc
import WebKit
from Foundation import NSURL, NSObject, NSURLRequest

import autostart
from config import Settings
from drop_zone import DropZone
from main import LOCAL_PORT, PORT, create_app, make_plugins, make_servers, port_owner, serve
from pairing import get_token

SETTINGS_URL = f"http://127.0.0.1:{LOCAL_PORT}/settings"


class AppDelegate(NSObject):
    """macOS calls these methods when things happen, such as a click on the icon.

    A colon in an Objective-C name becomes an underscore in Python, so
    "showWindow:" is written showWindow_.
    """

    def applicationDidFinishLaunching_(self, _notification):
        if owner := port_owner():
            alert = AppKit.NSAlert.alloc().init()
            if owner == "Sidedeck":
                alert.setMessageText_("Sidedeck is already running")
                alert.setInformativeText_("Close the copy in Terminal with Control-C, then open Sidedeck again.")
            else:
                alert.setMessageText_(f"{owner} is using Sidedeck's port")
                alert.setInformativeText_(f"Sidedeck needs ports {PORT} and {LOCAL_PORT}. Close {owner}, then open Sidedeck again.")
            AppKit.NSApp.activateIgnoringOtherApps_(True)
            alert.runModal()
            self.server = None
            AppKit.NSApp.terminate_(None)
            return
        self.start_server()
        self.add_menu_bar_icon()
        self.add_shortcuts()
        self.window = None
        if "--background" not in sys.argv:  # at login, start without a window
            self.showWindow_(None)

    @objc.python_method
    def start_server(self):
        settings = Settings()
        plugins = make_plugins(settings)
        by_name = {plugin.name: plugin for plugin in plugins}
        # Drags need a window, so only the app can carry them to and from the Shelf.
        by_name["cursor"].drops = DropZone(by_name["shelf"])
        app = create_app(plugins, get_token(), settings)
        self.server, mac_server = make_servers(app)
        self.thread = threading.Thread(target=asyncio.run, args=(serve(self.server, mac_server),), daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 10
        while not (self.server.started and mac_server.started) and self.thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)

    @objc.python_method
    def add_menu_bar_icon(self):
        bar = AppKit.NSStatusBar.systemStatusBar()
        self.status_item = bar.statusItemWithLength_(AppKit.NSVariableStatusItemLength)
        image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            "rectangle.split.3x1", "Sidedeck"
        )
        self.status_item.button().setImage_(image)

        menu = AppKit.NSMenu.alloc().init()
        menu.addItemWithTitle_action_keyEquivalent_("Customise and pair…", "showWindow:", "")
        self.login_item = menu.addItemWithTitle_action_keyEquivalent_(
            "Start at login", "toggleLogin:", ""
        )
        self.login_item.setState_(autostart.PLIST.exists())
        menu.addItem_(AppKit.NSMenuItem.separatorItem())
        menu.addItemWithTitle_action_keyEquivalent_("Quit Sidedeck", "terminate:", "q")
        self.status_item.setMenu_(menu)

    @objc.python_method
    def add_shortcuts(self):
        """Command-C, Command-V and so on only work if a menu defines them."""
        main = AppKit.NSMenu.alloc().init()
        for title, items in {
            "Sidedeck": [("Customise and Pair…", "showWindow:", ","), ("Close Window", "performClose:", "w"),
                         ("Quit Sidedeck", "terminate:", "q")],
            "Edit": [("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"),
                     ("Select All", "selectAll:", "a")],
        }.items():
            menu = AppKit.NSMenu.alloc().initWithTitle_(title)
            for item in items:
                menu.addItemWithTitle_action_keyEquivalent_(*item)
            main.addItemWithTitle_action_keyEquivalent_(title, None, "").setSubmenu_(menu)
        AppKit.NSApp.setMainMenu_(main)

    def showWindow_(self, _sender):
        if not self.window:
            style = (AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable
                     | AppKit.NSWindowStyleMaskMiniaturizable | AppKit.NSWindowStyleMaskResizable)
            self.window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                ((0, 0), (1060, 780)), style, AppKit.NSBackingStoreBuffered, False
            )
            self.window.setTitle_("Sidedeck")
            self.window.setReleasedWhenClosed_(False)  # keep it, so it can be shown again
            self.window.setAppearance_(
                AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameDarkAqua))
            self.window.setMinSize_((720, 520))
            self.web = WebKit.WKWebView.alloc().init()
            self.window.setContentView_(self.web)
            self.window.center()
        if not self.window.isVisible():  # already open: keep anything half-typed in it
            self.web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(SETTINGS_URL)))
        self.window.makeKeyAndOrderFront_(None)
        AppKit.NSApp.activateIgnoringOtherApps_(True)

    def toggleLogin_(self, _sender):
        if autostart.PLIST.exists():
            autostart.uninstall()
        else:
            autostart.install()
        self.login_item.setState_(autostart.PLIST.exists())

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _visible):
        self.showWindow_(None)  # the Dock icon was clicked, or the app opened again while running
        return True

    def applicationWillTerminate_(self, _notification):
        if self.server:
            # Let plug-ins tidy up: return the cursor, and save any recording.
            self.server.should_exit = True
            self.thread.join(timeout=25)


def keep_a_log() -> None:
    """Write warnings and errors to ~/Library/Logs/Sidedeck.log, which Console can show.

    An app started from Finder has nowhere to print, so without this, errors vanish.
    The log never holds what you copy or drag, only what happened.
    """
    path = Path.home() / "Library" / "Logs" / "Sidedeck.log"
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=1)
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    sys.stderr = ErrorsToLog()  # Python's own error reports, such as from macOS callbacks


class ErrorsToLog:
    """Stands in for the error output, and passes each line to the log."""

    def write(self, text: str) -> int:
        for line in text.rstrip().splitlines():
            logging.getLogger("errors").error(line)
        return len(text)

    def flush(self) -> None:
        pass


def main() -> None:
    keep_a_log()
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)  # in the Dock and Command-Tab
    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    main()
