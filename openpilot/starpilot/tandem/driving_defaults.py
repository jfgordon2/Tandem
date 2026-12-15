"""Tandem's one-time startup step that turns Smart Slowdowns on where no choice was ever saved.

StarPilot 7 defaults to Stock mode with the curve speed controller off, so the driving screen's
"Stopping ahead" and "Slowing for traffic" chips never show. Tandem's Smart Slowdowns is the pair
Automatic (Conditional Experimental) plus the curve speed controller. This step saves that pair
once, only for settings that were never saved, so a device keeps any choice its driver made.
A marker file beside the params folder records that the step ran, so it never runs again.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from openpilot.starpilot.conditional_mode.actions import commit_mode
from openpilot.starpilot.conditional_mode.policy import ModeChoice
from openpilot.starpilot.conditional_mode.preferences import SavedPreferences, encode_preferences
from openpilot.starpilot.conditional_mode.runtime_settings import read_mode_sources
from openpilot.starpilot.curve_speed.preferences import MASTER_KEY as CURVE_KEY
from openpilot.starpilot.saved_source import read_saved

MARKER_NAME = ".tandem_smart_slowdowns_default_applied"


def marker_path(params: Any) -> Path:
  """Returns the marker file that records the step ran.

  Args:
    params: The device's Params.

  Returns:
    The marker's path, beside the params folder like Tandem's other preferences.
  """
  return Path(params.get_param_path()).parent / MARKER_NAME


def apply_smart_slowdowns_default(params: Any) -> str | None:
  """Saves Automatic mode and the curve speed controller once, where neither was ever saved.

  A saved mode choice or a stored curve speed setting is left as it is. Unreadable sources and
  Safe Mode leave everything unchanged and the step retries at the next startup.

  Args:
    params: The device's Params.

  Returns:
    None when the step finished or already ran, otherwise a short reason to log.
  """
  marker = marker_path(params)
  if marker.exists():
    return None

  (document, readable), (baseline, baseline_readable), (safe, safe_readable) = read_mode_sources(params)
  units, units_readable = read_saved(params, "IsMetric", 8)
  curve, curve_readable = read_saved(params, CURVE_KEY, 8)
  if not (readable and baseline_readable and safe_readable and units_readable and curve_readable):
    return "Unreadable driving preferences preserved"
  if safe == b"1":
    return "Safe Mode is on; driving preferences left unchanged"

  if document is None:
    raw = encode_preferences(replace(SavedPreferences(), mode=ModeChoice.CEM))
    result = commit_mode(params, raw, baseline or b"0", expected=None, expected_baseline=baseline,
                         expected_units=units, expected_safe=safe, authorized=lambda: True)
    if not result.verified:
      return "Could not commit Automatic mode"

  if curve is None:
    params.put_bool(CURVE_KEY, True, block=True)
    if read_saved(params, CURVE_KEY, 8) != (b"1", True):
      return "Could not verify the curve speed controller"

  marker.touch()
  return None
