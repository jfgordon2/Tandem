"""The driving screen's bar when space is tight (design/onroadbar-tight.html): Standard and Larger text, the menu closed
and open, driving and navigating, with the compass and weather on. The road starts at the sidebar's width while the menu
is open, as MainLayout lays it out; the driving screen is drawn at its own sizes (T.standard), as onroad/view.py draws it."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import Any

from openpilot.selfdrive.ui.tandem import draw, tokens as T
from openpilot.selfdrive.ui.tandem.onroad import size as Z
from openpilot.selfdrive.ui.tandem.onroad.layers import ArcState, BarState
from openpilot.selfdrive.ui.tandem.onroad.overlay import OnroadOverlay
from openpilot.selfdrive.ui.tandem.onroad.state import DriveDisplay
from openpilot.selfdrive.ui.tandem.sidebar import Health, SidebarState, SidebarView, Status, connect_status, network_status
from openpilot.starpilot.ui.raylib import rl
from scene_onroad_port import mock_road

SCREEN = rl.Rectangle(0, 0, 2160, 1080)


@contextmanager
def text_size(larger: bool) -> Iterator[None]:
  """Display › All Screens › Text Size for this render, as tokens.ZOOM sets it at startup (tests/test_text_size.py)."""
  saved = T._zoom
  T._zoom = T.LARGER if larger else 1.0
  T._set_sizes()
  Z.set_text(larger)
  try:
    yield
  finally:
    T._zoom = saved
    T._set_sizes()
    Z.set_text(False)


def main(frame: Callable, save: Callable, out: str, tap: Callable, gui_app: Any) -> None:
  rows = [network_status("Wi-Fi", 4), connect_status(Health.GOOD), Status("Temperature", "Good", Health.GOOD),
          Status("Vehicle", "Connected", Health.GOOD), Status("Maps", "Up to date", Health.GOOD)]
  plain = DriveDisplay(BarState(engaged=True, set_speed=63, street="County Road F31", heading="NE", weather=("cloud", "34°")),
                       62, posted="60", monitor=1.0, arc=ArcState(0.1, 0.0, True))
  nav = replace(plain, bar=replace(plain.bar, navigating=True, arrive="4:52 PM", left="12 min · 8.4 mi", street="SE Hawthorne Blvd",
                                   weather=None), turn=("0.4 mi", "Turn right onto SE 39th Ave", "turn", "right"))
  noop = lambda *args: None  # noqa: E731
  for size in ("standard", "larger"):
    with text_size(size == "larger"):
      width = T.px(T.pick(288, 276))   # sidebar.WIDTH at this Text Size
      for opened in (False, True):
        for sample in (plain, nav):
          shown = replace(sample, bar=replace(sample.bar, menu_open=opened))
          state = SidebarState(rows, onroad=True, navigating=shown.bar.navigating)
          sidebar = SidebarView(lambda state=state: state, noop, noop, noop)
          road = rl.Rectangle(width, 0, SCREEN.width - width, SCREEN.height) if opened else SCREEN
          with T.standard():
            overlay = OnroadOverlay(lambda shown=shown: shown, noop, noop, noop, clock=lambda: .5)

          def render(overlay: OnroadOverlay = overlay, sidebar: SidebarView = sidebar, road: rl.Rectangle = road,
                     opened: bool = opened, width: float = width) -> None:
            rl.end_scissor_mode()   # a clip left from the other Text Size's frames would keep this one from clearing
            draw.fill(SCREEN, T.BG)
            if opened:
              sidebar.render(rl.Rectangle(0, 0, width, SCREEN.height))
            with T.standard():
              mock_road(road)
              overlay.render(road)

          for _ in range(4):
            frame(render)
          save(f"{out}/bartight-{size}-{'open' if opened else 'closed'}{'-nav' if sample is nav else ''}.png")
