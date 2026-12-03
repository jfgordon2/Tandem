"""Developer View with the menu open (design/onroaddev.html): the panel collapses so the road beside the menu isn't
squeezed, and the metrics strip stays. Standard and Larger, driving and navigating, laid out as onroad/view.py does."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from openpilot.selfdrive.ui.tandem import draw, tokens as T
from openpilot.selfdrive.ui.tandem.onroad import developer
from openpilot.selfdrive.ui.tandem.onroad.layers import ArcState, BarState, bar_height, bar_margin
from openpilot.selfdrive.ui.tandem.onroad.overlay import OnroadOverlay, road_rect
from openpilot.selfdrive.ui.tandem.onroad.state import DriveDisplay
from openpilot.selfdrive.ui.tandem.sidebar import Health, SidebarState, SidebarView, Status, connect_status, network_status
from openpilot.starpilot.ui.raylib import rl
from scene_bar_tight import SCREEN, text_size
from scene_developer import DATA
from scene_onroad_port import mock_road


def main(frame: Callable, save: Callable, out: str, tap: Callable, gui_app: Any) -> None:
  rows = [network_status("Wi-Fi", 4), connect_status(Health.GOOD), Status("Temperature", "Good", Health.GOOD),
          Status("Vehicle", "Connected", Health.GOOD), Status("Maps", "Up to date", Health.GOOD)]
  noop = lambda *a: None  # noqa: E731
  for size in ("standard", "larger"):
    with text_size(size == "larger"):
      width = T.px(T.pick(288, 276))
      for nav in (False, True):
        bar = BarState(engaged=True, set_speed=63, street="County Road F31", heading="NE", weather=("cloud", "34°"), menu_open=True)
        if nav:
          bar = replace(bar, navigating=True, arrive="4:52 PM", left="12 min · 8.4 mi", street="SE Hawthorne Blvd", weather=None)
        sample = DriveDisplay(bar, 62, posted="60", monitor=1.0, arc=ArcState(0.29, 0.0, True))
        sidebar = SidebarView(lambda nav=nav: SidebarState(rows, onroad=True, navigating=nav), noop, noop, noop)
        with T.standard():
          overlay = OnroadOverlay(lambda s=sample: s, noop, noop, noop)
        shown = developer.panel_shown(DATA, critical=False, menu_open=True)
        road = rl.Rectangle(width, 0, SCREEN.width - width - (developer.WIDTH if shown else 0), SCREEN.height)

        def render(overlay=overlay, sidebar=sidebar, road=road, width=width, shown=shown):
          rl.end_scissor_mode()
          draw.fill(SCREEN, T.BG)
          sidebar.render(rl.Rectangle(0, 0, width, SCREEN.height))
          with T.standard():
            mock_road(road)
            if shown:
              developer.draw_panel(rl.Rectangle(road.x + road.width, 0, developer.WIDTH, SCREEN.height), DATA)
            inner = road_rect(road)
            overlay.render(road)
            bottom = inner.y + inner.height - bar_margin() - bar_height() - developer.strip_gap()
            developer.draw_strip(rl.Rectangle(inner.x, bottom - developer.strip_h(), inner.width, developer.strip_h()), DATA)
        for _ in range(4):
          frame(render)
        save(f"{out}/onroaddev-menu-{size}{'-nav' if nav else ''}.png")
