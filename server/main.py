"""Sidedeck server: connects a paired phone to the plug-ins."""

import argparse
import asyncio
import contextlib
import json
import os
import socket
import subprocess
import sys
import urllib.request
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Body, Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

import autostart
import permissions
from config import PHONE_APP, Settings, installed_apps
from mac import MacError, load_quartz
from pairing import certificate_url, get_token, is_valid, lan_addresses, local_name, print_qr, qr_svg, reset_token
from plugins.base import Plugin
from plugins.clipboard import Clipboard
from plugins.cursor import Cursor
from plugins.desktops import Desktops
from plugins.keyboard import Keyboard
from plugins.launcher import Launcher
from plugins.look import Look
from plugins.media import Media
from plugins.notes import Notes
from plugins.sessions import Sessions
from plugins.shelf import Shelf
from plugins.spotify import Spotify
from plugins.stats import Stats
from plugins.system import System
from plugins.whatsapp import WhatsApp
from tls import Certificates

PORT = int(os.environ.get("SIDEDECK_PORT", 8941))  # 8000 is the usual port for Python projects, so it often clashes
# The phone connects to PORT over HTTPS. The settings page is on this Mac only, so it
# gets a plain HTTP port of its own, which browsers on the Mac open without warnings.
LOCAL_PORT = PORT - 1
CURSOR_GAP = 0.012  # seconds between cursor updates
SERVER_OPTIONS = {
    "log_level": "warning",
    "ws_per_message_deflate": False,  # messages are tiny, so compressing them only adds delay
    "timeout_graceful_shutdown": 3,
}
NOT_PAIRED = 4401  # our own close code; 4000-4999 is reserved for apps


def mac_only(request: Request) -> None:
    """Allow settings to be changed only from a browser on this Mac.

    The address check blocks other devices. The Host check blocks a trick called
    DNS rebinding, where a website makes its own name point at your computer.
    """
    local = request.client and request.client.host == "127.0.0.1"
    if not local or request.headers.get("host") != f"127.0.0.1:{LOCAL_PORT}":
        raise HTTPException(403, f"Open http://127.0.0.1:{LOCAL_PORT}/settings on your Mac")


