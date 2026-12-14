"""Text Size for every screen (design/larger-*.html): tokens grow 30% at Larger, the driving screen keeps its own sizes, and
the layouts that don't simply scale change as the larger mocks show."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from openpilot.selfdrive.ui.tandem import prefs, tokens as T
from openpilot.selfdrive.ui.tandem.base import Component
from openpilot.selfdrive.ui.tandem.chrome import HubGrid, HubTile
from openpilot.selfdrive.ui.tandem.controls import Switch
from openpilot.selfdrive.ui.tandem.rows import SettingRow
from openpilot.selfdrive.ui.tandem.settings.display import all_screens_panel


@contextmanager
def larger_text() -> Iterator[None]:
  """The screen started at Larger, as tokens.ZOOM does from the saved preference."""
  saved = T._zoom
  T._zoom = T.LARGER
  T._set_sizes()
  try:
    yield
  finally:
    T._zoom = saved
    T._set_sizes()


class Box(Component):
  """A control of a fixed size in mock px."""

  def __init__(self, w: float, h: float) -> None:
    super().__init__()
    self._w, self._h = w, h

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    return T.px(self._w), T.px(self._h)

  def _render(self, rect: Any) -> None:
    pass


def test_tokens_grow_at_larger_and_the_driving_screen_keeps_standard() -> None:
  standard = (T.px(100), T.SIZE_TITLE, T.BUTTON_HEIGHT, T.SIDEBAR_WIDTH)
  with larger_text():
    assert T.larger() and T.px(100) == round(100 * T.SCALE * 1.3) and T.SIZE_TITLE == T.font_px(28)
    assert T.SIDEBAR_WIDTH == T.px(214)   # narrower than scaled (design/larger-driving.html)
    with T.standard():
      assert not T.larger() and (T.px(100), T.SIZE_TITLE, T.BUTTON_HEIGHT, T.SIDEBAR_WIDTH) == standard
    assert T.larger() and T.SIZE_TITLE > standard[1]
  assert (T.px(100), T.SIZE_TITLE, T.BUTTON_HEIGHT, T.SIDEBAR_WIDTH) == standard


def test_the_driving_screens_buttons_are_made_at_standard_sizes() -> None:
  from openpilot.selfdrive.ui.tandem.controls import Button
  with larger_text():
    with T.standard():
      inside = Button("End route")
    outside = Button("End route")
  assert (inside._height, inside._font_size, inside._padding) == (T.px(44), T.font_px(16), T.px(18))
  assert outside._height > inside._height


def test_text_size_is_read_once_from_the_preference(monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.delenv("TANDEM_TEXT_SIZE", raising=False)
  assert T._saved_zoom() == 1.0
  prefs.LARGER_TEXT.set(True)
  assert T._saved_zoom() == T.LARGER
  monkeypatch.setenv("TANDEM_TEXT_SIZE", "standard")   # renders and tests choose their own
  assert T._saved_zoom() == 1.0


def test_a_control_too_wide_for_its_row_goes_under_its_label_at_larger() -> None:
  wide = SettingRow("Higher limits", "When a posted limit goes up", Box(320, 44))
  narrow = SettingRow("Driving Style", "Sets following gap", Box(220, 50))
  switch = SettingRow("Compass", "Heading beside the street name", Switch(lambda: True, lambda on: None))
  width = T.px(600)
  assert wide.preferred_size(width)[1] == T.ROW_HEIGHT and wide._stacked(width) is None   # Standard never stacks
  with larger_text():
    width = T.px(600)
    assert wide._stacked(width) is not None and wide.preferred_size(width)[1] > T.ROW_HEIGHT
    assert narrow._stacked(width) is None and narrow.preferred_size(width)[1] == T.ROW_HEIGHT
    assert switch._stacked(T.px(300)) is None   # a switch stays beside its label


def test_the_hub_shows_two_tiles_a_row_with_one_line_at_larger() -> None:
  def tiles() -> list[HubTile]:
    return [HubTile(f"Tile {i}", ["First line", "Second line"]) for i in range(6)]
  standard = HubGrid(tiles(), rows=[3, 3])
  assert standard._rows == [3, 3] and len(standard._tiles[0]._lines) == 2
  with larger_text():
    grid = HubGrid(tiles(), rows=[3, 3])
    assert grid._rows == [2, 2, 2] and grid._tile_height == T.px(100) and len(grid._tiles[0]._lines) == 1


class Model:
  def __init__(self) -> None:
    self.text_size = 0

  def set_text_size(self, index: int) -> None:
    self.text_size = index


class Window:
  def __init__(self) -> None:
    self.shown: list[Any] = []

  def present(self, widget: Any) -> None:
    self.shown.append(widget)

  def dismiss(self) -> None:
    self.shown.pop()


@pytest.mark.parametrize("parked", [True, False])
def test_changing_text_size_offers_to_restart_the_screen_while_parked(parked: bool) -> None:
  model, window, restarts = Model(), Window(), []
  panel = all_screens_panel(model, window, is_parked=lambda: parked, restart=lambda: restarts.append(1))  # type: ignore[arg-type]
  choose = panel.items[0]._control._on_change
  choose(0)                       # already Standard: nothing happens
  assert model.text_size == 0 and window.shown == []
  choose(1)
  assert model.text_size == 1
  if not parked:                  # driving: the driving screen follows now, the rest at the next start
    assert window.shown == [] and restarts == []
    return
  dialog = window.shown[-1]
  dialog._cancel._click_callback()   # Later
  assert window.shown == [] and restarts == []
  choose(0)
  window.shown[-1]._confirm._click_callback()   # Restart now
  assert restarts == [1] and model.text_size == 0


def test_a_touch_that_scrolls_the_hub_opens_nothing() -> None:
  """At Larger the hub scrolls: its tiles and Power user switches follow the scroll's touch check (a drag isn't a tap)."""
  from openpilot.selfdrive.ui.tandem.settings.pages import HubPage, Strip
  with larger_text():
    tiles = [HubTile(f"Tile {i}", ["Line"], on_click=lambda: None) for i in range(6)]
    switch = Switch(lambda: False, lambda on: None)
    HubPage("Driving", "Subtitle", tiles, rows=[3, 3], strip=Strip("POWER USER", "Extra detail", [switch]))
    page_scroll = tiles[0]._touch_valid_callback
    assert page_scroll is not None and switch._touch_valid_callback == page_scroll
    scroll = page_scroll.__self__
    scroll._touch_scrolled = True
    assert not tiles[0]._touch_valid() and not tiles[5]._touch_valid() and not switch._touch_valid()
    scroll._touch_scrolled = False
    assert tiles[0]._touch_valid()


def test_pages_scroll_at_larger_and_a_scroll_taps_nothing_inside() -> None:
  """A titled page (Offline Maps, Alerts ...) scrolls what doesn't fit at Larger; every widget in it, however deep, follows
  the scroll's touch check alongside its own."""
  from openpilot.selfdrive.ui.tandem.blocks import Columns, Scrolls, Stack
  from openpilot.selfdrive.ui.tandem.controls import Button
  from openpilot.selfdrive.ui.tandem.settings.pages import TitledPage
  standard = TitledPage("Offline Maps", "Subtitle", Columns([Stack([Button("Update maps")])]))
  assert not isinstance(standard._body, Scrolls)
  with larger_text():
    deep, own_ok = Button("Update maps"), [True]
    deep.set_touch_valid_callback(lambda: own_ok[0])
    page = TitledPage("Offline Maps", "Subtitle", Columns([Stack([Stack([deep]), Box(200, 900)])]))
    scrolls = page._body
    assert isinstance(scrolls, Scrolls)
    scrolls._join(scrolls, Box(1, 1)._rect)
    assert deep._touch_valid()
    scrolls._scroll._touch_scrolled = True
    assert not deep._touch_valid()   # a drag that scrolled the page
    scrolls._scroll._touch_scrolled = False
    own_ok[0] = False
    assert not deep._touch_valid()   # its own check still counts


