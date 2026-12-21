"""Stopping ahead when openpilot isn't controlling the speed, the way StarPilot 6 showed it.

StarPilot 6 ran its stop light detector every frame, on every car and in every mode, and the chip read it.
StarPilot 7 only runs the same reading inside conditional mode's planner host, which plannerd builds only for cars
openpilot can control the speed of, and only while Smart Slowdowns is Automatic or Chill. So with cruise off on a car
with its own cruise, or with Smart Slowdowns off, nothing reports a stop. StopWatch runs StarPilot 7's own detector
(conditional_mode/stop.py) here in the UI from the same messages, for the chip alone: it never reaches the planner.

The same pass follows the car ahead for the Slowing for traffic chip, and works out Light is green and Car ahead moved
for their chips with StarPilot 7's own rule (audio/departure_alert.py), which StarPilot 7 only runs with its chimes on.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from openpilot.common.realtime import DT_MDL
from openpilot.starpilot.audio.departure_alert import DepartureEpisode
from openpilot.starpilot.conditional_mode.preferences import CEMOptions
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.starpilot.conditional_mode.projection import FROZEN_CURVE_ACCEL_MPS2, _bend_excess, _horizon
from openpilot.starpilot.conditional_mode.stop import FROZEN_RAW_STOP_DISTANCE_M, StopFrame, StopLead, StopLightDetector
from openpilot.starpilot.lead_tracking import (CONTINUITY_THRESHOLD, FILTER_THRESHOLD, FILTER_TIME_S, RADARLESS_HOLD_S,
                                               _radarless_follow_window, _should_hold_vision, _should_track)

MODEL_STOP_S = CEMOptions().model_stop_s   # StarPilot's default "stop within" time, as Automatic uses it
RADAR_TO_CAMERA_M = 1.52                   # radard's offset from the model's frame to the radar's
VISION_LEAD_PROB = 0.5                     # radard's bar for a vision lead
MAX_REACH_M = 500.0                        # the detector's own bound on a plan's length
FOLLOW_S = 1.45                            # StarPilot's floor on the following time its radarless window uses
LEAD_GAP_S = 0.5                           # model frames further apart than this start the lead filter over
GREEN_LIGHT, LEAD_MOVED = 1, 2             # DepartureEpisode's notices
DEPARTURE_EVENTS = {GREEN_LIGHT: "greenLight", LEAD_MOVED: "leadDeparting"}   # ...as the events their chips read
NON_DRIVING_GEARS = frozenset({"neutral", "park", "reverse", "unknown"})
STOPPED_VISION_PROB, STOPPED_VISION_M, STOPPED_VISION_SIDE_M = 0.85, 25.0, 1.6   # departure_alert's camera-only lead


def _number(value: Any) -> float | None:
  if isinstance(value, bool) or not isinstance(value, (int, float)):
    return None
  number = float(value)
  return number if math.isfinite(number) else None


def _reach(model: Any) -> float | None:
  """How far ahead the model's plan reaches: its furthest point, plus the extra length of any bend, the way StarPilot 6
  read the plan's end (position.x[-1]). StarPilot 7's reading (projection._horizon) gives up on a plan whose points
  ever step back, and once the model plans a stop inside its 10 seconds, the flat end of the plan wobbles by a
  centimetre or so; until the stop was already caught, that drops every frame of it. The furthest point never reads
  shorter than where the plan stops, so a wobble can't make a stop look nearer than the model put it."""
  try:
    xs = tuple(model.position.x)
  except (AttributeError, TypeError, ValueError):
    return None
  if len(xs) != ModelConstants.IDX_N:
    return None
  values = tuple(_number(value) for value in xs)
  if any(value is None or not -MAX_REACH_M <= value <= MAX_REACH_M for value in values):
    return None
  forward, furthest = [], 0.0
  for value in values:
    assert value is not None
    furthest = max(furthest, value)
    forward.append(furthest)
  return min(furthest + _bend_excess(model, tuple(forward)), MAX_REACH_M)


def _lead(radar: Any, horizon: float | None, speed: float) -> StopLead:
  """radarState's leadOne as the detector reads it. Whether openpilot would follow it uses StarPilot's own tracking
  rule (lead_tracking._should_track) frame by frame, without its filter, since the chip only needs the scene."""
  lead = radar.leadOne
  if not bool(lead.present):
    return StopLead(False)
  distance, lead_speed = float(lead.dRel), float(lead.vLead)
  tracked = horizon is not None and _should_track(True, distance, horizon, speed, lead_speed, bool(lead.radar))
  return StopLead(True, distance, lead_speed, bool(lead.radar), float(lead.modelProb), tracked)


