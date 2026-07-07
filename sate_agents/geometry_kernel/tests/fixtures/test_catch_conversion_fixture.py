from __future__ import annotations

import json
from pathlib import Path

from geometry_kernel.checks import check_scene
from tests.support.geometry_fixtures import convert_catch_build_spec


REPO_ROOT = next(
    parent for parent in Path(__file__).resolve().parents
    if (parent / "data/input_data/thermal_catch/00_inputs/cad_build_spec.json").exists()
)
CATCH_SPEC_PATH = REPO_ROOT / "data/input_data/thermal_catch/00_inputs/cad_build_spec.json"


def test_catch_conversion_keeps_all_components_and_step_paths(tmp_path: Path) -> None:
    source = json.loads(CATCH_SPEC_PATH.read_text(encoding="utf-8"))

    fixture = convert_catch_build_spec(spec_path=CATCH_SPEC_PATH, output_dir=tmp_path)
    report = json.loads(fixture.report_path.read_text(encoding="utf-8"))

    assert len(fixture.components) == len(source["components"]) == 31
    assert fixture.scene_path == tmp_path / "00_inputs/geometry_scene.json"
    assert report["component_count"] == 31
    assert report["equipment_count"] == 31
    assert report["exact_step_count"] == 31
    assert report["step_paths"] == {
        component["id"]: component["real_cad"]["step_path"]
        for component in source["components"]
    }


def test_catch_conversion_maps_proxy_thermal_and_mount_report(tmp_path: Path) -> None:
    fixture = convert_catch_build_spec(CATCH_SPEC_PATH, tmp_path)
    source = json.loads(CATCH_SPEC_PATH.read_text(encoding="utf-8"))
    original = {component["id"]: component for component in source["components"]}["P013"]
    equipment = fixture.scene.equipment["P013"]
    report = json.loads(fixture.report_path.read_text(encoding="utf-8"))

    assert equipment.proxy_geometry.bbox == original["bbox"]
    assert equipment.proxy_geometry.dims_mm == tuple(
        max_value - min_value
        for min_value, max_value in zip(original["bbox"]["min"], original["bbox"]["max"])
    )
    assert equipment.thermal.power_W == original["thermal"]["power_W"]
    assert equipment.thermal.mass_kg == original["thermal"]["mass_kg"]
    assert equipment.exact_geometry is not None
    assert equipment.exact_geometry.step == original["real_cad"]["step_path"]
    assert report["mount_success_count"] + report["mount_failed_count"] == report["component_count"]
    assert "warning_count" in report


def test_catch_conversion_report_has_structured_mount_warnings(tmp_path: Path) -> None:
    fixture = convert_catch_build_spec(CATCH_SPEC_PATH, tmp_path)
    report = json.loads(fixture.report_path.read_text(encoding="utf-8"))

    failures = [warning for warning in report["warnings"] if warning["code"] == "legacy_mount_mapping_failed"]
    if failures:
        warning = failures[0]
        assert "component_id" in warning
        assert "legacy_install_face_id" in warning
        assert "legacy_component_face_id" in warning
        assert "candidate_face_regions" in warning
        assert "failed_field" in warning
        assert "suggested_fix" in warning

    check = check_scene(fixture.scene, scope="all")
    assert check["summary"]["errors"] == 0
