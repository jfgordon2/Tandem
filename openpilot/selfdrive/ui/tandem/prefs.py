"""Tandem's own on/off preferences, kept as marker files beside the params folder.

Upstream's param registry is compiled into the committed common/params_pyx.so and libcommon.a (the device runs
prebuilt), so a new key in params_keys.h is unknown on the device until those are rebuilt, and writing it crashes the UI.
A marker file needs no key: it exists only when the preference differs from its default.
"""
from __future__ import annotations

import os
from pathlib import Path
import tempfile


def prefs_dir() -> Path:
  if os.environ.get("TANDEM_PREFS_DIR"):
    return Path(os.environ["TANDEM_PREFS_DIR"])
  from openpilot.common.params import Params
  return Path(Params().get_param_path()).parent


class Flag:
  """An on/off preference kept as a marker file next to Params: the file exists only while it differs from the default."""

  def __init__(self, name: str, default: bool):
    self.name, self.default = name, default

  def _marker(self) -> Path:
    return prefs_dir() / f".tandem_{self.name}_{'off' if self.default else 'on'}"

  def get(self) -> bool:
    try:
      return self.default != self._marker().exists()
    except OSError:
      return self.default

  def set(self, on: bool) -> None:
    """Saves the setting: the marker file is removed at the default and created otherwise. A read-only disk is ignored."""
    marker = self._marker()
    try:
      if on == self.default:
        marker.unlink(missing_ok=True)
      else:
        marker.touch()
    except OSError:
      pass


class Choice:
  """A preference with a few values, kept as a small file holding the chosen one; None until the driver picks."""

  def __init__(self, name: str, values: tuple[str, ...]):
    self.name, self.values = name, values

  def _file(self) -> Path:
    return prefs_dir() / f".tandem_{self.name}"

  def get(self) -> str | None:
    try:
      value = self._file().read_text().strip()
    except OSError:
      return None
    return value if value in self.values else None

  def set(self, value: str) -> None:
    if value in self.values:
      try:
        self._file().write_text(value)
      except OSError:
        pass


class Text:
  """A small preference with a one-time read of a legacy param file, without querying its compiled key."""

  def __init__(self, name: str, legacy: str | None = None):
    self.name, self.legacy = name, legacy

  def _file(self) -> Path:
    return prefs_dir() / f".tandem_{self.name}"

  def get(self) -> str | None:
    """The saved text. The first read of an unset preference copies the legacy param's value, if there is one; None if neither exists."""
    try:
      return self._file().read_text()
    except OSError:
      if self.legacy:
        try:
          if os.getenv("TANDEM_PREFS_DIR"):
            legacy = prefs_dir() / (os.getenv("OPENPILOT_PREFIX") or "d") / self.legacy
          else:
            from openpilot.common.params import Params
            legacy = Path(Params().get_param_path(self.legacy))
          value = legacy.read_text()
          self.set(value)
          return value
        except OSError:
          pass
    return None

  def set(self, value: str) -> bool:
    """Save the text atomically. Return False if the write fails."""
    path = self._file()
    temporary = None
    try:
      with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".tmp_tandem_", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(value)
      temporary.replace(path)
      return True
    except OSError:
      return False
    finally:
      if temporary is not None:
        try:
          temporary.unlink(missing_ok=True)
        except OSError:
          pass


BACKUP_DIR = ".tandem_prefs"          # inside a settings backup, beside the copied params
NOT_BACKED_UP = {".tandem_forecast.json", ".tandem_compass_heading"}   # caches, not settings


def pref_files(folder: Path | None = None) -> list[Path]:
  """Tandem's settings files (marker files and choices) beside the params folder."""
  folder = folder or prefs_dir()
  try:
    return sorted(p for p in folder.glob(".tandem_*") if p.is_file() and p.name not in NOT_BACKED_UP)
  except OSError:
    return []


def save_prefs(backup: Path, folder: Path | None = None) -> None:
  """Copy Tandem's settings into a backup, so it holds them along with the params."""
  import shutil
  target = backup / BACKUP_DIR
  target.mkdir(parents=True, exist_ok=True)
  for path in pref_files(folder):
    shutil.copy2(path, target / path.name)


def restore_prefs(backup: Path, folder: Path | None = None) -> bool:
  """Makes Tandem's settings what the backup saved: a file there is restored, one it lacks goes back to its default.

  Args:
    backup: The backup's folder.
    folder: Where the settings live; the device's own by default.

  Returns:
    False when the backup was made before Tandem saved its settings, leaving the current ones alone; True otherwise.
  """
  import shutil
  source = backup / BACKUP_DIR
  if not source.is_dir():
    return False
  folder = folder or prefs_dir()
  saved = pref_files(source)
  names = {path.name for path in saved}
  with tempfile.TemporaryDirectory(prefix=".tandem-restore-", dir=folder) as staging:
    staged = Path(staging)
    for path in saved:
      shutil.copy2(path, staged / path.name)
    for path in saved:
      (staged / path.name).replace(folder / path.name)
    for path in pref_files(folder):
      if path.name not in names:
        path.unlink(missing_ok=True)
  return True


MAX_FOLLOWS_LIMIT = Flag("max_follows_limit", True)   # Speed Limits › MAX follows limits (onroad/limits.py LimitFollower)
WEATHER_HEADS_UP = Flag("weather_heads_up", True)     # Weather › Weather heads-up (forecast.py)
LEAD_TAG = Flag("lead_tag", True)                     # Display › Driving Screen › Lead Car Tag (onroad/view.py)
WEATHER_CHIME = Flag("weather_chime", True)           # Alerts › Chimes › Weather heads-up: its one chime
LARGER_TEXT = Flag("larger_text", False)              # Display › All Screens › Text Size: Larger (tokens.ZOOM, onroad/size.py)
REDUCE_MOTION = Flag("reduce_motion", False)          # Display › Driving Screen › Reduce Motion (onroad/size.py)
COMPASS = Flag("compass", True)                       # Display › Driving Screen › Compass (onroad/compass.py)
# Display › Theme › Turn Signal (onroad/turn_signals.py); None is Standard
TURN_SIGNAL = Choice("turn_signal", ("standard", "frog", "pouncing_cat", "bouncing_ball", "unicorn_rider"))
DEVELOPER_STRIP = Text("developer_strip_metrics", legacy="DeveloperStripMetrics")
TUNER_MODE = Flag("tuner_mode", False)            # Driving › Power User
TEMPERATURE = Choice("temperature", ("F", "C"))       # General › Temperature; until picked, it follows Units (km/h: °C)


def celsius(metric: bool) -> bool:
  """Temperatures in °C: the driver's choice, or Units until they've made one."""
  chosen = TEMPERATURE.get()
  return metric if chosen is None else chosen == "C"
