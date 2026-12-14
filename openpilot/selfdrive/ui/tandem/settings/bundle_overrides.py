"""Tuner Mode › Bundle Overrides (design/tunerbundles.html, tunerbundles-lead.html): each item a power-user bundle sets,
switched on its own, and Developer View's bar metrics (barmetrics.html).

A bundle (settings/bundles.py) sets StarPilot 7's Appearance settings together. Here each item can differ from what its
bundle sets: OVERRIDE marks one that does, and turning the bundle off or on again sets every item back. Developer View
sets one StarPilot setting (its sidebar); its bar metrics are Tandem's own (prefs.DEVELOPER_STRIP), read by
onroad/developer.py. StarPilot 6's per-metric panel switches have no StarPilot 7 setting.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from openpilot.starpilot.ui.raylib import rl

from openpilot.system.ui.lib.application import MousePos
from openpilot.system.ui.widgets import Widget
from openpilot.selfdrive.ui.tandem import draw, tokens as T
from openpilot.selfdrive.ui.tandem.base import Component, size_of
from openpilot.selfdrive.ui.tandem.blocks import Label
from openpilot.selfdrive.ui.tandem.controls import Badge, Button, ButtonStyle, Segmented, Switch, Tone
from openpilot.selfdrive.ui.tandem.i18n import N_, t_, tn_, translate
from openpilot.selfdrive.ui.tandem.layout import FILL, Align, column, inset
from openpilot.selfdrive.ui.tandem.onroad.developer import STRIP_MAX, STRIP_METRICS, strip_keys
from openpilot.selfdrive.ui.tandem.overlays import Sheet
from openpilot.selfdrive.ui.tandem.prefs import DEVELOPER_STRIP
from openpilot.selfdrive.ui.tandem.rows import ListPanel, SettingRow
from openpilot.selfdrive.ui.tandem.settings.bundles import APPEARANCE, BUNDLES, DEVELOPER_VIEW, LEAD_INSIGHTS, Bundle, Item
from openpilot.selfdrive.ui.tandem.settings.pages import Rebuilding
from openpilot.selfdrive.ui.tandem.settings.speed_steering import Rows

if TYPE_CHECKING:
  from openpilot.selfdrive.ui.tandem.settings.window import SettingsWindow

OVERRIDE = N_("Override")
ITEM_LINES = {"DeveloperSidebar": N_("The side panel with lead, device and controls data"),
              "HideLeadMarker": N_("The marker under the car ahead"),
              "LeadInfo": N_("Its distance above the marker"),
              "ShowBrakeStatus": N_("The pedals beside the speed")}


class Overrides:
  """The bundles' items as StarPilot holds them, and Developer View's bar metrics.

  Args:
    rows: StarPilot's settings pages.
  """

  def __init__(self, rows: Rows):
    self._rows = rows

  def bundle_on(self, bundle: Bundle) -> bool:
    return bundle.is_on(self._rows)

  def item_on(self, item: Item) -> bool:
    return self._rows(APPEARANCE).value(item.key) == item.on

  def set_item(self, item: Item, on: bool) -> None:
    self._rows(APPEARANCE).set(item.key, item.on if on else item.off)

  def editable(self, item: Item) -> bool:
    """StarPilot changes Appearance settings only while parked."""
    return self._rows(APPEARANCE).available(item.key)

  def differs(self, bundle: Bundle, item: Item) -> bool:
    """Whether an item isn't what its bundle sets: the bundle's on value while it's on, its off value while it's off."""
    expected = item.on if self.bundle_on(bundle) else item.off
    return self._rows(APPEARANCE).value(item.key) != expected

  def bundle_changes(self, bundle: Bundle) -> int:
    return sum(self.differs(bundle, item) for item in bundle.items)

  def changes(self) -> int:
    return sum(self.bundle_changes(bundle) for bundle in BUNDLES)

  def strip(self) -> list[str]:
    """The bar's metrics, in the order they're drawn; unset reads as the default five."""
    return strip_keys(DEVELOPER_STRIP.get())

  def toggle_strip(self, key: str) -> None:
    """Adds or removes a metric. Adding one past STRIP_MAX does nothing; the picker shows the rest as unavailable."""
    picked = self.strip()
    if key in picked:
      picked.remove(key)
    elif len(picked) < STRIP_MAX and key in STRIP_METRICS:
      picked.append(key)
    DEVELOPER_STRIP.set(",".join(k for k in STRIP_METRICS if k in picked) or "none")

  def strip_summary(self) -> str:
    picked = self.strip()
    return " · ".join(translate(STRIP_METRICS[k][0]) for k in picked) if picked else translate(N_("None"))


class Beside(Component):
  """Widgets side by side at their own widths, against the right edge (a value and its button, a badge and a switch)."""
  grow_touch_target = False

  def __init__(self, items: Sequence[Widget], gap: float | None = None):
    super().__init__()
    self._items = [self._child(w) for w in items]
    self._gap = T.px(12) if gap is None else gap

  def _shown(self, max_width: float) -> list[tuple[Widget, float, float]]:
    return [(w, *size_of(w, max_width)) for w in self._items if w.is_visible]

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    shown = self._shown(max_width)
    return sum(w for _, w, _ in shown) + self._gap * max(0, len(shown) - 1), max((h for _, _, h in shown), default=0)

  def set_touch_valid_callback(self, touch_callback: Callable[[], bool]) -> None:
    super().set_touch_valid_callback(touch_callback)
    for w in self._items:
      w.set_touch_valid_callback(touch_callback)

  def set_parent_rect(self, parent_rect: rl.Rectangle) -> None:
    super().set_parent_rect(parent_rect)
    for w in self._items:
      w.set_parent_rect(parent_rect)

  def _render(self, rect: rl.Rectangle) -> None:
    x = rect.x + rect.width
    for w, width, height in reversed(self._shown(rect.width)):
      x -= width
      w.render(rl.Rectangle(x, rect.y + (rect.height - height) / 2, width, height))
      x -= self._gap


class StripPicker(Component):
  """Developer View's bar metrics (design/barmetrics.html): a tile for each, picked or not. With STRIP_MAX picked the rest
  dim until one is taken away."""
  grow_touch_target = False
  COLUMNS = 3

  def __init__(self, overrides: Overrides):
    super().__init__()
    self._overrides = overrides
    self._keys = list(STRIP_METRICS)
    self._pressed: str | None = None

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    rows = -(-len(self._keys) // self.COLUMNS)
    return max_width, rows * T.px(78) + (rows - 1) * T.px(10)

  def _cells(self, rect: rl.Rectangle) -> list[tuple[str, rl.Rectangle]]:
    """The tiles, 78 mock px tall or shorter when the sheet has less room (Larger text), so the last row stays on screen."""
    gap, rows = T.px(10), -(-len(self._keys) // self.COLUMNS)
    room = (rect.height - gap * (rows - 1)) / rows if rect.height > 0 else T.px(78)
    tile = max(T.px(56), min(T.px(78), room))
    w = (rect.width - gap * (self.COLUMNS - 1)) / self.COLUMNS
    return [(k, rl.Rectangle(rect.x + (i % self.COLUMNS) * (w + gap), rect.y + (i // self.COLUMNS) * (tile + gap), w, tile))
            for i, k in enumerate(self._keys)]

  def _hit(self, pos: MousePos) -> str | None:
    return next((k for k, cell in self._cells(self._rect) if rl.check_collision_point_rec(rl.Vector2(pos.x, pos.y), cell)), None)

  def _handle_mouse_press(self, mouse_pos: MousePos) -> None:
    self._pressed = self._hit(mouse_pos)

  def _handle_mouse_release(self, mouse_pos: MousePos) -> None:
    super()._handle_mouse_release(mouse_pos)
    hit = self._hit(mouse_pos)
    if hit is not None and hit == self._pressed:
      self._overrides.toggle_strip(hit)
    self._pressed = None

  def _render(self, rect: rl.Rectangle) -> None:
    picked = self._overrides.strip()
    full = len(picked) >= STRIP_MAX
    for key, cell in self._cells(rect):
      on = key in picked
      draw.fill(cell, T.ACCENT_SELECTED if on else T.SURFACE_4, T.px(14))
      if on:
        draw.stroke(cell, T.ACCENT, T.px(14), T.px(2))
      elif self.is_pressed and key == self._pressed:
        draw.pressed(cell, T.px(14))
      body = inset(cell, x=T.px(16), y=T.px(12))
      label, line = column(body, [draw.line_height(T.font_px(17)), FILL], T.px(2))
      dim = full and not on
      draw.text(label, STRIP_METRICS[key][0], T.font_px(17), T.TEXT_MUTED if dim else T.TEXT, T.FONT_MONO_BOLD)
      draw.text(line, draw.fit(translate(STRIP_METRICS[key][1]), T.font_px(14), T.FONT, line.width), T.font_px(14),
                T.TEXT_MUTED if dim else T.TEXT_TERTIARY, v=Align.START)
      if on:
        draw.check(rl.Rectangle(body.x + body.width - T.px(18), label.y, T.px(18), label.height), T.ACCENT_TEXT, T.px(18))


def strip_sheet(overrides: Overrides, window: SettingsWindow) -> Sheet:
  """The Bar metrics sheet (design/barmetrics.html)."""
  return Sheet(N_("Bar metrics"), StripPicker(overrides),
               subtitle=lambda: t_("{} of {} picked. They spread evenly across the bar; pick none to hide it.", len(overrides.strip()),
                                   STRIP_MAX),
               actions=[Button(N_("Done"), window.dismiss, ButtonStyle.PRIMARY)], on_dismiss=window.dismiss)


class BundleHeader(Component):
  """The bundle tabs on the left, and whether that bundle is on at the right."""
  grow_touch_target = False

  def __init__(self, overrides: Overrides, tab: Callable[[], int], set_tab: Callable[[int], None]):
    super().__init__()
    self._overrides = overrides
    self._tab = tab
    self._tabs = self._child(Segmented([b.name for b in BUNDLES], tab, set_tab, height=T.px(48), font_size=T.font_px(15)))

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    return max_width, T.px(72)

  def set_parent_rect(self, parent_rect: rl.Rectangle) -> None:
    super().set_parent_rect(parent_rect)
    self._tabs.set_parent_rect(parent_rect)

  def set_touch_valid_callback(self, touch_callback: Callable[[], bool]) -> None:
    super().set_touch_valid_callback(touch_callback)
    self._tabs.set_touch_valid_callback(touch_callback)

  def _render(self, rect: rl.Rectangle) -> None:
    body = inset(rect, left=T.PANEL_HEADER_INSET, right=T.px(16))
    w, h = self._tabs.preferred_size(body.width)
    self._tabs.render(rl.Rectangle(body.x, body.y + (body.height - h) / 2, w, h))
    on = self._overrides.bundle_on(BUNDLES[self._tab()])
    draw.text(body, N_("Bundle on") if on else N_("Bundle off"), T.font_px(14), T.SUCCESS_TEXT if on else T.TEXT_MUTED, T.FONT_SEMIBOLD,
              Align.END)


def _item_row(overrides: Overrides, bundle: Bundle, item: Item) -> SettingRow:
  badge = Badge(OVERRIDE, Tone.WARNING)
  badge.set_visible(lambda: overrides.differs(bundle, item))
  line = SettingRow(item.name, ITEM_LINES.get(item.key), Beside([badge, Switch(lambda: overrides.item_on(item),
                                                                                     lambda on: overrides.set_item(item, on))]))
  line.set_enabled(lambda: overrides.editable(item))
  return line


def _footnote(overrides: Overrides, bundle: Bundle) -> str:
  if bundle is DEVELOPER_VIEW:
    return translate(N_("The panel's device and controls sections show whenever the sidebar is on; StarPilot 7 has no switch for each."))
  n, total = overrides.bundle_changes(bundle), len(bundle.items)
  reset = translate(N_("Turning Lead Insights off or on again sets all three."))
  return f"{tn_('{} of {} items differs from the bundle.', '{} of {} items differ from the bundle.', n, n, total)} {reset}" if n else reset


def bundle_overrides_panel(overrides: Overrides, window: SettingsWindow) -> Widget:
  """Tuner Mode › Bundle Overrides: a tab for each bundle, with its items (and, for Developer View, Bar metrics)."""
  state = {"tab": 0}

  def tab() -> int:
    return state["tab"]

  def set_tab(index: int) -> None:
    state["tab"] = index

  def build() -> Widget:
    bundle = BUNDLES[tab()]
    items: list[Widget] = [BundleHeader(overrides, tab, set_tab)]
    items += [_item_row(overrides, bundle, item) for item in bundle.items]
    if bundle is DEVELOPER_VIEW:
      summary = Label(overrides.strip_summary, T.font_px(15), T.TEXT_SECONDARY, T.FONT_MONO_BOLD, fit=True)
      choose = Button(N_("Choose"), lambda: window.present(strip_sheet(overrides, window)),
                      accessory=lambda r, c, s: draw.chevron(r, T.TEXT_TERTIARY, s))
      items.append(SettingRow(N_("Bar metrics"), N_("Up to five numbers in a strip above the bar"), Beside([summary, choose])))
    return ListPanel(items, footnote=lambda: _footnote(overrides, BUNDLES[tab()]))

  assert LEAD_INSIGHTS in BUNDLES and DEVELOPER_VIEW in BUNDLES
  return Rebuilding(tab, build)
