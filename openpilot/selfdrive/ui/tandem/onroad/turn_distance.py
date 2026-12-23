"""The turn card's distance, counted down between StarPilot's navigation updates.

StarPilot publishes the distance about once a second, measured at a GPS fix that is already up to a second old, so the card
read long and moved in steps. The car's speed since that fix fills in the rest.

A route measures a turn to where the two roads' center lines cross, and a car starts turning before that. On three guided
drives in December 2026 (13 turns) the card still read 10 to 79 ft, 47 ft in the middle, with the wheel already 45 degrees
into the turn. So a turn at a corner counts down to where the car starts turning, and reads 0 once the wheel is turned.
Only the card does this: turn slowing and turn desires keep StarPilot's distance.
"""
from __future__ import annotations

from dataclasses import replace
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
  from openpilot.starpilot.ui.navigation_state import NavigationDisplay

MAX_AGE_S = 2.5    # StarPilot stops using a fix older than this
SETTLE_M = 15.0    # a new fix a little behind the count holds it, so the number doesn't go back up
TURN_IN_M = 14.0   # how far before the crossing center lines the car starts turning (those drives' median)
TURNING_DEG = 45.0   # steering wheel angle toward the turn that means the car is turning
TURNING_M = 30.0   # only this near the crossing; the farthest turn on those drives started 25 m before it
CORNERS = frozenset({"turn", "end of road", "continue", "new name"})   # ramps, forks and roundabouts start where the route says
SIDES = {"left": 1, "sharpLeft": 1, "uturn": 1, "right": -1, "sharpRight": -1}   # the steering angle's sign: left is positive


def turn_side(navigation: NavigationDisplay) -> int:
  """Which way the wheel goes for a turn at a corner, 1 left or -1 right; 0 for everything else."""
  return SIDES.get(navigation.modifier, 0) if navigation.maneuver_type in CORNERS else 0


class TurnDistance:
  """Counts one turn down; a new turn starts over."""

  def __init__(self) -> None:
    self._key: tuple | None = None
    self._shown = 0.0
    self._turning = False

  def update(self, navigation: NavigationDisplay | None, fix_ns: int, speed: float | None, now_ns: int,
             steering: float | None = None) -> NavigationDisplay | None:
    """StarPilot's guidance with its distance brought up to now.

    Args:
      navigation: What StarPilot's own card would show, or None without a route.
      fix_ns: When the fix the distance was measured at arrived, or 0 when it isn't StarPilot's navigation.
      speed: The car's speed (m/s), or None.
      now_ns: Now, on the same clock as fix_ns.
      steering: The steering wheel's angle (degrees, left positive), or None.
    """
    if navigation is None or navigation.arrived or fix_ns <= 0 or speed is None or not math.isfinite(speed):
      self._key = None
      return navigation
    since = min(MAX_AGE_S, max(0.0, (now_ns - fix_ns) / 1e9))
    meters = max(0.0, navigation.distance_m - max(0.0, speed) * since)
    key = (navigation.key, navigation.text, navigation.maneuver_type, navigation.modifier)
    side = turn_side(navigation)
    self._turning = side != 0 and meters <= TURNING_M and (
      (self._turning and key == self._key) or (steering is not None and steering * side >= TURNING_DEG))
    if side:
      meters = 0.0 if self._turning else max(0.0, meters - TURN_IN_M)
    if key == self._key and 0 < meters - self._shown < SETTLE_M:
      meters = self._shown
    self._key, self._shown = key, meters
    return replace(navigation, distance_m=meters)