def _vision_lead(model: Any, horizon: float | None, speed: float) -> StopLead | None:
  """The model's own lead (modelV2.leadsV3[0]) as radard turns it into a vision lead, for when radarState isn't valid.
  StarPilot 6 read radarState's lead whatever its valid flag; StarPilot 7's UI drops a message marked invalid, which
  some cars' radarState always is. None when the model gives no lead reading."""
  try:
    leads = model.leadsV3
    if len(leads) < 1:
      return None
    lead = leads[0]
    prob = _number(lead.prob)
    if prob is None:
      return None
    if prob <= VISION_LEAD_PROB:
      return StopLead(False)
    distance, lead_speed = _number(lead.x[0]), _number(lead.v[0])
    velocity = model.velocity.x
    model_speed = _number(velocity[0]) if len(velocity) else speed
  except (AttributeError, IndexError, TypeError):
    return None
  if distance is None or lead_speed is None or model_speed is None:
    return None
  distance = max(distance - RADAR_TO_CAMERA_M, 0.0)
  lead_speed = speed + lead_speed - model_speed
  tracked = horizon is not None and _should_track(True, distance, horizon, speed, lead_speed, False)
  return StopLead(True, distance, lead_speed, False, prob, tracked)


def _path_y(model: Any, distance: float) -> float:
  """How far the model's path is to the side at a distance ahead, for the vision lead hold; 0 when it can't be read."""
  try:
    xs, ys = tuple(model.position.x), tuple(model.position.y)
  except (AttributeError, TypeError, ValueError):
    return 0.0
  values = tuple(_number(value) for value in (*xs, *ys))
  if len(xs) != ModelConstants.IDX_N or len(ys) != len(xs) or any(value is None for value in values):
    return 0.0
  return float(np.interp(distance, np.maximum.accumulate(np.array(xs, dtype=float)), np.array(ys, dtype=float)))


def _lead_motion(radar: Any, model: Any) -> tuple[float, float]:
  """(how hard the lead brakes, its offset to the side), from radarState's lead or else the model's own."""
  try:
    if radar is not None:
      lead = radar.leadOne
      brake, side = _number(lead.aLeadK), _number(lead.yRel)
    else:
      lead = model.leadsV3[0]
      brake, side = _number(lead.a[0]), _number(-lead.y[0])
  except (AttributeError, IndexError, TypeError):
    return 0.0, 0.0
  return brake or 0.0, side or 0.0


class LeadWatch:
  """Whether the car ahead is one openpilot would be following, as StarPilot reads it (lead_tracking.LeadDetector, and
  StarPilot 6's planner before it): its tracking rule, the vision hold and the radarless follow window, through the same
  half-second filter, updated only while moving and held through a stop. LeadDetector itself drops a plan whose points
  ever step back (the wobble _reach reads past) and starts over after any 0.1 s gap, which a skipped UI frame makes."""

  def __init__(self) -> None:
    self.reset()

  def reset(self) -> None:
    self.filter_value = 0.0
    self.tracked = False
    self.hold_until_s = 0.0
    self.last_s: float | None = None

  def step(self, lead: StopLead, brake: float, side: float, horizon: float | None, path_y: float, speed: float,
           standstill: bool, now_s: float) -> bool:
    if self.last_s is not None and now_s - self.last_s > LEAD_GAP_S:
      self.reset()
    self.last_s = now_s
    if standstill or horizon is None:
      return self.tracked
    present = bool(lead.present)
    distance, lead_speed = lead.distance_m or 0.0, lead.speed_mps or 0.0
    radar, prob = bool(lead.radar), lead.model_probability or 0.0
    candidate = _should_track(present, distance, horizon, speed, lead_speed, radar)
    continuity = self.tracked or self.filter_value >= CONTINUITY_THRESHOLD
    if not candidate and continuity:
      candidate = _should_hold_vision(present, distance, horizon, speed, prob, side, path_y, radar)
    window = present and _radarless_follow_window(speed, distance, lead_speed, FOLLOW_S, radar, max(0.0, -brake), prob)
    if window and (candidate or continuity):
      self.hold_until_s = now_s + RADARLESS_HOLD_S
    elif radar or not present:
      self.hold_until_s = 0.0
    if not candidate and window and now_s < self.hold_until_s:
      candidate = True
    alpha = DT_MDL / (FILTER_TIME_S + DT_MDL)
    self.filter_value = (1.0 - alpha) * self.filter_value + alpha * float(candidate)
    self.tracked = self.filter_value >= FILTER_THRESHOLD
    return self.tracked


