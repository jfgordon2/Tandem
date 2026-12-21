"""Speed limit sources in the driver's order (starpilot/tandem/limit_sources.py), over StarPilot 7's own Runtime."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from openpilot.starpilot.speed_limits import acceptance as acc, runtime as rt, selection as sel
from openpilot.starpilot.speed_limits.runtime_settings import parse
from openpilot.starpilot.tandem import limit_sources

MPH = 0.44704
UNKNOWN, ABSENT, STALE = acc.ObservationKind.UNKNOWN, acc.ObservationKind.ABSENT, acc.ObservationKind.STALE


@pytest.fixture(autouse=True)
def tandem_screens(monkeypatch: pytest.MonkeyPatch) -> None:
  for name in ("STARPILOT_UI", *limit_sources.SCREENS):
    monkeypatch.delenv(name, raising=False)


class Messages(dict):
  """The planner's SubMaster, as far as the distance uses it."""

  valid: dict[str, bool]
  alive: dict[str, bool]


class Drive:
  """A runtime with sources in a given order, fed one frame of readings (mph, or an ObservationKind) at a time."""

  def __init__(self, *order: str, base: bool = False) -> None:
    slots = (*order, "Off", "Off")[:3]
    settings = parse({"SpeedLimitController": True, **{f"SLCPriority{i + 1}": slot for i, slot in enumerate(slots)}})
    kind = rt.Runtime if base else limit_sources.runtime_class(rt.Runtime)
    self.runtime: Any = kind(settings, session_id="drive")

  def at(self, meters: float, **readings: float | acc.ObservationKind) -> tuple[str, int] | None:
    """The source and limit offered at a distance into the drive, or None when there's no reading to offer."""
    observations = dict.fromkeys(sel.Source, acc.Observation(UNKNOWN))
    for name, reading in readings.items():
      if isinstance(reading, acc.ObservationKind):
        observations[sel.Source(name)] = acc.Observation(reading)
      else:
        identity = acc.ObservationIdentity(acc.IdentityKind.PRODUCER_EPISODE, value=name)
        observations[sel.Source(name)] = acc.Observation(acc.ObservationKind.VALID, acc.Candidate(name, identity, reading * MPH))
    self.runtime._traveled_m = float(meters)
    candidate = sel.select_limit(observations, self.runtime._offer_policy(observations)).observation.candidate
    return None if candidate is None else (candidate.source, round(candidate.speed_mps / MPH))


def test_a_misread_sign_never_replaces_the_map_limit() -> None:
  # December 20: a blurry sign on a 45 mph road read as 70, and StarPilot's rule kept it for 97 seconds.
  starpilot, tandem = Drive("Maps", "Vision", base=True), Drive("Maps", "Vision")
  for drive in (starpilot, tandem):
    assert drive.at(0, map=45, vision=65) == ("map", 45)
  assert starpilot.at(1, map=45, vision=70) == ("vision", 70)
  assert tandem.at(1, map=45, vision=70) == ("map", 45)
  assert tandem.at(1500, map=35, vision=70) == ("map", 35)


def test_a_short_map_gap_does_not_bring_in_the_camera() -> None:
  drive = Drive("Maps", "Vision")
  assert drive.at(0, map=45, vision=70) == ("map", 45)
  for meters in (0, 55, 286, 300):   # 0: stopped at a light, however long
    assert drive.at(meters, map=UNKNOWN, vision=25) is None   # the last accepted limit stays
  assert drive.at(310, map=45, vision=25) == ("map", 45)


def test_the_camera_fills_in_where_maps_has_no_limit() -> None:
  drive = Drive("Maps", "Vision")
  assert drive.at(0, map=45, vision=70) == ("map", 45)
  assert drive.at(400, map=UNKNOWN, vision=70) is None   # read back where the map had a limit
  assert drive.at(410, map=UNKNOWN, vision=55) == ("vision", 55)
  assert drive.at(420, map=45, vision=55) == ("map", 45)   # the same number as before still takes over again
  assert Drive("Maps", "Vision").at(0, vision=35) == ("vision", 35)


def test_a_sign_read_during_a_gap_steps_in_once_the_gap_is_long() -> None:
  drive = Drive("Maps", "Vision")
  assert drive.at(0, map=45) == ("map", 45)
  assert drive.at(100, map=UNKNOWN, vision=55) is None
  assert drive.at(301, map=UNKNOWN, vision=55) == ("vision", 55)


def test_the_cars_no_sign_is_not_a_gap() -> None:
  drive = Drive("Dashboard", "Maps")
  assert drive.at(0, dashboard=40, map=45) == ("dashboard", 40)
  assert drive.at(1, dashboard=ABSENT, map=50) == ("map", 50)
  assert drive.at(2, dashboard=40, map=50) == ("dashboard", 40)


def test_a_camera_ranked_first_keeps_starpilots_rule() -> None:
  drive = Drive("Vision", "Maps", "Dashboard")
  assert drive.at(0, map=45, vision=35) == ("vision", 35)
  assert drive.at(1, map=55, vision=35) == ("map", 55)   # an old sign can't hide the next road's limit
  assert drive.at(2, map=55, vision=35, dashboard=30) == ("map", 55)   # Car is below Maps
  assert drive.at(3, map=55, vision=40, dashboard=30) == ("vision", 40)


@pytest.mark.parametrize("mode", ["Highest", "Lowest"])
def test_highest_and_lowest_keep_starpilots_rule(mode: str) -> None:
  drives = Drive(mode, "Vision", base=True), Drive(mode, "Vision")
  assert drives[0].runtime.settings.selection.mode is not sel.SelectionMode.ORDERED
  for step, readings in enumerate(({"map": 45}, {"map": 45, "vision": 70}, {"map": 35, "vision": 70}, {"map": STALE, "vision": 25})):
    assert drives[0].at(step, **readings) == drives[1].at(step, **readings)   # type: ignore[arg-type]


