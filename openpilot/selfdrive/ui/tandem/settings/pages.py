"""Page shapes the settings window is built from: a hub of tiles, and a sidebar of sections."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from functools import partial
from openpilot.starpilot.ui.raylib import rl

from openpilot.system.ui.widgets import Widget
from openpilot.selfdrive.ui.tandem import draw, tokens as T
from openpilot.selfdrive.ui.tandem.base import Bindable, Component, resolve, size_of
from openpilot.selfdrive.ui.tandem.chrome import HubGrid, HubTile, PageHeader, Sidebar, SidebarItem
from openpilot.selfdrive.ui.tandem.controls import Tone
from openpilot.selfdrive.ui.tandem.layout import FILL, column, inset, row
from openpilot.selfdrive.ui.tandem.scroll import ScrollPanel
from openpilot.selfdrive.ui.tandem.blocks import Scrolls


def can_go_back(page: Widget) -> bool:
  """True when the page has its own level to step back from (e.g. a sub-page inside a hosted panel)."""
  check = getattr(page, "can_go_back", None)
  return bool(check and check())


def go_back(page: Widget) -> None:
  go = getattr(page, "go_back", None)
  if callable(go):
    go()


def body_rect(rect: rl.Rectangle) -> rl.Rectangle:
  return inset(rect, left=T.PAGE_INSET, right=T.PAGE_INSET, top=T.px(18), bottom=T.px(14))


class HubPage(Component):
  """Title and subtitle, a grid of tiles, then an optional strip (e.g. the power-user switches)."""
  grow_touch_target = False

  def __init__(self, title: str, subtitle: str, tiles: list[HubTile], rows: list[int] | None = None, strip: Component | None = None,
               trailing: Widget | None = None):
    """Makes a hub page.

    Args:
      title: The page's title.
      subtitle: The line under it.
      tiles: The hub's tiles.
      rows: Tiles per row, top to bottom.
      strip: A strip under the tiles.
      trailing: A widget at the right of the title (the Search settings button).
    """
    super().__init__()
    # At Larger text the subtitle goes, and the tiles and strip scroll under the title (design/larger-hub.html).
    self._header = self._child(PageHeader(title, None if T.larger() else subtitle, trailing=trailing, size=T.font_px(30)))
    self._grid = self._child(HubGrid(tiles, rows=rows))
    self._strip = self._child(strip) if strip is not None else None
    self._scroll = ScrollPanel(horizontal=False)
    for w in (self._grid, self._strip):
      if w is not None:
        w.set_touch_valid_callback(self._scroll.is_touch_valid)
    self.pages: dict[str, Callable[[], None]] = {}   # each page the hub opens, by name (settings search opens them)

  def _render(self, rect: rl.Rectangle) -> None:
    body = inset(body_rect(rect), top=T.px(6))   # the hub's 24 px top padding, against 18 on other pages
    header_h = self._header.preferred_height(body.width)
    self._header.render(rl.Rectangle(body.x, body.y, body.width, header_h))
    gap = T.px(14)
    viewport = inset(body, top=header_h + gap)
    sizes = [self._grid.preferred_height(body.width)]
    if self._strip is not None:
      sizes.append(self._strip.preferred_height(body.width))
    content = sum(sizes) + gap * (len(sizes) - 1)
    offset = self._scroll.update(viewport, content) if content > viewport.height else 0.0
    rl.begin_scissor_mode(int(viewport.x), int(viewport.y), int(viewport.width), int(viewport.height))
    grid, *rest = column(rl.Rectangle(viewport.x, viewport.y + offset, viewport.width, content), sizes, gap)
    for w, r in ((self._grid, grid), (self._strip, rest[0] if rest else None)):
      if w is not None and r is not None:
        w.set_parent_rect(viewport)
        w.render(r)
    rl.end_scissor_mode()
    if content > viewport.height:
      draw.scroll_glow(viewport, offset, content, 0.0, 0.0)


class Strip(Component):
  """A tinted bar: caption, a short line, and controls on the right."""
  grow_touch_target = False

  def __init__(self, caption: str, text: str, controls: Sequence[Widget]):
    super().__init__()
    self._caption = caption
    self._text = text
    self._controls = [self._child(c) for c in controls]

  def set_touch_valid_callback(self, touch_callback: Callable[[], bool]) -> None:
    """Passes the scroll's touch check to each control, so a touch that scrolled the hub doesn't also open one."""
    super().set_touch_valid_callback(touch_callback)
    for w in self._controls:
      w.set_touch_valid_callback(touch_callback)

  def set_parent_rect(self, parent_rect: rl.Rectangle) -> None:
    """Clips each control's touches to the hub's scrolling area."""
    super().set_parent_rect(parent_rect)
    for w in self._controls:
      w.set_parent_rect(parent_rect)

  def preferred_size(self, max_width: float) -> tuple[float, float]:
    if T.larger():   # the caption and line, with the controls under them (design/larger-hub.html)
      return max_width, T.px(12) + draw.line_height(T.font_px(15)) + T.px(10) + T.BUTTON_HEIGHT + T.px(10)
    return max_width, T.px(60)

  def _render(self, rect: rl.Rectangle) -> None:
    draw.fill(rect, T.SURFACE_1, T.RADIUS_CARD)
    draw.stroke(rect, T.STRIP_EDGE, T.RADIUS_CARD)
    if T.larger():
      body = inset(rect, left=T.px(20), right=T.px(10), top=T.px(12), bottom=T.px(10))
      line = rl.Rectangle(body.x, body.y, body.width, draw.line_height(T.font_px(15)))
      w = draw.caption(line, self._caption, T.TEXT_MUTED)
      draw.text(inset(line, left=w + T.px(12)), self._text, T.font_px(15), T.TEXT_TERTIARY)
      x, y = body.x, body.y + body.height - T.BUTTON_HEIGHT
      for control in self._controls:
        w, h = size_of(control, body.width / len(self._controls))
        control.render(rl.Rectangle(x, y + (T.BUTTON_HEIGHT - h) / 2, w, h))
        x += w + T.px(12)
      return
    body = inset(rect, left=T.px(20), right=T.px(10), y=T.px(8))
    x = body.x + body.width
    for control in reversed(self._controls):
      w, h = size_of(control, body.width / 3)
      x -= w
      control.render(rl.Rectangle(x, body.y + (body.height - h) / 2, w, h))
      x -= T.px(12)
    w = draw.caption(body, self._caption, T.TEXT_MUTED)
    draw.text(rl.Rectangle(body.x + w + T.px(12), body.y, x - body.x - w - T.px(12), body.height), self._text, T.font_px(15), T.TEXT_TERTIARY)


@dataclass
class Section:
  """One entry in a section page's sidebar and the page it opens."""
  label: str
  page: Callable[[], Widget]
  value: Bindable[str] | None = None
  visible: Bindable[bool] = True
  value_tone: Tone = Tone.NEUTRAL
  dot: Bindable[bool] = False


