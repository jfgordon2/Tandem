"""Speed limit sources in the driver's order (Speed & Steering › Limit sources).

StarPilot 7 lets whichever source's number changed last hold the speed limit; its saved order only breaks ties. One
misread sign then replaces a correct map limit until the map's own number changes. With Tandem's screens, a source ranked
above another keeps the limit while it has one: Maps first and Camera second means the camera only fills in where Maps
has no limit.

Only Maps and Car hold their place this way, because they report the road the car is on now. The camera keeps its last
sign until it reads another, so a camera ranked first follows StarPilot's newest-number rule; otherwise an old sign would
hide every later map limit.
"""
from __future__ import annotations

import os
from typing import Any

from openpilot.starpilot.speed_limits import acceptance as acc, selection as sel

SCREENS = ("TANDEM_HOME", "TANDEM_SETTINGS", "TANDEM_ONROAD", "TANDEM_SIDEBAR")
LIVE = (sel.Source.MAP, sel.Source.DASHBOARD)   # sources that report the current road, not a remembered sign
# Maps loses its road match at many crossings and ramps: 76 of the 80 gaps measured on December 20, 2026 were under 290 m.
# A lower source waits this far to step in. It's a distance so that stopping at a light doesn't use the wait up.
GAP_M = 300.0
MAX_STEP_S = 0.5   # the longest time one frame's speed stands for, so a stall in the planner adds little distance


def enabled() -> bool:
  """Whether the driver's order applies: on Tandem's screens, not StarPilot's own UI or the small screen's."""
  if os.getenv("STARPILOT_UI") == "upstream" or any(os.getenv(name, "1") == "0" for name in SCREENS):
    return False
  from openpilot.common.hardware import HARDWARE
  return HARDWARE.get_device_type() != "mici"


def runtime_class(base: type) -> type:
  """StarPilot's speed limit Runtime with the driver's source order, or base unchanged without Tandem's screens.

  Args:
    base: StarPilot's Runtime (starpilot/speed_limits/runtime.py).
  """
  if not enabled():
    return base

  class TandemRuntime(base):  # type: ignore[valid-type, misc]
    """Keeps lower-ranked sources out while a higher one has a limit; the rest is StarPilot's."""

    def _start_session(self, session_id: str, previous_limit: acc.AcceptedLimit | None) -> None:
      super()._start_session(session_id, previous_limit)
      self._last_frame_ns = 0
      self._traveled_m = 0.0
      self._last_limit_m: dict[sel.Source, float] = {}   # how far into the drive each live source last had a limit

    def _observations(self, sm: Any, CP: Any, now_ns: int, now_boot_ns: int | None = None) -> dict[sel.Source, acc.Observation]:
      self._travel(sm, now_ns)
      return super()._observations(sm, CP, now_ns, now_boot_ns)

    def _travel(self, sm: Any, now_ns: int) -> None:
      """Adds the distance driven since the last frame; none while the car's speed isn't current."""
      seconds = min(max(now_ns - self._last_frame_ns, 0) / 1e9, MAX_STEP_S) if self._last_frame_ns else 0.0
      self._last_frame_ns = now_ns
      if sm.valid.get("carState", False) and sm.alive.get("carState", False):
        speed = float(sm["carState"].vEgo)
        if acc.number(speed):   # finite and not rolling back
          self._traveled_m += speed * seconds

    def _holder(self, observations: dict[sel.Source, acc.Observation], order: list[sel.Source]) -> sel.Source | None:
      """The highest-ranked live source with a limit now, or one that lost it within GAP_M."""
      for source in order:
        if source not in LIVE:
          continue
        observation = observations[source]
        if has_limit(observation):
          self._last_limit_m[source] = self._traveled_m
          return source
        if observation.kind is acc.ObservationKind.ABSENT:
          self._last_limit_m.pop(source, None)   # the car says there's no sign, so this isn't a gap
        elif source in self._last_limit_m and self._traveled_m - self._last_limit_m[source] <= GAP_M:
          return source
      return None

    def _offer_policy(self, observations: dict[sel.Source, acc.Observation]) -> sel.SelectionPolicy:
      policy = self.settings.selection
      if policy.mode is not sel.SelectionMode.ORDERED:
        return super()._offer_policy(observations)
      order = list(dict.fromkeys(source for source in policy.slots if source is not None))
      holder = self._holder(observations, order)
      if holder is None:
        return super()._offer_policy(observations)
      lower = order[order.index(holder) + 1:]
      current = has_limit(observations[holder])
      if current and self._offered in lower:
        self._seen.pop(holder, None)   # its limit is back: offer it again, even at the same number
      hidden = acc.Observation(acc.ObservationKind.UNKNOWN)
      offer = super()._offer_policy({source: hidden if source in lower else seen for source, seen in observations.items()})
      if current:
        # A number read while a higher source had the limit is spent: it doesn't step in later from another road. One
        # read during a gap isn't, so it can still step in once the gap is longer than GAP_M.
        for source in lower:
          candidate = observations[source].candidate
          if candidate is not None:
            self._seen[source] = candidate.speed_mps
          elif observations[source].kind is acc.ObservationKind.ABSENT:
            self._seen.pop(source, None)
      return offer

  return TandemRuntime


def has_limit(observation: acc.Observation) -> bool:
  """Whether a source has a usable limit now."""
  return (observation.kind is acc.ObservationKind.VALID and observation.candidate is not None and
          observation.candidate.speed_mps >= sel.MINIMUM_LIMIT_MPS)
