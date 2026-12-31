"""Mapbox's limits where Maps has none (starpilot/tandem/online_limits.py): the saved places, when it asks, what it offers."""
from __future__ import annotations

from concurrent.futures import Future
import json
from pathlib import Path
from typing import Any

import pytest

from openpilot.starpilot.tandem import online_limits as O

HERE = (41.5, -90.5)
DAY = 86_400.0
STEP = 1 / 111_320   # a meter of latitude


def north(meters: float, east: float = 0.0) -> tuple[float, float]:
  return HERE[0] + meters * STEP, HERE[1] + east * STEP / 0.749


def answer(*stretches: tuple[float, Any], confidence: float = 0.9) -> dict:
  """Mapbox's answer for a road going north from HERE: (length in meters, maxspeed entry) for each stretch."""
  ends, limits = [0.0], []
  for length, limit in stretches:
    ends.append(ends[-1] + length)
    limits.append({"speed": limit, "unit": "km/h"} if isinstance(limit, int) else limit)
  return {"code": "Ok", "matchings": [{"confidence": confidence, "legs": [{"annotation": {"maxspeed": limits}}],
                                       "geometry": {"coordinates": [[north(end)[1], north(end)[0]] for end in ends]}}]}


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setenv("TANDEM_STATE_DIR", str(tmp_path / "state"))
  monkeypatch.setenv("TANDEM_PREFS_DIR", str(tmp_path))
  monkeypatch.setenv("TANDEM_ROUTING_DIR", str(tmp_path / "routing"))


class Later:
  """An executor whose requests finish when the test says so."""

  def __init__(self) -> None:
    self.waiting: list[tuple[Future, Any, tuple]] = []

  def submit(self, work: Any, *args: Any) -> Future:
    self.waiting.append((Future(), work, args))
    return self.waiting[-1][0]

  def finish(self) -> None:
    for future, work, args in self.waiting:
      try:
        future.set_result(work(*args))
      except Exception as error:
        future.set_exception(error)
    self.waiting = []


class Car:
  """Drives north from HERE at 20 m/s, one fix a second."""

  def __init__(self, tmp_path: Path, reply: Any, map_limit: bool = False) -> None:
    O.LIMIT.write(None)
    self.asked: list[list[tuple[float, float]]] = []
    self.map_limit, self.reply, self.later = map_limit, reply, Later()
    self.path = tmp_path / "limits.json"
    self.now, self.at = 1000.0, 0.0
    self.new_drive()

  def new_drive(self) -> None:
    self.road: O.Road | None = None   # what Maps has for the road, for the list of differences
    self.disagreements = O.Disagreements(self.path.parent / "differences.csv", lambda: 100 * DAY + self.now)
    self.limits = O.OnlineLimits(lambda: self.map_limit or self.road is not None, O.LimitCache(self.path, lambda: 100 * DAY), self.ask,
                                 self.later, map_road=lambda: self.road, disagreements=self.disagreements)  # type: ignore[arg-type]

  def ask(self, token: str, trace: list[tuple[float, float]]) -> dict:
    self.asked.append(trace)
    if isinstance(self.reply, Exception):
      raise self.reply
    return self.reply

  def drive(self, seconds: int, speed: float = 20.0, way: float = 0.0, token: str = "key", driving: bool = True) -> int | None:
    """Returns the limit offered at the end, in mph."""
    for _ in range(seconds):
      self.now += 1
      self.at += speed
      self.limits.update(self.now, (north(self.at), speed, way), token, False, driving)
      self.later.finish()
    mps = O.current()
    return None if mps is None else round(mps / 0.44704)


def test_a_road_is_asked_about_once_then_known(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((3000, 72)))
  assert car.drive(6) == 45
  assert car.drive(60) == 45
  assert len(car.asked) == 1
  car.drive(1, driving=False)   # the end of the drive saves it
  car.new_drive()
  car.at = 0.0
  assert car.drive(1, token="") == 45   # at once, with no key, signal or trace needed
  assert len(car.asked) == 1


def test_it_isnt_asked_while_maps_has_a_limit(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((3000, 72)), map_limit=True)
  assert car.drive(30) is None and not car.asked
  car.map_limit = False
  assert car.drive(2) == 45 and len(car.asked) == 1


def test_no_limit_known_is_remembered_too(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((3000, {"unknown": True})))
  assert car.drive(60) is None
  assert len(car.asked) == 1


def test_a_limit_ends_where_mapbox_says_and_holds_only_a_little_past_what_it_knows(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((200, 72), (300, {"unknown": True})))
  assert car.drive(8) == 45          # 160 m
  assert car.drive(8) is None        # 320 m: known to have none
  car = Car(tmp_path / "b", answer((200, 72)))
  assert car.drive(8, token="key") == 45
  car.reply = ValueError("no signal")
  assert car.drive(6) == 45          # 280 m
  assert car.drive(10) is None       # 480 m


