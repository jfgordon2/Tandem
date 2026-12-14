"""The lead car's tag (design/gaptag.html) and ground bars (leadmarker.html): the gap, or distance, gap and relative
speed in the power-user views, and faint bars under the other cars.

On StarPilot 7 Tandem draws in place of the lead and stop lines StarPilot's model renderer paints on the path, as
release drew in place of its marker: the car you follow stays unobstructed under its tag, or gets the ground bar with the
tag off, where StarPilot's Lead Info text then goes. The tracker keeps the reading calm and restarts a short entrance for a
new lead or a cut-in. Where each car sits on screen is worked out here as StarPilot 7.0.2 placed its chevron marker
(lead_chevrons), since StarPilot 7.0.3 dropped the marker for a line across the path.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import TYPE_CHECKING, Any

import numpy as np

from openpilot.starpilot.ui.raylib import rl

from openpilot.common.constants import CV
from openpilot.selfdrive.ui.tandem import draw, tokens as T
from openpilot.selfdrive.ui.tandem.onroad.developer import Lead
from openpilot.selfdrive.ui.tandem.i18n import t_
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached

if TYPE_CHECKING:   # StarPilot's path markers bring in messaging, which renders and tests without a full build lack
  from openpilot.starpilot.ui.path_markers import PathMarkerInput

LEAD_UNSURE = 0.45          # opacity when the model isn't sure the car ahead is there
LEAD_SETTLE = 0.25          # s for a new car's tag to come in
LEAD_JUMP = 8.0             # m: a lead this much nearer than the last one is a new car (a cut-in)


class LeadSettle:
  """How far a lead's tag has come in (0 to 1): a car that appears, or one much nearer than the last (a cut-in), starts
  again and comes in over LEAD_SETTLE."""

  def __init__(self) -> None:
    self._since: float | None = None
    self._distance: float | None = None

  def update(self, present: bool, distance: float, now: float) -> float:
    """The settle-in, 0 to 1 with an ease-out: it restarts when a lead first appears or jumps much closer.

    Args:
      present: There's a lead to draw.
      distance: Its distance in meters.
      now: The time in seconds.
    """
    if not present:
      self._since = self._distance = None
      return 0.0
    if self._since is None or (self._distance is not None and self._distance - distance > LEAD_JUMP):
      self._since = now
    self._distance = distance
    t = min(1.0, (now - self._since) / LEAD_SETTLE)
    return 1.0 - (1.0 - t) ** 3   # ease out


DISTANCE_SPEED = 1.0       # m/s: enter distance mode near a stop
GAP_SPEED = 1.5            # m/s: return to seconds above this, avoiding flicker
VALUE_TAU = 0.3           # seconds: smooth the displayed value, never the driving data


@dataclass(frozen=True)
class LeadSample:
  """One frame's lead car, as the gap tag reads it: distance and speeds in m/s, and whether the model is confident."""
  distance: float
  speed: float
  relative_speed: float = 0.0
  metric: bool = False
  confident: bool = True
  radar: bool = False


@dataclass(frozen=True)
class GapTagState:
  """What the gap tag draws this frame: its label, the lead's values, its opacity and how far it has settled in."""
  label: str
  lead: Lead
  opacity: float
  progress: float


def read_lead_sample(state: Any, threshold: float) -> LeadSample | None:
  """Use only live, valid messages from this drive, including the model that places the marker."""
  sm = state.sm
  if not state.started or not all(sm.valid.get(name, False) and sm.alive.get(name, False)
                                  and sm.recv_frame.get(name, -1) >= state.started_frame
                                  for name in ("radarState", "carState", "modelV2")):
    return None
  lead, car = sm["radarState"].leadOne, sm["carState"]
  if not lead.present:
    return None
  distance, speed, relative = float(lead.dRel), float(car.vEgo), float(lead.vRel)
  if not all(math.isfinite(value) for value in (distance, speed, relative)) or not 0 < distance <= 1000 or speed < 0:
    return None
  probability = float(lead.modelProb)
  return LeadSample(distance, speed, relative, bool(state.is_metric), math.isfinite(probability) and probability >= threshold,
                    bool(getattr(lead, "radar", False)))


def detailed_tag_on(appearance: Any) -> bool:
  """Distance, gap and relative speed in either power-user view: Developer View, or StarPilot's Lead Info."""
  return bool(appearance.show_developer_sidebar or int(appearance.lead_info_mode) != 0)


@T.standard_sizes
def lead_anchor(chevron: list[tuple[float, float]]) -> rl.Vector2 | None:
  """Estimate the roof from StarPilot's projected ground point and marker size, without a new object detector."""
  if not chevron or len(chevron) != 3:
    return None
  x, ground = chevron[1]
  size = chevron[0][1] - ground
  if not all(math.isfinite(value) for value in (x, ground, size)) or size <= 0:
    return None
  return rl.Vector2(x, ground - size * 2.5 * 0.55 - T.px(2))


