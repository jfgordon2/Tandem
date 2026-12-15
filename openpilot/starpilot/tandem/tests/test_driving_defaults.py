"""Tests for Tandem's one-time Smart Slowdowns default."""
from dataclasses import replace
from pathlib import Path

from openpilot.starpilot.conditional_mode.policy import ModeChoice
from openpilot.starpilot.conditional_mode.preferences import SavedPreferences, decode_preferences, encode_preferences
from openpilot.starpilot.tandem.driving_defaults import apply_smart_slowdowns_default, marker_path


class FakeParams:
  """Keeps params as files under root/d, laid out like the device's params folder."""

  def __init__(self, root: Path):
    self.dir = root / "d"
    self.dir.mkdir(parents=True)

  def get_param_path(self, key: str = "") -> str:
    return str(self.dir / key) if key else str(self.dir)

  def put_raw(self, key: str, value: bytes) -> None:
    (self.dir / key).write_bytes(value)

  def put_bool(self, key: str, value: bool, block: bool = False) -> None:
    self.put_raw(key, b"1" if value else b"0")

  def raw(self, key: str) -> bytes | None:
    path = self.dir / key
    return path.read_bytes() if path.exists() else None


def _mode(params: FakeParams) -> ModeChoice | None:
  document = params.raw("ConditionalModeConfig")
  return None if document is None else decode_preferences(document).mode


def test_turns_smart_slowdowns_on_once_where_never_saved(tmp_path: Path) -> None:
  params = FakeParams(tmp_path)
  assert apply_smart_slowdowns_default(params) is None
  assert _mode(params) is ModeChoice.CEM
  assert params.raw("CurveSpeedController") == b"1"
  assert params.raw("ExperimentalMode") == b"0"
  assert marker_path(params) == tmp_path / ".tandem_smart_slowdowns_default_applied"
  assert marker_path(params).exists()

  (tmp_path / "d" / "ConditionalModeConfig").unlink()
  (tmp_path / "d" / "CurveSpeedController").unlink()
  assert apply_smart_slowdowns_default(params) is None
  assert _mode(params) is None
  assert params.raw("CurveSpeedController") is None


def test_keeps_saved_choices(tmp_path: Path) -> None:
  params = FakeParams(tmp_path)
  params.put_raw("ConditionalModeConfig", encode_preferences(replace(SavedPreferences(), mode=ModeChoice.CCM)))
  params.put_bool("CurveSpeedController", False)
  assert apply_smart_slowdowns_default(params) is None
  assert _mode(params) is ModeChoice.CCM
  assert params.raw("CurveSpeedController") == b"0"
  assert marker_path(params).exists()


def test_fills_only_the_missing_setting(tmp_path: Path) -> None:
  params = FakeParams(tmp_path)
  params.put_raw("ConditionalModeConfig", encode_preferences(SavedPreferences()))
  assert apply_smart_slowdowns_default(params) is None
  assert _mode(params) is ModeChoice.STOCK
  assert params.raw("CurveSpeedController") == b"1"


def test_keeps_end_to_end_baseline(tmp_path: Path) -> None:
  params = FakeParams(tmp_path)
  params.put_bool("ExperimentalMode", True)
  assert apply_smart_slowdowns_default(params) is None
  assert _mode(params) is ModeChoice.CEM
  assert params.raw("ExperimentalMode") == b"1"


def test_safe_mode_and_unreadable_settings_wait_for_next_startup(tmp_path: Path) -> None:
  params = FakeParams(tmp_path)
  params.put_bool("SafeMode", True)
  assert apply_smart_slowdowns_default(params) == "Safe Mode is on; driving preferences left unchanged"
  assert _mode(params) is None and not marker_path(params).exists()

  params.put_bool("SafeMode", False)
  params.put_raw("CurveSpeedController", b"x" * 64)
  assert apply_smart_slowdowns_default(params) == "Unreadable driving preferences preserved"
  assert _mode(params) is None and not marker_path(params).exists()

  (tmp_path / "d" / "CurveSpeedController").unlink()
  assert apply_smart_slowdowns_default(params) is None
  assert _mode(params) is ModeChoice.CEM