def test_turning_off_the_road_drops_its_limit(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((160, 72)))
  assert car.drive(8) == 45
  car.reply = ValueError("no signal")
  assert car.drive(2, way=90.0) is None


def test_it_asks_no_more_than_every_100_meters_and_backs_off_after_errors(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((1, 72)))   # answers that never cover the car
  car.drive(50)                          # 1 km
  assert 8 <= len(car.asked) <= 11
  car = Car(tmp_path / "b", ValueError("no signal"))
  car.drive(100)
  assert len(car.asked) <= 3


def test_parking_and_crawling_dont_ask(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((3000, 72)))
  assert car.drive(120, speed=2.0) is None and not car.asked


def test_the_other_direction_is_another_road(tmp_path: Path) -> None:
  cache = O.LimitCache(tmp_path / "c.json", lambda: 100 * DAY)
  assert O.learn(cache, answer((500, 72))) == 1
  assert cache.get(north(250), 0) == 72 and cache.get(north(250), 350) == 72
  assert cache.get(north(250), 180) is None and cache.get(north(250), 90) is None
  assert cache.get(north(250, east=8), 0) == 72 and cache.get(north(250, east=40), 0) is None


def test_roads_side_by_side_that_disagree_give_no_limit(tmp_path: Path) -> None:
  cache = O.LimitCache(tmp_path / "c.json", lambda: 100 * DAY)
  cache.put(north(0), 0, 105)
  cache.put(north(0, east=12), 0, 56)
  assert cache.get(north(0, east=6), 0) == 0


def test_saved_limits_expire_after_six_months_and_bad_files_are_ignored(tmp_path: Path) -> None:
  path, days = tmp_path / "c.json", [100.0]
  cache = O.LimitCache(path, lambda: days[0] * DAY)
  cache.put(HERE, 0, 72)
  cache.save()
  days[0] = 283.0
  assert O.LimitCache(path, lambda: days[0] * DAY).get(HERE, 0) == 72
  days[0] = 284.0
  assert O.LimitCache(path, lambda: days[0] * DAY).get(HERE, 0) is None
  for bad in ("", "[]", '{"month": 1}', '{"month": "a", "requests": 0, "cells": {"x": 5}}'):
    path.write_text(bad)
    assert len(O.LimitCache(path)) == 0


def test_the_least_recently_driven_places_go_first_and_that_order_is_saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setattr(O, "MAX_CELLS", 3)
  path = tmp_path / "c.json"
  cache = O.LimitCache(path, lambda: 100 * DAY)
  for at in (0, 1000, 2000):
    cache.put(north(at), 0, 72)
  assert cache.get(north(0), 0) == 72   # driven again
  cache.save()
  cache = O.LimitCache(path, lambda: 100 * DAY)
  cache.put(north(3000), 0, 72)
  assert [cache.get(north(at), 0) for at in (0, 1000, 2000, 3000)] == [72, None, 72, 72]


def test_a_road_driven_every_week_is_still_asked_about_again_after_six_months(tmp_path: Path) -> None:
  days = [100.0]
  cache = O.LimitCache(tmp_path / "c.json", lambda: days[0] * DAY)
  cache.put(HERE, 0, 72)
  for day in range(100, 284, 7):
    days[0] = float(day)
    assert cache.get(HERE, 0) == 72
  days[0] = 284.0
  assert cache.get(HERE, 0) is None


def test_the_cache_and_the_months_requests_are_capped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setattr(O, "MAX_CELLS", 10)
  monkeypatch.setattr(O, "MONTHLY_REQUESTS", 2)
  days = [100.0]
  cache = O.LimitCache(tmp_path / "c.json", lambda: days[0] * DAY)
  O.learn(cache, answer((500, 72)))
  assert len(cache) == 10
  assert [cache.spend() for _ in range(3)] == [True, True, False]
  cache.forget()
  assert not cache.spend()   # switching off and on doesn't renew it
  days[0] += 31
  assert cache.spend()


def test_unsure_or_mismatched_answers_arent_saved(tmp_path: Path) -> None:
  cache = O.LimitCache(tmp_path / "c.json", lambda: 100 * DAY)
  mismatched = answer((500, 72))
  mismatched["matchings"][0]["legs"][0]["annotation"]["maxspeed"] *= 2
  for response in (answer((500, 72), confidence=0.2), mismatched, {}, {"matchings": None}, {"matchings": [{}]}):
    assert O.learn(cache, response) == 0
  assert len(cache) == 0