def create_app(plugins: list[Plugin], token: str, settings: Settings | None = None) -> FastAPI:
    by_name = {p.name: p for p in plugins}
    phones: set[WebSocket] = set()  # every phone that has passed pairing

    async def read_state(plugin: Plugin) -> dict:
        # AppleScript blocks, so it runs in a thread. Otherwise one slow
        # script would freeze the server for everyone.
        try:
            state = await asyncio.to_thread(plugin.state)
        except MacError as error:
            state = {"error": str(error)}
        return {"type": "state", "app": plugin.name, "state": state}

    async def broadcast(plugin: Plugin) -> None:
        message = await read_state(plugin)
        for phone in list(phones):
            try:
                await phone.send_json(message)
            except (RuntimeError, WebSocketDisconnect):
                leave(phone)  # it left while we were sending

    def leave(phone: WebSocket) -> None:
        was_connected = phone in phones
        phones.discard(phone)
        if was_connected and not phones:
            for plugin in plugins:
                plugin.phone_left()

    async def deliver(queue: asyncio.Queue) -> None:
        """Send messages that plug-ins push at any moment, such as cursor moves."""
        while True:
            messages = [await queue.get()]
            while not queue.empty():
                messages.append(queue.get_nowait())
            for i, message in enumerate(messages):
                # If a newer position is already waiting, skip this one.
                if "x" in message and i + 1 < len(messages) and "x" in messages[i + 1]:
                    continue
                for phone in list(phones):
                    try:
                        await phone.send_json(message)
                    except (RuntimeError, WebSocketDisconnect):
                        leave(phone)
            # A mouse can report 1000 times a second, but a screen draws about 60.
            # Sending every report would queue up on Wi-Fi, and a queue feels like lag.
            await asyncio.sleep(CURSOR_GAP)

    async def keep_updating(plugin: Plugin) -> None:
        while True:
            if phones:  # do nothing while no phone is connected
                await broadcast(plugin)
            await asyncio.sleep(plugin.interval)

    async def run_action(phone: WebSocket, message: dict) -> None:
        plugin = by_name.get(str(message.get("app")))
        action = plugin and plugin.actions.get(str(message.get("action")))
        if not action:
            await phone.send_json({"type": "error", "message": "Unknown action"})
            return
        # A tapped button sends a number, and gets it back once its action is done, so it can react.
        ack = message.get("ack")
        ack = ack if isinstance(ack, int) and not isinstance(ack, bool) else None
        try:
            notice = await asyncio.to_thread(action, message.get("value"))
            if notice:
                await phone.send_json({"type": "notice", "message": notice})
            if ack is not None:
                await phone.send_json({"type": "done", "ack": ack})
        except (MacError, ValueError, TypeError) as error:
            await phone.send_json({"type": "error", "message": str(error), "ack": ack})
        await broadcast(plugin)  # show the result without waiting for the next update

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        tasks = [asyncio.create_task(keep_updating(p)) for p in plugins]
        tasks.append(asyncio.create_task(deliver(queue)))
        for plugin in plugins:
            # Plug-ins may push from another thread, and asyncio isn't thread-safe.
            # call_soon_threadsafe is the official way to hand something over.
            plugin.start(lambda message: loop.call_soon_threadsafe(queue.put_nowait, message))
        yield
        for task in tasks:
            task.cancel()
        for plugin in plugins:
            await asyncio.to_thread(plugin.stop)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.websocket("/ws")
    async def connect(phone: WebSocket) -> None:
        await phone.accept()
        try:
            # The first message must be the token, and it must arrive quickly.
            hello = await asyncio.wait_for(phone.receive_json(), timeout=5)
            if not isinstance(hello, dict) or not is_valid(hello.get("token"), token):
                await phone.close(NOT_PAIRED)
                return
            for plugin in plugins:
                await phone.send_json(await read_state(plugin))
            phones.add(phone)
            while True:
                message = await phone.receive_json()
                if isinstance(message, dict):
                    await run_action(phone, message)
        except (WebSocketDisconnect, RuntimeError):
            pass  # the phone left, which is normal
        except (TimeoutError, ValueError):
            await phone.close(1008)  # too slow, or not JSON
        finally:
            leave(phone)

    def paired(request: Request) -> None:
        """Allow only a paired phone. It sends its token in a header, so it never sits in an address."""
        header = request.headers.get("authorization", "")
        if not is_valid(header.removeprefix("Bearer "), token):
            raise HTTPException(401)

    @app.get("/desktops/{space_id}.jpg", dependencies=[Depends(paired)])
    def desktop_picture(space_id: int) -> Response:
        desktops = by_name.get("desktops")
        picture = desktops.picture(space_id) if desktops else None
        if not picture:
            raise HTTPException(404)
        # Pictures show what's on your screen, so the phone mustn't keep them.
        return Response(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/shelf/{item_id}", dependencies=[Depends(paired)])
    def shelf_file(item_id: str) -> FileResponse:
        """A file from the shelf, for its picture on the phone or to save it there."""
        shelf = by_name.get("shelf")
        path = shelf.store.path(item_id) if shelf else None
        if not path or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, filename=path.name, headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/clipboard/{entry_id}.png", dependencies=[Depends(paired)])
    def clipboard_picture(entry_id: str) -> FileResponse:
        clipboard = by_name.get("clipboard")
        path = clipboard.history.picture(entry_id) if clipboard else None
        if not path:
            raise HTTPException(404)
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/sidedeck.crt")
    def authority() -> Response:
        """The certificate the phone installs to trust Sidedeck. It's public: it holds no key."""
        try:
            pem = Certificates().authority_pem()
        except OSError:
            raise HTTPException(404)  # not made yet, as when running without HTTPS in tests
        return Response(pem, media_type="application/x-x509-ca-cert",
                        headers={"Content-Disposition": 'attachment; filename="Sidedeck.crt"'})

    @app.get("/hello")
    def hello() -> dict:
        """Lets a second copy of Sidedeck tell that the port is taken by Sidedeck, not another program."""
        return {"app": "sidedeck"}

    @app.get("/icons/{name}")
    def icon(name: str) -> FileResponse:
        launcher = by_name.get("launcher")
        path = launcher.icon(name) if launcher else None
        if not path:
            raise HTTPException(404)
        return FileResponse(path)

    if settings:
        @app.get("/preview", dependencies=[Depends(mac_only)])
        @app.get("/settings", dependencies=[Depends(mac_only)])
        def settings_page() -> FileResponse:
            return FileResponse(PHONE_APP / "index.html")

        @app.get("/api/settings", dependencies=[Depends(mac_only)])
        def read_settings() -> dict:
            return {"settings": settings.values, "installed": installed_apps()}

        # Browsers won't let another website send a PUT here without permission,
        # and this server never gives it. That stops cross-site requests.
        @app.put("/api/settings", dependencies=[Depends(mac_only)])
        async def save_settings(new: dict = Body()) -> dict:
            try:
                settings.save(new)
            except ValueError as error:
                raise HTTPException(422, str(error))
            if "look" in by_name:
                await broadcast(by_name["look"])  # phones update straight away
            return settings.values

        @app.get("/api/certificate.svg", dependencies=[Depends(mac_only)])
        def certificate_code(by_name: bool = False) -> Response:
            return Response(qr_svg(PORT, url=certificate_url(PORT, by_name)), media_type="image/svg+xml",
                            headers={"Cache-Control": "no-store"})

        @app.get("/api/pairing.svg", dependencies=[Depends(mac_only)])
        def pairing_code(by_name: bool = False) -> Response:
            return Response(qr_svg(PORT, by_name), media_type="image/svg+xml",
                            headers={"Cache-Control": "no-store"})

        if notes := by_name.get("notes"):
            # The key goes in but never comes back out, not even to this page.
            @app.get("/api/notion", dependencies=[Depends(mac_only)])
            def notion_status() -> dict:
                return notes.status()

            @app.put("/api/notion", dependencies=[Depends(mac_only)])
            async def connect_notion(new: dict = Body()) -> dict:
                try:
                    await asyncio.to_thread(notes.connect, new.get("key"), new.get("page"))
                except (MacError, ValueError) as error:
                    raise HTTPException(422, str(error))
                await broadcast(notes)
                return notes.status()

            @app.delete("/api/notion", dependencies=[Depends(mac_only)])
            async def disconnect_notion() -> dict:
                notes.disconnect()
                await broadcast(notes)
                return notes.status()

        @app.get("/api/permissions", dependencies=[Depends(mac_only)])
        def read_permissions() -> dict:
            return permissions.status()

        @app.put("/api/permissions/{name}", dependencies=[Depends(mac_only)])
        def open_permission(name: str) -> dict:
            if name not in permissions.PAGES:
                raise HTTPException(404)
            permissions.open_page(name)
            return {}

        @app.get("/api/desktops", dependencies=[Depends(mac_only)])
        def list_desktops() -> list[dict]:
            """For naming desktops in settings."""
            desktops = by_name.get("desktops")
            try:
                return desktops.read() if desktops else []
            except MacError as error:
                raise HTTPException(503, str(error))

        @app.get("/api/icon/{name}", dependencies=[Depends(mac_only)])
        def any_icon(name: str) -> FileResponse:
            path = Launcher.make_icon(name) if name in installed_apps() else None
            if not path:
                raise HTTPException(404)
            return FileResponse(path)

    if PHONE_APP.exists():  # the built React app; must come after the routes above
        app.mount("/", StaticFiles(directory=PHONE_APP, html=True))
    return app


def make_plugins(settings: Settings) -> list[Plugin]:
    load_quartz()  # must come before any plug-in starts a thread
    return [
        Look(settings),
        Spotify(settings),
        System(),
        Media(),
        Stats(),
        WhatsApp(),
        Launcher(settings),
        Cursor(settings),
        Desktops(settings),
        Shelf(),
        Clipboard(settings),
        Sessions(),
        Notes(),
        Keyboard(),
    ]


def already_running() -> bool:
    return any(_port_used(port) for port in (PORT, LOCAL_PORT))


def _port_used(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def make_servers(app: FastAPI) -> tuple[uvicorn.Server, uvicorn.Server]:
    """One server for the phone, over HTTPS on the network, and one for this Mac's settings page."""
    cert, key = Certificates(mac_name=socket.gethostname().removesuffix(".local")).ready(
        lan_addresses(), [local_name()])
    phone = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=PORT, ssl_certfile=str(cert),
                                          ssl_keyfile=str(key), **SERVER_OPTIONS))
    # The app starts its plug-ins once, with the phone's server, so this one skips that.
    mac = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=LOCAL_PORT, lifespan="off", **SERVER_OPTIONS))
    mac.capture_signals = contextlib.nullcontext  # the phone's server takes Control-C for both
    return phone, mac


