"""Display: the driving screen and the path's look.

StarPilot 7 keeps the camera, driver camera, style banner, blind spot border and power-user switches in its Appearance
owner, and the path in its onroad layout; both change only while parked. Text size, reduce motion and the lead car tag
are Tandem's own. StarPilot 7 dropped its compass and turn signal animations, so the compass and Turn Signal (with its
Whimsy packs, onroad/turn_signals.py) are Tandem's own; it also dropped boot logos and the startup message, so those
rows are gone.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from openpilot.starpilot.ui.raylib import rl

from openpilot.selfdrive.ui.tandem import draw, tokens as T
from openpilot.selfdrive.ui.tandem.base import Component
from openpilot.selfdrive.ui.tandem.layout import FILL, Align, column, inset, place
from openpilot.selfdrive.ui.tandem.controls import Button, ButtonStyle, Segmented, Switch, ValueButton
from openpilot.selfdrive.ui.tandem.overlays import Dialog, Sheet
from openpilot.system.ui.widgets import DialogResult
from openpilot.selfdrive.ui.tandem.prefs import COMPASS, LARGER_TEXT, LEAD_TAG, REDUCE_MOTION, TURN_SIGNAL
from openpilot.selfdrive.ui.tandem.rows import ListPanel, SectionHeader, SettingRow
from openpilot.selfdrive.ui.tandem.settings.bundles import APPEARANCE, DEVELOPER_VIEW, LEAD_INSIGHTS, Bundle
from openpilot.selfdrive.ui.tandem.settings.speed_steering import Rows
from openpilot.selfdrive.ui.tandem.settings.starpilot7 import RoadStyle
from openpilot.selfdrive.ui.tandem.i18n import N_, t_
from openpilot.selfdrive.ui.tandem.onroad.turn_signals import STANDARD, WHIMSY, pack_frames
from openpilot.system.ui.lib.application import MousePos

if TYPE_CHECKING:
  from openpilot.selfdrive.ui.tandem.settings.window import SettingsWindow

PATH_COLOR = "#5AAAF880"   # Essentials blue at 50%, as release's Standard path
# Path Style -> StarPilot's path mode (and color). Acceleration is openpilot's own path, colored by gas and braking.
PATH_STYLES = [
  (N_("Standard"), N_("A calm blue path"), {"pathMode": "color", "path": PATH_COLOR}),
  (N_("Rainbow"), N_("A rainbow path"), {"pathMode": "rainbow"}),
  (N_("Acceleration"), N_("openpilot's path, colored by gas and braking"), {"pathMode": "acceleration"}),
]
PATH_MODES = ["color", "rainbow", "acceleration"]
# StarPilot's camera choices this offers; Driver and None are left to StarPilot's own screens.
CAMERA_VIEWS = [(N_("Auto"), "Auto"), (N_("Standard"), "Standard"), (N_("Wide"), "Wide")]
# Turn Signal: (name, pack). Standard is Essentials' chevrons in the speed pill; the rest are the Whimsy packs.
SIGNAL_STYLES = [(N_("Standard"), STANDARD)] + [(name, slug) for slug, name in WHIMSY.items()]
TEXT_SIZES = [N_("Standard"), N_("Larger")]   # the driving screen's text, icons and touch targets (onroad/size.py)


class Display:
  """Display settings: StarPilot's appearance rows and path style, and Tandem's own driving screen preferences."""

  def __init__(self, rows: Rows, road: RoadStyle):
    self._rows = rows
    self._road = road

  def _appearance(self, key: str) -> bool:
    return self._rows(APPEARANCE).on(key)

  def _set_appearance(self, key: str, on: bool) -> None:
    self._rows(APPEARANCE).set_on(key, on)

  def editable(self, key: str) -> bool:
    """Whether StarPilot would change this appearance row now (parked, and the saved value readable)."""
    return self._rows(APPEARANCE).available(key)

  # Driving screen

  @property
  def path_style(self) -> int:
    from openpilot.starpilot.ui.road_colors import path_mode
    mode = path_mode(self._road.get())
    return PATH_MODES.index(mode) if mode in PATH_MODES else 0

  def set_path_style(self, index: int) -> None:
    self._road.set(PATH_STYLES[index][2])

  def path_editable(self) -> bool:
    return self._road.editable()

  @property
  def signal_style(self) -> int:
    """The chosen Turn Signal, as its place in SIGNAL_STYLES; Standard until the driver picks."""
    chosen = TURN_SIGNAL.get() or STANDARD
    return next((i for i, (_, slug) in enumerate(SIGNAL_STYLES) if slug == chosen), 0)

  def set_signal_style(self, index: int) -> None:
    TURN_SIGNAL.set(SIGNAL_STYLES[index][1])

  def signal_name(self) -> str:
    return SIGNAL_STYLES[self.signal_style][0]

  @property
  def driving_style_banner(self) -> bool:
    return not self._appearance("HidePersonalityAlerts")

  def set_driving_style_banner(self, on: bool) -> None:
    self._set_appearance("HidePersonalityAlerts", not on)

  @property
  def blind_spot(self) -> bool:
    return self._appearance("BlindSpotMetrics")

  def set_blind_spot(self, on: bool) -> None:
    self._set_appearance("BlindSpotMetrics", on)

  @property
  def compass(self) -> bool:
    """Tandem's compass: the heading beside the street name in the onroad bar (prefs.COMPASS, onroad/compass.py)."""
    return COMPASS.get()

  def set_compass(self, on: bool) -> None:
    COMPASS.set(on)

  @property
  def lead_tag(self) -> bool:
    """Tandem's tag above the car ahead (prefs.LEAD_TAG); off leaves only the bar under it."""
    return LEAD_TAG.get()

  def set_lead_tag(self, on: bool) -> None:
    LEAD_TAG.set(on)

  @property
  def text_size(self) -> int:
    """0 Standard, 1 Larger: about 30% larger text, icons and buttons on every screen (prefs.LARGER_TEXT). The driving
    screen follows it at once (onroad/size.py); the others when the screen next starts (tokens.ZOOM)."""
    return 1 if LARGER_TEXT.get() else 0

  def set_text_size(self, index: int) -> None:
    LARGER_TEXT.set(index == 1)

  @property
  def reduce_motion(self) -> bool:
    """Long street names and turn instructions end in an ellipsis instead of scrolling (prefs.REDUCE_MOTION)."""
    return REDUCE_MOTION.get()

  def set_reduce_motion(self, on: bool) -> None:
    REDUCE_MOTION.set(on)

  def bundle(self, bundle: Bundle) -> tuple[Callable[[], bool], Callable[[bool], None]]:
    return (lambda: bundle.is_on(self._rows)), (lambda on: bundle.set(self._rows, on))

  def bundle_editable(self, bundle: Bundle) -> bool:
    return bundle.editable(self._rows)

  @property
  def camera_view(self) -> int:
    value = self._rows(APPEARANCE).value("CameraView")
    return next((i for i, (_, v) in enumerate(CAMERA_VIEWS) if v == value), 1)

  def set_camera_view(self, index: int) -> None:
    self._rows(APPEARANCE).set("CameraView", CAMERA_VIEWS[index][1])

  @property
  def driver_camera_in_reverse(self) -> bool:
    return self._appearance("DriverCamera")

  def set_driver_camera_in_reverse(self, on: bool) -> None:
    self._set_appearance("DriverCamera", on)

  def summary(self) -> str:
    return N_("Style banner shown") if self.driving_style_banner else N_("Style banner hidden")

  def path_summary(self) -> str:
    return t_("{} path", PATH_STYLES[self.path_style][0])


