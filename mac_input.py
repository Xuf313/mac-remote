import os
import time

import Quartz
from AppKit import NSApplicationActivateIgnoringOtherApps, NSEvent, NSRunningApplication

KEY_CODES = {
    "left": 123,
    "right": 124,
    "down": 125,
    "up": 126,
    "enter": 36,
    "escape": 53,
    "space": 49,
    "backspace": 51,
    "tab": 48,
}

MEDIA_KEYS = {
    "volume_up": 0,
    "volume_down": 1,
    "mute": 7,
    "play_pause": 16,
    "next": 17,
    "previous": 18,
}

SHORTCUTS = {
    "browser_back": (33, ("command",)),
    "browser_forward": (30, ("command",)),
    "previous_tab": (48, ("control", "shift")),
    "next_tab": (48, ("control",)),
    "fullscreen": (3, ("control", "command")),
}

MODIFIER_FLAGS = {
    "command": Quartz.kCGEventFlagMaskCommand,
    "shift": Quartz.kCGEventFlagMaskShift,
    "control": Quartz.kCGEventFlagMaskControl,
}

MODIFIER_KEY_CODES = {
    "command": 55,
    "shift": 56,
    "control": 59,
}

MOUSE_BUTTONS = {
    "left": (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp, Quartz.kCGMouseButtonLeft),
    "right": (Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp, Quartz.kCGMouseButtonRight),
}

WINDOW_CYCLE_SECONDS = 2.0
MIN_WINDOW_SIDE = 120
SYSTEM_DEFINED_EVENT = 14
AUX_CONTROL_SUBTYPE = 8


def accessibility_granted(prompt=True):
    try:
        from HIServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
    except ImportError:
        return True
    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: prompt}))


def on_screen_windows():
    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    window_list = Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or []
    own_process = os.getpid()
    windows = []
    windows_seen_per_app = {}
    for window in window_list:
        if window.get("kCGWindowLayer", 1) != 0 or window.get("kCGWindowAlpha", 1) == 0:
            continue
        bounds = window.get("kCGWindowBounds") or {}
        if bounds.get("Width", 0) < MIN_WINDOW_SIDE or bounds.get("Height", 0) < MIN_WINDOW_SIDE:
            continue
        process = window.get("kCGWindowOwnerPID")
        if process is None or process == own_process:
            continue
        index_in_app = windows_seen_per_app.get(process, 0)
        windows_seen_per_app[process] = index_in_app + 1
        windows.append((process, index_in_app))
    return windows


def focus_window(process, index_in_app):
    try:
        from HIServices import (
            AXUIElementCopyAttributeValue,
            AXUIElementCreateApplication,
            AXUIElementPerformAction,
            AXUIElementSetAttributeValue,
            kAXMainAttribute,
            kAXRaiseAction,
            kAXWindowsAttribute,
        )

        application_element = AXUIElementCreateApplication(process)
        error, app_windows = AXUIElementCopyAttributeValue(application_element, kAXWindowsAttribute, None)
        if not error and app_windows and index_in_app < len(app_windows):
            window = app_windows[index_in_app]
            AXUIElementSetAttributeValue(window, kAXMainAttribute, True)
            AXUIElementPerformAction(window, kAXRaiseAction)
    except ImportError:
        pass
    application = NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
    if application is not None:
        application.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)


def post(event, flags=0):
    if flags is not None:
        Quartz.CGEventSetFlags(event, flags)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def post_key(key_code, pressed, flags=0):
    post(Quartz.CGEventCreateKeyboardEvent(None, key_code, pressed), flags)