def test_mph_signs_are_restored_from_whole_kmh() -> None:
  for mph, kph in ((25, 40), (35, 56), (45, 72), (55, 89), (65, 105), (70, 113)):
    assert O.posted_mps(kph, metric=False) == pytest.approx(mph * 0.44704)
    assert O.posted_mps(kph, metric=True) == pytest.approx(kph / 3.6)
  assert O.posted_mps(50, metric=False) == pytest.approx(50 / 3.6)   # not a mph sign
  assert O.limit_kph({"speed": 45, "unit": "mph"}) == 72
  assert [O.limit_kph(entry) for entry in ({"unknown": True}, {"none": True}, None, {"speed": "x"}, {"speed": 900})] == [0] * 5


def test_switching_off_deletes_the_saved_places_and_the_offer(tmp_path: Path) -> None:
  car = Car(tmp_path, answer((3000, 72)))
  assert car.drive(6) == 45
  car.limits.stop()
  assert O.current() is None
  assert json.loads(car.path.read_text())["cells"] == {}


def test_the_switch_is_off_until_chosen(tmp_path: Path) -> None:
  assert not O.switch_on()
  O.set_switch(True)
  assert O.switch_on()
  O.set_switch(False)
  assert not O.switch_on()


def test_an_old_or_malformed_offer_isnt_used() -> None:
  O.LIMIT.write({"mps": 20.0}, now=0.0)
  assert O.current() is None
  for value in ({"mps": -1}, {"mps": "x"}, [], None):
    O.LIMIT.write(value)
    assert O.current() is None


def rows(path: Path) -> list[dict[str, str]]:
  import csv
  with (path.parent / "differences.csv").open(newline="") as stream:
    return list(csv.DictReader(stream))


def known_road(tmp_path: Path) -> Car:
  """A car that has driven north through a 45 mph stretch Mapbox knows, then starts a new drive there."""
  car = Car(tmp_path, answer((3000, 72)))
  car.drive(6)
  car.drive(1, driving=False)
  car.new_drive()
  car.at = 0.0
  return car


def test_a_road_where_maps_and_mapbox_differ_is_listed_with_a_link_to_check(tmp_path: Path) -> None:
  car = known_road(tmp_path)
  asked = len(car.asked)
  car.road = O.Road(40 * 0.44704, 123456, "Main Street", "")
  car.drive(10)
  car.drive(1, driving=False)   # the end of the drive saves the list
  [row] = rows(car.path)
  assert (row["maps_limit"], row["mapbox_limit"], row["unit"], row["osm_way"], row["road"], row["drives"]) == ("40", "45", "mph", "123456", "Main Street", "1")
  assert row["openstreetmap"] == "https://www.openstreetmap.org/way/123456"
  assert abs(float(row["latitude"]) - north(60)[0]) < 1e-6 and row["heading"] == "0"   # where it had differed for 3 fixes
  assert len(car.asked) == asked   # nothing is asked or sent for it
  car.new_drive()
  car.at = 0.0
  car.road = O.Road(40 * 0.44704, 123456, "Main Street", "")
  car.drive(10)
  car.drive(1, driving=False)
  [row] = rows(car.path)
  assert row["drives"] == "2" and abs(float(row["latitude"]) - north(60)[0]) < 1e-6   # counted again, at its first place


def test_a_brief_or_no_difference_isnt_listed(tmp_path: Path) -> None:
  car = known_road(tmp_path)
  car.road = O.Road(45 * 0.44704, 1, "", "")
  car.drive(5)                  # the same limit
  car.road = O.Road(30 * 0.44704, 2, "Cross Street", "")
  car.drive(2)                  # a crossing road for two fixes
  car.road = None
  car.drive(5)
  car.drive(1, driving=False)
  assert not (car.path.parent / "differences.csv").exists()


def test_without_a_way_id_the_link_goes_to_the_place_and_metric_drivers_see_kmh(tmp_path: Path) -> None:
  car = known_road(tmp_path)
  car.road = O.Road(60 / 3.6)
  for _ in range(4):
    car.now += 1
    car.at += 20
    car.limits.update(car.now, (north(car.at), 20.0, 0.0), "key", True, True)
  car.limits.update(car.now + 1, None, "key", True, False)
  [row] = rows(car.path)
  assert (row["maps_limit"], row["mapbox_limit"], row["unit"], row["osm_way"]) == ("60", "72", "km/h", "")
  assert row["openstreetmap"].startswith(f"https://www.openstreetmap.org/?mlat={float(row['latitude']):.6f}&mlon=")


def test_the_list_keeps_the_places_seen_most_recently(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setattr(O, "MAX_DISAGREEMENTS", 3)
  listed = O.Disagreements(tmp_path / "differences.csv", lambda: DAY)
  for way in range(1, 6):
    listed.record(HERE, 0.0, O.Road(40 * 0.44704, way), 40, 45, "mph")
  listed.save()
  assert [row["osm_way"] for row in rows(tmp_path / "x")] == ["5", "4", "3"]
  assert len(O.Disagreements(tmp_path / "differences.csv")) == 3   # read back
