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
  assert follower.update(45 * MPH, 50 * MPH, 60 * MPH, True, 0.0) is None          # the first accepted limit
  assert follower.update(35 * MPH, 40 * MPH, 60 * MPH, True, 10.0) == 40 * MPH     # lower: MAX comes down to it
  follower.done(35 * MPH)
  assert follower.update(35 * MPH, 40 * MPH, 40 * MPH, True, 11.0) is None
  assert follower.update(55 * MPH, 60 * MPH, 40 * MPH, True, 20.0) == 60 * MPH     # higher: MAX goes up to it
  follower.done(55 * MPH)
  assert follower.update(55 * MPH, 60 * MPH, 50 * MPH, True, 21.0) is None         # the driver lowered MAX: it stays


def test_max_only_moves_toward_the_new_limit() -> None:
  follower = MaxFollower()
  follower.update(45 * MPH, 45 * MPH, 40 * MPH, True, 0.0)
  assert follower.update(35 * MPH, 35 * MPH, 30 * MPH, True, 10.0) is None         # lower limit, MAX already below it
  assert follower.update(55 * MPH, 55 * MPH, 70 * MPH, True, 20.0) is None         # higher limit, MAX already above it


def test_an_unsent_max_is_tried_again() -> None:
  follower = MaxFollower()
  follower.update(45 * MPH, 45 * MPH, 45 * MPH, True, 0.0)
  assert follower.update(35 * MPH, 35 * MPH, 45 * MPH, True, 10.0) == 35 * MPH
  assert follower.update(35 * MPH, 35 * MPH, 45 * MPH, True, 10.1) == 35 * MPH     # not sent: asked again
  assert follower.update(None, None, 45 * MPH, True, 10.2) is None


def test_an_older_limit_used_when_engaging_is_corrected() -> None:
  """The 2026-11-29 drive: accepted 35 while 45 waited, Set at 53 mph gave MAX 38, and 45 was accepted just after,
  in the frame Tandem still read as disengaged."""
  follower = MaxFollower()
  follower.update(35 * MPH, 38 * MPH, 0.0, False, 0.0)
  assert follower.update(45 * MPH, 48 * MPH, 38 * MPH, False, 1.00) is None         # waits for engagement
  assert follower.update(45 * MPH, 48 * MPH, 38 * MPH, True, 1.05) == 48 * MPH


def test_just_after_engaging_max_moves_either_way() -> None:
  follower = MaxFollower()
  follower.update(65 * MPH, 68 * MPH, 0.0, False, 0.0)
  follower.update(45 * MPH, 48 * MPH, 0.0, False, 5.0)                               # changed while disengaged
  assert follower.update(45 * MPH, 48 * MPH, 38 * MPH, True, 6.0) == 48 * MPH       # up, though the limit went down
  follower.done(45 * MPH)
  follower.update(45 * MPH, 48 * MPH, 48 * MPH, True, 20.0)
  assert follower.update(55 * MPH, 58 * MPH, 70 * MPH, True, 30.0) is None          # later, the usual rule again


def test_engaging_where_max_already_matches_moves_nothing() -> None:
  follower = MaxFollower()
  follower.update(35 * MPH, 38 * MPH, 0.0, False, 0.0)
  follower.update(45 * MPH, 48 * MPH, 0.0, False, 10.0)
  assert follower.update(45 * MPH, 48 * MPH, 48 * MPH, True, 60.0) is None
  assert follower.update(45 * MPH, 48 * MPH, 48 * MPH, True, 61.0) is None