class GapTracker:
  """Keep the display calm, restarting its 250 ms entrance for a new lead or the existing cut-in rule."""

  def __init__(self) -> None:
    self.reset()

  def reset(self) -> None:
    self._settle = LeadSettle()
    self._distance_mode: bool | None = None
    self._value: float | None = None
    self._last_time: float | None = None

  def update(self, sample: LeadSample | None, now: float) -> GapTagState | None:
    """Follows the lead car from frame to frame and returns what its tag shows.

    Below DISTANCE_SPEED the tag shows the distance, above GAP_SPEED the time gap, keeping its mode in between; the value
    eases toward each new reading.

    Args:
      sample: This frame's lead, or None when there isn't one (the tracker resets).
      now: The time in seconds.

    Returns:
      The tag's state, or None without a lead.
    """
    if sample is None:
      self.reset()
      return None
    progress = self._settle.update(True, sample.distance, now)
    previous_mode = self._distance_mode
    if progress == 0.0 or previous_mode is None:
      self._distance_mode = sample.speed < GAP_SPEED
    elif sample.speed < DISTANCE_SPEED:
      self._distance_mode = True
    elif sample.speed > GAP_SPEED:
      self._distance_mode = False

    distance = t_("{} m", round(sample.distance)) if sample.metric else t_("{} ft", round(sample.distance * CV.METER_TO_FOOT))
    relative = sample.relative_speed * (CV.MS_TO_KPH if sample.metric else CV.MS_TO_MPH)
    relative_text = f"{round(relative):+d} {'km/h' if sample.metric else 'mph'}".replace("-", "−")
    if sample.confident:
      target = sample.distance if self._distance_mode else sample.distance / sample.speed
      if progress == 0.0 or previous_mode != self._distance_mode or self._value is None or self._last_time is None:
        self._value = target
      else:
        dt = max(0.0, now - self._last_time)
        self._value += (target - self._value) * (1.0 - math.exp(-dt / VALUE_TAU))
      label = (t_("{} m", round(self._value)) if sample.metric else t_("{} ft", round(self._value * CV.METER_TO_FOOT))) \
              if self._distance_mode else t_("{} s", f"{self._value:.1f}")
      gap = "--" if self._distance_mode else label
    else:
      self._value = None      # returning confidence starts with the current value, never an old one
      label = distance = gap = relative_text = "--"
    self._last_time = now
    lead = Lead(distance, gap, relative_text, sample.confident and relative < -0.5, "radar" if sample.radar else "vision")
    return GapTagState(label, lead, 1.0 if sample.confident else LEAD_UNSURE, progress)


# ── Ground bars (design/leadmarker.html) ──

LEAD_INK = T.TEXT
LEAD_BRAKING_INK = T.WARNING
LEAD_OUTLINE = rl.Color(0x0B, 0x0D, 0x10, 0xB3)
LEAD_FAINT = 0.35           # a second car ahead, and cars in the next lanes


@T.standard_sizes
def lead_bar_rect(chevron: list[tuple[float, float]]) -> rl.Rectangle | None:
  """The bar under a car, from StarPilot's marker for it: the marker's tip is the car's ground point and its height
  scales with distance, so the bar keeps the marker's place and size."""
  if not chevron or len(chevron) < 3:
    return None
  (_, base_y), (x, y), _ = chevron
  sz = base_y - y
  if not all(math.isfinite(v) for v in (x, y, sz)) or sz <= 0:
    return None
  w, h = sz * 2.5, max(T.px(7), sz * 0.16)   # the marker's width, about the car's at that distance
  return rl.Rectangle(x - w / 2, y + sz * 0.08, w, h)


@T.standard_sizes
def draw_lead_bar(rect: rl.Rectangle, color: rl.Color, opacity: float = 1.0, scale: float = 1.0, outline: bool = True) -> None:
  """The bar under a car.

  Args:
    rect: Where the bar goes.
    color: Its fill.
    opacity: How opaque it is, 0 to 1.
    scale: How far it has grown from its center (the settle-in), 0 to 1.
    outline: A thin dark outline that keeps white readable on a bright road.
  """
  if opacity <= 0.01 or scale <= 0.01:
    return
  w = rect.width * scale
  bar = rl.Rectangle(rect.x + (rect.width - w) / 2, rect.y, w, rect.height)
  if outline:
    edge = T.px(2)
    out = rl.Rectangle(bar.x - edge, bar.y - edge, bar.width + edge * 2, bar.height + edge * 2)
    draw.fill(out, draw.alpha(LEAD_OUTLINE, opacity), out.height / 2)
  draw.fill(bar, draw.alpha(color, opacity), bar.height / 2)


# ── The stop line (design/stopline.html) ──

