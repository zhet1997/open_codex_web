"""Command-line entry point for geometry_kernel."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import runpy
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from checks import check_scene
from model import GeometryScene, scene_to_dict, surface_uv_to_3d
from normalize import normalize_scene
from preview import (
    CadQueryPreviewRequest,
    FreeCadGlbExportRequest,
    compile_cadquery_proxy_preview,
    export_freecad_glb_via_rpc,
    write_operations_glb,
)
from scene_io import (
    checks_path,
    geometry_dir,
    load_scene,
    normalized_path,
    output_paths,
    preview_glb_path,
    registry_path,
    save_scene,
    scene_path,
    write_json_atomic,
)
from scene_ops import (
    create_empty_scene,
    delete_entity,
    set_equipment,
    set_face,
    set_hull_from_template,
    set_mount,
    set_opening,
)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        payload = args.handler(args)
    except Exception as exc:
        payload = _result(args.workspace_dir, ok=False, errors=[{"message": str(exc), "type": type(exc).__name__}])
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="geometry-kernel")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scene = subparsers.add_parser("scene")
    scene_sub = scene.add_subparsers(dest="scene_command", required=True)
    _workspace(scene_sub.add_parser("sync"), handle_scene_sync)
    inspect_parser = _workspace(scene_sub.add_parser("inspect"), handle_scene_inspect)
    inspect_parser.add_argument("--view", choices=["summary", "faces", "boundaries", "panels", "equipment", "mounts", "warnings"], default="summary")

    hull = subparsers.add_parser("hull")
    hull_sub = hull.add_subparsers(dest="hull_command", required=True)
    hull_set = _workspace(hull_sub.add_parser("set"), handle_hull_set)
    hull_set.add_argument("--template", choices=["hex-prism"], required=True)
    hull_set.add_argument("--circumradius", type=float)
    hull_set.add_argument("--length-z", type=float)
    hull_set.add_argument("--panel-thickness", type=float)
    hull_set.add_argument("--central-tube-radius", type=float)
    hull_set.add_argument("--central-tube-thickness", type=float)
    hull_set.add_argument("--partition-plane", default="z=0")
    _sync_flags(hull_set)

    face = subparsers.add_parser("face")
    face_sub = face.add_subparsers(dest="face_command", required=True)
    face_set = _workspace(face_sub.add_parser("set"), handle_face_set)
    face_set.add_argument("--id", required=True)
    face_set.add_argument("--mountable", choices=["true", "false"])
    face_set.add_argument("--alias")
    face_set.add_argument("--tag", action="append", dest="tags")
    _sync_flags(face_set)

    equipment = subparsers.add_parser("equipment")
    equipment_sub = equipment.add_subparsers(dest="equipment_command", required=True)
    equipment_set = _workspace(equipment_sub.add_parser("set"), handle_equipment_set)
    equipment_set.add_argument("--id", required=True)
    equipment_set.add_argument("--shape", choices=["box"], default="box")
    equipment_set.add_argument("--dims", required=True)
    equipment_set.add_argument("--category", default="general")
    equipment_set.add_argument("--name", default="")
    equipment_set.add_argument("--mass", type=float)
    equipment_set.add_argument("--power", type=float)
    equipment_set.add_argument("--bbox")
    equipment_set.add_argument("--exact-step")
    _sync_flags(equipment_set)

    mount = subparsers.add_parser("mount")
    mount_sub = mount.add_subparsers(dest="mount_command", required=True)
    mount_set = _workspace(mount_sub.add_parser("set"), handle_mount_set)
    mount_set.add_argument("--id", required=True)
    mount_set.add_argument("--equipment", required=True)
    mount_set.add_argument("--face", required=True)
    mount_set.add_argument("--uv", required=True)
    mount_set.add_argument("--rot", type=float, default=0.0)
    mount_set.add_argument("--footprint-rect", required=True)
    mount_set.add_argument("--offset", type=float, default=0.0)
    _sync_flags(mount_set)

    opening = subparsers.add_parser("opening")
    opening_sub = opening.add_subparsers(dest="opening_command", required=True)
    opening_set = _workspace(opening_sub.add_parser("set"), handle_opening_set)
    opening_set.add_argument("--id", required=True)
    opening_set.add_argument("--type", choices=["circle", "rect"], required=True)
    opening_set.add_argument("--panel", required=True)
    opening_set.add_argument("--center-uv", required=True)
    opening_set.add_argument("--radius", type=float)
    opening_set.add_argument("--size")
    opening_set.add_argument("--purpose", default="clearance")
    _sync_flags(opening_set)

    entity = subparsers.add_parser("entity")
    entity_sub = entity.add_subparsers(dest="entity_command", required=True)
    entity_delete = _workspace(entity_sub.add_parser("delete"), handle_entity_delete)
    entity_delete.add_argument("--kind", choices=["equipment", "mount", "opening", "alias"], required=True)
    entity_delete.add_argument("--id", required=True)
    _sync_flags(entity_delete)

    check = _workspace(subparsers.add_parser("check"), handle_check)
    check.add_argument("--scope", choices=["all", "mounts", "collisions", "openings"], default="all")

    preview = _workspace(subparsers.add_parser("preview"), handle_preview)
    preview.add_argument("--mode", choices=["build", "watch"], default="build")
    preview.add_argument("--interval-sec", type=float, default=3.0)
    preview.add_argument("--once", action="store_true")
    preview.add_argument("--host")
    preview.add_argument("--port", type=int)
    return parser


def handle_scene_sync(args: argparse.Namespace) -> dict[str, Any]:
    scene = load_scene(args.workspace_dir)
    normalized = write_normalized_outputs(args.workspace_dir, scene)
    return _result(args.workspace_dir, changed_ids=[], warnings=normalized.derived.warnings)


def handle_scene_inspect(args: argparse.Namespace) -> dict[str, Any]:
    scene = normalize_scene(load_scene(args.workspace_dir))
    views: dict[str, Any] = {
        "summary": {
            "schema_version": scene.schema_version,
            "counts": scene.derived.registry.get("counts", {}),
            "outputs": output_paths(args.workspace_dir),
        },
        "faces": [scene_to_dict(face) for face in scene.face_regions.values()],
        "boundaries": [scene_to_dict(item) for item in scene.boundaries.values()],
        "panels": [scene_to_dict(item) for item in scene.panels.values()],
        "equipment": [scene_to_dict(item) for item in scene.equipment.values()],
        "mounts": [scene_to_dict(item) for item in scene.mounts.values()],
        "warnings": scene.derived.warnings,
    }
    return _result(args.workspace_dir, data=views[args.view])


def handle_hull_set(args: argparse.Namespace) -> dict[str, Any]:
    scene = _load_or_empty(args.workspace_dir)
    scene = set_hull_from_template(scene, args.template, vars(args))
    return _save_mutation(args, scene, changed_ids=list(scene.panels) + list(scene.compartments))


def handle_face_set(args: argparse.Namespace) -> dict[str, Any]:
    scene = load_scene(args.workspace_dir)
    scene = set_face(scene, args.id, mountable=_parse_bool(args.mountable), alias=args.alias, tags=args.tags)
    return _save_mutation(args, scene, changed_ids=[args.id])


def handle_equipment_set(args: argparse.Namespace) -> dict[str, Any]:
    scene = load_scene(args.workspace_dir)
    scene = set_equipment(
        scene,
        args.id,
        dims_mm=_triple(args.dims),
        category=args.category,
        name=args.name,
        mass_kg=args.mass,
        power_W=args.power,
        bbox=_parse_bbox(args.bbox) if args.bbox else None,
        exact_step=args.exact_step,
    )
    return _save_mutation(args, scene, changed_ids=[args.id])


def handle_mount_set(args: argparse.Namespace) -> dict[str, Any]:
    scene = load_scene(args.workspace_dir)
    scene = set_mount(
        scene,
        args.id,
        equipment_id=args.equipment,
        face_id=args.face,
        uv=_pair(args.uv),
        rotation_deg=args.rot,
        footprint_rect=_pair(args.footprint_rect),
        offset_mm=args.offset,
    )
    return _save_mutation(args, scene, changed_ids=[args.id])


def handle_opening_set(args: argparse.Namespace) -> dict[str, Any]:
    scene = load_scene(args.workspace_dir)
    scene = set_opening(
        scene,
        args.id,
        opening_type=args.type,
        panel_id=args.panel,
        center_uv=_pair(args.center_uv),
        radius_mm=args.radius,
        size_mm=_pair(args.size) if args.size else None,
        purpose=args.purpose,
    )
    return _save_mutation(args, scene, changed_ids=[args.id])


def handle_entity_delete(args: argparse.Namespace) -> dict[str, Any]:
    scene = delete_entity(load_scene(args.workspace_dir), kind=args.kind, entity_id=args.id)
    return _save_mutation(args, scene, changed_ids=[args.id])


def handle_check(args: argparse.Namespace) -> dict[str, Any]:
    scene = normalize_scene(load_scene(args.workspace_dir))
    report = check_scene(scene, scope=args.scope)
    write_json_atomic(checks_path(args.workspace_dir), report)
    return _result(args.workspace_dir, ok=bool(report["ok"]), data=report, errors=[] if report["ok"] else report["findings"])


def handle_preview(args: argparse.Namespace) -> dict[str, Any]:
    if args.mode == "watch" and not args.once:
        return _watch_preview(args)
    payload = build_preview(args.workspace_dir, host=args.host, port=args.port)
    success = bool(payload.get("success"))
    return _result(args.workspace_dir, ok=success, data=payload, warnings=payload.get("warnings", []), errors=[] if success else payload.get("warnings", []))


def build_preview(workspace_dir: str | Path, *, host: str | None = None, port: int | None = None) -> dict[str, Any]:
    workspace_dir = Path(workspace_dir).expanduser().resolve()
    scene = normalize_scene(load_scene(workspace_dir))
    geometry_dir(workspace_dir).mkdir(parents=True, exist_ok=True)
    step_path = geometry_dir(workspace_dir) / "live_preview.step"
    glb_path = preview_glb_path(workspace_dir)
    operations = _preview_operations(scene)
    script_payload = compile_cadquery_proxy_preview(CadQueryPreviewRequest(operations=operations, output_path=step_path))
    script_path = geometry_dir(workspace_dir) / "live_preview_cadquery.py"
    script_path.write_text(script_payload["script"], encoding="utf-8")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(script_path), run_name="__main__")
    except Exception as exc:
        return _build_direct_glb_preview(
            operations,
            step_path,
            glb_path,
            {"code": "cadquery_preview_failed_direct_glb_fallback", "message": str(exc)},
        )
    if step_path.exists():
        try:
            return export_freecad_glb_via_rpc(FreeCadGlbExportRequest(source_path=step_path, output_path=glb_path), host=host, port=port)
        except Exception as exc:
            return _build_direct_glb_preview(
                operations,
                step_path,
                glb_path,
                {"code": "freecad_glb_export_failed_direct_glb_fallback", "message": str(exc)},
            )
    return _build_direct_glb_preview(
        operations,
        step_path,
        glb_path,
        {"code": "preview_step_missing_direct_glb_fallback"},
    )


def _build_direct_glb_preview(operations: list[dict[str, Any]], step_path: Path, glb_path: Path, warning: dict[str, Any]) -> dict[str, Any]:
    try:
        payload = write_operations_glb(operations, glb_path)
    except Exception as exc:
        return {
            "success": False,
            "preview_step": str(step_path),
            "preview_glb": str(glb_path),
            "warnings": [warning, {"code": "direct_glb_preview_failed", "message": str(exc)}],
        }
    payload["preview_step"] = str(step_path)
    payload["preview_glb"] = str(glb_path)
    payload["warnings"] = [warning]
    return payload


def write_normalized_outputs(workspace_dir: str | Path, scene: GeometryScene) -> GeometryScene:
    normalized = normalize_scene(scene)
    write_json_atomic(normalized_path(workspace_dir), scene_to_dict(normalized))
    write_json_atomic(registry_path(workspace_dir), normalized.derived.registry)
    return normalized


def _save_mutation(args: argparse.Namespace, scene: GeometryScene, *, changed_ids: list[str]) -> dict[str, Any]:
    save_scene(args.workspace_dir, scene)
    warnings: list[dict[str, Any]] = []
    if not getattr(args, "no_sync", False):
        normalized = write_normalized_outputs(args.workspace_dir, scene)
        warnings.extend(normalized.derived.warnings)
    data = None
    if getattr(args, "preview", False):
        data = build_preview(args.workspace_dir)
    if data is not None and not data.get("success"):
        preview_warnings = list(data.get("warnings") or [])
        return _result(args.workspace_dir, ok=False, changed_ids=changed_ids, warnings=warnings + preview_warnings, errors=preview_warnings, data=data)
    return _result(args.workspace_dir, changed_ids=changed_ids, warnings=warnings + (list(data.get("warnings") or []) if data else []), data=data)


def _watch_preview(args: argparse.Namespace) -> dict[str, Any]:
    source = scene_path(args.workspace_dir)
    last_version: tuple[float, int] | None = None
    while True:
        stat = source.stat()
        version = (stat.st_mtime, stat.st_size)
        if version != last_version:
            build_preview(args.workspace_dir, host=args.host, port=args.port)
            last_version = version
        time.sleep(args.interval_sec)


def _preview_operations(scene: GeometryScene) -> list[dict[str, Any]]:
    operations: list[dict[str, Any]] = []
    for panel in scene.panels.values():
        surface = scene.surfaces.get(panel.surface_id)
        boundary = scene.boundaries.get(panel.boundary_id)
        if surface is None or boundary is None or boundary.outer_loop is None:
            continue
        points: list[list[float]] = []
        for edge in boundary.outer_loop.edges:
            vertex = boundary.outer_loop.vertices.get(edge.from_vertex)
            if vertex is None:
                points = []
                break
            points.append(list(surface_uv_to_3d(surface, vertex.uv)))
        if len(points) >= 3 and surface.frame is not None:
            normal = surface.frame.normal_axis_3d
            direction = -1.0 if panel.thickness.mode == "inward" else 1.0
            operations.append({
                "type": "panel",
                "points_3d": points,
                "normal_3d": [normal[0] * direction, normal[1] * direction, normal[2] * direction],
                "thickness_mm": panel.thickness.value_mm,
            })
    mounts_by_equipment = {
        mount.mounted_entity_id: mount
        for mount in scene.mounts.values()
    }
    for equipment in scene.equipment.values():
        bbox = equipment.proxy_geometry.bbox
        if bbox:
            minimum = bbox["min"]
            maximum = bbox["max"]
            size = [maximum[i] - minimum[i] for i in range(3)]
            center = [(minimum[i] + maximum[i]) / 2.0 for i in range(3)]
            placement_source = "bbox"
        else:
            size = list(equipment.proxy_geometry.dims_mm)
            center = _equipment_mount_center(scene, mounts_by_equipment.get(equipment.id), size)
            placement_source = "mount" if mounts_by_equipment.get(equipment.id) is not None else "origin"
        operations.append({"type": "box", "size": size, "translate": center, "equipment_id": equipment.id, "placement_source": placement_source})
    if not operations:
        operations.append({"type": "box", "size": [1.0, 1.0, 1.0], "translate": [0.0, 0.0, 0.0]})
    return operations


def _equipment_mount_center(scene: GeometryScene, mount: Any, size: list[float]) -> list[float]:
    if mount is None:
        return [0.0, 0.0, 0.0]
    face = scene.face_regions.get(mount.target_face_region_id)
    if face is None:
        return [0.0, 0.0, 0.0]
    surface = scene.surfaces.get(face.surface_id)
    if surface is None or surface.frame is None:
        return [0.0, 0.0, 0.0]
    origin = surface_uv_to_3d(surface, mount.mount_uv)
    normal = surface.frame.normal_axis_3d
    side = 1.0 if face.surface_side == "+N" else -1.0
    half_extent = 0.5 * sum(abs(float(normal[index])) * float(size[index]) for index in range(3))
    offset = float(getattr(mount, "offset_mm", 0.0) or 0.0)
    return [origin[index] + side * normal[index] * (half_extent + offset) for index in range(3)]


def _load_or_empty(workspace_dir: str | Path) -> GeometryScene:
    path = scene_path(workspace_dir)
    return load_scene(workspace_dir) if path.exists() else create_empty_scene()


def _workspace(parser: argparse.ArgumentParser, handler: Callable[[argparse.Namespace], dict[str, Any]]) -> argparse.ArgumentParser:
    parser.add_argument("--workspace-dir", required=True)
    parser.set_defaults(handler=handler)
    return parser


def _sync_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--no-sync", action="store_true")
    parser.add_argument("--preview", action="store_true")


def _result(workspace_dir: str | Path, *, ok: bool = True, changed_ids: list[str] | None = None, data: Any = None, warnings: list[Any] | None = None, errors: list[Any] | None = None) -> dict[str, Any]:
    payload = {
        "ok": ok,
        "workspace_dir": str(Path(workspace_dir).expanduser().resolve()),
        "changed_ids": changed_ids or [],
        "outputs": output_paths(workspace_dir),
        "warnings": warnings or [],
        "errors": errors or [],
    }
    if data is not None:
        payload["data"] = data
    return payload


def _parse_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    return value.lower() == "true"


def _pair(value: str) -> tuple[float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 2:
        raise ValueError(f"expected two comma-separated values: {value}")
    return (parts[0], parts[1])


def _triple(value: str) -> tuple[float, float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 3:
        raise ValueError(f"expected three comma-separated values: {value}")
    return (parts[0], parts[1], parts[2])


def _parse_bbox(value: str) -> dict[str, list[float]]:
    minimum_text, maximum_text = value.split(":", 1)
    return {"min": list(_triple(minimum_text)), "max": list(_triple(maximum_text))}


if __name__ == "__main__":
    raise SystemExit(main())
