"""Stopping ahead from the model's stop prediction on any car and in any mode (stop_watch.py), the way StarPilot 6 read it.
StarPilot 7 only runs this detector for cars openpilot can control the speed of, in Automatic or Chill."""
from __future__ import annotations

from types import SimpleNamespace

from openpilot.selfdrive.ui.tandem.onroad.stop_watch import StopWatch

FRAME_NS = 50_000_000
START_NS = 10_000_000_000


def _model(reach_m: float, should_stop: bool = False, lead_m: float | None = None) -> SimpleNamespace:
  """A model plan that runs straight ahead and ends reach_m away, with its own lead (a stopped car lead_m away)."""
  xs = [reach_m * i / 32 for i in range(33)]
  lead = SimpleNamespace(prob=0.9 if lead_m is not None else 0.1, x=[lead_m or 0.0], v=[0.0])
  return SimpleNamespace(position=SimpleNamespace(x=xs, y=[0.0] * 33), action=SimpleNamespace(shouldStop=should_stop),
                         leadsV3=[lead, lead], velocity=SimpleNamespace(x=[13.4]))


def _car(speed: float, *, standstill: bool = False, gas: bool = False) -> SimpleNamespace:
  return SimpleNamespace(canValid=True, canTimeout=False, vEgo=speed, standstill=standstill, leftBlinker=False,
                         rightBlinker=False, steeringAngleDeg=0.0, gasPressed=gas)


def _radar(distance: float | None = None, lead_speed: float = 0.0) -> SimpleNamespace:
  if distance is None:
    return SimpleNamespace(leadOne=SimpleNamespace(present=False))
  return SimpleNamespace(leadOne=SimpleNamespace(present=True, dRel=distance, vLead=lead_speed, radar=True, modelProb=1.0))


def _drive(watch: StopWatch, frames: int, model: SimpleNamespace, car: SimpleNamespace, radar: SimpleNamespace | None,
           start: int = 0) -> bool:
  seen = False
  for i in range(start, start + frames):
    now = START_NS + i * FRAME_NS
    seen = watch.update(model, car, radar, SimpleNamespace(curvature=0.0), "TOYOTA_RAV4", model_ns=now - 10_000_000,
                        car_ns=now - 10_000_000, radar_ns=now - 10_000_000, now_ns=now, dashboard_sign=False)
  return seen


def test_a_stop_ahead_shows_with_no_car_in_front() -> None:
  watch = StopWatch()
  assert _drive(watch, 40, _model(30.0), _car(13.4), _radar())   # 30 mph, the plan ends 30 m out


def test_an_open_road_shows_nothing() -> None:
  assert not _drive(StopWatch(), 40, _model(200.0), _car(13.4), _radar())


def test_a_car_stopped_ahead_is_traffic_not_a_stop() -> None:
  assert not _drive(StopWatch(), 40, _model(30.0), _car(13.4), _radar(25.0))


def test_it_keeps_showing_once_stopped_and_clears_on_the_gas() -> None:
  watch = StopWatch()
  assert _drive(watch, 40, _model(30.0), _car(13.4), _radar())
  assert _drive(watch, 20, _model(1.0, should_stop=True), _car(0.0, standstill=True), _radar(), start=40)   # "Stopped"
  assert not _drive(watch, 2, _model(60.0), _car(1.0, gas=True), _radar(), start=60)


def test_missing_messages_read_as_no_stop() -> None:
  watch = StopWatch()
  assert _drive(watch, 40, _model(30.0), _car(13.4), _radar())
  assert not watch.update(None, _car(13.4), _radar(), None, "TOYOTA_RAV4", model_ns=1, car_ns=1, radar_ns=1, now_ns=2,
                          dashboard_sign=False)


def test_without_radar_the_model_lead_stands_in() -> None:
  # Some cars' radarState is never valid, and the screen drops it: the model's own lead reading takes its place.
  assert _drive(StopWatch(), 40, _model(30.0), _car(13.4), None)
  assert not _drive(StopWatch(), 40, _model(30.0, lead_m=25.0), _car(13.4), None)   # a stopped car ahead is traffic


def test_without_radar_or_a_model_lead_nothing_shows() -> None:
  model = _model(30.0)
  model.leadsV3 = []
  assert not _drive(StopWatch(), 40, model, _car(13.4), None)


def _stop_plan(stop_m: float, wobble_m: float) -> SimpleNamespace:
  """A plan that reaches a stop stop_m ahead halfway through its points, then sits there with its end wobbling back and
  forth by wobble_m, as the model's plan does once it stops inside its 10 seconds."""
  model = _model(stop_m)
  model.position.x = [stop_m * min(i, 16) / 16 + (wobble_m * (-1) ** i if i > 16 else 0.0) for i in range(33)]
  return model


def test_a_wobbling_plan_end_still_reads_as_a_stop() -> None:
  # StarPilot 7's plan reading drops a plan whose points step back at all; the chip reads its furthest point instead.
  assert _drive(StopWatch(), 40, _stop_plan(30.0, 0.01), _car(13.4), _radar())
  assert not _drive(StopWatch(), 40, _stop_plan(150.0, 0.01), _car(13.4), _radar())   # a far stop is no stop yet


def test_a_wobble_never_makes_a_stop_look_nearer() -> None:
  # The furthest point, not the last: a plan that steps back from 200 m reads as reaching 200 m.
  model = _model(200.0)
  model.position.x[-1] = 20.0
  assert not _drive(StopWatch(), 40, model, _car(13.4), _radar())


def test_a_plan_that_isnt_whole_reads_as_unknown() -> None:
  model = _stop_plan(30.0, 0.01)
  model.position.x = model.position.x[:20]
  assert not _drive(StopWatch(), 40, model, _car(13.4), _radar())
