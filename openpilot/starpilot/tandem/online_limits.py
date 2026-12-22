"""Mapbox's posted limits where the offline maps have none, looked up once and kept on the device.

StarPilot 7 has an "online" speed limit source with nothing feeding it. With the driver's switch on (off by default; it
sends the car's location to Mapbox), navigation's process asks Mapbox's Map Matching API about the road just driven, but
only while Maps has no limit and this stretch isn't already saved. Answers, "no limit known" included, are saved, so the
next drive there needs no request and no signal. The least recently driven places are dropped first when the cache is
full, and every one is asked about again KEEP_DAYS after its answer, however often it's driven.

Places are saved by position and direction of travel, not by road ID: mapd gives no way ID in the gaps this fills (its
road is unknown or unmatched there), and Mapbox's answer has none. The planner reads the current limit from a snapshot
(limit_sources.py ranks it), and never waits for the network.

The saved places are on the device only, and turning the switch off deletes them. The Mapbox key is navigation's own.

Where Maps and Mapbox both have a limit for the road and they differ, the place is written to a list on the device
(disagreements_path(), a CSV file) with a link to the road on OpenStreetMap, to check there. Nothing is sent for it.
The list stays when the switch goes off.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass
import csv
import io
import json
import math
import os
from pathlib import Path
import tempfile
import time
from typing import Any

from openpilot.starpilot.tandem.routing import config as C
from openpilot.starpilot.tandem.state import Snapshot

LIMIT = Snapshot("online-limit.json")   # {"mps": the limit here}, or None
LIMIT_MAX_AGE_S = 2.5   # navigation writes it about once a second

URL = "https://api.mapbox.com/matching/v5/mapbox/driving/"
MONTHLY_REQUESTS = 20_000   # a fifth of Mapbox's free allowance for Map Matching (mapbox.com/pricing, 2026-12)
KEEP_DAYS = 183             # six months
MAX_CELLS = 40_000          # about 400 km of road

CELL_DEG = 1e-4             # about 11 m of latitude
SAMPLE_M = 5.0              # how closely a road is sampled into cells
NEAR_M = 15.0               # a saved cell this close, in the same direction, is the road being driven
SAME_WAY_DEG = 30.0
MIN_CONFIDENCE = 0.5        # Mapbox's own confidence in the match

POINT_M = 10.0              # spacing of the points sent
TRACE_M = 200.0             # how much of the road just driven is sent
MIN_TRACE_M = 40.0
MAX_FIX_GAP_S = 5.0         # a longer gap between fixes starts a new trace
MIN_SPEED = 3.0             # m/s; slower, GPS drifts and its heading is a guess
ASK_EVERY_M = 100.0
HOLD_M = 200.0              # a limit holds this far past the last place it's known for, on the same heading
RETRY_S = (30.0, 60.0, 120.0, 300.0, 600.0)
SAVE_EVERY_S = 300.0

KPH_TO_MPS = 1 / 3.6
MPH_TO_KPH = 1.609344
MPH_TO_MPS = 0.44704

DISAGREE_FIXES = 3           # fixes in a row before a difference is written: one at a crossing may be the other road
MAX_DISAGREEMENTS = 1_000    # places in the list; the ones seen longest ago go first
DISAGREEMENT_FIELDS = ("last_seen_utc", "first_seen_utc", "drives", "latitude", "longitude", "heading", "road", "osm_way",
                       "maps_limit", "mapbox_limit", "unit", "maps_condition", "openstreetmap")


def switch_path() -> Path:
  """The driver's switch, a marker file as prefs.Flag keeps them, named here so that no process needs the UI package."""
  return C.preference_path().parent / ".tandem_online_limits_on"


def switch_on() -> bool:
  try:
    return switch_path().is_file()
  except (OSError, ImportError):
    return False


