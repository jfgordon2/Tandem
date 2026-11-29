"""MAX follows limits (onroad/limits.py): each new posted limit is adopted once, through StarPilot's ADOPT, and MAX
follows StarPilot's accepted limit with its offset."""
from __future__ import annotations

from openpilot.selfdrive.ui.tandem.onroad.limits import LimitFollower, MaxFollower

MPH = 0.44704


def test_the_first_limit_is_where_following_starts() -> None:
  follower = LimitFollower()
  assert not follower.update(45 * MPH, True, False, True)
  assert not follower.update(45 * MPH, True, False, True)


def test_a_new_limit_is_adopted_once() -> None:
  follower = LimitFollower()
  follower.update(45 * MPH, True, False, True)
  assert follower.update(35 * MPH, True, False, True)
  assert not follower.update(35 * MPH, True, False, True)   # a MAX the driver sets now stays until the next limit
  assert follower.update(55 * MPH, True, False, True)


def test_a_limit_waiting_for_the_driver_is_adopted_after_they_accept_it() -> None:
  follower = LimitFollower()
  follower.update(45 * MPH, True, False, True)
  assert not follower.update(45 * MPH, True, True, True)    # StarPilot asks about 55; its limit is still 45
  assert follower.update(55 * MPH, True, False, True)       # accepted: the limit is now 55


def test_a_rejected_limit_leaves_max_alone() -> None:
  follower = LimitFollower()
  follower.update(45 * MPH, True, False, True)
  follower.update(45 * MPH, True, True, True)
  assert not follower.update(45 * MPH, True, False, True)


def test_changes_while_disengaged_or_without_a_live_limit_move_nothing() -> None:
  follower = LimitFollower()
  follower.update(45 * MPH, True, False, False)
  assert not follower.update(35 * MPH, True, False, False)  # disengaged: the new limit becomes the baseline
  assert not follower.update(35 * MPH, True, False, True)
  assert not follower.update(None, False, False, True) and not follower.update(25 * MPH, False, False, True)
  assert follower.update(25 * MPH, True, False, True)


def test_max_moves_to_each_new_accepted_limit_with_the_offset() -> None:
  follower = MaxFollower()
  assert follower.update(45 * MPH, 50 * MPH, 60 * MPH, True) is None             # the first accepted limit
  assert follower.update(35 * MPH, 40 * MPH, 60 * MPH, True) == 40 * MPH         # lower: MAX comes down to it
  follower.done(35 * MPH)
  assert follower.update(35 * MPH, 40 * MPH, 40 * MPH, True) is None
  assert follower.update(55 * MPH, 60 * MPH, 40 * MPH, True) == 60 * MPH         # higher: MAX goes up to it
  follower.done(55 * MPH)
  assert follower.update(55 * MPH, 60 * MPH, 50 * MPH, True) is None             # the driver lowered MAX: it stays


def test_max_only_moves_toward_the_new_limit() -> None:
  follower = MaxFollower()
  follower.update(45 * MPH, 45 * MPH, 40 * MPH, True)
  assert follower.update(35 * MPH, 35 * MPH, 30 * MPH, True) is None             # lower limit, MAX already below it
  assert follower.update(55 * MPH, 55 * MPH, 70 * MPH, True) is None             # higher limit, MAX already above it


def test_an_unsent_max_is_tried_again_and_disengaging_drops_it() -> None:
  follower = MaxFollower()
  follower.update(45 * MPH, 45 * MPH, 45 * MPH, True)
  assert follower.update(35 * MPH, 35 * MPH, 45 * MPH, True) == 35 * MPH
  assert follower.update(35 * MPH, 35 * MPH, 45 * MPH, True) == 35 * MPH         # not sent: asked again
  assert follower.update(35 * MPH, 35 * MPH, 45 * MPH, False) is None            # disengaged: becomes the baseline
  assert follower.update(35 * MPH, 35 * MPH, 45 * MPH, True) is None
  assert follower.update(None, None, 45 * MPH, True) is None
