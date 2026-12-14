"""Essentials design tokens. See design/tokens.md.

The mocks are drawn on a 1125x563 frame; the comma 3/3X panel is 2160x1080, so one mock
px is SCALE device px. Layout values below are already in device px. Font sizes are the
values to pass to draw calls. The text patch in application.py multiplies them by
FONT_SCALE, which is what turns a draw size into the same em size as CSS (the atlases
are sized by line height), so a mock's CSS font-size converts with SCALE alone.
"""

import functools
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from openpilot.starpilot.ui.raylib import rl

from openpilot.system.ui.lib.application import FontWeight
from openpilot.selfdrive.ui.tandem.fonts import ExtraFont

SCALE = 2160 / 1125
LARGER = 1.3   # Display › All Screens › Text Size: Larger (design/larger-*.html), as the driving screen's onroad/size.py


def _saved_zoom() -> float:
  """Text Size when the screen starts: TANDEM_TEXT_SIZE (larger or standard) for renders and tests, else the saved
  preference. It's read once, as many sizes are worked out when the screens are built: a change restarts the screen."""
  chosen = os.environ.get("TANDEM_TEXT_SIZE")
  if chosen:
    return LARGER if chosen == "larger" else 1.0
  try:
    from openpilot.selfdrive.ui.tandem.prefs import LARGER_TEXT
    return LARGER if LARGER_TEXT.get() else 1.0
  except Exception:
    return 1.0


ZOOM = _saved_zoom()
_zoom = ZOOM


def px(mock_px: float) -> int:
  """A mock's CSS px in device px, at the screen's Text Size."""
  return round(mock_px * SCALE * _zoom)


def font_px(mock_px: float) -> int:
  return round(mock_px * SCALE * _zoom)


def larger() -> bool:
  """Whether px() and font_px() are drawing at Larger (and not inside standard())."""
  return _zoom > 1.0


def pick(standard_mock: float, larger_mock: float) -> float:
  """A mock px value from the standard mock, or the larger-*.html mock where its layout differs from plain scaling."""
  return larger_mock if larger() else standard_mock


@contextmanager
def standard() -> Iterator[None]:
  """Standard sizes inside: the driving screen does its own Larger (onroad/size.py) and is built and drawn in here."""
  global _zoom
  saved, _zoom = _zoom, 1.0
  if saved != 1.0:
    _set_sizes()
  try:
    yield
  finally:
    _zoom = saved
    if saved != 1.0:
      _set_sizes()


def standard_sizes[F: Callable[..., Any]](method: F) -> F:
  """Runs a method inside standard(): for the driving screen's builders and drawing."""
  @functools.wraps(method)
  def wrapped(*args: Any, **kwargs: Any) -> Any:
    with standard():
      return method(*args, **kwargs)
  return wrapped  # type: ignore[return-value]


def _hex(value: str, alpha: int = 255) -> rl.Color:
  value = value.lstrip("#")
  return rl.Color(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), alpha)


# ── Surfaces, darkest to lightest ──
BG = _hex("000000")                     # true-black page ground for OLED
SCRIM = _hex("050608")                  # behind sheets and dialogs
NAV_BAR = _hex("0E1013")
NAV_BAR_EDGE = _hex("1F242B")
SURFACE_1 = _hex("13161A")              # grouped strips, sidebar sections, power-user rows
STRIP_EDGE = _hex("252A31")             # outline of the power-user strip
SURFACE_2 = _hex("16191D")              # panels and sheets
SURFACE_3 = _hex("1A1D22")              # hub tiles, cards on BG
SURFACE_4 = _hex("1E2227")              # cards inside a panel
CONTROL = _hex("23272E")                # segmented track, secondary buttons, row dividers
CONTROL_NAV = _hex("1F2328")            # back/close and onroad controls
KEY = _hex("262A31")                    # keyboard keys
KEY_MOD = _hex("353A43")                # shift, backspace, 123
TRACK = _hex("2A2F36")                  # slider and progress tracks, input outlines

# ── Text ──
TEXT = _hex("F2F5F9")
TEXT_SECONDARY = _hex("C9D0DA")         # labels on controls, unselected segments, nav
TEXT_TERTIARY = _hex("AEB6C2")          # row subtitles, data labels
TEXT_MUTED = _hex("8FA0B5")             # section labels, footnotes

# ── Accent (blue) ──
ACCENT = _hex("5AAAF8")                 # selected segment, primary buttons, switch on
ACCENT_INK = _hex("0B1A2B")             # text on ACCENT
ACCENT_TEXT = _hex("7DBBF9")            # links, icons, section headings
ACCENT_SURFACE = _hex("1F2E45")         # icon wells, selected sidebar item, speed chips
ACCENT_SELECTED = _hex("182434")        # selected card fill, with a 2 mock px ACCENT edge
ACCENT_EDGE = _hex("2D4A6E")             # edge of the active card (the current model)
ACCENT_INSET = _hex("13202E")            # boxes inside the active card
ACCENT_CHIP_TEXT = _hex("DCEBFF")

