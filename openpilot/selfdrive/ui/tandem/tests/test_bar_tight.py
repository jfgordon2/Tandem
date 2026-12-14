"""The drive screen's bar when space is tight (design/onroadbar-tight.html): the weather, then the compass, then MAX's
− and + (menu open only) give way, then arrival and time left take turns; End route moves into the menu while it's open."""
from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import Mock

import pytest

from openpilot.selfdrive.ui.tandem import draw
from openpilot.selfdrive.ui.tandem.controls import Button
from openpilot.selfdrive.ui.tandem.onroad import layers as L, size as Z
from openpilot.selfdrive.ui.tandem.onroad.layers import BarState, OnroadBar
from openpilot.selfdrive.ui.tandem.onroad.route_link import RouteLink
from openpilot.selfdrive.ui.tandem.sidebar import Health, SidebarState, SidebarView, Status
from openpilot.starpilot.ui.raylib import rl

PAD = 22 * 2   # mock px inside the middle card


@pytest.fixture(autouse=True)
def standard(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
  """Standard text, and text measured as half its size per character: the tests run without fonts loaded."""
  monkeypatch.setattr(draw, "text_width", lambda text, size, weight=None, tracking=0: len(text) * size * 0.5)
  Z.set_text(False, False)
  yield
  Z.set_text(False, False)


def bar(state: BarState) -> OnroadBar:
  return OnroadBar(lambda: state, lambda d: None, lambda: None, lambda: None)


def street_need(state: BarState) -> float:
  return min(draw.text_width(state.street, L.street_size()), Z.px(L.STREET_ROOM))


def test_the_weather_then_the_compass_give_way_for_the_street() -> None:
  state = BarState(street="County Road F31", heading="NE", weather=("cloud", "34°"))
  b = bar(state)
  heading, weather = L.heading_width("NE") + Z.px(20), L.weather_width("cloud", "34°") + Z.px(20)
  everything = Z.px(PAD) + street_need(state) + heading + weather
  assert b.fit(state, everything) == L.BarFit(heading=True, weather=True)
  assert b.fit(state, everything - 1) == L.BarFit(heading=True, weather=False)          # the weather goes first
  assert b.fit(state, everything - weather - 1) == L.BarFit(heading=False, weather=False)   # then the compass
  assert not b.fit(state, Z.px(PAD) + street_need(state) - 1).small_max   # MAX keeps − and + with the menu closed


def test_a_long_street_scrolls_before_the_compass_or_weather_give_way() -> None:
  """A street keeps STREET_ROOM before anything gives way for it; a longer name scrolls in that room, as before."""
  state = BarState(street="Southeast Martin Luther King Jr Parkway", heading="NE", weather=("cloud", "34°"))
  width = Z.px(PAD + L.STREET_ROOM) + L.heading_width("NE") + Z.px(20) + L.weather_width("cloud", "34°") + Z.px(20)
  assert draw.text_width(state.street, L.street_size()) > Z.px(L.STREET_ROOM)
  assert bar(state).fit(state, width) == L.BarFit(heading=True, weather=True)


def test_max_collapses_only_while_the_menu_is_open_and_the_bar_follows() -> None:
  state = BarState(street="County Road F31", menu_open=True)
  b = bar(state)
  tight = Z.px(PAD) + street_need(state) - 1
  assert b.fit(state, tight).small_max
  b._fit = b.fit(state, tight)
  rect = rl.Rectangle(0, 0, 1600, 1080)
  assert b.rects(rect)["speed"].width == Z.px(L.SPEED_SMALL_W)
  b._fit = L.BarFit()
  assert b.rects(rect)["speed"].width == Z.px(L.SPEED_W) and "menu" not in b.rects(rect)


def navigating(**changes: object) -> BarState:
  state = BarState(navigating=True, street="SE Hawthorne Blvd", arrive="4:52 PM", left="12 min · 8.4 mi", heading="NE")
  for key, value in changes.items():
    setattr(state, key, value)
  return state


def test_end_route_moves_into_the_open_menu_and_the_compass_then_max_make_room() -> None:
  closed, opened = navigating(), navigating(menu_open=True)
  b = bar(closed)
  arrive = L._TripEstimate.measure("ARRIVE", closed.arrive).width
  left = L._TripEstimate.measure("LEFT", closed.left).width
  both, heading = arrive + Z.px(24) + left, L.heading_width("NE") + Z.px(20)
  end = b._end.preferred_size(1000)[0] + Z.px(20)
  street = Z.px(24 + L.STREET_NAV_MIN)   # at Standard the street goes beside them, after a divider
  roomy = Z.px(PAD) + end + heading + both + street
  assert b.fit(closed, roomy) == L.BarFit(heading=True, end_route=True, together=True, beside=True, left=closed.left)
  assert b.fit(opened, roomy).end_route is False                        # End route is in the menu while it's open
  fit = b.fit(closed, roomy - 1)
  assert not fit.heading and fit.together and not fit.small_max         # the compass gives way first
  gain = Z.px(L.SPEED_W) - Z.px(L.SPEED_SMALL_W)
  fit = b.fit(opened, Z.px(PAD) + both + street - gain)
  assert not fit.heading and fit.small_max and fit.together and fit.beside   # then MAX's − and +, with the menu open
  fit = b.fit(closed, Z.px(PAD) + end + both - 1)
  assert not fit.small_max and not fit.together                          # menu closed: they take turns instead


def test_time_left_drops_its_distance_when_even_alone_it_doesnt_fit() -> None:
  state = navigating(heading="")
  b = bar(state)
  end = b._end.preferred_size(1000)[0] + Z.px(20)
  alone = L._TripEstimate.measure("LEFT", state.left).width
  assert b.fit(state, Z.px(PAD) + end + alone).left == state.left
  assert b.fit(state, Z.px(PAD) + end + alone - 1).left == "12 min"


def test_the_bar_leaves_end_route_out_while_the_menu_has_it(monkeypatch: pytest.MonkeyPatch) -> None:
  state = navigating(menu_open=True)
  b = bar(state)
  monkeypatch.setattr(L, "heading_tag", lambda *_args: 0.0)
  monkeypatch.setattr(draw, "caption", lambda *_args, **_kwargs: None)
  monkeypatch.setattr(draw, "text", lambda *_args, **_kwargs: 0.0)
  monkeypatch.setattr(b._street_scroll, "draw", lambda *_args, **_kwargs: None)
  monkeypatch.setattr(rl, "draw_rectangle_rec", lambda *_args: None)
  end = Mock()
  monkeypatch.setattr(b._end, "render", end)
  center = rl.Rectangle(0, 0, 1200, 90)
  b._navigating(center, state, center, b.fit(state, center.width))
  assert not end.called
  state.menu_open = False
  b._navigating(center, state, center, b.fit(state, center.width))
  assert end.called


def sidebar_buttons(monkeypatch: pytest.MonkeyPatch, state: SidebarState, on_end: Mock) -> dict[str, rl.Rectangle]:
  """Render the sidebar and return where each button went, by its label."""
  drawn: dict[str, rl.Rectangle] = {}
  monkeypatch.setattr(draw, "fill", lambda *_args, **_kwargs: None)
  monkeypatch.setattr(draw, "text", lambda *_args, **_kwargs: 0.0)
  monkeypatch.setattr(Button, "render", lambda self, rect: drawn.__setitem__(str(self._label), rect))
  SidebarView(lambda: state, Mock(), Mock(), Mock(), on_end).render(rl.Rectangle(0, 0, 540, 1080))
  return drawn


def test_end_route_sits_above_save_a_clip_in_the_menu_while_navigating(monkeypatch: pytest.MonkeyPatch) -> None:
  rows = [Status("Network", "Wi-Fi", Health.GOOD)]
  drawn = sidebar_buttons(monkeypatch, SidebarState(rows, onroad=True, navigating=True), Mock())
  assert drawn["End route"].y + drawn["End route"].height < drawn["Save a clip"].y
  assert "End route" not in sidebar_buttons(monkeypatch, SidebarState(rows, onroad=True), Mock())
  assert "End route" not in sidebar_buttons(monkeypatch, SidebarState(rows, navigating=True), Mock())   # parked: no menu route


def test_status_rows_that_dont_fit_above_the_buttons_are_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
  texts: list[str] = []
  rows = [Status(f"Row {i}", "Good", Health.GOOD) for i in range(40)]
  monkeypatch.setattr(draw, "fill", lambda *_args, **_kwargs: None)
  monkeypatch.setattr(draw, "text", lambda _rect, text, *_args, **_kwargs: texts.append(text) or 0.0)
  monkeypatch.setattr(Button, "render", lambda self, rect: None)
  SidebarView(lambda: SidebarState(rows, onroad=True, navigating=True), Mock(), Mock(), Mock()).render(rl.Rectangle(0, 0, 540, 1080))
  shown = [t for t in texts if t.startswith("Row ")]
  assert 0 < len(shown) < 40 and shown == [f"Row {i}" for i in range(len(shown))]


def test_the_menus_end_route_ends_the_driving_screens_route() -> None:
  link, ended = RouteLink(), Mock()
  link.end_route()   # nothing registered yet: nothing happens
  link.end = ended
  link.end_route()
  assert ended.called


def test_developer_views_panel_collapses_while_the_menu_is_open() -> None:
  """design/onroaddev.html: the menu and the panel would squeeze the road between them; the panel comes back when it closes."""
  from openpilot.selfdrive.ui.tandem.onroad.developer import panel_shown
  dev = Mock()
  assert panel_shown(dev, critical=False, menu_open=False)
  assert not panel_shown(dev, critical=False, menu_open=True)
  assert not panel_shown(dev, critical=True, menu_open=False) and not panel_shown(None, critical=False, menu_open=False)
