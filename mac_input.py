import Quartz
from AppKit import NSEvent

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

ARROW_KEY_FLAGS = Quartz.kCGEventFlagMaskSecondaryFn | Quartz.kCGEventFlagMaskNumericPad
ARROW_KEY_CODES = {123, 124, 125, 126}
FUNCTION_KEY_CODES = {122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111, 117, 115, 119, 116, 121}

SHORTCUTS = {
    "browser_back": (33, ("command",)),
    "browser_forward": (30, ("command",)),
    "previous_tab": (48, ("control", "shift")),
    "next_tab": (48, ("control",)),
    "previous_space": (123, ("control",)),
    "next_space": (124, ("control",)),
    "fullscreen": (3, ("control", "command")),
    "close_window": (13, ("command",)),
    "quit_app": (12, ("command",)),
    "screenshot": (20, ("command", "shift")),
    "record_screen": (23, ("command", "shift")),
    "stop_recording": (53, ("control", "command")),
    "mission_control": (126, ("control",)),
    "show_desktop": (103, ()),
}

MODIFIER_FLAGS = {
    "command": Quartz.kCGEventFlagMaskCommand,
    "shift": Quartz.kCGEventFlagMaskShift,
    "control": Quartz.kCGEventFlagMaskControl,
    "option": Quartz.kCGEventFlagMaskAlternate,
}

MODIFIER_KEY_CODES = {
    "command": 55,
    "shift": 56,
    "control": 59,
    "option": 58,
}

MODIFIER_ORDER = ["control", "option", "shift", "command"]

COMBO_KEY_CODES = {
    **dict(zip("asdfhgzxcv", [0, 1, 2, 3, 4, 5, 6, 7, 8, 9])),
    **dict(zip("bqweryt", [11, 12, 13, 14, 15, 16, 17])),
    **dict(zip("oui", [31, 32, 34])), "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
    **dict(zip("1234657", [18, 19, 20, 21, 22, 23, 26])), "9": 25, "8": 28, "0": 29,
    "=": 24, "-": 27, "]": 30, "[": 33, "'": 39, ";": 41, "\\": 42, ",": 43, "/": 44, ".": 47, "`": 50,
    "return": 36, "tab": 48, "space": 49, "delete": 51, "escape": 53, "forward_delete": 117,
    "home": 115, "end": 119, "page_up": 116, "page_down": 121,
    "left": 123, "right": 124, "down": 125, "up": 126,
    **{f"f{number}": code for number, code in zip(range(1, 13), [122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111])},
}

MOUSE_BUTTONS = {
    "left": (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp, Quartz.kCGMouseButtonLeft),
    "right": (Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp, Quartz.kCGMouseButtonRight),
}

SYSTEM_DEFINED_EVENT = 14
AUX_CONTROL_SUBTYPE = 8


def accessibility_granted(prompt=True):
    try:
        from HIServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
    except ImportError:
        return True
    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: prompt}))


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

    def point_at(self, fraction_x, fraction_y):
        bounds = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
        self.warp_to(bounds.origin.x + fraction_x * (bounds.size.width - 1), bounds.origin.y + fraction_y * (bounds.size.height - 1))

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
        flags = ARROW_KEY_FLAGS if key_code in ARROW_KEY_CODES else 0
        for pressed in (True, False):
            post_key(key_code, pressed, flags)

    def press_shortcut(self, name):
        key_code, modifiers = SHORTCUTS[name]
        self.press_key_code(key_code, modifiers)

    def press_combo(self, key_name, modifiers):
        key_code = COMBO_KEY_CODES[str(key_name).lower()]
        chosen = [modifier for modifier in MODIFIER_ORDER if modifier in set(modifiers)]
        self.press_key_code(key_code, chosen)

    def press_key_code(self, key_code, modifiers):
        flags = 0
        for modifier in modifiers:
            flags |= MODIFIER_FLAGS[modifier]
            post_key(MODIFIER_KEY_CODES[modifier], True, flags)
        key_flags = flags | (ARROW_KEY_FLAGS if key_code in ARROW_KEY_CODES else 0)
        key_flags |= Quartz.kCGEventFlagMaskSecondaryFn if key_code in FUNCTION_KEY_CODES else 0
        post_key(key_code, True, key_flags)
        post_key(key_code, False, key_flags)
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
