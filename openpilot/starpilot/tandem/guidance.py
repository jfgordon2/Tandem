"""Following a route closer to where the car is, on top of StarPilot 7's navigation (starpilot/navigation/runtime.py).

Two guided drives in December 2026 showed three things, each fixed here on Tandem's screens only:

- The comma's own GPS reports where the car was 0.6 s ago, so turns read long. `current` moves each fix up by that.
- A reroute could start on a cross street. StarPilot takes any road within 90 degrees of the car's heading, then follows the
  route until the car is 300 m from its start (a rule for garages and lots). `HeadingEngine` asks for roads nearer the
  heading, and `runtime_class` hides and replaces a route the car is plainly not on.
- Driving straight past a turn showed the turn after it for 7 to 8 s, as if the car had turned. `FollowedRoute` keeps the
  passed turn until the car faces the new road, and notices sooner that it won't.

Turn slowing and turn desires read the same guidance, so whenever it's in doubt it isn't offered to them (controlValid).
"""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import replace
import math
from typing import Any

from openpilot.starpilot.navigation.owner import ValidationError
from openpilot.starpilot.navigation.route_engine import HEADING_CHECK_MPS, MapboxRouteEngine, NavigationRoute, Progress, distance
from openpilot.starpilot.tandem import limit_sources

Point = tuple[float, float]   # (longitude, latitude), as StarPilot passes positions
Fix = tuple[int, Point, float | None, float | None]   # StarPilot's: when it was received, where, speed (m/s), bearing

GPS_DELAY_S = 0.6   # the modem GPS against the wheels (0.55 to 0.6 s) and against its own clock (0.62 to 0.64 s), two drives
MOVING_MPS = 5.0    # slower than this, GPS headings and small offsets say little (StarPilot's own number)
TURNING_MPS = 2.5   # at a corner, headings held up down to this on the December drives; turns are made slower than MOVING_MPS
HEADING_RANGE = 45  # degrees either side of the car's heading a route may start
FAR_START_M = 50.0  # the other reroutes on those drives started within 35 m of the car, the bad one 134 m away
AWAY_DEG = 45.0     # pointing this far from the route's line isn't following it
PASSED_M = 20.0     # past a corner by this much, still facing away from the new road: the car didn't turn
CORNER_M = 15.0     # how far into the next step the car can be placed while it's still at the corner
ASTRAY_S = 3.0      # on another road this long, StarPilot's own 2 s wait starts and then it reroutes. It doubles while
#                     routes keep starting elsewhere, until StarPilot's 300 m rule is the sooner one.
HIDE_S = 1.5        # near the line but facing away may be the start of a turn onto it, so its card stays this long


def current(position: Fix | None, sm: Any) -> Fix | None:
  """StarPilot's chosen fix, moved to where the car was when the fix arrived.

  Only for the comma's modem GPS, whose delay was measured; other sources pass through.

  Args:
    position: runtime.location()'s answer.
    sm: Navigation's SubMaster, to tell which source the fix came from.
  """
  if position is None or not limit_sources.enabled():
    return position
  try:
    if sm.logMonoTime["gpsLocation"] != position[0] or str(sm["gpsLocation"].source) != "qcomdiag":
      return position
  except (AttributeError, KeyError, TypeError):
    return position
  stamp, (longitude, latitude), speed, bearing = position
  if speed is None or bearing is None or speed < 1.0:
    return position
  meters, heading = speed * GPS_DELAY_S, math.radians(bearing)
  per_degree = 6371007.2 * math.pi / 180
  return (stamp, (longitude + meters * math.sin(heading) / (per_degree * max(math.cos(math.radians(latitude)), 0.01)),
                  latitude + meters * math.cos(heading) / per_degree), speed, bearing)


def angle(a: float, b: float) -> float:
  """Degrees between two headings, 0 to 180."""
  return abs((a - b + 180) % 360 - 180)


class FollowedRoute(NavigationRoute):
  """StarPilot's route, which knows a passed turn from a taken one. `held` is whether the last progress kept a turn."""

  held = False

  def progress(self, position: Point, speed: float | None, bearing: float | None = None) -> Progress:
    found = super().progress(position, speed, bearing)
    self.held = False
    if speed is None or bearing is None or not math.isfinite(speed) or speed < TURNING_MPS:
      return found
    along = self.steps[-1].end - found.instruction["remainingDistanceMeters"]
    if speed >= MOVING_MPS and angle(self._direction(along), bearing) > AWAY_DEG:
      found = replace(found, off_route=found.off_route or found.separation > PASSED_M)
    index = min(len(self.steps) - 1, max(0, bisect_right(self.starts, along + .001) - 1))
    if not 0 < index < len(self.steps) - 1 or along - self.steps[index].start > max(CORNER_M, found.separation):
      return found
    # The road after the corner: step lengths and the drawn line differ by a few meters, so the line here may still be the old road.
    if angle(self._direction(max(along, min(self.steps[index].start + CORNER_M, self.steps[index].end))), bearing) <= AWAY_DEG:
      return found
    self.held = True
    passed, shown = self.steps[index - 1], found.instruction
    instruction = {**shown, "text": passed.text, "maneuverType": passed.maneuver_type, "maneuverModifier": passed.modifier,
                   "distanceMeters": 0.0, "lanes": []}
    following = {key: shown[key] for key in ("maneuverType", "maneuverModifier", "distanceMeters")}
    return replace(found, instruction=instruction, next_maneuver=following)

  def _direction(self, along: float) -> float:
    """The line's heading at a distance along the steps; at a corner, the road after it."""
    drawn = along * max(self.cumulative[-1], 1.0) / self.steps[-1].end + 0.5
    index = min(len(self.points) - 2, max(0, bisect_right(self.cumulative, drawn) - 1))
    a, b = self.points[index], self.points[index + 1]
    return math.degrees(math.atan2((b[0] - a[0]) * math.cos(math.radians(a[1])), b[1] - a[1])) % 360


