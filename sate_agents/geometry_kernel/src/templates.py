"""GeometryScene template builders."""

from __future__ import annotations

import math
from typing import Any, Callable

from model import (
    BoundaryDef,
    CompartmentDef,
    CurveDef,
    EdgeDef,
    FaceRegionDef,
    GeometryScene,
    LoopDef,
    PanelDef,
    SolidizationDef,
    SurfaceDef,
    SurfaceFrameDef,
    ThicknessDef,
    VertexDef,
)
from normalize import normalize_scene


TemplateBuilder = Callable[[GeometryScene, dict[str, Any]], GeometryScene]


TEMPLATE_REGISTRY: dict[str, TemplateBuilder] = {}


def register_template(template_id: str) -> Callable[[TemplateBuilder], TemplateBuilder]:
    def decorator(builder: TemplateBuilder) -> TemplateBuilder:
        TEMPLATE_REGISTRY[template_id] = builder
        return builder

    return decorator


def build_scene_from_template(scene: GeometryScene, template_id: str, params: dict[str, Any]) -> GeometryScene:
    normalized_id = template_id.replace("_", "-").lower()
    builder = TEMPLATE_REGISTRY.get(normalized_id)
    if builder is None:
        raise ValueError(f"unknown hull template: {template_id}")
    return builder(scene, params)


