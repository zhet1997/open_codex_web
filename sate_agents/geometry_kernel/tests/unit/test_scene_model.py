from __future__ import annotations

from geometry_kernel.model import GeometryScene, SimulationSelectionDef, ThermalBoundaryDef, scene_from_dict, scene_to_dict, surface_uv_to_3d
from geometry_kernel.scene_ops import set_equipment, set_hull_from_template, set_mount


def test_geometry_scene_round_trips_with_boundary_model() -> None:
    scene = set_hull_from_template(GeometryScene(), "hex-prism", {"circumradius": 1000, "length_z": 1000, "panel_thickness": 12})
    scene = set_equipment(scene, "EQ_001", dims_mm=(80, 60, 50), bbox={"min": [-40, -30, -275], "max": [40, 30, -225]})
    scene = set_mount(scene, "M_EQ_001", equipment_id="EQ_001", face_id="FR_CABIN_A_SIDE_00_INNER", uv=(500, -250), footprint_rect=(90, 70))
    scene.thermal_boundaries["TB_001"] = ThermalBoundaryDef(id="TB_001", face_region_ids=["FR_CABIN_A_SIDE_00_INNER"], value=120.0, units="W/m2")
    scene.simulation_selections["SIM_SEL_001"] = SimulationSelectionDef(id="SIM_SEL_001", face_region_ids=["FR_CABIN_A_SIDE_00_INNER"])

    payload = scene_to_dict(scene)
    loaded = scene_from_dict(payload)

    assert loaded.schema_version == "geometry_scene/1.1"
    assert loaded.boundaries["B_SIDE_00_FULL"].outer_loop is not None
    assert loaded.boundaries["B_SIDE_00_FULL"].outer_loop.edges[0].from_vertex == "A"
    arc_edge = payload["boundaries"]["B_EXAMPLE_CIRCULAR_LOOP_TWO_ARCS"]["outer_loop"]["edges"][0]
    assert arc_edge["curve"]["type"] == "arc"
    assert arc_edge["curve"]["center_uv"] == [0.0, 0.0]
    assert arc_edge["curve"]["radius_mm"] == 100.0
    assert arc_edge["curve"]["direction"] == "ccw"
    assert arc_edge["curve"]["sweep_deg"] == 180.0
    assert loaded.equipment["EQ_001"].proxy_geometry.dims_mm == (80, 60, 50)
    assert loaded.mounts["M_EQ_001"].contact_patch.size_mm == (90, 70)
    assert loaded.thermal_boundaries["TB_001"].face_region_ids == ["FR_CABIN_A_SIDE_00_INNER"]
    assert loaded.simulation_selections["SIM_SEL_001"].face_region_ids == ["FR_CABIN_A_SIDE_00_INNER"]
    assert loaded.aliases["CABIN_A_S1"] == "FR_CABIN_A_SIDE_00_INNER"


def test_surface_frame_maps_uv_to_3d() -> None:
    scene = set_hull_from_template(GeometryScene(), "hex-prism", {"circumradius": 1000, "length_z": 1000, "panel_thickness": 12})
    point = surface_uv_to_3d(scene.surfaces["SURF_SIDE_00"], (0.0, -500.0))

    assert point == (1000.0, 0.0, -500.0)
