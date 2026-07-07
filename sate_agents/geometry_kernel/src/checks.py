"""Validation and lightweight geometry checks for GeometryScene."""

from __future__ import annotations

from dataclasses import asdict
import math
from typing import Any

from model import BoundaryDef, GeometryScene, LoopDef
from normalize import normalize_scene


def check_scene(scene: GeometryScene, scope: str = "all") -> dict[str, Any]:
    normalized = normalize_scene(scene)
    findings: list[dict[str, Any]] = []

    if scope == "all":
        findings.extend(_check_boundaries(normalized))
        findings.extend(_check_face_regions(normalized))
        findings.extend(_check_panels(normalized))
    if scope in ("all", "mounts"):
        findings.extend(_check_mounts(normalized))
    if scope in ("all", "collisions"):
        findings.extend(_check_equipment_collisions(normalized))
        findings.extend(_check_compartment_bounds(normalized))
    if scope in ("all", "openings"):
        findings.extend(_check_openings(normalized))
    if scope == "all":
        findings.extend(_check_face_region_references(normalized, "thermal_boundary", normalized.thermal_boundaries.values()))
        findings.extend(_check_face_region_references(normalized, "simulation_selection", normalized.simulation_selections.values()))

    errors = [item for item in findings if item.get("severity") == "error"]
    return {
        "schema_version": "geometry_scene_checks/1.1",
        "ok": len(errors) == 0,
        "scope": scope,
        "summary": {
            "errors": len(errors),
            "warnings": sum(1 for item in findings if item.get("severity") == "warning"),
            "findings": len(findings),
        },
        "findings": findings,
    }


def _check_boundaries(scene: GeometryScene) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for boundary in scene.boundaries.values():
        if boundary.surface_id not in scene.surfaces:
            findings.append(_finding("boundary", "missing_surface", "error", boundary_id=boundary.id, surface_id=boundary.surface_id))
        if boundary.coordinate_space != "surface_uv":
            findings.append(_finding("boundary", "unsupported_coordinate_space", "error", boundary_id=boundary.id, coordinate_space=boundary.coordinate_space))
        if boundary.outer_loop is None:
            findings.append(_finding("boundary", "missing_outer_loop", "error", boundary_id=boundary.id))
            continue
        findings.extend(_check_loop(boundary, boundary.outer_loop, "outer_loop"))
        if _polygon_self_intersects(boundary.outer_loop):
            findings.append(_finding("boundary", "outer_loop_self_intersection", "error", boundary_id=boundary.id))
        for index, inner in enumerate(boundary.inner_loops):
            findings.extend(_check_loop(boundary, inner, f"inner_loop[{index}]"))
            if not _loop_inside(boundary.outer_loop, inner):
                findings.append(_finding("boundary", "inner_loop_outside_outer_loop", "error", boundary_id=boundary.id, loop_index=index))
    return findings