def test_a_new_session_forgets_the_last_drives_gap() -> None:
  drive = Drive("Maps", "Vision")
  assert drive.at(0, map=45) == ("map", 45)
  drive.runtime.reset()
  assert drive.at(1, map=UNKNOWN, vision=30) == ("vision", 30)


@pytest.mark.parametrize("name,value", [("STARPILOT_UI", "upstream"), *((name, "0") for name in limit_sources.SCREENS)])
def test_starpilots_screens_keep_its_runtime(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
  monkeypatch.setenv(name, value)
  assert limit_sources.runtime_class(rt.Runtime) is rt.Runtime


def test_the_small_screen_keeps_starpilots_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
  from openpilot.common.hardware import HARDWARE
  monkeypatch.setattr(HARDWARE, "get_device_type", lambda: "mici")
  assert limit_sources.runtime_class(rt.Runtime) is rt.Runtime


def test_the_planner_builds_the_wrapped_runtime() -> None:
  source = (Path(rt.__file__).parent / "planner_host.py").read_text()
  assert "SlcRuntime = runtime_class(SlcRuntime)" in source


def test_distance_comes_from_the_cars_speed(monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setattr(rt.Runtime, "_observations", lambda *args: {})
  runtime = Drive("Maps", "Vision").runtime

  def frame(seconds: float, speed: float, current: bool = True) -> float:
    messages = Messages(carState=SimpleNamespace(vEgo=speed))
    messages.valid = messages.alive = {"carState": current}
    runtime._observations(messages, None, int(seconds * 1e9), None)
    return round(runtime._traveled_m, 3)

  assert frame(100.0, 20) == 0   # no frame before it to measure from
  assert frame(100.05, 20) == 1
  assert frame(100.10, 0) == 1   # stopped at a light
  assert frame(100.15, -0.2) == 1
  assert frame(100.20, float("nan")) == 1
  assert frame(100.25, 20, current=False) == 1
  assert frame(110.0, 20) == 1 + 20 * limit_sources.MAX_STEP_S   # a stall counts for half a second at most


def test_mapbox_stands_in_for_maps_at_maps_rank() -> None:
  drive = Drive("Maps", "Vision")
  assert drive.at(0, map=45, vision=65, online=40) == ("map", 45)
  assert drive.at(100, vision=65, online=40) == ("online", 40)    # at once, with no wait
  assert drive.at(1000, vision=30, online=40) == ("online", 40)   # and the camera waits, as under Maps
  assert drive.at(1100, vision=30) is None
  assert drive.at(1500, vision=30) is None                        # read while Mapbox had the limit: spent
  assert drive.at(1510, vision=35) == ("vision", 35)
  assert drive.at(1600, vision=35, online=55) == ("online", 55)
  assert drive.at(1610, map=45, vision=35, online=55) == ("map", 45)


def test_mapbox_works_before_maps_has_ever_had_a_limit() -> None:
  assert Drive("Maps", "Vision").at(0, online=40) == ("online", 40)


def test_mapbox_never_outranks_a_source_above_maps_or_works_without_maps() -> None:
  drive = Drive("Vision", "Maps")
  assert drive.at(0, vision=65, online=40) == ("vision", 65)
  car = Drive("Dashboard", "Maps")
  assert car.at(0, dashboard=50, online=40) == ("dashboard", 50)
  assert car.at(100, online=40) is None                           # the car's own gap
  assert car.at(400, online=40) == ("online", 40)
  assert Drive("Vision", "Off").at(0, online=40) is None
  assert Drive("Highest", "Maps").at(0, online=40) is None


def test_the_planner_reads_the_published_limit_twice_a_second(monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setattr(rt.Runtime, "_observations", lambda *args: dict.fromkeys(sel.Source, acc.Observation(UNKNOWN)))
  reads: list[int] = []
  monkeypatch.setattr(limit_sources.online_limits, "current", lambda: reads.append(1) or 20.0)
  messages = Messages()
  messages.valid = messages.alive = {}
  runtime = Drive("Maps", "Vision").runtime
  for frame in range(21):   # a second at 20 Hz
    seen = runtime._observations(messages, None, 10**12 + frame * 50_000_000, None)
  assert len(reads) == 3
  assert acc.observation_is_valid(seen[sel.Source.ONLINE], session_id="drive") and seen[sel.Source.ONLINE].candidate.speed_mps == 20.0
  without_maps = Drive("Vision", "Off").runtime
  assert without_maps._observations(messages, None, 10**12, None)[sel.Source.ONLINE].kind is UNKNOWN


def test_a_held_maps_preview_still_outranks_mapbox() -> None:
  """StarPilot's upcoming-limit preview compares a held Maps limit under the offered policy; Mapbox mustn't retire it."""
  observations = dict.fromkeys(sel.Source, acc.Observation(UNKNOWN))
  for source, mph in ((sel.Source.MAP, 35), (sel.Source.ONLINE, 45)):
    identity = acc.ObservationIdentity(acc.IdentityKind.PRODUCER_EPISODE, value=source.value)
    observations[source] = acc.Observation(acc.ObservationKind.VALID, acc.Candidate(source.value, identity, mph * MPH))
  assert sel.select_limit(observations, limit_sources.ONLINE_ONLY).selected_source is sel.Source.MAP
  observations[sel.Source.MAP] = acc.Observation(UNKNOWN)
  assert sel.select_limit(observations, limit_sources.ONLINE_ONLY).selected_source is sel.Source.ONLINE