# ── Status ──
SUCCESS = _hex("1F9A55")                # engaged border, engage button
SUCCESS_BRIGHT = _hex("3FD08A")         # turn signal chevrons, status dots
SUCCESS_TEXT = _hex("6FD8A0")
SUCCESS_SURFACE = _hex("13301F")
SUCCESS_CARD = _hex("13221A")           # a card for something that worked (button detected)
SUCCESS_EDGE = _hex("1F5A3A")
SUCCESS_WELL = _hex("1B3A28")
SUCCESS_CHIP_TEXT = _hex("D2F5E1")

WARNING = _hex("F0B35A")                # Tuner Mode, paused or blocked chips, working arc
WARNING_BORDER = _hex("E0A23A")         # warning alert border
WARNING_SURFACE = _hex("3A2E1B")
WARNING_BANNER = _hex("221D14")
WARNING_BANNER_BORDER = _hex("4A3B22")
WARNING_TITLE = _hex("FFD08A")
WARNING_CHIP_TEXT = _hex("FFE3B8")

DANGER = _hex("D9434F")                 # critical alert border
DANGER_BUTTON = _hex("C8404D")          # destructive confirm
DANGER_TEXT = _hex("F2A7B1")
DANGER_SURFACE = _hex("3A2026")
DANGER_BORDER = _hex("5A3A40")
DANGER_BANNER = _hex("2A1519")
DANGER_BANNER_BORDER = _hex("5A2A31")
DANGER_BANNER_ICON = _hex("E5646F")
DANGER_STRIPE = _hex("2A1A1E")          # the darker band of the hatched safety floor; the other is DANGER_SURFACE
CRITICAL_FILL = _hex("2A0E12")
DANGER_CHIP = _hex("4A161C", 242)      # the red status chip: fill, icon and text
DANGER_CHIP_ICON = _hex("FF7A84")
DANGER_CHIP_TEXT = _hex("FFD6DA")

# ── Switch ──
SWITCH_TRACK_ON = ACCENT
SWITCH_KNOB_ON = _hex("0E1520")
SWITCH_TRACK_OFF = _hex("343A44")
SWITCH_KNOB_OFF = TEXT

# ── Onroad ──
ONROAD_BAR_SCRIM_TOP = _hex("0B0D10", 0)        # bar is a vertical gradient between these
ONROAD_BAR_SCRIM_BOTTOM = _hex("0B0D10", 140)
ONROAD_CONTROL = _hex("1F2328", 204)
ONROAD_IDLE_BORDER = _hex("36536B")
ONROAD_CARD = _hex("0B0D10", 230)                # speed, status chips, road name
ONROAD_METRICS_STRIP = _hex("0B0D10", 153)
LEAD_MARKER = _hex("E9B44C")
STEER_ARC_TRACK = _hex("FFFFFF", 46)
STEER_ARC_COMFORT = _hex("FFFFFF", 230)          # under 60%
STEER_ARC_WORKING = WARNING                      # 60-85%
STEER_ARC_LIMIT = _hex("FF6A3D")                 # over 85% for STEER_LIMIT_HOLD_MS
STEER_ARC_LANE_TINT = _hex("FF8A4D")

# ── Type ──
FONT = FontWeight.NORMAL                        # Figtree Regular on every UI size
FONT_MEDIUM = FontWeight.MEDIUM
FONT_SEMIBOLD = FontWeight.SEMI_BOLD            # row titles, buttons, nav
FONT_BOLD = FontWeight.BOLD                     # panel titles, selected segments
FONT_EXTRABOLD = ExtraFont.EXTRA_BOLD           # screen titles, speed, big values (loaded on first use)
FONT_MONO = ExtraFont.MONO                      # Developer View (loaded on first use)
FONT_MONO_BOLD = ExtraFont.MONO_BOLD
FONT_UNIFONT = FontWeight.UNIFONT               # names in other scripts, e.g. the language list

SIZE_VALUE: int                         # value editors
SIZE_SPEED: int
SIZE_TITLE: int                         # screen titles
SIZE_PANEL_TITLE: int
SIZE_CARD_TITLE: int                    # hub tiles, card headings
SIZE_ROW_TITLE: int
SIZE_BODY: int                          # sidebar items, nav, primary buttons
SIZE_BUTTON: int                        # segments, secondary buttons
SIZE_LABEL: int
SIZE_SUBTITLE: int                      # row subtitles, footnotes
SIZE_CAPTION: int                       # section labels, drawn in capitals with CAPTION_TRACKING
SIZE_BADGE: int
CAPTION_TRACKING: int

# ── Shape ──
RADIUS_PANEL: int                       # panels, hub tiles, sheets (top corners 26)
RADIUS_SHEET: int
RADIUS_CARD: int                        # cards in a panel, nav pills
RADIUS_ITEM: int                        # sidebar items, list rows
RADIUS_SEGMENT_TRACK: int
RADIUS_CONTROL: int                     # buttons, chips
RADIUS_SEGMENT: int
RADIUS_BADGE: int
SELECTED_EDGE: int
DIVIDER = 2

