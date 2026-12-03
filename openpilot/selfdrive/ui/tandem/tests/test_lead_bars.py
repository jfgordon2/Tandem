"""The lead cars' ground bars on StarPilot 7 (onroad/lead.py, design/leadmarker.html and gaptag.html), drawn by Tandem in
place of StarPilot's red marker."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from openpilot.selfdrive.ui.tandem import draw
from openpilot.selfdrive.ui.tandem.onroad import lead as L
from openpilot.starpilot.ui.raylib import rl

ROOT = Path(__file__).resolve().parents[5]


def chevron(x: float, y: float, sz: float) -> list[tuple[float, float]]:
  """StarPilot's marker for a car whose ground point is (x, y), sz tall."""
  return [(x + sz * 1.25, y + sz), (x, y), (x - sz * 1.25, y + sz)]


def test_the_bar_takes_the_markers_place_and_size() -> None:
  rect = L.lead_bar_rect(chevron(500, 400, 40))
  assert rect is not None and rect.x + rect.width / 2 == 500 and rect.width == 100 and rect.y > 400
  far = L.lead_bar_rect(chevron(500, 300, 10))
  assert far is not None and far.width < rect.width
  assert L.lead_bar_rect([]) is None and L.lead_bar_rect(chevron(500, 400, 0)) is None
  assert L.lead_bar_rect(chevron(float("nan"), 400, 40)) is None


@pytest.fixture
def fills(monkeypatch: pytest.MonkeyPatch) -> list[tuple[rl.Rectangle, rl.Color]]:
  drawn: list[tuple[rl.Rectangle, rl.Color]] = []
  monkeypatch.setattr(draw, "fill", lambda rect, color, *_: drawn.append((rect, color)))
  return drawn


def test_white_with_a_dark_outline_amber_when_braking_and_faint_for_other_cars(fills: list) -> None:
  rect = rl.Rectangle(0, 0, 100, 8)
  L.draw_lead_bar(rect, L.LEAD_INK)
  assert len(fills) == 2 and fills[0][0].width > rect.width and fills[1][1].a == L.LEAD_INK.a   # outline, then the bar
  fills.clear()
  L.draw_lead_bar(rect, L.LEAD_BRAKING_INK)
  assert fills[1][1].r == L.LEAD_BRAKING_INK.r
  fills.clear()
  L.draw_lead_bar(rect, L.LEAD_INK, L.LEAD_FAINT, outline=False)
  assert len(fills) == 1 and abs(fills[0][1].a - L.LEAD_INK.a * L.LEAD_FAINT) <= 1   # no outline, 35% opacity


def test_a_new_car_grows_in_from_the_center_and_an_invisible_bar_draws_nothing(fills: list) -> None:
  rect = rl.Rectangle(0, 0, 100, 8)
  L.draw_lead_bar(rect, L.LEAD_INK, scale=0.5, outline=False)
  bar = fills[0][0]
  assert bar.width == 50 and bar.x == 25
  fills.clear()
  L.draw_lead_bar(rect, L.LEAD_INK, opacity=0.0)
  L.draw_lead_bar(rect, L.LEAD_INK, scale=0.0)
  assert fills == []


class Renderer:
  """StarPilot's renderer as the lead placement uses it: a straight, flat path and a camera that puts a point x meters
  ahead and y to the left at (1080 - 100 y, 600 - x), showing only what's under 90 m ahead."""

  def __init__(self) -> None:
    self._path = SimpleNamespace(raw_points=np.array([[d, 0.0, 0.0] for d in range(0, 100, 5)], dtype=np.float32))
    self._path_offset_z = 1.2
    self._rect = rl.Rectangle(0, 0, 2160, 1080)
    self._car_space_transform = np.array([[0, -100, 900], [-1, 0, 500], [0, 0, 1 / 1.2]])
    self._clip_region = rl.Rectangle(0, 511, 2160, 569)

  @staticmethod
  def _get_path_length_idx(xs: np.ndarray, distance: float) -> int:
    return int(np.searchsorted(xs, distance))


