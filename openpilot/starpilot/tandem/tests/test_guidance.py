"""Following a route (guidance.py), on StarPilot's own runtime and routes.

The shapes are December 21, 2026's: south on a road, a reroute that started on a cross street, and turns driven past.
"""
from __future__ import annotations

from concurrent.futures import Future
import dataclasses
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from openpilot.starpilot.navigation.owner import NavigationOwner, ValidationError
from openpilot.starpilot.navigation.route_engine import MapboxRouteEngine, NavigationRoute, distance
from openpilot.starpilot.navigation.runtime import RouteRuntime
from openpilot.starpilot.tandem import guidance, limit_sources

DEGREE = 6371007.2 * math.pi / 180
S = 1_000_000_000


@pytest.fixture(autouse=True)
def tandem_screens(monkeypatch: pytest.MonkeyPatch) -> None:
  for name in ("STARPILOT_UI", *limit_sources.SCREENS):
    monkeypatch.delenv(name, raising=False)
  monkeypatch.setattr(NavigationOwner, "_is_metric", lambda self: True)


def at(east: float, north: float) -> tuple[float, float]:
  return east / DEGREE, north / DEGREE


def route(*corners: tuple[float, float], turns: tuple[str, ...]) -> NavigationRoute:
  """A route through corners (meters east and north), turning as told at each one between the ends."""
  points = [at(*corner) for corner in corners]
  lengths = [distance(a, b) for a, b in zip(points, points[1:], strict=False)]
  steps: list[dict] = [{"distance": length, "duration": length / 15, "maneuver": {"type": "turn"}, "bannerInstructions": [
    {"primary": {"type": "turn" if i < len(turns) else "arrive", "modifier": turns[i] if i < len(turns) else "", "text": f"Road {i + 1}"}}]}
    for i, length in enumerate(lengths)]
  steps.append({"distance": 0.0, "duration": 0.0, "maneuver": {"type": "arrive", "instruction": "Arrived"}})
  return NavigationRoute({"distance": sum(lengths), "duration": 100.0, "geometry": {"coordinates": points}, "legs": [{"steps": steps}]})


class Executor:
  def __init__(self) -> None:
    self.jobs: list[Future] = []

  def submit(self, *_: Any) -> Future:
    self.jobs.append(Future())
    return self.jobs[-1]


class Drive:
  """A car heading north at a steady speed, one fix a second, with whatever routes the test answers with."""

  def __init__(self, tmp_path: Path, base: Any = None) -> None:
    owner = NavigationOwner(tmp_path, runtime_source=lambda: None)
    settings = owner.configure({"enabled": True, "token": "pk.test"}, "0", True)
    far = at(5000, 5000)
    owner.select({"name": "Far", "longitude": far[0], "latitude": far[1]}, settings["revision"], True)
    self.executor = Executor()
    self.runtime = (base or guidance.runtime_class(RouteRuntime))(owner, engine=SimpleNamespace(fetch=None), executor=self.executor)
    self.t, self.north, self.east, self.bearing = 10, 0.0, 0.0, 0.0

  def go(self, seconds: int, speed: float = 15.0) -> list[dict]:
    out = []
    for _ in range(seconds):
      self.t += 1
      self.north += speed * math.cos(math.radians(self.bearing))
      self.east += speed * math.sin(math.radians(self.bearing))
      out.append(self.runtime.update(self.t * S, (self.t * S, at(self.east, self.north), speed, self.bearing), S))
    return out

  def answer(self, value: NavigationRoute) -> None:
    self.executor.jobs[-1].set_result(value)


L_SHAPE = ((0.0, 0.0), (0.0, 300.0), (-800.0, 300.0), (-800.0, 3000.0))   # north, left at 300 m, then right


def driving(tmp_path: Path, base: Any = None) -> Drive:
  drive = Drive(tmp_path, base)
  drive.go(1)
  drive.answer(route(*L_SHAPE, turns=("left", "right")))
  return drive


