"""Tandem's mapd patch (starpilot/tandem/mapd/keep_road.patch): StarPilot's mapd shadow keeps the current road past
cross streets and re-reads an interrupted clock pair, and the bundled program is rebuilt from that source."""
from __future__ import annotations

import json
from pathlib import Path

from openpilot.starpilot.maps.artifact import source_digest

ROOT = Path(__file__).resolve().parents[4]
MAPD = ROOT / "mapd_repo"
PROVIDER = ROOT / "openpilot/starpilot/maps/provider"


def test_the_patch_is_in_mapds_source() -> None:
  """A merge that takes upstream's mapd_repo drops the patch: reapply and rebuild with starpilot/tandem/mapd/build.sh."""
  assert "func currentThroughCrossings(" in (MAPD / "way.go").read_text()
  assert "clockPairAttempts" in (MAPD / "cereal/gps.go").read_text()


def test_the_bundled_mapd_was_built_from_this_source() -> None:
  """StarPilot's launch check refuses a program whose manifest doesn't match mapd_repo, and then no map data arrives
  (no street names, no map speed limits). After any change to mapd_repo, run starpilot/tandem/mapd/build.sh."""
  manifest = json.loads((PROVIDER / "manifest.json").read_text())
  assert manifest["sourceDigest"] == source_digest(MAPD)