def set_switch(on: bool) -> None:
  """Saves the switch. A read-only disk is ignored, as for Tandem's other preferences."""
  try:
    if on:
      switch_path().touch()
    else:
      switch_path().unlink(missing_ok=True)
  except OSError:
    pass


def key_saved() -> bool:
  """Whether navigation has a Mapbox key, read from its settings file without building its owner."""
  try:
    from openpilot.starpilot.storage import starpilot_storage_root
    value = json.loads((starpilot_storage_root() / "navigation" / "settings.json").read_text())
    return isinstance(value, dict) and bool(value.get("token"))
  except (OSError, ValueError, ImportError):
    return False


def cache_path() -> Path:
  return C.root() / "mapbox-limits.json"


def disagreements_path() -> Path:
  return C.root() / "mapbox-disagreements.csv"


def posted_mps(kph: int, metric: bool) -> float:
  """The limit as posted, in m/s. Mapbox rounds a mph sign to whole km/h (45 mph comes as 72): undo that for mph drivers."""
  if not metric:
    mph = 5 * round(kph / MPH_TO_KPH / 5)
    if mph and round(mph * MPH_TO_KPH) == kph:
      return mph * MPH_TO_KPH * KPH_TO_MPS
  return kph * KPH_TO_MPS


def meters(a: tuple[float, float], b: tuple[float, float]) -> float:
  """The distance between two nearby (latitude, longitude) points."""
  return math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(a[0]))) * 111_320


def heading(a: tuple[float, float], b: tuple[float, float]) -> float:
  """The direction from one (latitude, longitude) point to another nearby one, in degrees from north."""
  return math.degrees(math.atan2((b[1] - a[1]) * math.cos(math.radians(a[0])), b[0] - a[0])) % 360


def turned(a: float, b: float) -> float:
  return abs((a - b + 180) % 360 - 180)


