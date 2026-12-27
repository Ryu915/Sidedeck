"""Carries drags across the screen's edge, between the Mac and the Shelf on the phone.

macOS runs every drag itself, and a drag can only end on a window. So while
the cursor is on the phone, Sidedeck keeps a tiny, almost invisible window at
the spot on the edge where the Mac's cursor is parked:
  - Mac to phone: you let go over the Shelf, and cursor.py lets go on this
    window, which takes what you dragged. Let go anywhere else on the phone,
    and the window refuses it, so the drag goes back where it came from.
  - Phone to Mac: you press on a Shelf item and slide off the phone. Sidedeck
    starts a real drag from this window, with your mouse button still down,
    so you carry the item on to Finder or any app.

Only the Mac app can do this, because windows need its main thread.
Everything here is called from other threads, so it hops to the main one.
"""

import logging
import threading

import AppKit
import objc
from PyObjCTools import AppHelper

import pasteboard

log = logging.getLogger("sidedeck.drag")
SIZE = 24  # points
COPY = AppKit.NSDragOperationCopy
NONE = AppKit.NSDragOperationNone


def to_cocoa(point) -> AppKit.NSPoint:
    """Event taps measure from the top of the main screen; windows from its bottom."""
    height = AppKit.NSScreen.screens()[0].frame().size.height
    return AppKit.NSMakePoint(point[0], height - point[1])


class DropView(AppKit.NSView, protocols=[objc.protocolNamed("NSDraggingSource")]):
    # Dropping onto the shelf. While the drag moves, the window always says it would take it:
    # macOS remembers the last answer and refuses a drop without asking again, and the
    # phone only says yes at the moment you let go. The real answer comes in
    # prepareForDragOperation_, and a no there still sends the drag back.

    def draggingEntered_(self, _info):
        log.info("drag entered the drop window")
        return COPY

    def draggingUpdated_(self, info):
        log.debug("drag moved over the drop window to %s", tuple(info.draggingLocation()))
        return COPY

    def draggingExited_(self, _info):
        log.info("drag left the drop window")

    def prepareForDragOperation_(self, _info):
        log.info("drop on the drop window, accepting=%s", self.zone.accepting)
        return self.zone.accepting

    def performDragOperation_(self, info):
        if not self.zone.accepting:
            return False
        clip = pasteboard.read(info.draggingPasteboard())
        log.info("dropped: %s", sorted(clip) if clip else "nothing readable")
        if not clip:
            self.zone.shelf.push({"type": "error", "message": "The shelf can't take that kind of drag"})
            return False
        self.zone.shelf.take(clip)
        return True

    def concludeDragOperation_(self, _info):
        self.zone.accepting = False
        self.zone.hide()

    # Dragging off the shelf

    def acceptsFirstMouse_(self, _event):
        return True  # the first click starts the drag, without activating Sidedeck first

    def mouseDown_(self, event):
        clip, self.zone.outgoing = self.zone.outgoing, None
        if not clip:
            return
        items = []
        if "files" in clip:
            for path in clip["files"]:
                item = AppKit.NSDraggingItem.alloc().initWithPasteboardWriter_(AppKit.NSURL.fileURLWithPath_(path))
                item.setDraggingFrame_contents_(self.bounds_for(event), AppKit.NSWorkspace.sharedWorkspace().iconForFile_(path))
                items.append(item)
        else:
            item = AppKit.NSDraggingItem.alloc().initWithPasteboardWriter_(clip["text"])
            item.setDraggingFrame_contents_(self.bounds_for(event), AppKit.NSWorkspace.sharedWorkspace().iconForFileType_("txt"))
            items.append(item)
        self.beginDraggingSessionWithItems_event_source_(items, event, self)

    @objc.python_method
    def bounds_for(self, event):
        spot = self.convertPoint_fromView_(event.locationInWindow(), None)
        return AppKit.NSMakeRect(spot.x - 24, spot.y - 24, 48, 48)

    def draggingSession_sourceOperationMaskForDraggingContext_(self, _session, _context):
        return COPY

    def draggingSession_endedAtPoint_operation_(self, _session, _point, _operation):
        self.zone.hide()


class DropZone:
    def __init__(self, shelf) -> None:
        self.shelf = shelf  # the Shelf plug-in
        self.accepting = False
        self.outgoing: dict | None = None  # what the next press on the window starts dragging
        self.window = None

    def _make(self) -> None:
        style = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
        window = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (SIZE, SIZE)), style, AppKit.NSBackingStoreBuffered, False)
        window.setOpaque_(False)
        # Nearly clear: a fully clear window would let drags fall through to what's behind.
        window.setBackgroundColor_(AppKit.NSColor.colorWithCalibratedWhite_alpha_(0, 0.02))
        window.setHasShadow_(False)
        # Above other apps' windows. Not higher: macOS doesn't send drags to screen saver level windows.
        window.setLevel_(AppKit.NSFloatingWindowLevel)
        window.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
        window.setReleasedWhenClosed_(False)
        view = DropView.alloc().initWithFrame_(((0, 0), (SIZE, SIZE)))
        view.zone = self
        view.registerForDraggedTypes_([AppKit.NSPasteboardTypeFileURL, AppKit.NSPasteboardTypeString,
                                       AppKit.NSPasteboardTypePNG, AppKit.NSPasteboardTypeTIFF])
        window.setContentView_(view)
        self.window = window

    def show(self, point, display=None, wait: float = 0.5) -> bool:
        """Put the window under a spot, measured as event taps measure.

        With a display's bounds, it's a strip down that display's whole edge, so it
        doesn't matter where along the edge a drag arrives. A drag only notices a
        window it moves onto, so the strip goes up while the drag is still moving
        towards the edge. Waits until it's there, unless `wait` is 0.
        """
        ready = threading.Event()

        def on_main():
            if not self.window:
                self._make()
            if display:
                top = to_cocoa((0, display.origin.y + display.size.height))
                frame = ((point[0] - SIZE / 2, top.y), (SIZE, display.size.height))
            else:
                middle = to_cocoa(point)
                frame = ((middle.x - SIZE / 2, middle.y - SIZE / 2), (SIZE, SIZE))
            self.window.setFrame_display_(frame, False)
            self.window.orderFrontRegardless()
            log.info("drop window shown at %s", frame)
            ready.set()
        AppHelper.callAfter(on_main)
        return ready.wait(wait) if wait else True

    def hide(self) -> None:
        def on_main():
            if self.window:
                self.window.orderOut_(None)
        AppHelper.callAfter(on_main)