class SectionPage(Component):
  """A sidebar of sections; the chosen section fills the rest. Sections are built when first chosen."""
  grow_touch_target = False

  def __init__(self, caption: str, sections: list[Section], selected: int = 0, tone: Tone = Tone.ACCENT,
               footer: Sequence[Widget] | None = None):
    """Makes a section page.

    Args:
      caption: The sidebar's caption.
      sections: The sidebar's entries.
      selected: The entry shown first.
      tone: Colors the caption and selection (WARNING for Tuner Mode).
      footer: Widgets at the bottom of the sidebar.
    """
    super().__init__()
    self._sections = sections
    self._pages: dict[int, Widget] = {}
    self._selected = selected
    self._shown = False
    items = [SidebarItem(s.label, on_select=partial(self.select, i), value=s.value, value_tone=s.value_tone,
                         visible=s.visible, dot=s.dot) for i, s in enumerate(sections)]
    self._sidebar = self._child(Sidebar(caption, items, selected=lambda: self._selected, tone=tone, footer=footer))

  @property
  def selected(self) -> int:
    return self._selected

  @property
  def current(self) -> Widget:
    if self._selected not in self._pages:
      self._pages[self._selected] = self._sections[self._selected].page()
    return self._pages[self._selected]

  def select(self, index: int) -> None:
    if index == self._selected or not 0 <= index < len(self._sections) or not resolve(self._sections[index].visible):
      return
    if self._shown:
      self.current.hide_event()
    self._selected = index
    if self._shown:
      self.current.show_event()

  def can_go_back(self) -> bool:
    return can_go_back(self.current)

  def go_back(self) -> None:
    go_back(self.current)

  def show_event(self) -> None:
    super().show_event()
    self._shown = True
    self.current.show_event()

  def hide_event(self) -> None:
    super().hide_event()
    self._shown = False
    self.current.hide_event()

  def _update_state(self) -> None:
    # A section can hide (e.g. Tuner sections when Tuner Mode turns off); fall back to the first one.
    if not resolve(self._sections[self._selected].visible):
      self.select(0)

  def _render(self, rect: rl.Rectangle) -> None:
    side, content = row(body_rect(rect), [T.SIDEBAR_WIDTH, FILL], T.PANEL_GAP)
    self._sidebar.render(inset(side, top=T.px(8)))
    self.current.render(content)