def test_a_passed_turn_stays_on_the_card_and_reroutes_sooner(tmp_path: Path) -> None:
  ours, starpilots = driving(tmp_path / "a"), driving(tmp_path / "b", RouteRuntime)
  seen, before = ours.go(35), starpilots.go(35)
  texts = [row["instruction"].get("text") for row in seen]
  assert "Road 2" not in texts and "Road 2" in [row["instruction"].get("text") for row in before]
  held = [row for row in seen if row["status"] == "guiding" and row["instruction"]["distanceMeters"] == 0]
  assert held and not any(row["controlValid"] for row in held)   # nothing may slow for a turn that was passed
  first, was = ([row["status"] for row in rows].index("routing") for rows in (seen, before))
  assert was - first >= 2   # at 34 mph; StarPilot waits for more distance the faster the car goes


def test_a_turn_that_is_made_shows_the_next_one_and_never_reroutes(tmp_path: Path) -> None:
  drive = driving(tmp_path)
  drive.go(17)
  drive.go(1, 7.0)
  for drive.bearing in (340.0, 315.0, 290.0, 270.0):
    last = drive.go(1, 7.0)[0]
  assert last["status"] == "guiding" and last["instruction"]["text"] == "Road 2" and last["controlValid"]
  assert all(row["status"] == "guiding" for row in drive.go(20)) and len(drive.executor.jobs) == 1


def test_cutting_a_corner_slowly_keeps_its_turn_until_the_car_faces_the_new_road() -> None:
  """December 22: a slow left was nearer the new road before the car had turned, and the card skipped ahead and back."""
  followed = route((0, 0), (0, 300), (-600, 300), (-600, 900), turns=("left", "right"))
  followed.__class__ = guidance.FollowedRoute
  for speed in (4.2, 5.1):
    slow = followed.progress(at(-6, 298), speed, 355.0)
    assert slow.instruction["text"] == "Road 1" and slow.instruction["distanceMeters"] == 0 and not slow.off_route
  assert followed.progress(at(-6, 298), 4.2, 280.0).instruction["text"] == "Road 2"
  assert not followed.progress(at(-15, 326), 4.2, 0.0).off_route   # that slow, being off the line is StarPilot's to judge


def test_a_step_that_ends_a_little_before_the_drawn_corner_keeps_its_turn() -> None:
  followed = route((0, 0), (0, 300), (-600, 300), (-600, 900), turns=("left", "right"))
  followed.steps[0] = dataclasses.replace(followed.steps[0], end=295.0)
  followed.steps[1] = dataclasses.replace(followed.steps[1], start=295.0)
  followed.starts[1] = 295.0
  followed.__class__ = guidance.FollowedRoute
  before = followed.progress(at(0, 297), 4.2, 0.0).instruction
  assert before["text"] == "Road 1" and before["distanceMeters"] == 0
  assert followed.progress(at(-6, 299), 4.2, 280.0).instruction["text"] == "Road 2"


def cross_street(north: float) -> NavigationRoute:
  return route((0.0, north), (-540.0, north), (-540.0, 3000.0), turns=("right",))


def test_a_route_that_starts_on_a_cross_street_is_hidden_and_replaced(tmp_path: Path) -> None:
  drive = Drive(tmp_path)
  drive.go(1)
  drive.answer(cross_street(150.0))
  seen = drive.go(7)
  assert not any(row["instruction"] or row["route"] or row["controlValid"] for row in seen)
  assert {row["status"] for row in seen} == {"routing"} and len(drive.executor.jobs) == 2
  drive.answer(route((0.0, drive.north), (0.0, 3000.0), (-500.0, 3000.0), turns=("left",)))
  assert drive.go(1)[0]["instruction"]["text"] == "Road 1"


def test_routes_that_keep_starting_elsewhere_are_asked_for_less_and_less(tmp_path: Path) -> None:
  drive, asked = Drive(tmp_path), []
  drive.go(1)
  for _ in range(180):
    if not drive.executor.jobs[-1].done():
      asked.append(drive.t)
      drive.answer(cross_street(drive.north + 100))
    drive.go(1)
  gaps = [b - a for a, b in zip(asked, asked[1:], strict=False)]
  assert gaps == sorted(gaps) and gaps[0] <= 8 and gaps[-1] >= 25   # StarPilot's own pace, from its 300 m rule


def test_facing_away_beside_the_route_keeps_its_card_a_moment(tmp_path: Path) -> None:
  drive = Drive(tmp_path)
  drive.go(1)
  drive.answer(cross_street(drive.north + 15))
  first, *_, last = drive.go(4)
  assert first["status"] == "guiding" and first["instruction"] and last["status"] == "routing"