async def serve(phone: uvicorn.Server, mac: uvicorn.Server) -> None:
    """Run both servers until the phone's stops, then stop the other too."""
    mac_task = asyncio.create_task(mac.serve())
    try:
        await phone.serve()
    finally:
        mac.should_exit = True
        await mac_task


def port_owner() -> str | None:
    """Who's using Sidedeck's port: None if nobody, "Sidedeck", or another program's name."""
    if not already_running():
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{LOCAL_PORT}/hello", timeout=2) as answer:
            if json.load(answer).get("app") == "sidedeck":
                return "Sidedeck"
    except (OSError, ValueError, AttributeError):
        pass  # not Sidedeck, or not answering
    try:
        found = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT}", f"-iTCP:{LOCAL_PORT}", "-sTCP:LISTEN", "-Fc"],
                               capture_output=True, text=True, timeout=5).stdout
        names = [line[1:] for line in found.splitlines() if line.startswith("c")]
    except (OSError, subprocess.SubprocessError):
        names = []
    return names[0] if names else "another program"


def port_taken_message(owner: str) -> str:
    if owner == "Sidedeck":
        return "Sidedeck is already running. To show the pairing code, add --qr"
    return (f"{owner} is using port {PORT} or {LOCAL_PORT}, which Sidedeck needs. Close it, or start "
            f"Sidedeck on other ports with SIDEDECK_PORT=<number>.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Control this Mac from your phone")
    parser.add_argument("--qr", action="store_true", help="show the pairing code, then exit")
    parser.add_argument("--by-name", action="store_true",
                        help="pair using the Mac's name, which survives Wi-Fi address changes")
    parser.add_argument("--reset", action="store_true", help="unpair every phone")
    parser.add_argument("--install", action="store_true", help="start automatically at login")
    parser.add_argument("--uninstall", action="store_true", help="stop starting at login")
    args = parser.parse_args()

    if args.uninstall:
        autostart.uninstall()
        print("Sidedeck won't start at login any more.")
        return
    if args.reset:
        reset_token()
        get_token()
        autostart.restart_if_installed()  # the running copy still has the old token
    if args.install:
        if already_running() and not autostart.PLIST.exists():
            sys.exit("Stop the running Sidedeck first (Ctrl+C in its window), then try again.")
        autostart.install()
        print("Sidedeck is running, and will start whenever you log in.\n")
    if args.qr or args.install:
        print_qr(PORT, args.by_name)
        return
    if owner := port_owner():
        if args.reset and owner == "Sidedeck":
            print("Phones unpaired. If Sidedeck is open in another window, restart it there.\n")
            print_qr(PORT, args.by_name)
            return
        sys.exit(port_taken_message(owner))

    settings = Settings()
    if sys.stdout.isatty():  # in the background, the code would leak the token into a log
        print_qr(PORT, args.by_name)
        print(f"Choose apps and colours: http://127.0.0.1:{LOCAL_PORT}/settings\n")
    asyncio.run(serve(*make_servers(create_app(make_plugins(settings), get_token(), settings))))


if __name__ == "__main__":
    main()
