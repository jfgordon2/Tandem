"""The driving bar's arrival time and what's left, from StarPilot 7's navigation display (onroad/state.py)."""
from __future__ import annotations

import dataclasses
import datetime

import pytest

from openpilot.starpilot.ui.navigation_state import NavigationDisplay
from openpilot.selfdrive.ui.tandem.onroad.state import route_progress, turn
from openpilot.selfdrive.ui.tandem.onroad.turn_distance import TURN_IN_M, TurnDistance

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
  shown = dataclasses.replace(guiding(720, 13_518.0), maneuver_type="fork")   # 120 m at the fix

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


def test_a_corner_counts_down_to_where_the_car_starts_turning() -> None:
  counter, second = TurnDistance(), 1_000_000_000

  def meters(distance: float, steering: float | None = 0.0, **changes: str) -> float:
    result = counter.update(dataclasses.replace(guiding(720, 13_518.0), distance_m=distance, **changes), second, 5.0, second, steering)
    assert result is not None
    return result.distance_m
  assert meters(120) == 120 - TURN_IN_M and meters(24) == 24 - TURN_IN_M and meters(10) == 0
  for kind, modifier in (("off ramp", "right"), ("fork", "left"), ("roundabout", "right"), ("turn", "slightLeft"), ("turn", "none")):
    assert meters(24, 90.0, maneuver_type=kind, modifier=modifier) == 24   # these start where the route says


@pytest.mark.parametrize(("modifier", "wheel"), [("left", 60.0), ("sharpLeft", 60.0), ("right", -60.0), ("sharpRight", -60.0)])
def test_a_corner_reads_zero_once_the_wheel_is_turned_into_it(modifier: str, wheel: float) -> None:
  counter, second = TurnDistance(), 1_000_000_000

  def meters(distance: float, steering: float | None, text: str = "Oak Street") -> float:
    shown = dataclasses.replace(guiding(720, 13_518.0), distance_m=distance, modifier=modifier, text=text)
    result = counter.update(shown, second, 5.0, second, steering)
    assert result is not None
    return result.distance_m
  assert meters(60, wheel) == 60 - TURN_IN_M   # a bend, well before the turn
  assert meters(25, -wheel) == 25 - TURN_IN_M and meters(25, None) == 25 - TURN_IN_M
  assert meters(24, wheel) == 0 and meters(23, 0.0) == 0   # and stays there as the wheel straightens
  assert meters(200, 0.0, "Elm Street") == 200 - TURN_IN_M   # the next turn starts over
