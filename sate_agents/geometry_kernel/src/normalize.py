"""Normalize GeometryScene design intent into registry data."""

from __future__ import annotations

from copy import deepcopy

from model import FaceRegionDef, GeometryScene


def normalize_scene(scene: GeometryScene) -> GeometryScene:
    normalized = deepcopy(scene)
    normalized.aliases = dict(normalized.aliases)
    normalized.derived.warnings = []

    for face in normalized.face_regions.values():
        for alias in face.aliases:
            normalized.aliases[alias] = face.id

    # Legacy requested_face_regions are still accepted for old scenes, but new
    # templates and converters should write first-class FaceRegion objects.
    for index, request in enumerate(normalized.requested_face_regions.values(), start=1):
        panel = normalized.panels.get(request.panel_id)
        if panel is None:
            normalized.derived.warnings.append({
                "code": "requested_face_panel_missing",
                "requested_face_region_id": request.id,
                "panel_id": request.panel_id,
            })
            continue
        if request.id in normalized.face_regions:
            continue
        boundary_id = panel.boundary_id
        face_id = request.id if request.id.startswith("FR_") else _face_region_id(request, index)
        face = FaceRegionDef(
            id=face_id,
            surface_id=panel.surface_id,
            panel_id=panel.id,
            boundary_id=boundary_id,
            cabin_id=request.compartment_id,
            surface_side="-N" if request.side == "inner" else "+N",
            side_role=request.side,
            mountable=request.mountable,
            requested_region_id=request.id,
            aliases=[request.alias] if request.alias else [],
            tags=list(request.tags),
            metadata=dict(request.metadata),
        )
        normalized.face_regions[face.id] = face
        if request.alias:
            normalized.aliases[request.alias] = face.id

    normalized.derived.registry = build_registry(normalized)
    return normalized


def build_registry(scene: GeometryScene) -> dict[str, object]:
    return {
        "schema_version": "geometry_scene_registry/1.1",
        "counts": {
            "surfaces": len(scene.surfaces),
            "boundaries": len(scene.boundaries),
            "panels": len(scene.panels),
            "compartments": len(scene.compartments),
            "face_regions": len(scene.face_regions),
            "equipment": len(scene.equipment),
            "mounts": len(scene.mounts),
            "openings": len(scene.openings),
            "thermal_boundaries": len(scene.thermal_boundaries),
            "simulation_selections": len(scene.simulation_selections),
        },
        "entities": [
            {"id": item.id, "kind": "surface", "surface_type": item.surface_type}
            for item in scene.surfaces.values()
        ] + [
            {"id": item.id, "kind": "boundary", "surface_id": item.surface_id, "role": item.role}
            for item in scene.boundaries.values()
        ] + [
            {"id": item.id, "kind": "panel", "surface_id": item.surface_id, "boundary_id": item.boundary_id}
            for item in scene.panels.values()
        ] + [
            {
                "id": item.id,
                "kind": "face_region",
                "panel_id": item.panel_id,
                "boundary_id": item.boundary_id,
                "cabin_id": item.cabin_id,
                "mountable": item.mountable,
            }
            for item in scene.face_regions.values()
        ] + [
            {"id": item.id, "kind": "equipment", "category": item.category}
            for item in scene.equipment.values()
        ] + [
            {"id": item.id, "kind": "thermal_boundary", "face_region_ids": list(item.face_region_ids)}
            for item in scene.thermal_boundaries.values()
        ] + [
            {"id": item.id, "kind": "simulation_selection", "face_region_ids": list(item.face_region_ids)}
            for item in scene.simulation_selections.values()
        ],
        "aliases": dict(scene.aliases),
    }


def _face_region_id(request, index: int) -> str:
    compartment = request.compartment_id or "GLOBAL"
    suffix = f"{index:03d}"
    base = f"FR_{compartment}_{request.panel_id}_{request.side}_{suffix}"
    return base.replace("PANEL_", "").replace("__", "_").upper()