class LimitCache:
  """Limits by place and direction of travel, with this month's request count, in one file.

  Args:
    path: The file; read once here, written by save().
    clock: Wall time, for the days kept and the calendar month.
  """

  def __init__(self, path: Path, clock: Callable[[], float] = time.time):  # noqa: TID251 - calendar days and months
    self._path, self._clock = path, clock
    self._cells: dict[str, list[int]] = {}   # "latitude cell,longitude cell,eighth of a turn" -> [km/h or 0, heading, day]
    self._month, self._requests = "", 0
    self.dirty = False    # something new to save
    self.used = False     # only the order of use has changed
    try:
      saved = json.loads(path.read_text())
      self._month, self._requests = str(saved["month"]), int(saved["requests"])
      self._cells = {str(key): [int(kph), int(way), int(day)] for key, (kph, way, day) in saved["cells"].items()}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
      self._cells = {}

  def __len__(self) -> int:
    return len(self._cells)

  def _day(self) -> int:
    return int(self._clock() // 86_400)

  @staticmethod
  def _cell(point: tuple[float, float]) -> tuple[int, int, float]:
    """The point's row and column, and the width of a column there in degrees."""
    row = round(point[0] / CELL_DEG)
    width = CELL_DEG / max(0.01, math.cos(math.radians(round(point[0]))))   # one width per degree of latitude
    return row, round(point[1] / width), width

  def put(self, point: tuple[float, float], way: float, kph: int) -> None:
    row, column, _ = self._cell(point)
    key = f"{row},{column},{round(way / 45) % 8}"
    self._cells.pop(key, None)   # to the end, the most recently used
    self._cells[key] = [kph, round(way) % 360, self._day()]
    while len(self._cells) > MAX_CELLS:
      del self._cells[next(iter(self._cells))]
    self.dirty = True

  def get(self, point: tuple[float, float], way: float) -> int | None:
    """The limit here in km/h; 0 when Mapbox knows of none, or roads this close disagree; None when never asked."""
    row, column, width = self._cell(point)
    today, eighth = self._day(), round(way / 45)
    found = set()
    for r in range(row - 1, row + 2):
      for c in range(column - 1, column + 2):
        if meters(point, (r * CELL_DEG, c * width)) > NEAR_M:
          continue
        for e in (eighth - 1, eighth, eighth + 1):
          key = f"{r},{c},{e % 8}"
          cell = self._cells.get(key)
          if cell is not None and turned(way, cell[1]) <= SAME_WAY_DEG and 0 <= today - cell[2] <= KEEP_DAYS:
            found.add(cell[0])
            self._cells[key] = self._cells.pop(key)   # to the end; its day stays, so use doesn't put off asking again
            self.used = True
    if not found:
      return None
    return found.pop() if len(found) == 1 else 0

  def spend(self) -> bool:
    """Counts a request about to be made. False when this month's share is used up."""
    month = time.strftime("%Y-%m", time.gmtime(self._clock()))
    if month != self._month:
      self._month, self._requests = month, 0
    if self._requests >= MONTHLY_REQUESTS:
      return False
    self._requests += 1
    self.dirty = True
    return True

  def forget(self) -> None:
    """Deletes every saved place. The request count stays, so switching off and on doesn't renew it."""
    if self._cells:
      self._cells.clear()
      self.dirty = True

  def save(self) -> None:
    today = self._day()
    cells = {key: cell for key, cell in self._cells.items() if 0 <= today - cell[2] <= KEEP_DAYS}
    self.dirty = self.used = False   # on a full or read-only disk, the drive goes on with what's in memory
    try:
      self._path.parent.mkdir(parents=True, exist_ok=True)
      C.atomic_json(self._path, {"month": self._month, "requests": self._requests, "cells": cells})
    except OSError:
      pass


def learn(cache: LimitCache, response: dict) -> int:
  """Saves the limits along the road Mapbox matched. Returns how many stretches it read."""
  count = 0
  for matching in response.get("matchings") or []:
    try:
      points = [(float(lat), float(lon)) for lon, lat in matching["geometry"]["coordinates"]]
      limits = [entry for leg in matching["legs"] for entry in leg["annotation"]["maxspeed"]]
      confident = float(matching["confidence"]) >= MIN_CONFIDENCE
    except (KeyError, TypeError, ValueError):
      continue
    if not confident or len(limits) != len(points) - 1:   # one limit per stretch between points, or the two don't line up
      continue
    for a, b, entry in zip(points, points[1:], limits, strict=False):
      length = meters(a, b)
      if length < 0.5:
        continue
      way, steps, kph = heading(a, b), max(1, math.ceil(length / SAMPLE_M)), limit_kph(entry)
      for i in range(steps + 1):
        cache.put((a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps), way, kph)
      count += 1
  return count


def limit_kph(entry: Any) -> int:
  """Mapbox's maxspeed for a stretch in whole km/h; 0 when it's unknown or there's no limit."""
  try:
    speed = float(entry["speed"])
    kph = round(speed * MPH_TO_KPH if entry.get("unit") == "mph" else speed)
  except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
    return 0
  return kph if 5 <= kph <= 150 else 0


def fetch(token: str, trace: list[tuple[float, float]]) -> dict:
  """Mapbox's match for a trace of (latitude, longitude) points, with the limit of each stretch.

  Raises:
    ValidationError: No usable answer; StarPilot's reader keeps the key out of its message.
  """
  import requests
  from openpilot.starpilot.navigation.owner import response_json
  with requests.Session() as session:
    return response_json(session, URL + ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in trace), {
      "access_token": token, "annotations": "maxspeed", "overview": "full", "geometries": "geojson",
      "waypoints": f"0;{len(trace) - 1}", "radiuses": ";".join(["15"] * len(trace))})


@dataclass(frozen=True)
class Road:
  """The road Maps has matched with a limit, from mapd's message."""
  mps: float
  way_id: int = 0
  name: str = ""
  condition: str = ""   # mapd's conditional limit, such as a school zone's, which can explain a difference