class HeadingEngine:
  """StarPilot's Mapbox engine asked for a road near the car's heading first, and StarPilot's own way if that's no good.

  Args:
    engine: StarPilot's MapboxRouteEngine.
    moving: Whether the car is moving, so its GPS heading means something.
  """

  def __init__(self, engine: Any, moving: Callable[[], bool]):
    self._engine, self._moving = engine, moving

  def fetch(self, token: str, position: Point, destination: dict, bearing: float | None = None,
            exclusions: tuple[str, ...] = ()) -> Any:
    """A route as MapboxRouteEngine.fetch gives it; a second request only when the first fails or starts away from the car."""
    if bearing is None or not self._moving():
      return self._engine.fetch(token, position, destination, bearing, exclusions)
    first = None
    try:
      first = self._engine.fetch(token, position, destination, bearing, exclusions, bearing_range=HEADING_RANGE)
      if distance(position, first.points[0]) <= FAR_START_M:
        return first
    except ValidationError:
      pass   # no road that way: StarPilot's wider request may have one
    try:
      second = self._engine.fetch(token, position, destination, bearing, exclusions)
    except (ValidationError, OSError, ValueError):
      if first is None:
        raise
      return first
    return second if first is None else min(first, second, key=lambda route: distance(position, route.points[0]))


def runtime_class(base: type) -> type:
  """StarPilot's RouteRuntime with the fixes above, or base unchanged without Tandem's screens.

  Args:
    base: StarPilot's RouteRuntime (passed in, so this module doesn't import StarPilot's navigation process).
  """
  if not limit_sources.enabled():
    return base
  from openpilot.starpilot.navigation.runtime import PARKED_RADIUS_M

  class GuidedRouteRuntime(base):  # type: ignore[valid-type, misc]
    """Keeps StarPilot's rules for following and rerouting, and adds one: a route on another road is hidden and replaced."""

    engine: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
      self._now_ns = 0
      self._speed: float = 0.0
      self._moving_start = False   # the route was asked for on the road, not in a garage or lot
      self._astray = self._hidden = False
      self._astray_since = 0
      self._bad_starts = 0
      super().__init__(*args, **kwargs)
      if isinstance(self.engine, MapboxRouteEngine):
        self.engine = HeadingEngine(self.engine, lambda: self._speed >= MOVING_MPS)

    @property
    def route(self) -> Any:
      return self._route

    @route.setter
    def route(self, value: Any) -> None:
      """Every route StarPilot takes up (fetched, chosen or sent from the phone) passes here; it stays the same object."""
      if type(value) is NavigationRoute:
        value.__class__ = FollowedRoute
      self._route = value

    def update(self, now_ns: int, position: Any, drive_id: int) -> dict:
      self._now_ns = now_ns
      self._speed = position[2] if position is not None and position[2] is not None else 0.0
      self._hidden = False
      left_astray, self._astray = self._astray, False
      if self.route is None:
        self._astray = left_astray   # remembered until the next route, to count bad starts in a row
      result: dict = super().update(now_ns, position, drive_id)
      if result["status"] == "guiding":
        if self._hidden:   # its turns are for a road the car isn't on
          result.update(status="routing", instruction={}, nextManeuver={}, route=[], controlValid=False)
        elif getattr(self.route, "held", False):
          result["controlValid"] = False   # 0 m to a turn the car may have passed must not slow it
      return result

    def _may_reroute(self, coordinates: Point, progress: Progress, destination: dict) -> bool:
      if self.route is not self.joined_route:
        self._bad_starts = self._bad_starts + 1 if self._astray else 0
        self._moving_start, self._astray, self._astray_since = self._speed >= MOVING_MPS, False, 0
      allowed: bool = super()._may_reroute(coordinates, progress, destination)
      self._astray = (self._moving_start and not self.joined and progress.off_route and self._speed >= HEADING_CHECK_MPS and
                      distance(coordinates, (destination["longitude"], destination["latitude"])) >= PARKED_RADIUS_M)
      if not self._astray:
        self._astray_since = 0
        return allowed
      self._astray_since = self._astray_since or self._now_ns
      since = (self._now_ns - self._astray_since) / 1e9
      self._hidden = progress.separation > PASSED_M or since >= HIDE_S
      return allowed or since >= ASTRAY_S * 2 ** min(self._bad_starts, 8)

  return GuidedRouteRuntime
