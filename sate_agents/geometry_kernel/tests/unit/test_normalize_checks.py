from __future__ import annotations

from geometry_kernel.checks import check_scene
from geometry_kernel.model import GeometryScene, MountDef, SimulationSelectionDef, ThermalBoundaryDef
from geometry_kernel.cli import _preview_operations
from geometry_kernel.scene_ops import set_equipment, set_hull_from_template
from geometry_kernel.scene_ops import set_mount


def test_hex_prism_template_generates_boundary_counts() -> None:
    scene = set_hull_from_template(GeometryScene(), "hex-prism", {"circumradius": 1000, "length_z": 1000, "panel_thickness": 12})

    assert len(scene.surfaces) == 9
    assert len(scene.boundaries) == 22
    assert len(scene.panels) == 9
    assert len(scene.face_regions) == 16
    assert scene.face_regions["FR_CABIN_A_SIDE_00_INNER"].panel_id == "PANEL_SIDE_00"
    assert scene.face_regions["FR_CABIN_B_SIDE_00_INNER"].panel_id == "PANEL_SIDE_00"
    assert scene.face_regions["FR_CABIN_A_PARTITION_Z0_SIDE"].surface_side == "-N"
    assert scene.face_regions["FR_CABIN_B_PARTITION_Z0_SIDE"].surface_side == "+N"


def test_checks_report_missing_mount_target_as_error() -> None:
    scene = set_hull_from_template(GeometryScene(), "hex-prism", {"circumradius": 1000, "length_z": 1000, "panel_thickness": 12})
    scene = set_equipment(scene, "EQ_001", dims_mm=(10, 10, 10))
    scene.mounts["BROKEN"] = MountDef(id="BROKEN", mounted_entity_id="EQ_001", target_face_region_id="NO_FACE")

    report = check_scene(scene, scope="mounts")

    assert report["ok"] is False
    assert any(item["classification"] == "missing_face_region" for item in report["findings"])


def test_checks_detect_equipment_overlap() -> None:
    scene = set_hull_from_template(GeometryScene(), "hex-prism", {"circumradius": 1000, "length_z": 1000, "panel_thickness": 12})
    scene = set_equipment(scene, "EQ_001", dims_mm=(10, 10, 10), bbox={"min": [0, 0, 0], "max": [10, 10, 10]})
    scene = set_equipment(scene, "EQ_002", dims_mm=(10, 10, 10), bbox={"min": [5, 5, 5], "max": [15, 15, 15]})

    report = check_scene(scene, scope="collisions")

    assert report["ok"] is False
    assert any(item["classification"] == "equipment_equipment" for item in report["findings"])


def test_preview_places_equipment_from_mount_when_bbox_is_absent() -> None:
    scene = set_hull_from_template(GeometryScene(), "hex-prism", {"circumradius": 1000, "length_z": 1000, "panel_thickness": 12})
    scene = set_equipment(scene, "EQ_MOUNTED", dims_mm=(20, 20, 20))
    scene = set_mount(
        scene,
        "M_EQ_MOUNTED",
        equipment_id="EQ_MOUNTED",
        face_id="FR_CABIN_A_END_NEG_Z_INNER",
        uv=(100.0, 100.0),
        footprint_rect=(30.0, 30.0),
    )

    equipment_ops = [op for op in _preview_operations(scene) if op.get("equipment_id") == "EQ_MOUNTED"]

    assert len(equipment_ops) == 1
    assert equipment_ops[0]["placement_source"] == "mount"
    assert equipment_ops[0]["translate"] == [100.0, -100.0, -510.0]


def test_thermal_and_simulation_selection_must_reference_face_regions() -> None:
    scene = set_hull_from_template(GeometryScene(), "hex-prism", {"circumradius": 1000, "length_z": 1000, "panel_thickness": 12})
    scene.thermal_boundaries["TB_BAD"] = ThermalBoundaryDef(id="TB_BAD", face_region_ids=["PANEL_SIDE_00"])
    scene.simulation_selections["SIM_BAD"] = SimulationSelectionDef(id="SIM_BAD", face_region_ids=["SURF_SIDE_00"])

    report = check_scene(scene, scope="all")

    assert report["ok"] is False
    assert any(item["scope"] == "thermal_boundary" and item["classification"] == "references_panel_or_surface_id" for item in report["findings"])
    assert any(item["scope"] == "simulation_selection" and item["classification"] == "references_panel_or_surface_id" for item in report["findings"])
