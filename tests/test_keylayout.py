"""Key map geometry, key names and the read-modify-write of single keys."""

import pytest

from atk_yogo import keylayout as kl
from atk_yogo.device import AtkYogo


def _x(name):
    return kl.LAYOUT[kl.key_index(name)][2]


def test_rows_match_the_led_order():
    assert [len(r) for r in kl.KEY_ROWS] == [16, 15, 15, 14, 14, 10]
    assert all(sum(w for _, w in row) == 16 for row in kl.KEY_ROWS)
    assert len(set(kl.KEY_NAMES)) == kl.NLED == 84
    assert [kl.key_index(k) for k in ("esc", "grave", "tab", "caps", "lshift", "lctrl",
                                      "right")] == [0, 16, 31, 46, 60, 74, 83]


def test_key_centres():
    assert (_x("esc"), _x("q"), _x("a"), _x("z")) == (0.5, 2.0, 2.25, 2.75)
    assert _x("space") == 6.875
    # the right-hand column is straight
    assert {_x(k) for k in ("del", "home", "end", "pgup", "pgdn", "right")} == {15.5}


def test_names_and_aliases():
    assert all(v in kl.KEY_NAMES for v in kl.ALIASES.values())
    assert not set(kl.ALIASES) & set(kl.KEY_NAMES)
    assert kl.key_index("ESC") == 0
    assert kl.key_index(" ") == kl.key_index("space")
    assert kl.key_index("\\") == kl.key_index("backslash")
    with pytest.raises(ValueError, match="unknown key"):
        kl.key_index("nope")


@pytest.mark.parametrize("effect", kl.EFFECTS.values())
def test_effects_give_one_valid_colour_per_led(effect):
    for t in (0.0, 1.3, 60.0):
        frame = effect(t, kl.LAYOUT)
        assert len(frame) == kl.NLED
        assert all(0 <= c <= 255 for px in frame for c in px)


class _Fake(AtkYogo):
    def __init__(self, mode, brightness):
        super().__init__(None)
        self.state = {"mode": mode, "brightness": brightness}
        self.written = None

    def get_backlight(self):
        return self.state

    def read_key_colors(self):
        return [(1, 2, 3)] * 128

    def set_key_colors(self, pixels, *, set_mode=False, brightness=None):
        self.written = (list(pixels), set_mode, brightness)


def test_update_keeps_the_other_keys_in_custom_mode():
    dev = _Fake(253, 40)
    dev.update_key_colors({5: (255, 0, 0)})
    pixels, set_mode, _ = dev.written
    assert pixels[5] == (255, 0, 0) and pixels[4] == (1, 2, 3)
    assert not set_mode


def test_update_from_another_mode_starts_dark_and_visible():
    dev = _Fake(4, 0)
    dev.update_key_colors({5: (255, 0, 0)})
    pixels, set_mode, brightness = dev.written
    assert pixels[5] == (255, 0, 0) and pixels[4] == (0, 0, 0)
    assert set_mode and brightness == 80
