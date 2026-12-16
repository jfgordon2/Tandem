"""The native font gate and lazy loader keep stock behavior and warm alert faces."""
from unittest.mock import Mock

import pytest

from openpilot.starpilot.tandem.font_loading import defer_inter
from openpilot.system.ui.lib import application as app


def test_font_gate_respects_native_and_recovery_layouts() -> None:
  """The small and recovery layouts retain all the native faces at startup."""
  assert defer_inter(True, {})
  assert not defer_inter(False, {})
  assert not defer_inter(True, {"STARPILOT_UI": "upstream"})
  assert not defer_inter(True, dict.fromkeys(("TANDEM_HOME", "TANDEM_SETTINGS", "TANDEM_ONROAD", "TANDEM_SIDEBAR"), "0"))


def test_medium_and_semibold_load_on_first_request(monkeypatch: pytest.MonkeyPatch) -> None:
  """Use the same native loader and keep the regular and bold alert faces warm."""
  monkeypatch.setattr(app, "BIG_UI", True)
  monkeypatch.setattr(app.multilang, "languages", {})
  monkeypatch.setattr(app.multilang, "requires_font_fallback", lambda: False)
  owner = object.__new__(type(app.gui_app))
  owner._fonts, owner._deferred_faces = {}, {}
  loaded = Mock(side_effect=lambda weight, _: owner._fonts.__setitem__(weight, weight))
  owner._load_face = loaded
  owner._load_fonts()
  assert set(owner._fonts) == {app.FontWeight.NORMAL, app.FontWeight.BOLD, app.FontWeight.UNIFONT}
  assert owner.font(app.FontWeight.MEDIUM) == app.FontWeight.MEDIUM
  assert owner.font(app.FontWeight.MEDIUM) == app.FontWeight.MEDIUM
  assert loaded.call_count == 4



def test_unloading_assets_forgets_deferred_faces(monkeypatch: pytest.MonkeyPatch) -> None:
  """A face deferred before the fonts were unloaded doesn't load afterward, outside any reload."""
  monkeypatch.setattr(app.rl, "unload_texture", Mock())
  monkeypatch.setattr(app.rl, "unload_font", Mock())
  owner = object.__new__(type(app.gui_app))
  owner._textures, owner._fonts, owner._fallback_fonts = {}, {app.FontWeight.NORMAL: object()}, {}
  owner._language_name_fonts = {}
  owner._deferred_faces = {app.FontWeight.MEDIUM: [65]}
  owner.unload_assets()
  assert owner._deferred_faces == {}

@pytest.mark.parametrize(("weight", "size", "trilinear"), [
  (app.FontWeight.NORMAL, 200, True),
  (app.FontWeight.MEDIUM, 200, True),
  (app.FontWeight.UNIFONT, 16, False),
])
def test_faces_load_through_upstreams_loader(weight: app.FontWeight, size: int, trilinear: bool) -> None:
  """A face, deferred or not, loads as StarPilot's own loader loads it (which releases its CPU glyph images)."""
  owner = object.__new__(type(app.gui_app))
  owner._fonts = {}
  font = object()
  owner._load_font = Mock(return_value=font)
  owner._load_face(weight, [65])
  owner._load_font.assert_called_once_with(weight, size, [65], trilinear=trilinear)
  assert owner._fonts[weight] is font