def test_a_garage_keeps_starpilots_patience(tmp_path: Path) -> None:
  drive = Drive(tmp_path)
  drive.go(1, 0.0)
  drive.answer(cross_street(150.0))
  assert all(row["status"] == "guiding" for row in drive.go(30, 3.0)) and len(drive.executor.jobs) == 1


class Response:
  """Stands in for StarPilot's response_json: a route from where each heading range finds a road, or none."""

  def __init__(self, starts: dict[int, float | None]) -> None:
    self.starts, self.asked = starts, []   # type: ignore[var-annotated]

  def __call__(self, _session: Any, _url: str, params: dict) -> dict:
    self.asked.append(params.get("bearings"))
    allowed = int(params["bearings"].rstrip(";").split(",")[1]) if "bearings" in params else 0
    north = self.starts[allowed]
    if north is None:
      raise ValidationError("No driving route was found")
    points = [at(0.0, north), at(0.0, north + 900)]
    return {"code": "Ok", "routes": [{"distance": 900.0, "duration": 60.0, "geometry": {"coordinates": points}, "legs": [{"steps": [
      {"distance": 900.0, "duration": 60.0, "maneuver": {"type": "depart"}}, {"distance": 0.0, "duration": 0.0, "maneuver": {"type": "arrive"}}]}]}]}


@pytest.mark.parametrize("starts,ranges,north", [
  ({45: 10.0}, [45], 10), ({45: 134.0, 90: 20.0}, [45, 90], 20), ({45: 60.0, 90: 134.0}, [45, 90], 60),
  ({45: None, 90: 30.0}, [45, 90], 30), ({45: 134.0, 90: None}, [45, 90], 134),
])
def test_mapbox_is_asked_for_the_cars_own_road_first(monkeypatch: pytest.MonkeyPatch, starts: dict, ranges: list[int], north: int) -> None:
  from openpilot.starpilot.navigation import route_engine
  answers = Response(starts)
  monkeypatch.setattr(route_engine, "response_json", answers)
  got = guidance.HeadingEngine(MapboxRouteEngine(None), lambda: True).fetch("pk", at(0, 0), {"longitude": 1.0, "latitude": 1.0}, 180.0)
  assert answers.asked == [f"180,{r};" for r in ranges] and round(got.points[0][1] * DEGREE) == north


def test_starpilots_request_is_unchanged_when_parked_and_on_its_own_screens(monkeypatch: pytest.MonkeyPatch) -> None:
  from openpilot.starpilot.navigation import route_engine
  answers = Response({90: 0.0, 45: 0.0})
  monkeypatch.setattr(route_engine, "response_json", answers)
  engine = MapboxRouteEngine(None)
  guidance.HeadingEngine(engine, lambda: False).fetch("pk", at(0, 0), {"longitude": 1.0, "latitude": 1.0}, 180.0)
  engine.fetch("pk", at(0, 0), {"longitude": 1.0, "latitude": 1.0}, 180.0)
  assert answers.asked == ["180,90;"] * 2
  monkeypatch.setenv("STARPILOT_UI", "upstream")
  assert guidance.runtime_class(RouteRuntime) is RouteRuntime


def gps(source: str = "qcomdiag", stamp: int = 5) -> Any:
  class Master(dict):
    logMonoTime = {"gpsLocation": stamp}
  return Master(gpsLocation=SimpleNamespace(source=source))


def test_only_the_modem_gps_is_brought_up_to_now(monkeypatch: pytest.MonkeyPatch) -> None:
  fix = (5, (-90.5, 41.5), 20.0, 90.0)
  moved = guidance.current(fix, gps())
  assert moved is not None and distance(fix[1], moved[1]) == pytest.approx(12.0, abs=.05)
  assert moved[1][0] > fix[1][0] and moved[1][1] == pytest.approx(fix[1][1]) and (moved[0], *moved[2:]) == (5, 20.0, 90.0)
  assert guidance.current(fix, gps("car")) == fix and guidance.current(fix, gps(stamp=6)) == fix
  assert guidance.current((5, fix[1], 0.2, 90.0), gps()) == (5, fix[1], 0.2, 90.0) and guidance.current(None, gps()) is None
  monkeypatch.setenv("STARPILOT_UI", "upstream")
  assert guidance.current(fix, gps()) == fix