class MacInput:
    def __init__(self):
        self.remainder_x = 0.0
        self.remainder_y = 0.0
        self.left_button_held = False
        self.window_cycle = []
        self.window_cycle_index = 0
        self.window_cycle_time = 0.0

    def cursor_position(self):
        return Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))

    def screen_bounds(self):
        _, display_ids, display_count = Quartz.CGGetActiveDisplayList(16, None, None)
        rectangles = [Quartz.CGDisplayBounds(display_id) for display_id in display_ids[:display_count]]
        left = min(rectangle.origin.x for rectangle in rectangles)
        top = min(rectangle.origin.y for rectangle in rectangles)
        right = max(rectangle.origin.x + rectangle.size.width for rectangle in rectangles)
        bottom = max(rectangle.origin.y + rectangle.size.height for rectangle in rectangles)
        return left, top, right - 1, bottom - 1

    def screen_size(self):
        bounds = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
        return int(bounds.size.width), int(bounds.size.height)

    def warp_to(self, target_x, target_y, step_x=0, step_y=0):
        if self.left_button_held:
            event_type = Quartz.kCGEventLeftMouseDragged
        else:
            event_type = Quartz.kCGEventMouseMoved
        event = Quartz.CGEventCreateMouseEvent(None, event_type, (target_x, target_y), Quartz.kCGMouseButtonLeft)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventDeltaX, step_x)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventDeltaY, step_y)
        post(event)

    def move(self, delta_x, delta_y):
        self.remainder_x += delta_x
        self.remainder_y += delta_y
        step_x = int(self.remainder_x)
        step_y = int(self.remainder_y)
        if not step_x and not step_y:
            return
        self.remainder_x -= step_x
        self.remainder_y -= step_y
        position = self.cursor_position()
        left, top, right, bottom = self.screen_bounds()
        target_x = min(max(position.x + step_x, left), right)
        target_y = min(max(position.y + step_y, top), bottom)
        self.warp_to(target_x, target_y, step_x, step_y)

    def center(self):
        bounds = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
        self.warp_to(bounds.origin.x + bounds.size.width / 2, bounds.origin.y + bounds.size.height / 2)

    def mouse_event(self, button, pressed, click_state=1):
        down_type, up_type, button_number = MOUSE_BUTTONS[button]
        event = Quartz.CGEventCreateMouseEvent(
            None, down_type if pressed else up_type, self.cursor_position(), button_number
        )
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, click_state)
        post(event)

    def click(self, button, click_state):
        self.mouse_event(button, True, click_state)
        self.mouse_event(button, False, click_state)

    def set_button(self, button, pressed):
        self.mouse_event(button, pressed)
        if button == "left":
            self.left_button_held = pressed

    def scroll(self, delta_x, delta_y):
        event = Quartz.CGEventCreateScrollWheelEvent(
            None, Quartz.kCGScrollEventUnitPixel, 2, int(round(delta_y)), int(round(delta_x))
        )
        post(event)

    def press_key(self, name):
        key_code = KEY_CODES[name]
        for pressed in (True, False):
            post_key(key_code, pressed)

    def next_window(self):
        now = time.monotonic()
        if now - self.window_cycle_time > WINDOW_CYCLE_SECONDS or not self.window_cycle:
            self.window_cycle = on_screen_windows()
            self.window_cycle_index = 0
        self.window_cycle_time = now
        if len(self.window_cycle) < 2:
            return
        self.window_cycle_index = (self.window_cycle_index + 1) % len(self.window_cycle)
        focus_window(*self.window_cycle[self.window_cycle_index])

    def press_shortcut(self, name):
        if name == "next_window":
            self.next_window()
            return
        key_code, modifiers = SHORTCUTS[name]
        flags = 0
        for modifier in modifiers:
            flags |= MODIFIER_FLAGS[modifier]
            post_key(MODIFIER_KEY_CODES[modifier], True, flags)
        post_key(key_code, True, flags)
        post_key(key_code, False, flags)
        for modifier in reversed(modifiers):
            flags &= ~MODIFIER_FLAGS[modifier]
            post_key(MODIFIER_KEY_CODES[modifier], False, flags)

    def type_text(self, text):
        for character in text:
            for pressed in (True, False):
                event = Quartz.CGEventCreateKeyboardEvent(None, 0, pressed)
                Quartz.CGEventKeyboardSetUnicodeString(event, len(character.encode("utf-16-le")) // 2, character)
                post(event)

    def press_media_key(self, name):
        key = MEDIA_KEYS[name]
        for flags, state in ((0xA00, 0xA), (0xB00, 0xB)):
            event = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                SYSTEM_DEFINED_EVENT, (0, 0), flags, 0, 0, None, AUX_CONTROL_SUBTYPE, (key << 16) | (state << 8), -1
            )
            post(event.CGEvent(), flags=None)
