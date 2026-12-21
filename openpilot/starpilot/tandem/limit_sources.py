"""Speed limit sources in the driver's order (Speed & Steering › Limit sources).

StarPilot 7 lets whichever source's number changed last hold the speed limit; its saved order only breaks ties. One
misread sign then replaces a correct map limit until the map's own number changes. With Tandem's screens, a source ranked
above another keeps the limit while it has one: Maps first and Camera second means the camera only fills in where Maps
has no limit.

Only Maps and Car hold their place this way, because they report the road the car is on now. The camera keeps its last
sign until it reads another, so a camera ranked first follows StarPilot's newest-number rule; otherwise an old sign would
hide every later map limit.

With the Mapbox switch on (online_limits.py), Mapbox's limit stands in for Maps while Maps has none, at Maps' own rank:
above the sources ranked below Maps, below those ranked above it. Highest and Lowest don't use it.

Engaging: while the car only steers, StarPilot keeps the last accepted limit and lets a new one wait to apply. It then
starts SET at the waiting limit only when that's from Maps and offered at that very moment, and otherwise at the old one:
on December 19, 2026 that set 38 on a 65 mph highway. Here a waiting limit keeps waiting through a gap (_keep_waiting),
and starts SET whichever source it's from (engagement_target). One that needs the driver's confirmation still asks.
"""
from __future__ import annotations

import os
from typing import Any

from openpilot.starpilot.speed_limits import acceptance as acc, selection as sel
from openpilot.starpilot.tandem import online_limits

SCREENS = ("TANDEM_HOME", "TANDEM_SETTINGS", "TANDEM_ONROAD", "TANDEM_SIDEBAR")
LIVE = (sel.Source.MAP, sel.Source.DASHBOARD)   # sources that report the current road, not a remembered sign
# Maps loses its road match at many crossings and ramps: 76 of the 80 gaps measured on December 20, 2026 were under 290 m.
# A lower source waits this far to step in. It's a distance so that stopping at a light doesn't use the wait up.
GAP_M = 300.0
ONLINE_EVERY_NS = 500_000_000   # how often the planner reads the published Mapbox limit, which changes about once a second
# StarPilot's own way to offer it. Maps stays first, so the planner's upcoming-limit preview still sees Maps' rank.
ONLINE_ONLY = sel.SelectionPolicy(sel.SelectionMode.ORDERED, (sel.Source.MAP, None), True)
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
      self._online_mps: float | None = None
      self._online_read_ns = 0
      self._last_limit_m: dict[sel.Source, float] = {}   # how far into the drive each live source last had a limit

    def _observations(self, sm: Any, CP: Any, now_ns: int, now_boot_ns: int | None = None) -> dict[sel.Source, acc.Observation]:
      self._travel(sm, now_ns)
      observations: dict[sel.Source, acc.Observation] = super()._observations(sm, CP, now_ns, now_boot_ns)
      policy = self.settings.selection
      if policy.mode is sel.SelectionMode.ORDERED and sel.Source.MAP in policy.slots:
        if not 0 <= now_ns - self._online_read_ns < ONLINE_EVERY_NS:
          self._online_read_ns, self._online_mps = now_ns, online_limits.current()
        if self._online_mps is not None:
          identity = acc.ObservationIdentity(acc.IdentityKind.SESSION_VALUE, session_id=self.session_id)
          observations[sel.Source.ONLINE] = acc.Observation(
            acc.ObservationKind.VALID, acc.Candidate(sel.Source.ONLINE.value, identity, self._online_mps))
      return observations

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

    def _online_stands_in(self, observations: dict[sel.Source, acc.Observation], order: list[sel.Source]) -> bool:
      """Whether Mapbox's limit is the one to offer: Maps has none, and nothing ranked above Maps has one or just lost it."""
      online = observations.get(sel.Source.ONLINE)
      if online is None or not has_limit(online) or sel.Source.MAP not in order or has_limit(observations[sel.Source.MAP]):
        return False
      rank = order.index(sel.Source.MAP)
      if any(has_limit(observations[source]) for source in order[:rank]) or self._holder(observations, order[:rank]) is not None:
        return False
      self._last_limit_m[sel.Source.MAP] = self._traveled_m   # as if Maps had it: lower sources wait their distance from here
      self._offered = sel.Source.MAP
      self._spend(observations, order[rank + 1:])
      return True

    def _spend(self, observations: dict[sel.Source, acc.Observation], lower: list[sel.Source]) -> None:
      """Marks numbers read while a higher source had the limit, so they don't step in later from another road."""
      for source in lower:
        candidate = observations[source].candidate
        if candidate is not None:
          self._seen[source] = candidate.speed_mps
        elif observations[source].kind is acc.ObservationKind.ABSENT:
          self._seen.pop(source, None)

    def _offer_policy(self, observations: dict[sel.Source, acc.Observation]) -> sel.SelectionPolicy:
      return self._keep_waiting(observations, self._ranked_offer(observations))

    def _keep_waiting(self, observations: dict[sel.Source, acc.Observation], offer: sel.SelectionPolicy) -> sel.SelectionPolicy:
      """With nothing offered, offers the last limit again if it's still waiting to apply: it's newer than the accepted one.

      StarPilot applies it on engaging, and from then on a gap is like any other. The car's own reading isn't kept: its
      evidence has to be current. This puts the limit back in observations, which StarPilot reads after the policy.
      """
      last, accepted = self.last_received, self.state.acceptance.accepted
      if last is None or accepted is None or last.speed_mps == accepted.candidate.speed_mps or self.advance.encounter is not None:
        return offer
      confirms = self.settings.acceptance
      if confirms.confirm_higher if last.speed_mps > accepted.candidate.speed_mps else confirms.confirm_lower:
        return offer
      source, slots = sel.Source(last.source), self.settings.selection.slots
      if (source is sel.Source.DASHBOARD or (sel.Source.MAP if source is sel.Source.ONLINE else source) not in slots or
          sel.select_limit(observations, offer).selected_source is not None):
        return offer
      observations[source] = acc.Observation(acc.ObservationKind.VALID, last)
      return ONLINE_ONLY if source is sel.Source.ONLINE else sel.SelectionPolicy(sel.SelectionMode.ORDERED, (source, None), False)

    def _ranked_offer(self, observations: dict[sel.Source, acc.Observation]) -> sel.SelectionPolicy:
      """StarPilot's offer among the sources the driver's order allows now."""
      policy = self.settings.selection
      if policy.mode is not sel.SelectionMode.ORDERED:
        return super()._offer_policy(observations)
      order = list(dict.fromkeys(source for source in policy.slots if source is not None))
      if self._online_stands_in(observations, order):
        return ONLINE_ONLY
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
        # One read during a gap isn't spent, so it can still step in once the gap is longer than GAP_M.
        self._spend(observations, lower)
      return offer

  return TandemRuntime


