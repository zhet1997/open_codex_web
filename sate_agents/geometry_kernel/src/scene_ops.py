"""Design-level operations for GeometryScene."""

from __future__ import annotations

from typing import Any

from model import (
    ContactPatchDef,
    EquipmentDef,
    ExactGeometryDef,
    GeometryScene,
    MountDef,
    OpeningDef,
    ProxyGeometryDef,
    ThermalDef,
)
from normalize import normalize_scene
from templates import build_scene_from_template


def create_empty_scene() -> GeometryScene:
    return GeometryScene()


def resolve_face_id(scene: GeometryScene, face_or_alias: str) -> str:
    return scene.aliases.get(face_or_alias, face_or_alias)


def set_hull_from_template(scene: GeometryScene, template_id: str, params: dict[str, Any]) -> GeometryScene:
    return build_scene_from_template(scene, template_id, params)


def set_face(scene: GeometryScene, face_id: str, *, mountable: bool | None = None, alias: str | None = None, tags: list[str] | None = None) -> GeometryScene:
    normalized = normalize_scene(scene)
    normalized_id = resolve_face_id(normalized, face_id)
    face = normalized.face_regions.get(normalized_id)
    if face is None:
        raise ValueError(f"unknown face region: {face_id}")
    source_face = scene.face_regions.get(face.id)
    if source_face is None:
        source_face = face
        scene.face_regions[face.id] = source_face
    if mountable is not None:
        source_face.mountable = mountable
    if alias is not None:
        source_face.aliases = sorted(set([*source_face.aliases, alias]))
        scene.aliases[alias] = source_face.id
    if tags is not None:
        source_face.tags = tags
    return normalize_scene(scene)


def set_equipment(
    scene: GeometryScene,
    equipment_id: str,
    *,
    dims_mm: tuple[float, float, float],
    category: str = "general",
    name: str = "",
    mass_kg: float | None = None,
    power_W: float | None = None,
    bbox: dict[str, list[float]] | None = None,
    exact_step: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> GeometryScene:
    scene.equipment[equipment_id] = EquipmentDef(
        id=equipment_id,
        name=name or equipment_id,
        category=category,
        proxy_geometry=ProxyGeometryDef(shape="box", dims_mm=dims_mm, bbox=bbox),
        exact_geometry=ExactGeometryDef(step=exact_step) if exact_step else None,
        thermal=ThermalDef(power_W=power_W, mass_kg=mass_kg),
        metadata=metadata or {},
    )
    return scene


def set_mount(
    scene: GeometryScene,
    mount_id: str,
    *,
    equipment_id: str,
    face_id: str,
    uv: tuple[float, float],
    rotation_deg: float = 0.0,
    footprint_rect: tuple[float, float] = (1.0, 1.0),
    offset_mm: float = 0.0,
    metadata: dict[str, Any] | None = None,
) -> GeometryScene:
    normalized = normalize_scene(scene)
    target_face_id = resolve_face_id(normalized, face_id)
    if target_face_id not in normalized.face_regions:
        raise ValueError(f"unknown face region or alias: {face_id}")
    scene.mounts[mount_id] = MountDef(
        id=mount_id,
        mounted_entity_id=equipment_id,
        target_face_region_id=target_face_id,
        mount_uv=uv,
        in_plane_rotation_deg=rotation_deg,
        offset_mm=offset_mm,
        contact_patch=ContactPatchDef(patch_type="rect", size_mm=footprint_rect),
        metadata=metadata or {},
    )
    return normalize_scene(scene)


def set_opening(scene: GeometryScene, opening_id: str, *, opening_type: str, panel_id: str, center_uv: tuple[float, float], radius_mm: float | None = None, size_mm: tuple[float, float] | None = None, purpose: str = "clearance") -> GeometryScene:
    scene.openings[opening_id] = OpeningDef(
        id=opening_id,
        opening_type=opening_type,  # type: ignore[arg-type]
        panel_id=panel_id,
        center_uv=center_uv,
        radius_mm=radius_mm,
        size_mm=size_mm,
        purpose=purpose,
    )
    return scene


def delete_entity(scene: GeometryScene, *, kind: str, entity_id: str) -> GeometryScene:
    stores = {
        "equipment": scene.equipment,
        "mount": scene.mounts,
        "opening": scene.openings,
        "alias": scene.aliases,
    }
    if kind not in stores:
        raise ValueError(f"unsupported delete kind: {kind}")
    if kind == "equipment":
        referencing = [mount.id for mount in scene.mounts.values() if mount.mounted_entity_id == entity_id]
        if referencing:
            raise ValueError(f"equipment {entity_id} is still referenced by mounts: {referencing}")
    stores[kind].pop(entity_id, None)
    return normalize_scene(scene)
