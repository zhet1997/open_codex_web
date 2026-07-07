from __future__ import annotations

from geometry_kernel.checks import check_scene
from geometry_kernel.scene_io import load_scene, scene_path
from tests.support.geometry_fixtures import write_hex_prism_fixture


def test_hex_prism_fixture_writes_scene_with_ten_components(tmp_path) -> None:
    scene = write_hex_prism_fixture(tmp_path)
    loaded = load_scene(tmp_path)
    report = check_scene(loaded, scope="all")

    assert scene_path(tmp_path).exists()
    assert len(scene.surfaces) == 9
    assert len(scene.boundaries) == 22
    assert len(scene.panels) == 9
    assert len(scene.face_regions) == 16
    assert len(scene.equipment) == 10
    assert len(scene.mounts) == 10
    assert len(loaded.face_regions) == 16
    assert report["ok"] is True
