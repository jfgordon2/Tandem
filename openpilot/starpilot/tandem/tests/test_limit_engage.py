"""Engaging after a limit changed while the car only steered: StarPilot's own planner runtime and card, with Tandem's hooks.

December 19, 2026: engaged at 72 mph with Maps and the camera both reading 65, SET started at 38, from the road before.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from openpilot.selfdrive.car import cruise
from openpilot.starpilot.speed_limits import acceptance as acc, runtime as rt, selection as sel
from openpilot.starpilot.speed_limits.runtime_settings import parse
from openpilot.starpilot.speed_limits.speed_domain import OffsetBand, OffsetSchedule
from openpilot.starpilot.speed_limits.tests import test_engagement as engagement
from openpilot.starpilot.tandem import limit_sources

MPH = 0.44704
FRAME = 50_000_000


@pytest.fixture(autouse=True)
def tandem_screens(monkeypatch: pytest.MonkeyPatch) -> None:
  for name in ("STARPILOT_UI", *limit_sources.SCREENS):
    monkeypatch.delenv(name, raising=False)


class Trip:
  """Accepts 35 while engaged, then steers only, with whatever each source reads; engage() returns the new SET in mph."""

  def __init__(self, monkeypatch: pytest.MonkeyPatch, confirmation: int = 0, order: tuple[str, str] = ("Maps", "Vision")) -> None:
    self.readings: dict[str, float] = {"map": 35}
    monkeypatch.setattr(rt.Runtime, "_observations", lambda *args: self.observe())
    monkeypatch.setattr(limit_sources.online_limits, "current", lambda: self.readings["online"] * MPH if "online" in self.readings else None)
    _, self.sm, self.cp = engagement.drive()
    settings = replace(parse({"SpeedLimitController": True, "SLCPriority1": order[0], "SLCPriority2": order[1], "SLCConfirmation": confirmation}),
                       offsets=OffsetSchedule((OffsetBand(0.0, None, 3 * MPH),)))
    self.runtime: Any = limit_sources.runtime_class(rt.Runtime)(settings, is_metric=False)
    self.now = engagement.START
    self.control(True)
    self.sm["carState"].vCruise = self.sm["carState"].vCruiseCluster = cruise.slc_target_kph(38 * MPH, False)
    self.frames(3)
    if confirmation:
      self.runtime.state = replace(self.runtime.state, acceptance=replace(self.runtime.state.acceptance, pending=None, accepted=acc.AcceptedLimit(
        acc.Candidate("map", acc.ObservationIdentity(acc.IdentityKind.GEOGRAPHIC, value="map"), 35 * MPH), self.runtime.session_id, self.now)))
    self.control(False)
    self.frames(2)
    assert self.accepted == 35

  def observe(self) -> dict[sel.Source, acc.Observation]:
    observations = dict.fromkeys(sel.Source, acc.Observation(acc.ObservationKind.UNKNOWN))
    for name, mph in self.readings.items():
      if name != "online":   # that one comes through online_limits
        identity = acc.ObservationIdentity(acc.IdentityKind.GEOGRAPHIC, value=name)
        observations[sel.Source(name)] = acc.Observation(acc.ObservationKind.VALID, acc.Candidate(name, identity, mph * MPH))
    return observations

  def control(self, on: bool) -> None:
    self.sm["carControl"].enabled = self.sm["carControl"].longActive = on
    self.sm["carControl"].latActive = True
    self.sm["controlsState"].longControlState = "pid" if on else "off"

  def frames(self, count: int, **readings: float) -> None:
    if readings:
      self.readings = readings
    for _ in range(count):
      self.now += FRAME
      self.sm.advance(self.now)
      self.state = self.runtime.step(self.sm, self.cp, now_ns=self.now).message.slcState
      self.sm.data["slcState"] = self.state
      for flags in (self.sm.valid, self.sm.alive, self.sm.updated):
        flags["slcState"] = True
      self.sm.logMonoTime["slcState"] = self.now

  def gap(self, count: int = 1) -> None:
    self.readings = {}
    self.frames(count)

  @property
  def accepted(self) -> int:
    return round(self.state.acceptedSpeedLimit / MPH)

  def engage(self) -> int:
    car = engagement.owner(self.sm, self.cp)
    engagement.engage(car, now=self.now + 10_000_000)
    self.control(True)
    self.now += 10_000_000
    self.frames(2)
    return round(car.v_cruise_helper.v_cruise_kph / 1.609344)


@pytest.mark.parametrize("readings", [{"map": 65}, {"vision": 65}, {"online": 65}, {"map": 65, "vision": 65}])
def test_engaging_starts_at_the_waiting_limit_from_any_source(monkeypatch: pytest.MonkeyPatch, readings: dict[str, float]) -> None:
  trip = Trip(monkeypatch)
  trip.gap()
  trip.runtime._traveled_m = 1000.0   # past Maps' own wait, so the camera can offer
  trip.frames(12, **readings)   # the planner reads Mapbox's limit twice a second
  assert trip.accepted == 35 and trip.state.hasPending
  assert trip.engage() == 68
  assert trip.accepted == 65 and trip.state.effectiveCap >= 67 * MPH   # and the planner doesn't hold the car to the old one


@pytest.mark.parametrize("before", [{"map": 65}, {"online": 65}])
def test_engaging_in_a_gap_uses_the_limit_that_was_waiting(monkeypatch: pytest.MonkeyPatch, before: dict[str, float]) -> None:
  trip = Trip(monkeypatch)
  trip.frames(12, **before)
  trip.gap(20)
  assert trip.engage() == 68
  assert trip.accepted == 65 and trip.state.effectiveCap >= 67 * MPH
  trip.gap(2)
  assert trip.state.source == "none"   # applied: from here a gap is a gap


def test_a_lower_waiting_limit_counts_too(monkeypatch: pytest.MonkeyPatch) -> None:
  trip = Trip(monkeypatch)
  trip.frames(3, map=25)
  trip.gap(5)
  assert trip.engage() == 28 and trip.accepted == 25


def test_a_new_reading_replaces_the_waiting_one(monkeypatch: pytest.MonkeyPatch) -> None:
  trip = Trip(monkeypatch)
  trip.frames(3, map=65)
  trip.gap(5)
  trip.frames(2, map=55)
  assert trip.engage() == 58 and trip.accepted == 55


@pytest.mark.parametrize("gap", [False, True])
def test_a_limit_that_needs_confirming_still_asks(monkeypatch: pytest.MonkeyPatch, gap: bool) -> None:
  trip = Trip(monkeypatch, confirmation=1)
  trip.frames(3, map=65)
  if gap:
    trip.gap(3)
    assert trip.state.source == "none"
  assert trip.engage() == 38 and trip.accepted == 35


def test_starpilots_own_screens_keep_its_rule(monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setenv("STARPILOT_UI", "upstream")
  trip = Trip(monkeypatch)
  trip.frames(3, vision=65)
  assert trip.engage() == 38