def test_each_column_scrolls_at_larger_unless_it_already_scrolls() -> None:
  """A card column (Alerts' Volume) scrolls on its own; a list column keeps its own scroll, with no second clip around it,
  as raylib's clip doesn't nest."""
  from openpilot.selfdrive.ui.tandem.blocks import Columns, Scrolls, Stack
  from openpilot.selfdrive.ui.tandem.rows import ListPanel
  card, lst = Stack([Box(200, 900)]), ListPanel([SettingRow("Green Light", "When the light turns green")])
  assert Columns([card, lst])._items == [card, lst]
  with larger_text():
    columns = Columns([card, lst])
    wrapped_card, wrapped_list = columns._items
    assert isinstance(wrapped_card, Scrolls) and isinstance(wrapped_list, Scrolls)
    assert not (hasattr(wrapped_card._body, "_scroll") or wrapped_card._scrolls_itself(wrapped_card._body))
    assert hasattr(wrapped_list._body, "_scroll")   # drawn as it is, inside its own clip


def test_the_signal_cards_shrink_to_the_sheets_room() -> None:
  from openpilot.starpilot.ui.raylib import rl
  from openpilot.selfdrive.ui.tandem.settings.display import SignalPicker
  picker = SignalPicker(lambda: 0, lambda index: None)
  roomy = picker.preferred_size(T.px(1000))[1]
  picker._rect = rl.Rectangle(0, 0, T.px(1000), roomy)
  assert picker._card_h() == pytest.approx(picker.CARD_H)
  picker._rect = rl.Rectangle(0, 0, T.px(1000), roomy - T.px(60))
  assert picker._card_h() == pytest.approx(picker.CARD_H - T.px(60))


def test_sidebar_items_never_sit_under_the_footer() -> None:
  """Four Tuner Mode sections at Larger don't fit above Reset all tuning: the items scroll above it, a tap under the
  footer picks none, and the selected section is brought into view."""
  from openpilot.starpilot.ui.raylib import rl
  from openpilot.selfdrive.ui.tandem.chrome import Sidebar, SidebarItem
  with larger_text():
    chosen = [3]
    picked: list[int] = []
    items = [SidebarItem(f"Section {i}", on_select=lambda i=i: picked.append(i)) for i in range(4)]
    bar = Sidebar("TUNER MODE", items, lambda: chosen[0], footer=[Box(200, 52)])   # Reset all tuning's size
    rect = rl.Rectangle(0, 0, T.SIDEBAR_WIDTH, T.px(300))
    bar._rect = rect
    bar._scroll.update = lambda bounds, content: bar._scroll.get_offset()   # type: ignore[method-assign]  # no window to read touches
    bar._place_items(rect)
    footer_top = rect.height - T.px(52) - T.px(8)
    assert bar._list.y + bar._list.height <= footer_top
    rects = dict(bar.item_rects())
    assert rects[3].y >= bar._list.y and rects[3].y + rects[3].height <= bar._list.y + bar._list.height + 1   # selected, in view
    assert bar._hit(rl.Vector2(T.px(20), footer_top + T.px(20))) is None   # on the footer: no section
