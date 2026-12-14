"""MAX follows limits (prefs.MAX_FOLLOWS_LIMIT): when the posted limit changes, MAX becomes the limit plus the offset.

StarPilot otherwise coasts down to a lower limit under an unchanged MAX, which can take a minute or more, and never
goes above MAX for a higher one. With this on, two steps follow each change. LimitFollower adopts the new limit once
through StarPilot's own ADOPT action (the one its "Match the speed limit" wheel button sends); a higher limit that
StarPilot asks about is adopted only after the driver accepts it, as ADOPT is refused while a limit is pending. ADOPT
only accepts the limit: StarPilot 7 writes MAX itself only on a Tesla. So MaxFollower then sets MAX to StarPilot's
accepted limit with its offset, through StarPilot's cruiseSet request, as release's Tandem set it. Only a change moves
MAX, so a MAX the driver sets afterwards stays until the next limit. It applies only where StarPilot sets MAX (not the
car's own cruise), while engaged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def same(a: float, b: float) -> bool:
  return math.isclose(a, b, rel_tol=0.0, abs_tol=0.1)


@dataclass
class LimitFollower:
  """Which posted limit MAX last followed (m/s), so each change is adopted once."""
  limit: float = 0.0

  def update(self, limit: float | None, valid: bool, pending: bool, engaged: bool) -> bool:
    """Whether to adopt the posted limit now.

    Args:
      limit: StarPilot's posted limit in m/s, if any.
      valid: StarPilot has a live limit from a real source (not its fallback).
      pending: StarPilot is asking the driver about a new limit, or adopting one itself.
      engaged: openpilot is engaged.

    Returns:
      True once when the limit has changed and can be adopted.
    """
    if not valid or limit is None or limit <= 1:
      return False
    if self.limit <= 1:
      self.limit = limit                  # the first limit seen: follow from here on
      return False
    if same(limit, self.limit) or pending:
      return False                        # unchanged, or wait until the driver answers
    self.limit = limit
    return engaged


ENGAGE_S = 5.0   # how long after engaging MAX may move either way to the accepted limit


@dataclass
class MaxFollower:
  """Which accepted limit MAX last followed (m/s), so each change moves MAX once: down for a lower limit when MAX is
  above it, up for a higher one when MAX is below it.

  A change while disengaged waits for engagement. Engaging starts MAX from StarPilot's accepted limit, which can still
  be an older one while the new limit waits to be accepted (a 2026-11-29 drive: accepted 35 with 45 waiting set MAX
  38, and 45 was accepted a quarter second later). So for ENGAGE_S after engaging, MAX moves to the accepted limit in
  either direction.
  """
  limit: float = 0.0
  engaged_at: float | None = None

  def update(self, limit: float | None, target: float | None, set_speed: float, engaged: bool, now: float) -> float | None:
    """The MAX to set for StarPilot's accepted limit, or None to leave MAX alone. Call done() once it's sent.

    Args:
      limit: StarPilot's accepted limit in m/s, if any.
      target: The accepted limit with the driver's offset, in m/s: the MAX to set.
      set_speed: The current MAX in m/s.
      engaged: openpilot is engaged.
      now: Monotonic seconds.
    """
    if not engaged:
      self.engaged_at = None
    elif self.engaged_at is None:
      self.engaged_at = now
    if limit is None or limit <= 1 or target is None or target <= 1:
      return None
    if self.limit <= 1 or same(limit, self.limit):
      self.limit = limit                  # the first accepted limit, or no change: follow from here on
      return None
    if not engaged:
      return None                         # the change waits for engagement
    if set_speed <= 0:
      self.limit = limit
      return None
    if self.engaged_at is not None and now - self.engaged_at <= ENGAGE_S:
      move = abs(target - set_speed) > 0.3
    else:
      move = target < set_speed - 0.3 if limit < self.limit else target > set_speed + 0.3
    if move:
      return target                       # kept until done(), so a request that wasn't sent is tried again
    self.limit = limit                    # MAX is already where the limit would put it
    return None

  def done(self, limit: float) -> None:
    """The request for this accepted limit was sent."""
    self.limit = limit