@register_template("hex-prism")
def build_regular_hex_prism_scene(scene: GeometryScene, params: dict[str, Any]) -> GeometryScene:
    side_length = float(params.get("hexagon_side_length_mm") or params.get("circumradius") or 1000.0)
    circumradius = float(params.get("circumradius") or params.get("circumradius_mm") or side_length)
    axis_length = float(params.get("length_z") or params.get("axis_length_mm") or 1000.0)
    panel_thickness = float(params.get("panel_thickness") or params.get("panel_thickness_mm") or 12.0)
    partition_thickness = float(params.get("partition_thickness_mm") or 10.0)
    half_z = axis_length / 2.0

    scene.surfaces.clear()
    scene.boundaries.clear()
    scene.panels.clear()
    scene.compartments.clear()
    scene.requested_face_regions.clear()
    scene.face_regions.clear()
    scene.aliases.clear()
    scene.openings.clear()
    scene.joints.clear()

    vertices_xy = [
        (circumradius * math.cos(math.radians(60 * i)), circumradius * math.sin(math.radians(60 * i)))
        for i in range(6)
    ]

    scene.compartments["CABIN_A"] = CompartmentDef(
        id="CABIN_A",
        label="Cabin A",
        bbox={"min": [-circumradius, -circumradius, -half_z], "max": [circumradius, circumradius, 0.0]},
        metadata={"partition_id": "PARTITION_Z0", "side": "negative"},
    )
    scene.compartments["CABIN_B"] = CompartmentDef(
        id="CABIN_B",
        label="Cabin B",
        bbox={"min": [-circumradius, -circumradius, 0.0], "max": [circumradius, circumradius, half_z]},
        metadata={"partition_id": "PARTITION_Z0", "side": "positive"},
    )

    for index, (start, end) in enumerate(zip(vertices_xy, vertices_xy[1:] + vertices_xy[:1])):
        side = f"{index:02d}"
        surface_id = f"SURF_SIDE_{side}"
        panel_id = f"PANEL_SIDE_{side}"
        full_boundary_id = f"B_SIDE_{side}_FULL"
        cabin_a_boundary_id = f"B_SIDE_{side}_CABIN_A"
        cabin_b_boundary_id = f"B_SIDE_{side}_CABIN_B"

        u_axis = _unit((end[0] - start[0], end[1] - start[1], 0.0))
        origin = (start[0], start[1], 0.0)
        normal = _unit((start[0] + end[0], start[1] + end[1], 0.0))
        scene.surfaces[surface_id] = SurfaceDef(
            id=surface_id,
            surface_type="plane",
            frame=SurfaceFrameDef(
                origin_3d=_round3(origin),
                u_axis_3d=_round3(u_axis),
                v_axis_3d=(0.0, 0.0, 1.0),
                normal_axis_3d=_round3(normal),
            ),
            source={"kind": "regular_hex_prism_side", "primitive_id": "HEX_PRISM_BODY", "side_index": index},
            uv_domain_hint={"u_min_mm": 0.0, "u_max_mm": side_length, "v_min_mm": -half_z, "v_max_mm": half_z},
        )
        scene.boundaries[full_boundary_id] = _rect_boundary(full_boundary_id, surface_id, 0.0, side_length, -half_z, half_z, "physical_panel_full_boundary")
        scene.boundaries[cabin_a_boundary_id] = _rect_boundary(cabin_a_boundary_id, surface_id, 0.0, side_length, -half_z, 0.0, "face_region_boundary")
        scene.boundaries[cabin_b_boundary_id] = _rect_boundary(cabin_b_boundary_id, surface_id, 0.0, side_length, 0.0, half_z, "face_region_boundary")
        scene.panels[panel_id] = PanelDef(
            id=panel_id,
            panel_type="flat",
            role="outer_shell_side_panel",
            surface_id=surface_id,
            boundary_id=full_boundary_id,
            material_id="AL_7075_T6",
            thickness=ThicknessDef(value_mm=panel_thickness, mode="symmetric"),
            solidization=SolidizationDef(split_face_regions_do_not_split_solid=True),
        )
        _add_face_region(scene, f"FR_CABIN_A_SIDE_{side}_INNER", surface_id, panel_id, cabin_a_boundary_id, "CABIN_A", "-N", "inner", [f"CABIN_A_S{index + 1}", f"CABIN_A_SIDE_{side}_INNER"])
        _add_face_region(scene, f"FR_CABIN_B_SIDE_{side}_INNER", surface_id, panel_id, cabin_b_boundary_id, "CABIN_B", "-N", "inner", [f"CABIN_B_S{index + 1}", f"CABIN_B_SIDE_{side}_INNER"])

    hex_uv = [(x, -y) for x, y in vertices_xy]
    scene.surfaces["SURF_END_NEG_Z"] = SurfaceDef(
        id="SURF_END_NEG_Z",
        surface_type="plane",
        frame=SurfaceFrameDef((0.0, 0.0, -half_z), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0)),
        source={"kind": "regular_hex_prism_end", "primitive_id": "HEX_PRISM_BODY", "end": "negative_z"},
    )
    scene.surfaces["SURF_END_POS_Z"] = SurfaceDef(
        id="SURF_END_POS_Z",
        surface_type="plane",
        frame=SurfaceFrameDef((0.0, 0.0, half_z), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        source={"kind": "regular_hex_prism_end", "primitive_id": "HEX_PRISM_BODY", "end": "positive_z"},
    )
    scene.surfaces["SURF_PARTITION_Z0"] = SurfaceDef(
        id="SURF_PARTITION_Z0",
        surface_type="plane",
        frame=SurfaceFrameDef((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        source={"kind": "partition_plane", "partition_id": "PARTITION_Z0"},
    )

    scene.boundaries["B_END_NEG_Z_FULL"] = _polygon_boundary("B_END_NEG_Z_FULL", "SURF_END_NEG_Z", hex_uv, "physical_panel_full_boundary")
    scene.boundaries["B_END_POS_Z_FULL"] = _polygon_boundary("B_END_POS_Z_FULL", "SURF_END_POS_Z", vertices_xy, "physical_panel_full_boundary")
    scene.boundaries["B_PARTITION_Z0_FULL"] = _polygon_boundary("B_PARTITION_Z0_FULL", "SURF_PARTITION_Z0", vertices_xy, "physical_panel_full_boundary")
    scene.boundaries["B_EXAMPLE_CIRCULAR_LOOP_TWO_ARCS"] = _two_arc_boundary("B_EXAMPLE_CIRCULAR_LOOP_TWO_ARCS", "SURF_PARTITION_Z0")

    for panel_id, surface_id, boundary_id, role, thickness in (
        ("PANEL_END_NEG_Z", "SURF_END_NEG_Z", "B_END_NEG_Z_FULL", "outer_shell_end_panel", panel_thickness),
        ("PANEL_END_POS_Z", "SURF_END_POS_Z", "B_END_POS_Z_FULL", "outer_shell_end_panel", panel_thickness),
        ("PANEL_PARTITION_Z0", "SURF_PARTITION_Z0", "B_PARTITION_Z0_FULL", "internal_partition_panel", partition_thickness),
    ):
        scene.panels[panel_id] = PanelDef(
            id=panel_id,
            panel_type="flat",
            role=role,
            surface_id=surface_id,
            boundary_id=boundary_id,
            material_id="AL_7075_T6",
            thickness=ThicknessDef(value_mm=thickness, mode="symmetric"),
        )

    _add_face_region(scene, "FR_CABIN_A_END_NEG_Z_INNER", "SURF_END_NEG_Z", "PANEL_END_NEG_Z", "B_END_NEG_Z_FULL", "CABIN_A", "+N", "inner", ["CABIN_A_BOTTOM", "CABIN_A_END_NEG_Z_INNER"])
    _add_face_region(scene, "FR_CABIN_B_END_POS_Z_INNER", "SURF_END_POS_Z", "PANEL_END_POS_Z", "B_END_POS_Z_FULL", "CABIN_B", "-N", "inner", ["CABIN_B_TOP", "CABIN_B_END_POS_Z_INNER"])
    _add_face_region(scene, "FR_CABIN_A_PARTITION_Z0_SIDE", "SURF_PARTITION_Z0", "PANEL_PARTITION_Z0", "B_PARTITION_Z0_FULL", "CABIN_A", "-N", "partition_side", ["A_PARTITION"])
    _add_face_region(scene, "FR_CABIN_B_PARTITION_Z0_SIDE", "SURF_PARTITION_Z0", "PANEL_PARTITION_Z0", "B_PARTITION_Z0_FULL", "CABIN_B", "+N", "partition_side", ["B_PARTITION"])

    return normalize_scene(scene)


def _add_face_region(
    scene: GeometryScene,
    region_id: str,
    surface_id: str,
    panel_id: str,
    boundary_id: str,
    cabin_id: str,
    surface_side: str,
    side_role: str,
    aliases: list[str],
) -> None:
    scene.face_regions[region_id] = FaceRegionDef(
        id=region_id,
        surface_id=surface_id,
        panel_id=panel_id,
        boundary_id=boundary_id,
        cabin_id=cabin_id,
        surface_side=surface_side,  # type: ignore[arg-type]
        side_role=side_role,  # type: ignore[arg-type]
        mountable=True,
        aliases=aliases,
    )
    for alias in aliases:
        scene.aliases[alias] = region_id


def _rect_boundary(boundary_id: str, surface_id: str, u0: float, u1: float, v0: float, v1: float, role: str) -> BoundaryDef:
    return _polygon_boundary(boundary_id, surface_id, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], role)


def _polygon_boundary(boundary_id: str, surface_id: str, points: list[tuple[float, float]], role: str) -> BoundaryDef:
    names = [chr(ord("A") + i) for i in range(len(points))]
    vertices = {name: VertexDef(uv=_round2(point)) for name, point in zip(names, points)}
    edges = [
        EdgeDef(id=f"E_{names[i]}{names[(i + 1) % len(names)]}", from_vertex=names[i], to_vertex=names[(i + 1) % len(names)], curve=CurveDef("line"))
        for i in range(len(names))
    ]
    return BoundaryDef(
        id=boundary_id,
        surface_id=surface_id,
        role=role,
        outer_loop=LoopDef(vertices=vertices, edges=edges, winding="ccw"),
        inner_loops=[],
    )


def _two_arc_boundary(boundary_id: str, surface_id: str) -> BoundaryDef:
    return BoundaryDef(
        id=boundary_id,
        surface_id=surface_id,
        role="example_circular_boundary_not_used_by_default",
        outer_loop=LoopDef(
            vertices={"A": VertexDef((100.0, 0.0)), "B": VertexDef((-100.0, 0.0))},
            edges=[
                EdgeDef("E_A_B_ARC_CCW_180", "A", "B", CurveDef("arc", center_uv=(0.0, 0.0), radius_mm=100.0, direction="ccw", sweep_deg=180.0)),
                EdgeDef("E_B_A_ARC_CCW_180", "B", "A", CurveDef("arc", center_uv=(0.0, 0.0), radius_mm=100.0, direction="ccw", sweep_deg=180.0)),
            ],
            winding="ccw",
        ),
    )


def _unit(vector: tuple[float, float, float]) -> tuple[float, float, float]:
    length = math.sqrt(sum(value * value for value in vector))
    if length <= 0:
        return (0.0, 0.0, 0.0)
    return (vector[0] / length, vector[1] / length, vector[2] / length)


def _round3(vector: tuple[float, float, float]) -> tuple[float, float, float]:
    return (round(vector[0], 9), round(vector[1], 9), round(vector[2], 9))


def _round2(vector: tuple[float, float]) -> tuple[float, float]:
    return (round(vector[0], 9), round(vector[1], 9))