def test_a_car_in_the_next_lane_is_placed_as_starpilot_placed_its_leads() -> None:
  renderer = Renderer()
  left = SimpleNamespace(status=True, dRel=30.0, yRel=3.5, vRel=-1.0)
  marker = L.adjacent_chevron(renderer, left)
  assert marker is not None and np.allclose(marker[1], (1080 + 350, 570))   # standing on the path, 1.2 m below the camera
  assert L.adjacent_chevron(renderer, SimpleNamespace(status=False, dRel=30.0, yRel=0.0, vRel=0.0)) is None
  assert L.adjacent_chevron(renderer, SimpleNamespace(status=True, dRel=95.0, yRel=0.0, vRel=0.0)) is None   # off screen


def test_the_lead_and_the_car_past_it_get_7_0_2s_marker() -> None:
  """StarPilot 7.0.3 dropped its chevron; Tandem keeps placing and sizing cars as 7.0.2 did, so its bars and tag stay put."""
  renderer = Renderer()
  one = SimpleNamespace(present=True, dRel=30.0, yRel=0.0)
  radar = SimpleNamespace(leadOne=one, leadTwo=SimpleNamespace(present=False, dRel=0.0, yRel=0.0))
  first, second = L.lead_chevrons(renderer, radar)
  sz = (25 * 30) / (30 / 3 + 30) * 2.35   # 7.0.2's size at 30 m
  assert second is None and first is not None
  assert np.allclose(first, [(1080 + sz * 1.25, 570 + sz), (1080, 570), (1080 - sz * 1.25, 570 + sz)])
  near = L.chevron(2.0, (2150.0, 1075.0), renderer._rect)   # a close car at the screen's corner is kept on screen
  assert near[1][0] < 2150 and near[1][1] < 1075


def test_the_starpilot_renderer_internals_tandem_uses_still_exist() -> None:
  """view.py replaces the renderer's path markers (its lead and stop lines) with its own, and places cars with the
  renderer's path, transform and clip."""
  source = (ROOT / "openpilot/selfdrive/ui/onroad/model_renderer.py").read_text()
  markers = (ROOT / "openpilot/starpilot/ui/path_markers.py").read_text()
  methods = {n.name for n in ast.walk(ast.parse(source + "\n" + markers)) if isinstance(n, ast.FunctionDef)}
  assert {"_get_path_length_idx", "_update_markers", "_draw_markers"} <= methods
  assert "self._update_markers(sm)" in source and "self._draw_markers()" in source
  for name in ("self._path_offset_z", "self._car_space_transform", "self._clip_region", "self._path.raw_points"):
    assert name in source, name
  schema = (ROOT / "openpilot/cereal/custom.capnp").read_text()
  assert "leadLeft @" in schema and "leadRight @" in schema


def test_the_stop_line_spans_the_lane_and_turns_amber_while_braking(fills: list) -> None:
  """design/stopline.html: drawn like the lead bar, from lane line to lane line with its rounded ends just inside them."""
  box = rl.Rectangle(100, 500, 400, 20)
  L.draw_stop_line(box, False, 1.0)
  bar = fills[1][0]
  assert len(fills) == 2 and bar.x == 120 and bar.width == 360 and fills[1][1].r == L.LEAD_INK.r   # outline, then white
  fills.clear()
  L.draw_stop_line(box, True, 0.5)
  assert fills[1][1].r == L.LEAD_BRAKING_INK.r and abs(fills[1][1].a - L.LEAD_BRAKING_INK.a * 0.5) <= 1
  fills.clear()
  L.draw_stop_line(box, False, 0.0)   # StarPilot faded it out
  assert fills == []


def test_the_stop_line_follows_starpilots_rules_wherever_openpilot_controls_speed() -> None:
  """Shown regardless of StarPilot's lead marker setting, and committed while conditional mode has accepted a stop."""
  pytest.importorskip("openpilot.cereal.messaging", reason="needs openpilot's messaging library (a device or full build)")
  from dataclasses import replace
  from openpilot.starpilot.ui.onroad_state import OnroadState, SpeedLimitObservation
  state = OnroadState(True, True, 20.0, 80.0, SpeedLimitObservation())
  markers = L.stop_markers(state)
  assert markers.indicator and not markers.stop_committed and not markers.lateral_active
  assert L.stop_markers(replace(state, force_stop=True)).stop_committed
