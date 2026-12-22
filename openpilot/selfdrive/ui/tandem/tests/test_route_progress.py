"""The driving bar's arrival time and what's left, from StarPilot 7's navigation display (onroad/state.py)."""
from __future__ import annotations

import dataclasses
import datetime

from openpilot.starpilot.ui.navigation_state import NavigationDisplay
from openpilot.selfdrive.ui.tandem.onroad.state import route_progress, turn
from openpilot.selfdrive.ui.tandem.onroad.turn_distance import TurnDistance

NOW = datetime.datetime(2026, 11, 18, 16, 40)


def guiding(seconds: float, meters: float) -> NavigationDisplay:
  return NavigationDisplay(("session", 1), "Turn left onto SE Belmont St", "turn", "left", 120.0, meters, seconds)


def test_arrival_and_whats_left_in_miles_and_kilometers() -> None:
  assert route_progress(guiding(720, 13_518.0), False, NOW) == ("4:52 PM", "12 min · 8.4 mi")
  assert route_progress(guiding(720, 13_518.0), True, NOW) == ("4:52 PM", "12 min · 13.5 km")


def test_the_last_minute_still_reads_one_and_no_route_is_blank() -> None:
  assert route_progress(guiding(10, 50.0), False, NOW)[1] == "1 min · 0.0 mi"
  assert route_progress(None, False, NOW) == ("", "")


def test_the_turn_card_reads_starpilots_next_turn() -> None:
  assert turn(guiding(720, 13_518.0), False) == ("400 ft", "Turn left onto SE Belmont St", "turn", "left")
  assert turn(guiding(720, 13_518.0), True) == ("125 m", "Turn left onto SE Belmont St", "turn", "left")
  arrived = NavigationDisplay(("session", 1), "You have arrived", "arrive", "", 0.0, 0.0, 0.0, arrived=True)
  assert turn(arrived, False) == ("", "You have arrived", "arrive", "") and turn(None, False) is None


def test_the_turn_distance_counts_down_between_fixes_and_never_back_up() -> None:
  counter, second = TurnDistance(), 1_000_000_000
  shown = guiding(720, 13_518.0)   # 120 m at the fix

  def meters(fix: float, now: float, distance: float = 120.0, speed: float = 15.0) -> float:
    result = counter.update(dataclasses.replace(shown, distance_m=distance), int(fix * second), speed, int(now * second))
    assert result is not None and result.text == shown.text
    return result.distance_m
  assert meters(10, 10) == 120 and meters(10, 11) == 105 and meters(10, 12) == 90
  assert meters(12, 12, 95.0) == 90   # the next fix is a little behind the count: hold
  assert meters(12, 13, 95.0) == 80
  assert meters(13, 13, 300.0) == 300   # a real change shows
  assert meters(13, 60, 20.0) == 0    # old fixes don't count past the turn


def test_the_turn_distance_leaves_other_guidance_alone() -> None:
  counter, shown = TurnDistance(), guiding(720, 13_518.0)
  assert counter.update(None, 1, 15.0, 2) is None
  assert counter.update(shown, 0, 15.0, 2_000_000_000) is shown and counter.update(shown, 1, None, 2_000_000_000) is shown