def engagement_target(sm: Any, observation: Any, producer_session: str, now_ns: int, *, after_ns: int = 0,
                      current_only: bool = False) -> tuple[float | None, Any]:
  """StarPilot's starting SET on engaging (physical_actions.engagement_target), or the limit waiting to apply, from any source.

  Returns:
    SET in m/s, or None for StarPilot's usual start; and the state card answers for, or None when there's none to adopt.
  """
  from openpilot.starpilot.speed_limits import physical_actions
  if enabled() and not current_only:
    state = physical_actions._current_state(sm, now_ns)
    if (state is not None and int(state.frameMonoTime) > after_ns and not state.upcomingBoundaryId and state.hasPending and
        state.automaticAdoptionPending and state.decisionId > 0 and state.pendingSource == state.source and
        state.pendingSpeedLimit == state.speedLimit and state.hasPresentationAdjustedLimit):
      target = float(state.presentationAdjustedLimit)
      if acc.number(target, positive=True) and physical_actions.V_CRUISE_MIN / 3.6 - 1e-5 <= target <= physical_actions.V_CRUISE_MAX / 3.6 + 1e-5:
        adopt = physical_actions.engagement_state(sm, observation, producer_session, now_ns, after_ns=after_ns)
        # Without a state to adopt, the planner applies the waiting limit itself on the frame longitudinal control starts.
        # The car's own reading still has to match what card sees now.
        if adopt is not None or state.source != "dashboard":
          return target, adopt
  return physical_actions.engagement_target(sm, observation, producer_session, now_ns, after_ns=after_ns, current_only=current_only)


def has_limit(observation: acc.Observation) -> bool:
  """Whether a source has a usable limit now."""
  return (observation.kind is acc.ObservationKind.VALID and observation.candidate is not None and
          observation.candidate.speed_mps >= sel.MINIMUM_LIMIT_MPS)