BUNDLE_LINES = {"Developer View": N_("Side panel with system and controls data."),
                "Lead Insights": N_("Distance to the car ahead, and the pedals on screen.")}


def bundle_items(bundle: Bundle) -> list[tuple[str, str]]:
  """(name, StarPilot's setting) for every option a bundle sets."""
  return [(item.name, item.key) for item in bundle.items]


class BundleGrid(Component):
  """The options a bundle sets, as tiles of name and param, four across (design/bundlesheet.html)."""
  grow_touch_target = False
  COLUMNS, TILE, GAP = 4, T.px(64), T.px(10)

  def __init__(self, bundle: Callable[[], Bundle]):
    super().__init__()
    self._bundle = bundle

  def _rows(self) -> int:
    return -(-len(bundle_items(self._bundle())) // self.COLUMNS)

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    rows = self._rows()
    return max_width, rows * self.TILE + (rows - 1) * self.GAP + T.px(16) + draw.line_height(T.SIZE_SUBTITLE)

  def _render(self, rect: rl.Rectangle) -> None:
    items = bundle_items(self._bundle())
    w = (rect.width - self.GAP * (self.COLUMNS - 1)) / self.COLUMNS
    for i, (name, key) in enumerate(items):
      tile = rl.Rectangle(rect.x + (i % self.COLUMNS) * (w + self.GAP), rect.y + (i // self.COLUMNS) * (self.TILE + self.GAP), w, self.TILE)
      draw.fill(tile, T.SURFACE_4, T.px(14))
      top, bottom = column(place(inset(tile, x=T.px(14)), w - T.px(28), T.px(44)), [T.px(24), FILL], T.px(2))
      draw.text(top, name, T.font_px(16), T.TEXT, T.FONT_SEMIBOLD)
      draw.text(bottom, key, T.font_px(12), T.TEXT_TERTIARY, T.FONT_MONO)
    note_y = rect.y + self._rows() * (self.TILE + self.GAP) + T.px(6)
    note = rl.Rectangle(rect.x, note_y, rect.width, draw.line_height(T.SIZE_SUBTITLE))
    draw.icon(rl.Rectangle(note.x, note.y, T.px(18), note.height), "info", T.ACCENT_TEXT, T.px(18))
    draw.text(inset(note, left=T.px(28)), N_("Switching off turns these back off."),
              T.SIZE_SUBTITLE, T.TEXT_SECONDARY)


def bundle_sheet(window: SettingsWindow, start: int = 0) -> Sheet:
  """What Developer View and Lead Insights each set, with tabs to switch between them."""
  bundles = [DEVELOPER_VIEW, LEAD_INSIGHTS]
  tab = [start]
  tabs = Segmented([b.name for b in bundles], lambda: tab[0], lambda i: tab.__setitem__(0, i), height=T.px(52), font_size=T.font_px(16))
  return Sheet(lambda: t_("{} sets", bundles[tab[0]].name), BundleGrid(lambda: bundles[tab[0]]),
               subtitle=N_("One switch for the details most drivers never need"),
               actions=[Button(N_("Done"), window.dismiss, ButtonStyle.PRIMARY)], on_dismiss=window.dismiss, header=tabs)


def driving_screen_panel(model: Display, window: SettingsWindow) -> ListPanel:
  """Display › Driving Screen: text size, and what the drive screen shows, by bundle and by switch."""
  dev_get, dev_set = model.bundle(DEVELOPER_VIEW)
  lead_get, lead_set = model.bundle(LEAD_INSIGHTS)

  def appearance(row: SettingRow, key: str) -> SettingRow:
    row.set_enabled(lambda: model.editable(key))
    return row

  developer = SettingRow(DEVELOPER_VIEW.name, BUNDLE_LINES[DEVELOPER_VIEW.name], Switch(dev_get, dev_set),
                         link=(t_("Sets {} options", len(bundle_items(DEVELOPER_VIEW))), lambda: window.present(bundle_sheet(window, 0))))
  developer.set_enabled(lambda: model.bundle_editable(DEVELOPER_VIEW))
  lead = SettingRow(LEAD_INSIGHTS.name, BUNDLE_LINES[LEAD_INSIGHTS.name], Switch(lead_get, lead_set),
                    link=(t_("Sets {} options", len(bundle_items(LEAD_INSIGHTS))), lambda: window.present(bundle_sheet(window, 1))))
  lead.set_enabled(lambda: model.bundle_editable(LEAD_INSIGHTS))
  return ListPanel([
    SettingRow(N_("Reduce Motion"), N_("Long street names end in … instead of scrolling"),
               Switch(lambda: model.reduce_motion, model.set_reduce_motion)),
    appearance(SettingRow(N_("Camera View"), N_("Wide shows more of the road at low speed"),
                          Segmented([name for name, _ in CAMERA_VIEWS], lambda: model.camera_view, model.set_camera_view)), "CameraView"),
    appearance(SettingRow(N_("Driver Camera in Reverse"), N_("Shows the inside camera while backing up"),
                          Switch(lambda: model.driver_camera_in_reverse, model.set_driver_camera_in_reverse)), "DriverCamera"),
    appearance(SettingRow(N_("Driving Style Banner"), N_("Shows the current style when it changes"),
                          Switch(lambda: model.driving_style_banner, model.set_driving_style_banner)), "HidePersonalityAlerts"),
    SettingRow(N_("Compass"), N_("Heading beside the street name, like NE"), Switch(lambda: model.compass, model.set_compass)),
    appearance(SettingRow(N_("Blind Spot Highlights"), N_("Colors the screen edge when a car is beside you"),
                          Switch(lambda: model.blind_spot, model.set_blind_spot)), "BlindSpotMetrics"),
    SettingRow(N_("Lead Car Tag"), N_("Numbers above the car ahead. Off keeps only the bar under it"), Switch(lambda: model.lead_tag, model.set_lead_tag)),
    SectionHeader(N_("POWER USER")),
    developer,
    lead,
  ], title=N_("Driving Screen"), footnote=N_("StarPilot changes the camera, banner and highlights only while parked."))


RESTART_MESSAGE = N_("Every screen changes size when the screen restarts. Later, it changes the next time you start the car.")
ALL_SCREENS_NOTE = N_("Home, settings, the keyboard, alerts and the driving screen follow it. Lists scroll, and controls that don't fit go under their names.")


def parked() -> bool:
  from openpilot.selfdrive.ui.ui_state import ui_state
  return not ui_state.started


def restart_screen() -> None:
  """Ends the screen's process; the manager starts it again (process_config: ui restarts on exit), at the new size."""
  os._exit(0)


def all_screens_panel(model: Display, window: SettingsWindow, is_parked: Callable[[], bool] = parked,
                      restart: Callable[[], None] = restart_screen) -> ListPanel:
  """Text Size for every screen (design/larger-display.html). Every screen but the driving screen is built at its size,
  so while parked a change offers to restart the screen now; otherwise it applies when the screen next starts."""
  def choose(index: int) -> None:
    if index == model.text_size:
      return
    model.set_text_size(index)
    if not is_parked():
      return

    def done(result: DialogResult) -> None:
      window.dismiss()
      if result == DialogResult.CONFIRM:
        restart()
    window.present(Dialog(N_("Restart the screen?"), RESTART_MESSAGE, N_("Restart now"), done, cancel_label=N_("Later"),
                          glyph=lambda r, c, sz: draw.icon(r, "restart", c, sz)))

  return ListPanel([
    SettingRow(N_("Text Size"), N_("Larger text, icons and buttons on every screen"), Segmented(TEXT_SIZES, lambda: model.text_size, choose)),
  ], title=N_("All Screens"), footnote=ALL_SCREENS_NOTE)


def theme_panel(model: Display, window: SettingsWindow) -> ListPanel:
  """How the path and the turn signal look, each one preset from pictures (design/displaytheme.html)."""
  def path_sheet() -> None:
    window.present(Sheet(N_("Path Style"), PathStylePicker(lambda: model.path_style, model.set_path_style),
                         subtitle=N_("How the path ahead is drawn"),
                         actions=[Button(N_("Done"), window.dismiss, ButtonStyle.PRIMARY)], on_dismiss=window.dismiss))

  def signal_sheet() -> None:
    window.present(Sheet(N_("Turn Signal"), SignalPicker(lambda: model.signal_style, model.set_signal_style),
                         subtitle=N_("Plays beside the speed while a blinker is on"),
                         actions=[Button(N_("Done"), window.dismiss, ButtonStyle.PRIMARY)], on_dismiss=window.dismiss))

  style = SettingRow(N_("Path Style"), N_("How the path ahead is drawn"), ValueButton(lambda: PATH_STYLES[model.path_style][0], path_sheet))
  style.set_enabled(model.path_editable)
  signal = SettingRow(N_("Turn Signal"), N_("Chevrons by the speed, or a whimsical animation"), ValueButton(model.signal_name, signal_sheet))
  return ListPanel([style, signal], title=N_("Theme"), end_divider=True)


def _hex(value: str, alpha: float = 1.0) -> rl.Color:
  return rl.Color(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), round(255 * alpha))


# Each style's preview, from the mock (a 220 x 150 picture): path corners at the top and bottom, lane line width, and the
# path's colors from the bottom of the path to the top, with its opacity.
PREVIEWS = [
  ((104, 116, 70, 150), 3, [(0.0, "3A73B3"), (1.0, "3A73B3")], 0.65),
  ((104, 116, 70, 150), 3, [(0.0, "E5484D"), (0.25, "F5A524"), (0.5, "F5E06B"), (0.75, "3FD08A"), (1.0, "5AAAF8")], 0.75),
  ((104, 116, 70, 150), 3, [(0.0, "3FD08A"), (0.6, "3FD08A"), (1.0, "F0B35A")], 0.6),
]
PREVIEW_W, PREVIEW_H = 220, 150
ROAD = _hex("132231")
LANE = _hex("5C6B7A")


def _gradient(stops: list[tuple[float, str]], t: float, alpha: float) -> rl.Color:
  for (t0, c0), (t1, c1) in zip(stops, stops[1:], strict=False):
    if t <= t1:
      f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
      a, b = _hex(c0), _hex(c1)
      return rl.Color(round(a.r + (b.r - a.r) * f), round(a.g + (b.g - a.g) * f), round(a.b + (b.b - a.b) * f), round(255 * alpha))
  return _hex(stops[-1][1], alpha)


def draw_path_preview(rect: rl.Rectangle, index: int) -> None:
  """The mock's little road picture: two lane lines and the path in this style, scaled to cover rect."""
  (top_l, top_r, bottom_l, bottom_r), lane_w, stops, alpha = PREVIEWS[index]
  scale = max(rect.width / PREVIEW_W, rect.height / PREVIEW_H)
  ox = rect.x + (rect.width - PREVIEW_W * scale) / 2
  oy = rect.y + (rect.height - PREVIEW_H * scale) / 2

  def at(x: float, y: float) -> rl.Vector2:
    return rl.Vector2(ox + x * scale, oy + y * scale)

  draw.fill(rect, ROAD, T.px(12))
  rl.begin_scissor_mode(int(rect.x), int(rect.y), int(rect.width), int(rect.height))
  for a, b in (((100, 10), (30, 150)), ((120, 10), (190, 150))):
    rl.draw_line_ex(at(*a), at(*b), lane_w * scale, LANE)
  y0, y1 = at(0, 10).y, at(0, 150).y
  for i in range(int(y1 - y0)):   # the path, one pixel row at a time, so the color can change along it
    t = i / max(1.0, y1 - y0)
    left = top_l + (bottom_l - top_l) * t
    right = top_r + (bottom_r - top_r) * t
    x0 = at(left, 0).x
    rl.draw_rectangle_rec(rl.Rectangle(x0, y0 + i, at(right, 0).x - x0, 1), _gradient(stops, 1 - t, alpha))
  rl.end_scissor_mode()


class PathStylePicker(Component):
  """The path styles side by side, each a picture of the path in that style, with its name under it."""
  GAP = T.px(14)

  def __init__(self, selected: Callable[[], int], on_change: Callable[[int], None]):
    super().__init__()
    self._selected = selected
    self._on_change = on_change
    self._pressed: int | None = None

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    return max_width, T.px(214) + T.px(14) + draw.line_height(T.SIZE_SUBTITLE)

  def _cards(self) -> list[rl.Rectangle]:
    w = (self._rect.width - self.GAP * (len(PATH_STYLES) - 1)) / len(PATH_STYLES)
    return [rl.Rectangle(self._rect.x + i * (w + self.GAP), self._rect.y, w, self._card_h()) for i in range(len(PATH_STYLES))]

  def _card_h(self) -> float:
    """214 mock px, or shorter when the sheet has less room (Larger text), so the cards don't run off the screen."""
    room = self._rect.height - T.px(14) - draw.line_height(T.SIZE_SUBTITLE)
    return max(T.px(120), min(T.px(214), room)) if self._rect.height > 0 else T.px(214)

  def _hit(self, pos: MousePos) -> int | None:
    return next((i for i, r in enumerate(self._cards()) if rl.check_collision_point_rec(rl.Vector2(pos.x, pos.y), r)), None)

  def _handle_mouse_press(self, mouse_pos: MousePos) -> None:
    self._pressed = self._hit(mouse_pos)

  def _handle_mouse_release(self, mouse_pos: MousePos) -> None:
    super()._handle_mouse_release(mouse_pos)
    hit = self._hit(mouse_pos)
    if hit is not None and hit == self._pressed and hit != self._selected():
      self._on_change(hit)
    self._pressed = None

  def _render(self, rect: rl.Rectangle) -> None:
    selected = self._selected()
    for i, card in enumerate(self._cards()):
      chosen = i == selected
      draw.fill(card, T.SURFACE_4, T.px(20))
      if chosen:
        draw.stroke(card, T.ACCENT, T.px(20), T.px(2))
      elif self.is_pressed and i == self._pressed:
        draw.pressed(card, T.px(20))
      body = inset(card, T.px(12))
      label_h = draw.line_height(T.font_px(18))
      draw_path_preview(rl.Rectangle(body.x, body.y, body.width, body.height - label_h - T.px(12)), i)
      draw.text(rl.Rectangle(body.x, body.y + body.height - label_h, body.width, label_h), PATH_STYLES[i][0], T.font_px(18), T.TEXT,
                T.FONT_BOLD if chosen else T.FONT_SEMIBOLD, Align.CENTER)
    note = rl.Rectangle(rect.x, rect.y + self._card_h() + T.px(14), rect.width, draw.line_height(T.SIZE_SUBTITLE))
    draw.text(note, N_("Acceleration is openpilot's own path, colored by gas and braking."),
              T.SIZE_SUBTITLE, T.TEXT_TERTIARY)


def figure_bounds(path: Path) -> tuple[int, int, int, int] | None:
  """(x, y, width, height) of a frame's figure, ignoring faint motion trails (alpha 30% or less), as StarPilot's own
  preview cropped it; None if the frame can't be read or is empty."""
  try:
    from PIL import Image
    with Image.open(path) as frame:
      box = frame.convert("RGBA").getchannel("A").point(lambda a: 255 if a > 0.3 * 255 else 0).getbbox()
  except OSError:
    return None
  return (box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None


class SignalThumb:
  """One frame from the middle of a Whimsy pack, cropped to the figure, loaded the first time it's drawn."""

  def __init__(self, slug: str):
    self._slug = slug
    self._texture: rl.Texture | None = None
    self._loaded = False

  def _load(self) -> None:
    self._loaded = True
    frames = pack_frames(self._slug)
    if not frames:
      return
    path = frames[len(frames) // 2]
    image = rl.load_image(str(path))
    try:
      if image.width > 0 and image.height > 0:
        box = figure_bounds(path)
        if box is not None:   # StarPilot 7's raylib has no image_alpha_crop
          rl.image_crop(image, rl.Rectangle(*box))  # type: ignore[attr-defined]  # raylib_nb's stubs omit it
        texture = rl.load_texture_from_image(image)
        if texture.id:
          rl.set_texture_filter(texture, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
          self._texture = texture
    finally:
      rl.unload_image(image)

  def draw(self, rect: rl.Rectangle) -> None:
    """Draws the frame centered in rect, or "No preview" when the pack is missing."""
    if not self._loaded:
      self._load()
    if self._texture is None:
      draw.text(rect, N_("No preview"), T.SIZE_SUBTITLE, T.TEXT_TERTIARY, h=Align.CENTER)
      return
    t = self._texture
    scale = min(rect.width * 0.8 / t.width, rect.height * 0.8 / t.height, 1.5)   # small figures (the ball) stay near their size on the road
    box = place(rect, t.width * scale, t.height * scale)
    rl.draw_texture_pro(t, rl.Rectangle(0, 0, t.width, t.height), box, rl.Vector2(0, 0), 0, rl.WHITE)


def draw_signal_standard(rect: rl.Rectangle) -> None:
  """Essentials' signal: the chevrons lit beside the speed in its pill."""
  size = T.font_px(44)
  w = T.px(18) + T.px(34) + T.px(10) + draw.text_width("62", size, T.FONT_EXTRABOLD) + T.px(18)
  pill = place(rect, w, T.px(64))
  draw.fill(pill, T.BG, T.px(16))
  body = inset(pill, x=T.px(18))
  chevrons = rl.Rectangle(body.x, body.y, T.px(34), body.height)
  draw.icon(rl.Rectangle(chevrons.x, chevrons.y, T.px(20), chevrons.height), "back", draw.alpha(T.ACCENT, 0.35), T.px(22))
  draw.icon(rl.Rectangle(chevrons.x + T.px(14), chevrons.y, T.px(20), chevrons.height), "back", T.ACCENT, T.px(22))
  draw.text(inset(body, left=T.px(44)), "62", size, T.TEXT, T.FONT_EXTRABOLD)


class SignalPicker(Component):
  """Standard, then the Whimsy animations, side by side like the path styles: a picture of each with its name under it."""
  GAP = T.px(14)
  CARD_H = T.px(214)

  def __init__(self, selected: Callable[[], int], on_change: Callable[[int], None]):
    super().__init__()
    self._selected = selected
    self._on_change = on_change
    self._pressed: int | None = None
    self._thumbs = {slug: SignalThumb(slug) for _, slug in SIGNAL_STYLES[1:]}

  def _label_h(self) -> float:
    return draw.line_height(T.font_px(13)) + T.px(8)

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    return max_width, self._label_h() + self.CARD_H + T.px(14) + draw.line_height(T.SIZE_SUBTITLE)

  def _card_h(self) -> float:
    """CARD_H, or shorter when the sheet has less room (Larger text): the cards shrink rather than run off the screen."""
    room = self._rect.height - self._label_h() - T.px(14) - draw.line_height(T.SIZE_SUBTITLE)
    return max(T.px(120), min(self.CARD_H, room)) if self._rect.height > 0 else self.CARD_H

  def _cards(self) -> list[rl.Rectangle]:
    n = len(SIGNAL_STYLES)
    w = (self._rect.width - self.GAP * (n - 1)) / n
    y = self._rect.y + self._label_h()
    return [rl.Rectangle(self._rect.x + i * (w + self.GAP), y, w, self._card_h()) for i in range(n)]

  def _hit(self, pos: MousePos) -> int | None:
    return next((i for i, r in enumerate(self._cards()) if rl.check_collision_point_rec(rl.Vector2(pos.x, pos.y), r)), None)

  def _handle_mouse_press(self, mouse_pos: MousePos) -> None:
    self._pressed = self._hit(mouse_pos)

  def _handle_mouse_release(self, mouse_pos: MousePos) -> None:
    super()._handle_mouse_release(mouse_pos)
    hit = self._hit(mouse_pos)
    if hit is not None and hit == self._pressed and hit != self._selected():
      self._on_change(hit)
    self._pressed = None

  def _render(self, rect: rl.Rectangle) -> None:
    selected = self._selected()
    cards = self._cards()
    label = rl.Rectangle(rect.x, rect.y, rect.width, draw.line_height(T.font_px(13)))
    for x, text in ((cards[0].x, N_("ESSENTIALS")), (cards[1].x, N_("WHIMSY"))):
      draw.text(rl.Rectangle(x, label.y, rect.width, label.height), text, T.font_px(13), T.TEXT_SECONDARY, T.FONT_BOLD, tracking=T.px(1.6))
    for i, card in enumerate(cards):
      chosen = i == selected
      draw.fill(card, T.SURFACE_4, T.px(20))
      if chosen:
        draw.stroke(card, T.ACCENT, T.px(20), T.px(2))
      elif self.is_pressed and i == self._pressed:
        draw.pressed(card, T.px(20))
      body = inset(card, T.px(12))
      label_h = draw.line_height(T.font_px(18))
      art = rl.Rectangle(body.x, body.y, body.width, body.height - label_h - T.px(12))
      draw.fill(art, ROAD, T.px(12))
      if i == 0:
        draw_signal_standard(art)
      else:
        self._thumbs[SIGNAL_STYLES[i][1]].draw(art)
      draw.text(rl.Rectangle(body.x, body.y + body.height - label_h, body.width, label_h), SIGNAL_STYLES[i][0], T.font_px(18), T.TEXT,
                T.FONT_BOLD if chosen else T.FONT_SEMIBOLD, Align.CENTER)
    note = rl.Rectangle(rect.x, cards[0].y + cards[0].height + T.px(14), rect.width, draw.line_height(T.SIZE_SUBTITLE))
    draw.text(note, N_("Whimsy animations cross the road above the bar while you signal; the chevrons by the speed stay."),
              T.SIZE_SUBTITLE, T.TEXT_TERTIARY)
