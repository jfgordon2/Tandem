"""Stopping ahead when openpilot isn't controlling the speed, the way StarPilot 6 showed it.

StarPilot 6 ran its stop light detector every frame, on every car and in every mode, and the chip read it.
StarPilot 7 only runs the same reading inside conditional mode's planner host, which plannerd builds only for cars
openpilot can control the speed of, and only while Smart Slowdowns is Automatic or Chill. So with cruise off on a car
with its own cruise, or with Smart Slowdowns off, nothing reports a stop. StopWatch runs StarPilot 7's own detector
(conditional_mode/stop.py) here in the UI from the same messages, for the chip alone: it never reaches the planner.
"""
from __future__ import annotations

import math
from typing import Any

from openpilot.starpilot.conditional_mode.preferences import CEMOptions
from openpilot.starpilot.conditional_mode.projection import FROZEN_CURVE_ACCEL_MPS2, _horizon
from openpilot.starpilot.conditional_mode.stop import StopFrame, StopLead, StopLightDetector
from openpilot.starpilot.lead_tracking import _should_track

MODEL_STOP_S = CEMOptions().model_stop_s   # StarPilot's default "stop within" time, as Automatic uses it


def _number(value: Any) -> float | None:
  if isinstance(value, bool) or not isinstance(value, (int, float)):
    return None
  number = float(value)
  return number if math.isfinite(number) else None


def _lead(radar: Any, horizon: float | None, speed: float) -> StopLead:
  """radarState's leadOne as the detector reads it. Whether openpilot would follow it uses StarPilot's own tracking
  rule (lead_tracking._should_track) frame by frame, without its filter, since the chip only needs the scene."""
  lead = radar.leadOne
  if not bool(lead.present):
    return StopLead(False)
  distance, lead_speed = float(lead.dRel), float(lead.vLead)
  tracked = horizon is not None and _should_track(True, distance, horizon, speed, lead_speed, bool(lead.radar))
  return StopLead(True, distance, lead_speed, bool(lead.radar), float(lead.modelProb), tracked)


class StopWatch:
  """StarPilot 7's stop light detector, stepped once per model frame. Between model frames it keeps its last answer."""

  def __init__(self) -> None:
    self.detector = StopLightDetector()
    self.last_model_ns = 0
    self.stopping = False

  def reset(self) -> None:
    self.detector.reset()
    self.last_model_ns = 0
    self.stopping = False

  def update(self, model: Any, car: Any, radar: Any, controls: Any, fingerprint: str, *, model_ns: int, car_ns: int,
             radar_ns: int, now_ns: int, dashboard_sign: bool) -> bool:
    """Whether the model sees a stop ahead (or the car has stopped for one).

    Args:
      model, car, radar: the current modelV2, carState and radarState; any of them None means not known now.
      controls: the current controlsState, for how hard the road bends; None reads as a straight road.
      fingerprint: carParams.carFingerprint.
      model_ns, car_ns, radar_ns: each message's logMonoTime.
      now_ns: the UI's monotonic clock.
      dashboard_sign: the car's own dashboard shows a stop sign.
    """
    if model is None or car is None or radar is None or not car.canValid or car.canTimeout:
      self.reset()
      return False
    if model_ns == self.last_model_ns:
      return self.stopping
    self.last_model_ns = model_ns
    speed = max(float(car.vEgo), 0.0)
    horizon = _horizon(model)
    curvature = _number(getattr(controls, "curvature", None)) if controls is not None else None
    in_curve = curvature is not None and abs(speed * speed * curvature) >= FROZEN_CURVE_ACCEL_MPS2
    should_stop = getattr(getattr(model, "action", None), "shouldStop", None)
    frame = StopFrame(
      observed_mono_s=min(model_ns, car_ns, radar_ns) / 1e9,
      now_mono_s=now_ns / 1e9,
      speed_mps=speed,
      model_horizon_m=horizon,
      model_stop_time_s=MODEL_STOP_S,
      traffic_mode=False,
      stop_sign_confirmed=False,
      forcing_stop=False,
      lead=_lead(radar, horizon, speed),
      standstill=bool(car.standstill),
      left_blinker=bool(car.leftBlinker),
      right_blinker=bool(car.rightBlinker),
      steering_angle_deg=float(car.steeringAngleDeg),
      driving_in_curve=in_curve,
      car_fingerprint=fingerprint or "unknown",
      dashboard_stop_sign=dashboard_sign,
      pedal_override=bool(car.gasPressed),
      model_tick_mono_s=model_ns / 1e9,
      model_should_stop=should_stop if type(should_stop) is bool else None,
    )
    self.stopping = self.detector.step(frame).light_detected is True
    return self.stopping