def stop_markers(state: Any) -> PathMarkerInput:
  """What StarPilot's renderer reads to decide its stop line: on wherever openpilot controls speed (Tandem shows it
  regardless of StarPilot's lead marker setting, as it does the lead bars), and committed while conditional mode has
  accepted a stop, as StarPilot's own screen passes it (path_markers.path_markers)."""
  from openpilot.starpilot.ui.onroad_conditional import stop_active
  from openpilot.starpilot.ui.path_markers import PathMarkerInput
  return PathMarkerInput(indicator=True, lateral_active=bool(state.lateral_active),
                         stop_committed=bool(stop_active(state) or state.force_stop))


def draw_stop_line(box: rl.Rectangle, braking: bool, opacity: float) -> None:
  """The stop line across the lane, drawn like the lead bar with rounded ends just inside the lane lines.

  Args:
    box: The bounds of StarPilot's strip for the stop, lane line to lane line.
    braking: The car is braking (status.braking): amber, as the lead bar.
    opacity: StarPilot's fade for it, 0 to 1.
  """
  inset = min(box.height, box.width / 4)
  draw_lead_bar(rl.Rectangle(box.x + inset, box.y, box.width - inset * 2, box.height), LEAD_BRAKING_INK if braking else LEAD_INK,
                opacity)


# ── Where each car sits on screen (StarPilot 7.0.2's ModelRenderer._update_leads) ──

Chevron = list[tuple[float, float]]


def project(renderer: Any, x: float, y: float, z: float) -> tuple[float, float] | None:
  """A point in car space on the renderer's screen, or None off the screen's margin (its old _map_to_screen).

  Args:
    renderer: StarPilot's model renderer, after it has drawn the path this frame.
    x: Meters ahead.
    y: Meters to the left.
    z: Meters up.
  """
  pt = renderer._car_space_transform @ np.array([x, y, z])
  if abs(pt[2]) < 1e-6:
    return None
  sx, sy = float(pt[0] / pt[2]), float(pt[1] / pt[2])
  clip = renderer._clip_region
  if clip is None or not (clip.x <= sx <= clip.x + clip.width and clip.y <= sy <= clip.y + clip.height):
    return None
  return sx, sy


def chevron(d_rel: float, point: tuple[float, float], rect: rl.Rectangle) -> Chevron:
  """StarPilot's old marker for a car at a screen point: its ground point on top, sized by distance (_update_lead_vehicle).

  Args:
    d_rel: Meters to the car.
    point: Its screen point.
    rect: The renderer's rect, which keeps the marker on screen.
  """
  sz = float(np.clip((25 * 30) / (d_rel / 3 + 30), 15.0, 30.0)) * 2.35
  x = float(np.clip(point[0], 0.0, rect.width - sz / 2))
  y = min(point[1], rect.height - sz * 0.6)
  return [(x + sz * 1.25, y + sz), (x, y), (x - sz * 1.25, y + sz)]


def place(renderer: Any, d_rel: float, y_rel: float) -> Chevron | None:
  """The marker for a car d_rel meters ahead and y_rel to the side, standing on the path's height there."""
  points = renderer._path.raw_points
  if len(points) == 0 or not (math.isfinite(d_rel) and math.isfinite(y_rel)) or d_rel <= 0:
    return None
  idx = renderer._get_path_length_idx(points[:, 0], d_rel)
  z = points[idx, 2] if idx < len(points) else 0.0
  point = project(renderer, d_rel, -y_rel, z + renderer._path_offset_z)
  return chevron(d_rel, point, renderer._rect) if point else None


def lead_chevrons(renderer: Any, radar_state: Any) -> list[Chevron | None]:
  """Markers for radarState's lead and the one past it, None for a car that isn't there or isn't on screen."""
  return [place(renderer, float(lead.dRel), float(lead.yRel)) if lead.present else None
          for lead in (radar_state.leadOne, radar_state.leadTwo)]


def adjacent_chevron(renderer: Any, lead: Any) -> Chevron | None:
  """The marker for a car in the next lane (starpilotRadarState.leadLeft/Right); None without a usable path or point."""
  if not getattr(lead, "status", False):
    return None
  return place(renderer, float(lead.dRel), float(lead.yRel))


def draw_lead_info(chevron: Chevron, text: str, rect: rl.Rectangle) -> None:
  """StarPilot 7.0.2's Lead Info text, where it drew it: centered just above the marker's glow, kept on screen.

  Args:
    chevron: The lead's marker.
    text: StarPilot's Lead Info for it (format_lead_info).
    rect: The renderer's rect.
  """
  font = gui_app.font(FontWeight.SEMI_BOLD)
  size = measure_text_cached(font, text, 48)
  (_, base_y), (tip_x, y), _ = chevron
  tip_y = y - (base_y - y) / 10
  x = min(max(tip_x - size.x / 2, rect.x), rect.x + rect.width - size.x)
  y = max(tip_y - size.y - 12, rect.y)
  for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
    rl.draw_text_ex(font, text, rl.Vector2(x + dx, y + dy), 48, 0, rl.BLACK)
  rl.draw_text_ex(font, text, rl.Vector2(x, y), 48, 0, rl.WHITE)