class Disagreements:
  """Places where Maps' and Mapbox's limits differ, one row per road, direction and pair of limits, in a CSV file.

  Args:
    path: The file; read once here, written by save().
    clock: Wall time, for when each place was seen.
  """

  def __init__(self, path: Path, clock: Callable[[], float] = time.time):  # noqa: TID251 - the date a place was seen
    self._path, self._clock = path, clock
    self._rows: dict[str, dict[str, str]] = {}
    self._this_drive: set[str] = set()   # rows already counted on this drive
    self.dirty = False
    try:
      with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
          if all(isinstance(row.get(name), str) for name in DISAGREEMENT_FIELDS):
            self._rows[self._key(row)] = {name: row[name] for name in DISAGREEMENT_FIELDS}
    except (OSError, ValueError, csv.Error):
      self._rows = {}

  def __len__(self) -> int:
    return len(self._rows)

  @staticmethod
  def _key(row: dict[str, str]) -> str:
    try:
      eighth = round(float(row["heading"]) / 45) % 8
      place = row["osm_way"] or f"{float(row['latitude']):.3f},{float(row['longitude']):.3f}"   # about 100 m without a way ID
    except ValueError:
      eighth, place = 0, row["osm_way"]
    return f"{place},{eighth},{row['maps_limit']},{row['mapbox_limit']},{row['unit']}"

  def new_drive(self) -> None:
    self._this_drive = set()

  def record(self, point: tuple[float, float], way: float, road: Road, maps: int, mapbox: int, unit: str) -> None:
    """Notes one place, counted once a drive; the first place a road's difference was seen stays its place."""
    seen = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(self._clock()))
    row = {"last_seen_utc": seen, "first_seen_utc": seen, "drives": "1", "latitude": f"{point[0]:.6f}",
           "longitude": f"{point[1]:.6f}", "heading": str(round(way) % 360), "road": " ".join(road.name.split())[:80],
           "osm_way": str(road.way_id) if road.way_id > 0 else "", "maps_limit": str(maps), "mapbox_limit": str(mapbox),
           "unit": unit, "maps_condition": " ".join(road.condition.split())[:80],
           "openstreetmap": (f"https://www.openstreetmap.org/way/{road.way_id}" if road.way_id > 0 else
                             f"https://www.openstreetmap.org/?mlat={point[0]:.6f}&mlon={point[1]:.6f}#map=19/{point[0]:.6f}/{point[1]:.6f}")}
    key = self._key(row)
    if key in self._this_drive:
      return
    self._this_drive.add(key)
    old = self._rows.pop(key, None)
    if old is not None:
      row = {**old, "last_seen_utc": seen, "drives": str(int(old["drives"]) + 1 if old["drives"].isdigit() else 1)}
    self._rows[key] = row
    while len(self._rows) > MAX_DISAGREEMENTS:
      del self._rows[next(iter(self._rows))]
    self.dirty = True

  def save(self) -> None:
    """Writes the list, newest first. A full or read-only disk is ignored."""
    self.dirty = False
    text = io.StringIO()
    writer = csv.DictWriter(text, DISAGREEMENT_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(reversed(list(self._rows.values())))
    temporary = None
    try:
      self._path.parent.mkdir(parents=True, exist_ok=True)
      with tempfile.NamedTemporaryFile(mode="w", dir=self._path.parent, delete=False, newline="") as stream:
        temporary = Path(stream.name)
        stream.write(text.getvalue())
        stream.flush()
        os.fsync(stream.fileno())
      temporary.replace(self._path)
    except OSError:
      pass
    finally:
      if temporary is not None:
        try:
          temporary.unlink(missing_ok=True)
        except OSError:
          pass


def posted(mps: float, metric: bool) -> int:
  """A limit as the sign shows it, in the driver's units."""
  return round(mps / (KPH_TO_MPS if metric else MPH_TO_MPS))


@dataclass
class Fix:
  point: tuple[float, float]   # latitude, longitude
  way: float
  traveled: float              # meters since the lookup started


class OnlineLimits:
  """Follows the car once a second: finds the saved limit here, asks Mapbox when there's none, and publishes the result.

  Args:
    map_has_limit: Whether Maps has a limit for the road now; Mapbox is only asked while it hasn't.
    cache: The saved limits.
    ask: The request, a stand-in in tests.
    executor: Runs the request off this thread.
    map_road: The road Maps has a limit for now, or None; where it and a saved Mapbox limit differ, the place is listed.
    disagreements: The list of those places.
  """

  def __init__(self, map_has_limit: Callable[[], bool], cache: LimitCache | None = None,
               ask: Callable[[str, list[tuple[float, float]]], dict] = fetch, executor: Executor | None = None,
               map_road: Callable[[], Road | None] | None = None, disagreements: Disagreements | None = None):
    self._map_has_limit, self._ask, self._map_road = map_has_limit, ask, map_road
    self._disagreements = (disagreements if disagreements is not None else
                           Disagreements(disagreements_path()) if map_road is not None else None)
    self._metric = False
    self._cache = cache if cache is not None else LimitCache(cache_path())
    self._executor = executor if executor is not None else ThreadPoolExecutor(max_workers=1, thread_name_prefix="online-limits")
    self._future: Future[dict] | None = None
    self._saved_at = 0.0
    self._published = False
    self._failures, self._retry_at = 0, 0.0
    self._start_trace()

  def _start_trace(self) -> None:
    self._differs: tuple[tuple[int, int, int], int] | None = None   # (way, Maps' limit, Mapbox's) and fixes in a row
    self._trace: deque[Fix] = deque()
    self._last: Fix | None = None
    self._last_at = 0.0
    self._asked: Fix | None = None
    self._held: tuple[int, Fix] | None = None   # a limit and the last place it's known for

  def stop(self) -> None:
    """The switch is off: nothing is offered, and the saved places are deleted."""
    self._future = None   # an answer still on its way is dropped
    self._start_trace()
    self._cache.forget()
    if self._cache.dirty:
      self._cache.save()
    self._publish(None)

  def update(self, now: float, position: tuple[tuple[float, float], float | None, float | None] | None, token: str,
             metric: bool, driving: bool) -> None:
    """One step, about once a second.

    Args:
      now: Monotonic seconds.
      position: ((latitude, longitude), speed in m/s, heading in degrees), or None without a current fix.
      token: The Mapbox key, or "" when Mapbox mustn't be asked; saved limits still work.
      metric: The driver's units, for posted_mps.
      driving: The car is on.
    """
    self._receive(now)
    self._metric = metric
    if not driving:
      self._start_trace()
      if self._disagreements is not None:
        self._disagreements.new_drive()
      if self._cache.dirty or self._cache.used:
        self._cache.save()
      if self._disagreements is not None and self._disagreements.dirty:
        self._disagreements.save()
      self._publish(None)
      return
    if self._last is not None and now - self._last_at > MAX_FIX_GAP_S:
      self._start_trace()
    if position is not None:
      point, speed, way = position
      if speed is not None and way is not None and speed >= MIN_SPEED:
        self._follow(now, point, way, token)
      elif self._last is not None:
        self._last_at = now   # stopped or crawling: still the same place
    if now - self._saved_at >= SAVE_EVERY_S and (self._cache.dirty or self._disagreements is not None and self._disagreements.dirty):
      self._saved_at = now
      if self._cache.dirty:
        self._cache.save()
      if self._disagreements is not None and self._disagreements.dirty:
        self._disagreements.save()
    self._publish(None if self._held is None else posted_mps(self._held[0], metric))

  def _follow(self, now: float, point: tuple[float, float], way: float, token: str) -> None:
    fix = Fix(point, way, 0.0 if self._last is None else self._last.traveled + meters(self._last.point, point))
    self._last, self._last_at = fix, now
    if not self._trace or fix.traveled - self._trace[-1].traveled >= POINT_M:
      self._trace.append(fix)
    while fix.traveled - self._trace[0].traveled > TRACE_M:
      self._trace.popleft()
    kph = self._cache.get(point, way)
    self._compare(point, way, kph)
    if kph is not None:
      self._held = (kph, fix) if kph else None
    elif self._held is not None and (fix.traveled - self._held[1].traveled > HOLD_M or turned(way, self._held[1].way) > SAME_WAY_DEG):
      self._held = None
    if (kph is None and token and self._future is None and now >= self._retry_at and
        fix.traveled - self._trace[0].traveled >= MIN_TRACE_M and
        (self._asked is None or fix.traveled - self._asked.traveled >= ASK_EVERY_M) and
        not self._map_has_limit() and self._cache.spend()):
      self._asked = self._trace[-1]
      self._future = self._executor.submit(self._ask, token, [f.point for f in self._trace])

  def _compare(self, point: tuple[float, float], way: float, kph: int | None) -> None:
    """Lists the place once Maps and Mapbox's saved limit for it have differed for DISAGREE_FIXES fixes in a row."""
    road = self._map_road() if kph and self._map_road is not None and self._disagreements is not None else None
    if road is None or self._disagreements is None:
      self._differs = None
      return
    maps, mapbox = posted(road.mps, self._metric), posted(posted_mps(kph, self._metric), self._metric)
    if maps == mapbox:
      self._differs = None
      return
    pair = (road.way_id, maps, mapbox)
    count = self._differs[1] + 1 if self._differs is not None and self._differs[0] == pair else 1
    self._differs = (pair, count)
    if count >= DISAGREE_FIXES:
      self._disagreements.record(point, way, road, maps, mapbox, "km/h" if self._metric else "mph")

  def _receive(self, now: float) -> None:
    if self._future is None or not self._future.done():
      return
    future, self._future = self._future, None
    try:
      learn(self._cache, future.result())
    except (OSError, ValueError):   # ValidationError is a ValueError
      self._retry_at = now + RETRY_S[min(self._failures, len(RETRY_S) - 1)]
      self._failures += 1
      return
    self._failures = 0
    if self._asked is not None:   # the car has moved on since asking: what's known there holds for a while on this heading
      kph = self._cache.get(self._asked.point, self._asked.way)
      if kph:
        self._held = (kph, self._asked)

  def _publish(self, mps: float | None) -> None:
    if mps is not None or self._published:
      LIMIT.write(None if mps is None else {"mps": mps})
    self._published = mps is not None


def current() -> float | None:
  """The limit navigation published for here, in m/s, for the planner; None when there's none or it's old."""
  value = LIMIT.read(LIMIT_MAX_AGE_S)
  mps = value.get("mps") if isinstance(value, dict) else None
  return float(mps) if isinstance(mps, (int, float)) and math.isfinite(mps) and mps > 0 else None


class MapLimit:
  """Whether offline Maps has a limit for the road now, from mapd's own message."""

  def __init__(self) -> None:
    from openpilot.cereal import messaging
    self._sm = messaging.SubMaster(["mapdOut"])

  def __call__(self) -> bool:
    return self.road() is not None

  def road(self) -> Road | None:
    """The road mapd has matched with a limit now, or None."""
    self._sm.update(0)
    road = self._sm["mapdOut"]
    if not (self._sm.valid["mapdOut"] and self._sm.alive["mapdOut"] and str(road.waySelectionType) == "current" and
            str(road.roadStatus) == "matchedLimit" and road.speedLimit > 0):
      return None
    name = str(road.roadName) or str(road.wayName) or str(road.wayRef)
    return Road(float(road.speedLimit), int(road.wayId), name, str(road.conditionalSpeedLimit))
