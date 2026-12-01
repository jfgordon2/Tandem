"""Opening and leaving Settings on Tandem's screens: the sidebar's Settings button starts on Driving, and the screen's
idle timeout leaves Settings only while driving (screens.keep_settings_while_parked)."""
from __future__ import annotations

from enum import Enum
from openpilot.selfdrive.ui.tandem.screens import keep_settings_while_parked
from openpilot.selfdrive.ui.tandem.settings.window import PANEL_TABS, Tab


def test_the_settings_button_starts_on_driving() -> None:
  assert PANEL_TABS["DEVICE"] == Tab.DRIVING                       # the sidebar's Settings button
  assert PANEL_TABS["FIREHOSE"] == Tab.DEVICE == PANEL_TABS["DEVELOPER"]   # pages that are Device's still open there


class MainState(Enum):
  """MainLayout's modes as Tandem sees them (layouts/main.py imports messaging, which host tests lack)."""
  HOME = 0
  SETTINGS = 1


class Layout:
  """MainLayout's part here: its mode, and the callback the idle timeout runs."""

  def __init__(self) -> None:
    self._current_mode = MainState.SETTINGS
    self.calls = 0

  def _set_mode_for_state(self) -> None:
    self.calls += 1
    self._current_mode = MainState.HOME


def test_the_idle_timeout_leaves_settings_only_while_driving() -> None:
  layout, started = Layout(), [False]
  other = []
  timeouts = [lambda: other.append(1), layout._set_mode_for_state]
  assert keep_settings_while_parked(layout, timeouts, lambda: started[0])
  for callback in timeouts:
    callback()
  assert layout._current_mode == MainState.SETTINGS and layout.calls == 0 and other == [1]   # parked: Settings stays
  started[0] = True
  for callback in timeouts:
    callback()
  assert layout._current_mode == MainState.HOME and layout.calls == 1                         # driving: as before
  layout._current_mode = MainState.HOME
  started[0] = False
  timeouts[1]()
  assert layout.calls == 2                                         # parked on home: the timeout runs as before


def test_nothing_is_wrapped_without_mainlayouts_callback() -> None:
  assert not keep_settings_while_parked(Layout(), [lambda: None], lambda: False)