class StopWatch:
  """StarPilot 7's stop light detector, stepped once per model frame. Between model frames it keeps its last answer.

  Attributes:
    stopping: The model sees a stop ahead, or the car has stopped for one (update's answer).
    tracking: The car ahead is one openpilot would be following (LeadWatch).
    departure: GREEN_LIGHT or LEAD_MOVED for three seconds once, while stopped, the light turns green or the car ahead
      moves off; 0 otherwise.
  """

  def __init__(self) -> None:
    self.detector = StopLightDetector()
    self.leads = LeadWatch()
    self.episode = DepartureEpisode()
    self.last_model_ns = 0
    self.stopping = False
    self.tracking = False
    self.departure = 0
    self._scene: dict[str, Any] = {}

  def reset(self) -> None:
    self.detector.reset()
    self.leads.reset()
    self.episode.reset()
    self.last_model_ns = 0
    self.stopping = False
    self.tracking = False
    self.departure = 0
    self._scene = {}

  @property
  def departure_event(self) -> str:
    """The event the departure's chip reads (status.chips_for), or "" with none."""
    return DEPARTURE_EVENTS.get(self.departure, "")

  def update(self, model: Any, car: Any, radar: Any, controls: Any, fingerprint: str, *, model_ns: int, car_ns: int,
             radar_ns: int, now_ns: int, dashboard_sign: bool, drive: int = 0, radar_unavailable: bool = False) -> bool:
    """Whether the model sees a stop ahead (or the car has stopped for one).

    Args:
      model, car: the current modelV2 and carState; either None means not known now.
      radar: the current radarState, or None when it isn't valid: the model's own lead then stands in (_vision_lead).
      controls: the current controlsState, for how hard the road bends; None reads as a straight road.
      fingerprint: carParams.carFingerprint.
      model_ns, car_ns, radar_ns: each message's logMonoTime.
      now_ns: the UI's monotonic clock.
      dashboard_sign: the car's own dashboard shows a stop sign.
      drive: which drive this is (the UI's started frame), so a notice never carries into the next one.
      radar_unavailable: carParams.radarUnavailable: the car's leads come from the camera alone.
    """
    if model is None or car is None or not car.canValid or car.canTimeout:
      self.reset()
      return False
    # StarPilot 6's gears (NON_DRIVING_GEARS): StarPilot 7's notices count drive alone, which leaves out L.
    stationary = bool(car.standstill and not car.gasPressed and str(getattr(car, "gearShifter", "unknown")) not in NON_DRIVING_GEARS)
    if model_ns == self.last_model_ns:
      if self._scene:
        self.departure = self.episode.step(drive=drive, model_ns=model_ns, now_ns=now_ns, stationary=stationary, **self._scene)[0]
      return self.stopping
    self.last_model_ns = model_ns
    speed = max(float(car.vEgo), 0.0)
    horizon = _horizon(model)
    if horizon is None:
      horizon = _reach(model)
    curvature = _number(getattr(controls, "curvature", None)) if controls is not None else None
    in_curve = curvature is not None and abs(speed * speed * curvature) >= FROZEN_CURVE_ACCEL_MPS2
    lead = _lead(radar, horizon, speed) if radar is not None else _vision_lead(model, horizon, speed)
    if lead is None:
      self.reset()
      return False
    brake, side = _lead_motion(radar, model)
    path_y = _path_y(model, lead.distance_m) if lead.present and lead.distance_m is not None else 0.0
    self.tracking = self.leads.step(lead, brake, side, horizon, path_y, speed, bool(car.standstill), model_ns / 1e9)
    should_stop = getattr(getattr(model, "action", None), "shouldStop", None)
    frame = StopFrame(
      observed_mono_s=min(model_ns, car_ns, radar_ns if radar is not None else model_ns) / 1e9,
      now_mono_s=now_ns / 1e9,
      speed_mps=speed,
      model_horizon_m=horizon,
      model_stop_time_s=MODEL_STOP_S,
      traffic_mode=False,
      stop_sign_confirmed=False,
      forcing_stop=False,
      lead=lead,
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
    light = self.detector.step(frame).light_detected
    self.stopping = light is True
    lead_id = (bool(lead.radar), int(getattr(radar.leadOne, "radarTrackId", -1)) if radar is not None else -1)
    measured = lead.distance_m is not None and lead.speed_mps is not None
    # As departure_alert.DepartureNotifications reads a stopped car ahead on a car without radar: the camera's lead
    # counts while stopped even if it wasn't followed on the way in, so the car ahead moving off isn't read as the light.
    vision_lead = bool(stationary and radar_unavailable and lead.present and not lead.radar and
                       (lead.model_probability or 0.0) >= STOPPED_VISION_PROB and lead.distance_m is not None and
                       0.0 < lead.distance_m < STOPPED_VISION_M and abs(side) <= STOPPED_VISION_SIDE_M)
    self._scene = {
      "valid": (horizon is not None or self.tracking or vision_lead) and (measured or not (self.tracking or vision_lead)),
      "light": light is True,
      "model_stopped": bool(horizon is not None and horizon < FROZEN_RAW_STOP_DISTANCE_M or should_stop is True),
      "tracked": self.tracking or vision_lead, "distance": lead.distance_m, "lead_speed": lead.speed_mps,
      "lead_id": lead_id, "vision_lead": vision_lead,
      "enabled": (True, True), "sign": dashboard_sign,   # both notices, whether or not their chimes are on
    }
    self.departure = self.episode.step(drive=drive, model_ns=model_ns, now_ns=now_ns, stationary=stationary, **self._scene)[0]
    return self.stopping