# ── Layout ──
NAV_HEIGHT: int
NAV_BUTTON: int                         # back/close, StarPilot pill, tab height
SIDEBAR_WIDTH: int                      # narrower at Larger (design/larger-driving.html)
SIDEBAR_ITEM_HEIGHT: int
PAGE_INSET: int
PANEL_GAP: int
PANEL_HEADER_INSET: int
ROW_HEIGHT: int                         # a settings row, as on the Theme & Startup mock
SUB_ROW_HEIGHT: int                     # indented rows under a choice, on SURFACE_1
SEGMENT_HEIGHT: int                     # the whole track: 42 px segments inside 4 px of padding, as in the mocks
BUTTON_HEIGHT: int
PRIMARY_BUTTON_HEIGHT: int
SWITCH_WIDTH: int
SWITCH_HEIGHT: int
ICON_WELL: int
ONROAD_BAR_HEIGHT: int
ONROAD_CONTROL_SIZE: int
STATUS_CHIP_HEIGHT: int


def _set_sizes() -> None:
  """Works the size tokens out at the current zoom: at import, and in and out of standard()."""
  global SIZE_VALUE, SIZE_SPEED, SIZE_TITLE, SIZE_PANEL_TITLE, SIZE_CARD_TITLE, SIZE_ROW_TITLE, SIZE_BODY, SIZE_BUTTON
  global SIZE_LABEL, SIZE_SUBTITLE, SIZE_CAPTION, SIZE_BADGE, CAPTION_TRACKING, RADIUS_PANEL, RADIUS_SHEET, RADIUS_CARD
  global RADIUS_ITEM, RADIUS_SEGMENT_TRACK, RADIUS_CONTROL, RADIUS_SEGMENT, RADIUS_BADGE, SELECTED_EDGE, NAV_HEIGHT, NAV_BUTTON
  global SIDEBAR_WIDTH, SIDEBAR_ITEM_HEIGHT, PAGE_INSET, PANEL_GAP, PANEL_HEADER_INSET, ROW_HEIGHT, SUB_ROW_HEIGHT, SEGMENT_HEIGHT
  global BUTTON_HEIGHT, PRIMARY_BUTTON_HEIGHT, SWITCH_WIDTH, SWITCH_HEIGHT, ICON_WELL, ONROAD_BAR_HEIGHT, ONROAD_CONTROL_SIZE, STATUS_CHIP_HEIGHT
  SIZE_VALUE = font_px(72)
  SIZE_SPEED = font_px(62)
  SIZE_TITLE = font_px(28)
  SIZE_PANEL_TITLE = font_px(24)
  SIZE_CARD_TITLE = font_px(22)
  SIZE_ROW_TITLE = font_px(19)
  SIZE_BODY = font_px(18)
  SIZE_BUTTON = font_px(16)
  SIZE_LABEL = font_px(15)
  SIZE_SUBTITLE = font_px(14)
  SIZE_CAPTION = font_px(13)
  SIZE_BADGE = font_px(12)
  CAPTION_TRACKING = px(1.6)
  RADIUS_PANEL = px(22)
  RADIUS_SHEET = px(26)
  RADIUS_CARD = px(18)
  RADIUS_ITEM = px(14)
  RADIUS_SEGMENT_TRACK = px(13)
  RADIUS_CONTROL = px(12)
  RADIUS_SEGMENT = px(10)
  RADIUS_BADGE = px(8)
  SELECTED_EDGE = px(2)
  NAV_HEIGHT = px(102)
  NAV_BUTTON = px(74)
  SIDEBAR_WIDTH = px(pick(300, 214))
  SIDEBAR_ITEM_HEIGHT = px(56)
  PAGE_INSET = px(20)
  PANEL_GAP = px(18)
  PANEL_HEADER_INSET = px(22)
  ROW_HEIGHT = px(70)
  SUB_ROW_HEIGHT = px(48)
  SEGMENT_HEIGHT = px(50)
  BUTTON_HEIGHT = px(44)
  PRIMARY_BUTTON_HEIGHT = px(60)
  SWITCH_WIDTH = px(72)
  SWITCH_HEIGHT = px(42)
  ICON_WELL = px(62)
  ONROAD_BAR_HEIGHT = px(92)
  ONROAD_CONTROL_SIZE = px(74)
  STATUS_CHIP_HEIGHT = px(44)


_set_sizes()

MIN_TOUCH = 112                         # mock controls under 58 px grow to this

# ── States ──
PRESSED_OVERLAY = _hex("FFFFFF", 20)    # drawn over any control while touched
DISABLED_ALPHA = 0.5                    # whole row or control, label stays readable

# ── Motion ──
SHEET_MS = 240                          # sheets slide up, dialogs fade and scale from 96%
SWITCH_MS = 150
PRESSED_ROW_MS = 600                    # wheel-button "PRESSED" highlight after a press
STATUS_CHIP_HOLD_MS = 2000              # stays this long after its reason ends
STATUS_CHIP_FADE_MS = 200
TOAST_MS = 4000
STEER_LIMIT_HOLD_MS = 500
SPEED_LIMIT_PROMPT_MS = 8000            # higher-limit confirmation times out to Ignore