def _check_loop(boundary: BoundaryDef, loop: LoopDef, loop_role: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if not loop.vertices:
        return [_finding("boundary", "loop_missing_vertices", "error", boundary_id=boundary.id, loop=loop_role)]
    if not loop.edges:
        return [_finding("boundary", "loop_missing_edges", "error", boundary_id=boundary.id, loop=loop_role)]
    for vertex_id, vertex in loop.vertices.items():
        if not isinstance(vertex.uv, tuple) or len(vertex.uv) != 2:
            findings.append(_finding("boundary", "vertex_missing_uv", "error", boundary_id=boundary.id, vertex_id=vertex_id))
    previous_to = None
    first_from = None
    for edge in loop.edges:
        if edge.from_vertex not in loop.vertices:
            findings.append(_finding("boundary", "edge_from_missing", "error", boundary_id=boundary.id, edge_id=edge.id, vertex_id=edge.from_vertex))
            continue
        if edge.to_vertex not in loop.vertices:
            findings.append(_finding("boundary", "edge_to_missing", "error", boundary_id=boundary.id, edge_id=edge.id, vertex_id=edge.to_vertex))
            continue
        if first_from is None:
            first_from = edge.from_vertex
        if previous_to is not None and edge.from_vertex != previous_to:
            findings.append(_finding("boundary", "edge_chain_break", "error", boundary_id=boundary.id, edge_id=edge.id, expected_from=previous_to, actual_from=edge.from_vertex))
        previous_to = edge.to_vertex
        start = loop.vertices[edge.from_vertex].uv
        end = loop.vertices[edge.to_vertex].uv
        if edge.curve.curve_type == "line":
            if _distance(start, end) <= 1e-9:
                findings.append(_finding("boundary", "line_edge_degenerate", "error", boundary_id=boundary.id, edge_id=edge.id))
        elif edge.curve.curve_type == "arc":
            curve = edge.curve
            if curve.center_uv is None or curve.radius_mm is None or curve.direction not in {"cw", "ccw"} or curve.sweep_deg is None:
                findings.append(_finding("boundary", "arc_missing_parameters", "error", boundary_id=boundary.id, edge_id=edge.id))
            else:
                start_radius = _distance(start, curve.center_uv)
                end_radius = _distance(end, curve.center_uv)
                if abs(start_radius - curve.radius_mm) > 1e-6 or abs(end_radius - curve.radius_mm) > 1e-6:
                    findings.append(_finding("boundary", "arc_endpoint_radius_mismatch", "error", boundary_id=boundary.id, edge_id=edge.id))
                if curve.sweep_deg <= 0 or curve.sweep_deg > 360:
                    findings.append(_finding("boundary", "arc_invalid_sweep", "error", boundary_id=boundary.id, edge_id=edge.id, sweep_deg=curve.sweep_deg))
        else:
            findings.append(_finding("boundary", "unsupported_curve_type", "error", boundary_id=boundary.id, edge_id=edge.id, curve_type=edge.curve.curve_type))
    if previous_to != first_from:
        findings.append(_finding("boundary", "loop_not_closed", "error", boundary_id=boundary.id, loop=loop_role, first=first_from, last=previous_to))
    return findings


def _check_face_regions(scene: GeometryScene) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for face in scene.face_regions.values():
        surface = scene.surfaces.get(face.surface_id)
        panel = scene.panels.get(face.panel_id)
        boundary = scene.boundaries.get(face.boundary_id)
        if surface is None:
            findings.append(_finding("face_region", "missing_surface", "error", face_region_id=face.id, surface_id=face.surface_id))
        if panel is None:
            findings.append(_finding("face_region", "missing_panel", "error", face_region_id=face.id, panel_id=face.panel_id))
        if boundary is None:
            findings.append(_finding("face_region", "missing_boundary", "error", face_region_id=face.id, boundary_id=face.boundary_id))
        elif boundary.surface_id != face.surface_id:
            findings.append(_finding("face_region", "boundary_surface_mismatch", "error", face_region_id=face.id, boundary_id=boundary.id, boundary_surface_id=boundary.surface_id, surface_id=face.surface_id))
        if face.cabin_id is not None and face.cabin_id not in scene.compartments:
            findings.append(_finding("face_region", "missing_cabin", "error", face_region_id=face.id, cabin_id=face.cabin_id))
        if face.surface_side not in {"+N", "-N"}:
            findings.append(_finding("face_region", "invalid_surface_side", "error", face_region_id=face.id, surface_side=face.surface_side))
        if not isinstance(face.mountable, bool):
            findings.append(_finding("face_region", "invalid_mountable", "error", face_region_id=face.id))
    return findings


def _check_panels(scene: GeometryScene) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for panel in scene.panels.values():
        surface = scene.surfaces.get(panel.surface_id)
        boundary = scene.boundaries.get(panel.boundary_id)
        if panel.thickness.value_mm <= 0:
            findings.append(_finding("panel", "invalid_thickness", "error", panel_id=panel.id, thickness_mm=panel.thickness.value_mm))
        if surface is None:
            findings.append(_finding("panel", "missing_surface", "error", panel_id=panel.id, surface_id=panel.surface_id))
        if boundary is None:
            findings.append(_finding("panel", "missing_boundary", "error", panel_id=panel.id, boundary_id=panel.boundary_id))
        elif boundary.surface_id != panel.surface_id:
            findings.append(_finding("panel", "boundary_surface_mismatch", "error", panel_id=panel.id, boundary_id=boundary.id))
        elif surface and surface.surface_type == "plane" and _loop_area(boundary.outer_loop) <= 0:
            findings.append(_finding("panel", "non_positive_panel_area", "error", panel_id=panel.id, boundary_id=boundary.id))
    return findings


def _check_mounts(scene: GeometryScene) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for mount in scene.mounts.values():
        equipment = scene.equipment.get(mount.mounted_entity_id)
        face = scene.face_regions.get(mount.target_face_region_id)
        if equipment is None:
            findings.append(_finding("mounts", "missing_equipment", "error", mount_id=mount.id, equipment_id=mount.mounted_entity_id))
        if face is None:
            findings.append(_finding("mounts", "missing_face_region", "error", mount_id=mount.id, face_region_id=mount.target_face_region_id))
        elif not face.mountable:
            findings.append(_finding("mounts", "face_not_mountable", "error", mount_id=mount.id, face_region_id=face.id))
        elif not _mount_patch_inside_face(scene, mount, face):
            findings.append(_finding("mounts", "footprint_outside_boundary", "error", mount_id=mount.id, face_region_id=face.id, mount_uv=list(mount.mount_uv)))
        if mount.contact_patch.patch_type not in {"rect", "rectangle_uv"}:
            findings.append(_finding("mounts", "unsupported_contact_patch", "error", mount_id=mount.id, patch=asdict(mount.contact_patch)))
    return findings


def _check_equipment_collisions(scene: GeometryScene) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    items = list(scene.equipment.values())
    for left_index, left in enumerate(items):
        if left.metadata.get("collision_check") == "skip_legacy_catch_proxy":
            continue
        left_bbox = _equipment_bbox(left)
        if left_bbox is None:
            continue
        for right in items[left_index + 1:]:
            if right.metadata.get("collision_check") == "skip_legacy_catch_proxy":
                continue
            right_bbox = _equipment_bbox(right)
            if right_bbox is None:
                continue
            if _bbox_intersects(left_bbox, right_bbox):
                findings.append(_finding("collisions", "equipment_equipment", "error", relation="equipment-equipment", equipment_id=left.id, other_equipment_id=right.id))
    return findings


def _check_compartment_bounds(scene: GeometryScene) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for mount in scene.mounts.values():
        face = scene.face_regions.get(mount.target_face_region_id)
        equipment = scene.equipment.get(mount.mounted_entity_id)
        if face is None or equipment is None or face.cabin_id is None:
            continue
        compartment = scene.compartments.get(face.cabin_id)
        equipment_bbox = _equipment_bbox(equipment)
        if compartment is None or equipment_bbox is None or not compartment.bbox:
            continue
        if not _bbox_contains(compartment.bbox, equipment_bbox):
            findings.append(_finding("collisions", "equipment_compartment_boundary", "warning", relation="equipment-compartment boundary", equipment_id=equipment.id, compartment_id=compartment.id))
    return findings


def _check_openings(scene: GeometryScene) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for opening in scene.openings.values():
        if opening.panel_id not in scene.panels:
            findings.append(_finding("openings", "missing_panel", "error", opening_id=opening.id, panel_id=opening.panel_id))
        if opening.opening_type == "circle" and not opening.radius_mm:
            findings.append(_finding("openings", "missing_radius", "error", opening_id=opening.id))
        if opening.opening_type == "rect" and not opening.size_mm:
            findings.append(_finding("openings", "missing_rect_size", "error", opening_id=opening.id))
    return findings


def _check_face_region_references(scene: GeometryScene, entity: str, items) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for item in items:
        face_region_ids = getattr(item, "face_region_ids", [])
        if not face_region_ids:
            findings.append(_finding(entity, "missing_face_region_ids", "error", id=item.id))
        for face_region_id in face_region_ids:
            if face_region_id not in scene.face_regions:
                classification = "references_panel_or_surface_id" if face_region_id in scene.panels or face_region_id in scene.surfaces else "missing_face_region"
                findings.append(_finding(entity, classification, "error", id=item.id, face_region_id=face_region_id))
    return findings


def _mount_patch_inside_face(scene: GeometryScene, mount, face) -> bool:
    boundary = scene.boundaries.get(face.boundary_id)
    if boundary is None or boundary.outer_loop is None:
        return False
    width, height = mount.contact_patch.size_mm
    u, v = mount.mount_uv
    points = [
        (u - width / 2.0, v - height / 2.0),
        (u + width / 2.0, v - height / 2.0),
        (u + width / 2.0, v + height / 2.0),
        (u - width / 2.0, v + height / 2.0),
    ]
    return all(_point_in_loop(point, boundary.outer_loop) for point in points)


def _equipment_bbox(equipment) -> dict[str, list[float]] | None:
    bbox = equipment.proxy_geometry.bbox
    if not bbox:
        return None
    minimum = bbox.get("min")
    maximum = bbox.get("max")
    if not isinstance(minimum, list) or not isinstance(maximum, list) or len(minimum) != 3 or len(maximum) != 3:
        return None
    return {"min": [float(v) for v in minimum], "max": [float(v) for v in maximum]}


def _bbox_intersects(left: dict[str, list[float]], right: dict[str, list[float]]) -> bool:
    for axis in range(3):
        if left["max"][axis] <= right["min"][axis] or right["max"][axis] <= left["min"][axis]:
            return False
    return True


def _bbox_contains(outer: dict[str, list[float]], inner: dict[str, list[float]]) -> bool:
    return all(outer["min"][axis] <= inner["min"][axis] and inner["max"][axis] <= outer["max"][axis] for axis in range(3))


def _loop_points(loop: LoopDef | None) -> list[tuple[float, float]]:
    if loop is None:
        return []
    points: list[tuple[float, float]] = []
    for edge in loop.edges:
        vertex = loop.vertices.get(edge.from_vertex)
        if vertex is None:
            return []
        points.append(vertex.uv)
    return points


def _loop_area(loop: LoopDef | None) -> float:
    points = _loop_points(loop)
    if len(points) < 3:
        return 0.0
    area = 0.0
    for index, current in enumerate(points):
        nxt = points[(index + 1) % len(points)]
        area += current[0] * nxt[1] - nxt[0] * current[1]
    return abs(area) / 2.0


def _polygon_self_intersects(loop: LoopDef) -> bool:
    points = _loop_points(loop)
    if len(points) < 4:
        return False
    segments = list(zip(points, points[1:] + points[:1]))
    for i, seg_a in enumerate(segments):
        for j, seg_b in enumerate(segments):
            if abs(i - j) <= 1 or {i, j} == {0, len(segments) - 1}:
                continue
            if _segments_intersect(seg_a[0], seg_a[1], seg_b[0], seg_b[1]):
                return True
    return False


def _loop_inside(outer: LoopDef, inner: LoopDef) -> bool:
    return all(_point_in_loop(point, outer) for point in _loop_points(inner))


def _point_in_loop(point: tuple[float, float], loop: LoopDef) -> bool:
    points = _loop_points(loop)
    inside = False
    x, y = point
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]
        if _point_on_segment(point, a, b):
            continue
        if ((a[1] > y) != (b[1] > y)) and (x < (b[0] - a[0]) * (y - a[1]) / ((b[1] - a[1]) or 1e-12) + a[0]):
            inside = not inside
    return inside


def _segments_intersect(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float], d: tuple[float, float]) -> bool:
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def _point_on_segment(point: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> bool:
    cross = (point[1] - a[1]) * (b[0] - a[0]) - (point[0] - a[0]) * (b[1] - a[1])
    if abs(cross) > 1e-9:
        return False
    return min(a[0], b[0]) - 1e-9 <= point[0] <= max(a[0], b[0]) + 1e-9 and min(a[1], b[1]) - 1e-9 <= point[1] <= max(a[1], b[1]) + 1e-9


def _distance(left: tuple[float, float], right: tuple[float, float]) -> float:
    return math.hypot(left[0] - right[0], left[1] - right[1])


def _finding(scope: str, classification: str, severity: str, **extra: Any) -> dict[str, Any]:
    return {"scope": scope, "classification": classification, "severity": severity, **extra}
