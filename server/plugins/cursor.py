"""Lets the Mac's cursor slide off the screen's edge and onto the phone.

macOS can share mouse events through an "event tap". Two are used:
  - a listener, which only watches for a push against the edge
  - a blocker, which is on only while the cursor is on the phone, so your
    clicks go to the phone and not to whatever is behind the Mac's cursor

In the Mac app, drags cross too, to and from the Shelf. See drop_zone.py.
"""

import logging
import threading
import time

from config import Settings
from crossing import Crossing
from mac import NEEDS_ACCESSIBILITY
from plugins.base import Plugin, to_int

log = logging.getLogger("sidedeck.drag")
OURS = 0x5D5D  # marks the clicks Sidedeck makes itself, so the blocker lets them through
DROP_WAIT = 1.5  # seconds to wait for the phone to say whether a drop landed on the Shelf


class Cursor(Plugin):
    name = "cursor"
    interval = 10.0

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.crossing = Crossing()
        self.size: tuple[int, int] | None = None  # the phone's screen, once it tells us
        self.problem: str | None = None
        self.push = lambda message: None
        self.blocker = None
        self.drops = None  # a DropZone, set by the Mac app; drags don't cross without it
        self.dragging: str | None = None  # what's being dragged onto the phone, as the phone shows it
        self.press_count = 0  # the drag pasteboard's change count at the last click
        self.edge_drag: bool | None = None  # whether the push against the edge is a drag; None: not checked
        self.park = (0.0, 0.0)  # where the Mac's cursor waits while it's on the phone
        self.drop_timer: threading.Timer | None = None
        self.actions = {"size": self.set_size, "drop": self.drop}

    def set_size(self, value) -> None:
        if not isinstance(value, dict):
            raise ValueError("Expected a width and height")
        self.size = (to_int(value.get("w"), 100, 10_000), to_int(value.get("h"), 100, 10_000))
        if self.crossing.on_phone:
            self.release()  # the phone was turned, so the old position is meaningless

    def state(self) -> dict:
        return {"error": self.problem} if self.problem else {}

    def start(self, push) -> None:
        self.push = push
        # Event taps need a loop of their own, so they get a thread.
        threading.Thread(target=self.listen, daemon=True).start()

    def stop(self) -> None:
        if self.crossing.on_phone:
            self.release()

    def phone_left(self) -> None:
        """No phone is connected, so never leave the cursor stranded."""
        self.size = None
        self.stop()

    def listen(self) -> None:
        import Quartz as Q

        if not Q.CGPreflightPostEventAccess():
            Q.CGRequestPostEventAccess()
            self.problem = NEEDS_ACCESSIBILITY
            return

        moves = [Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDragged, Q.kCGEventRightMouseDragged]
        others = [Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp, Q.kCGEventRightMouseDown,
                  Q.kCGEventRightMouseUp, Q.kCGEventScrollWheel]

        def add_tap(kind, types, callback):
            mask = sum(Q.CGEventMaskBit(t) for t in types)
            tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, kind, mask, callback, None)
            if tap:
                source = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
                Q.CFRunLoopAddSource(Q.CFRunLoopGetCurrent(), source, Q.kCFRunLoopCommonModes)
            return tap

        def watch(_proxy, kind, event, _info):
            if kind == Q.kCGEventTapDisabledByTimeout:
                Q.CGEventTapEnable(listener, True)  # macOS pauses taps it thinks are slow
            elif kind == Q.kCGEventLeftMouseDown:
                if self.drops:  # a drag that starts after this click changes the count
                    self.press_count = drag_count()
            elif kind == Q.kCGEventLeftMouseUp:
                if not self.crossing.on_phone:
                    self.stop_edge_drag()  # dropped on the Mac, so the drop window goes
            elif not self.crossing.on_phone:
                self.watch_edge(Q, event, kind)
            return event

        def block(_proxy, kind, event, _info):
            if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                if self.crossing.on_phone:
                    Q.CGEventTapEnable(self.blocker, True)
                return event
            if not self.crossing.on_phone or Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceUserData) == OURS:
                return event
            self.on_phone_event(Q, kind, event, moves)
            return None  # None swallows the event, so the Mac never sees it

        listener = add_tap(Q.kCGEventTapOptionListenOnly, moves + [Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp], watch)
        self.blocker = add_tap(Q.kCGEventTapOptionDefault, moves + others, block)
        if not listener or not self.blocker:
            self.problem = NEEDS_ACCESSIBILITY
            return
        Q.CGEventTapEnable(self.blocker, False)
        Q.CFRunLoopRun()  # runs until Sidedeck closes

    def watch_edge(self, Q, event, kind) -> None:
        edge = self.settings.values["cursorEdge"]
        if edge == "off" or not self.size:
            return
        sign = 1 if edge == "right" else -1
        point = Q.CGEventGetLocation(event)
        dx = Q.CGEventGetIntegerValueField(event, Q.kCGMouseEventDeltaX)
        # It's the real edge only if no other monitor continues beyond it.
        _, beyond, _ = Q.CGGetDisplaysWithPoint((point.x + sign * 2, point.y), 1, None, None)
        _, displays, _ = Q.CGGetDisplaysWithPoint(point, 1, None, None)
        if kind == Q.kCGEventLeftMouseDragged and self.drops and displays:
            self.watch_edge_drag(point, Q.CGDisplayBounds(displays[0]), pushing=not beyond and dx * sign >= 0)
        if not self.crossing.push_edge(dx * sign, at_edge=not beyond):
            return
        if not displays:
            return
        self.screen = Q.CGDisplayBounds(displays[0])
        ratio = (point.y - self.screen.origin.y) / self.screen.size.height
        self.crossing.enter(edge, *self.size, ratio)
        self.park = (point.x, point.y)
        Q.CGEventTapEnable(self.blocker, True)
        # Unhook the mouse from the Mac's cursor, which stays parked at the edge.
        Q.CGAssociateMouseAndMouseCursorPosition(False)
        arrival = {"type": "cursor", **self.crossing.position()}
        if kind == Q.kCGEventLeftMouseDragged and self.edge_drag:
            self.edge_drag = None  # the drag is the phone's business now
            self.dragging = describe(pasteboard_read_drag()) or "Item"
            log.info("a drag crossed to the phone at %s", self.park)
            arrival["carrying"] = self.dragging
            threading.Thread(target=self.hold_drag, args=(Q,), daemon=True).start()
        self.push(arrival)

    def watch_edge_drag(self, point, display, pushing: bool) -> None:
        """While a drag pushes against the edge, put the drop window there, ready to cross."""
        if pushing and self.edge_drag is None:
            # Something is being dragged, not just the mouse moved with its button down.
            self.edge_drag = drag_count() != self.press_count
            if self.edge_drag:
                self.drops.accepting = False  # nothing is taken until it's let go over the Shelf
                self.drops.show((point.x, point.y), display, wait=0)
        elif not pushing:
            self.stop_edge_drag()

    def stop_edge_drag(self) -> None:
        if self.edge_drag:
            self.drops.hide()
        self.edge_drag = None

    def hold_drag(self, Q) -> None:
        """Make sure the drop window is under the parked cursor, and nudge the drag over it."""
        if not self.drops.show(self.park, self.screen):
            return
        x, y = self.park
        for spot in ((x - 1, y), (x, y)):
            self.post(Q, Q.kCGEventLeftMouseDragged, spot)

    def post(self, Q, kind, spot) -> None:
        event = Q.CGEventCreateMouseEvent(None, kind, spot, Q.kCGMouseButtonLeft)
        Q.CGEventSetIntegerValueField(event, Q.kCGEventSourceUserData, OURS)
        Q.CGEventPost(Q.kCGHIDEventTap, event)

    def drop(self, value) -> None:
        """The phone says whether the drag was let go over the Shelf."""
        if self.dragging is not None:
            self.finish_drag(value is True)

    def finish_drag(self, keep: bool) -> None:
        import Quartz as Q

        if self.drop_timer:
            self.drop_timer.cancel()
            self.drop_timer = None
        if self.dragging is None:
            return
        self.dragging = None
        self.drops.accepting = keep
        log.info("letting go of the drag, keep=%s", keep)
        # Let go on the drop window. It takes the drop, or refuses it and the drag goes home.
        self.post(Q, Q.kCGEventLeftMouseUp, self.park)
        threading.Timer(1.0, self.drops.hide).start()  # after any snap-back animation

    def on_phone_event(self, Q, kind, event, moves) -> None:
        if kind in moves:
            dx = Q.CGEventGetIntegerValueField(event, Q.kCGMouseEventDeltaX)
            dy = Q.CGEventGetIntegerValueField(event, Q.kCGMouseEventDeltaY)
            if self.crossing.move(dx, dy):
                self.release(leaving=True)
            else:
                self.push({"type": "cursor", **self.crossing.position()})
        elif kind == Q.kCGEventLeftMouseUp and self.dragging is not None:
            # Hold on to the drag until the phone says where it was let go.
            self.push({"type": "cursor", "pressed": False, "dropping": True})
            self.drop_timer = threading.Timer(DROP_WAIT, self.finish_drag, args=(False,))
            self.drop_timer.start()
        elif kind in (Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp):
            self.push({"type": "cursor", "pressed": kind == Q.kCGEventLeftMouseDown})
        elif kind == Q.kCGEventScrollWheel:
            amount = Q.CGEventGetIntegerValueField(event, Q.kCGScrollWheelEventPointDeltaAxis1)
            sideways = Q.CGEventGetIntegerValueField(event, Q.kCGScrollWheelEventPointDeltaAxis2)
            self.push({"type": "cursor", "scroll": -amount, "scrollX": -sideways})

    def release(self, leaving: bool = False) -> None:
        """Give the cursor back to the Mac. `leaving` means it slid off the phone's edge."""
        import Quartz as Q

        if self.dragging is not None:  # it came back with the drag, which carries on on the Mac
            self.dragging = None
            self.drops.accepting = False
            self.drops.hide()
        ratio = self.crossing.leave()
        Q.CGEventTapEnable(self.blocker, False)
        x = self.screen.origin.x + (self.screen.size.width - 6 if self.crossing.edge == "right" else 6)
        spot = (x, self.screen.origin.y + ratio * (self.screen.size.height - 1))
        Q.CGWarpMouseCursorPosition(spot)
        Q.CGAssociateMouseAndMouseCursorPosition(True)
        self.push({"type": "cursor", "hidden": True})
        if not self.drops:
            return
        held, self.drops.shelf.holding = self.drops.shelf.holding, None
        button_down = Q.CGEventSourceButtonState(Q.kCGEventSourceStateHIDSystemState, Q.kCGMouseButtonLeft)
        if leaving and held and button_down:  # an item from the Shelf, still held
            threading.Thread(target=self.drag_out, args=(Q, held, spot), daemon=True).start()

    def drag_out(self, Q, item_id: str, spot) -> None:
        """Carry a Shelf item off the phone: press on the drop window, which starts a drag."""
        self.drops.accepting = False  # so the window never takes back its own drag
        try:
            self.drops.outgoing = self.drops.shelf.store.as_clip(item_id)
        except ValueError as error:
            self.push({"type": "error", "message": str(error)})
            return
        if self.drops.show(spot, self.screen):
            time.sleep(0.03)  # let the window server see the window before the press
            self.post(Q, Q.kCGEventLeftMouseDown, spot)


def drag_count() -> int:
    """Goes up when a new drag starts, so a drag started since the last click shows here."""
    import AppKit

    return int(AppKit.NSPasteboard.pasteboardWithName_(AppKit.NSPasteboardNameDrag).changeCount())


def pasteboard_read_drag() -> dict | None:
    import AppKit

    import pasteboard

    return pasteboard.read(AppKit.NSPasteboard.pasteboardWithName_(AppKit.NSPasteboardNameDrag))


def describe(clip: dict | None) -> str | None:
    """A short label for what's being dragged, shown next to the cursor on the phone."""
    if not clip:
        return None
    if "files" in clip:
        from pathlib import Path

        first = Path(clip["files"][0]).name
        return first if len(clip["files"]) == 1 else f"{first} and {len(clip['files']) - 1} more"
    if "png" in clip:
        return "Picture"
    return clip["text"].strip().splitlines()[0][:40]