class PanelPage(Component):
  """One panel filling the page, for screens without a sidebar (e.g. Alerts)."""
  grow_touch_target = False

  def __init__(self, panel: Widget):
    super().__init__()
    self._panel = self._child(panel)

  def _render(self, rect: rl.Rectangle) -> None:
    self._panel.render(body_rect(rect))


class TitledPage(Component):
  """A page title with its subtitle beside it, then a body filling the rest (usually Columns), as on Alerts."""
  grow_touch_target = False

  def __init__(self, title: str, subtitle: str, body: Widget):
    super().__init__()
    self._header = self._child(PageHeader(title, subtitle))
    self._body = self._child(Scrolls(body) if T.larger() else body)   # what no longer fits at Larger text scrolls

  def _render(self, rect: rl.Rectangle) -> None:
    body = inset(body_rect(rect), top=T.px(2))
    header, content = column(body, [self._header.preferred_height(body.width), FILL], T.px(14))
    self._header.render(header)
    self._body.render(content)


class FillPage(Component):
  """A body filling the page, for column layouts without a title (e.g. Vehicle)."""
  grow_touch_target = False

  def __init__(self, body: Widget):
    super().__init__()
    self._body = self._child(Scrolls(body) if T.larger() else body)   # what no longer fits at Larger text scrolls

  def _render(self, rect: rl.Rectangle) -> None:
    self._body.render(inset(body_rect(rect), top=T.px(2)))


class Rebuilding(Component):
  """Rebuilds its content when key() changes, e.g. a list of models after a download finishes."""
  grow_touch_target = False

  def __init__(self, key: Callable[[], object], build: Callable[[], Widget], tick: Callable[[], None] | None = None,
               on_show: Callable[[], None] | None = None):
    super().__init__()
    self._on_show = on_show
    self._key_fn = key
    self._build = build
    self._tick = tick
    self._key: object = None
    self._content: Widget | None = None
    self._shown = False

  def show_event(self) -> None:
    super().show_event()
    self._shown = True
    if self._on_show is not None:
      self._on_show()
    if self._content is not None:
      self._content.show_event()

  def hide_event(self) -> None:
    super().hide_event()
    self._shown = False
    if self._content is not None:
      self._content.hide_event()

  def _update_state(self) -> None:
    if self._tick is not None:
      self._tick()
    key = self._key_fn()
    if self._content is None or key != self._key:
      if self._content is not None and self._shown:
        self._content.hide_event()
      self._key, self._content = key, self._build()
      if self._shown:
        self._content.show_event()

  def _render(self, rect: rl.Rectangle) -> None:
    if self._content is not None:
      self._content.render(rect)
