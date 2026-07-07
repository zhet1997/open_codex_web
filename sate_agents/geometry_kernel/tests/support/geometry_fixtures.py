"""Fixture builders for geometry kernel development tests."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from geometry_kernel.model import (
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
from geometry_kernel.normalize import normalize_scene
from geometry_kernel.scene_io import conversion_report_path, save_scene, write_json_atomic
from geometry_kernel.scene_ops import set_equipment, set_hull_from_template, set_mount


CATCH_SPEC_RELATIVE_PATH = Path("data/input_data/thermal_catch/00_inputs/cad_build_spec.json")


@dataclass(frozen=True)
class CatchConversionFixture:
    source_spec_path: Path
    report_path: Path
    schema_version: str
    units: dict[str, str]
    components: tuple[dict[str, Any], ...]
    scene: GeometryScene
    scene_path: Path | None = None


def write_hex_prism_fixture(workspace_dir: Path | str) -> GeometryScene:
    """Write the canonical hex-prism development scene to a workspace."""

    scene = set_hull_from_template(
        GeometryScene(),
        "hex-prism",
        {
            "hexagon_side_length_mm": 1000.0,
            "circumradius": 1000.0,
            "length_z": 1000.0,
            "panel_thickness": 12.0,
            "partition_thickness_mm": 10.0,
        },
    )
    placements = [
        ("EQ_001", "FR_CABIN_A_SIDE_00_INNER", (500.0, -250.0), (80, 60, 50), (-40, -30, -275), (40, 30, -225)),
        ("EQ_002", "FR_CABIN_A_SIDE_01_INNER", (420.0, -180.0), (80, 60, 50), (-260, 210, -205), (-180, 270, -155)),
        ("EQ_003", "FR_CABIN_A_SIDE_02_INNER", (360.0, -110.0), (80, 60, 50), (-440, 210, -135), (-360, 270, -85)),
        ("EQ_004", "FR_CABIN_A_END_NEG_Z_INNER", (250.0, -150.0), (80, 60, 50), (210, -180, -470), (290, -120, -420)),
        ("EQ_005", "FR_CABIN_A_PARTITION_Z0_SIDE", (-250.0, 120.0), (80, 60, 50), (-290, 90, -60), (-210, 150, -10)),
        ("EQ_006", "FR_CABIN_B_SIDE_03_INNER", (500.0, 250.0), (80, 60, 50), (-40, -30, 225), (40, 30, 275)),
        ("EQ_007", "FR_CABIN_B_SIDE_04_INNER", (420.0, 180.0), (80, 60, 50), (180, -270, 155), (260, -210, 205)),
        ("EQ_008", "FR_CABIN_B_SIDE_05_INNER", (360.0, 110.0), (80, 60, 50), (360, -270, 85), (440, -210, 135)),
        ("EQ_009", "FR_CABIN_B_END_POS_Z_INNER", (250.0, 150.0), (80, 60, 50), (210, 120, 420), (290, 180, 470)),
        ("EQ_010", "FR_CABIN_B_PARTITION_Z0_SIDE", (250.0, -120.0), (80, 60, 50), (210, -150, 10), (290, -90, 60)),
    ]
    for equipment_id, face_id, uv, dims, minimum, maximum in placements:
        scene = set_equipment(
            scene,
            equipment_id,
            dims_mm=tuple(float(v) for v in dims),
            category="payload" if equipment_id in {"EQ_001", "EQ_006"} else "avionics",
            mass_kg=1.2,
            power_W=5.0,
            bbox={"min": list(minimum), "max": list(maximum)},
        )
        scene = set_mount(
            scene,
            f"M_{equipment_id}",
            equipment_id=equipment_id,
            face_id=face_id,
            uv=uv,
            footprint_rect=(90.0, 70.0),
        )
    save_scene(workspace_dir, scene)
    return scene


def convert_catch_build_spec(spec_path: Path | str | None = None, output_dir: Path | str | None = None) -> CatchConversionFixture:
    resolved_spec_path = Path(spec_path) if spec_path is not None else _find_catch_spec()
    resolved_spec_path = resolved_spec_path.resolve()
    resolved_output_dir = Path(output_dir).resolve() if output_dir is not None else resolved_spec_path.parent / "geometry_kernel_fixture"
    resolved_output_dir.mkdir(parents=True, exist_ok=True)

    spec = json.loads(resolved_spec_path.read_text(encoding="utf-8"))
    scene = _build_catch_scene(spec)
    scene = normalize_scene(scene)
    report = _build_conversion_report(spec, scene)
    report_path = conversion_report_path(resolved_output_dir)
    write_json_atomic(report_path, report)
    scene_path = save_scene(resolved_output_dir, scene) if output_dir is not None else None
    return CatchConversionFixture(
        source_spec_path=resolved_spec_path,
        report_path=report_path,
        schema_version=str(spec["schema_version"]),
        units=dict(spec["units"]),
        components=tuple(spec["components"]),
        scene=scene,
        scene_path=scene_path,
    )


def write_catch_conversion_fixture(output_dir: Path | str, spec_path: Path | str | None = None) -> CatchConversionFixture:
    return convert_catch_build_spec(spec_path=spec_path, output_dir=output_dir)


def _build_catch_scene(spec: dict[str, Any]) -> GeometryScene:
    scene = GeometryScene()
    envelope = spec["envelope"]
    outer = envelope["outer_bbox"]
    thickness = float(envelope.get("shell_thickness") or 10.0)
    _add_box_shell(scene, outer, thickness)
    for cabin in spec.get("cabins", []):
        scene.compartments[cabin["id"]] = CompartmentDef(id=cabin["id"], label=cabin.get("id", ""), bbox=cabin.get("bbox", {}))
    if not scene.compartments:
        scene.compartments["GLOBAL"] = CompartmentDef(id="GLOBAL", label="Global", bbox=outer)

    for component in spec["components"]:
        bbox = component["bbox"]
        size = tuple(float(bbox["max"][i]) - float(bbox["min"][i]) for i in range(3))
        thermal = component.get("thermal", {})
        real_cad = component.get("real_cad", {})
        scene = set_equipment(
            scene,
            component["id"],
            dims_mm=size,
            category=str(component.get("category") or "general"),
            name=str(component.get("display_name") or component["id"]),
            mass_kg=float(thermal["mass_kg"]) if thermal.get("mass_kg") is not None else None,
            power_W=float(thermal["power_W"]) if thermal.get("power_W") is not None else None,
            bbox={"min": list(bbox["min"]), "max": list(bbox["max"])},
            exact_step=real_cad.get("step_path"),
            metadata={
                "geometry_id": component.get("geometry_id"),
                "thermal_id": component.get("thermal_id"),
                "collision_check": "skip_legacy_catch_proxy",
            },
        )
        target = _map_legacy_install_face(component.get("mount", {}), scene)
        if target:
            center = _face_boundary_center(scene, target)
            scene = set_mount(
                scene,
                f"M_{component['id']}",
                equipment_id=component["id"],
                face_id=target,
                uv=center,
                footprint_rect=_footprint_size(component.get("mount", {}), default=(20.0, 20.0)),
                metadata={"legacy_mount": component.get("mount", {})},
            )
        else:
            scene.derived.warnings.append(_mount_warning(component, scene))
    return scene


def _add_box_shell(scene: GeometryScene, outer_bbox: dict[str, list[float]], thickness: float) -> None:
    min_x, min_y, min_z = [float(v) for v in outer_bbox["min"]]
    max_x, max_y, max_z = [float(v) for v in outer_bbox["max"]]
    specs = [
        ("XMIN", "SURF_BOX_XMIN", "PANEL_BOX_XMIN", (min_x, 0, 0), (0, 1, 0), (0, 0, 1), (-1, 0, 0), (min_y, max_y, min_z, max_z)),
        ("XMAX", "SURF_BOX_XMAX", "PANEL_BOX_XMAX", (max_x, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0), (min_y, max_y, min_z, max_z)),
        ("YMIN", "SURF_BOX_YMIN", "PANEL_BOX_YMIN", (0, min_y, 0), (1, 0, 0), (0, 0, 1), (0, -1, 0), (min_x, max_x, min_z, max_z)),
        ("YMAX", "SURF_BOX_YMAX", "PANEL_BOX_YMAX", (0, max_y, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), (min_x, max_x, min_z, max_z)),
        ("ZMIN", "SURF_BOX_ZMIN", "PANEL_BOX_ZMIN", (0, 0, min_z), (1, 0, 0), (0, 1, 0), (0, 0, -1), (min_x, max_x, min_y, max_y)),
        ("ZMAX", "SURF_BOX_ZMAX", "PANEL_BOX_ZMAX", (0, 0, max_z), (1, 0, 0), (0, 1, 0), (0, 0, 1), (min_x, max_x, min_y, max_y)),
    ]
    for label, surface_id, panel_id, origin, u_axis, v_axis, normal, domain in specs:
        boundary_id = f"B_BOX_{label}_FULL"
        face_id = f"FR_BOX_{label}_INNER"
        u0, u1, v0, v1 = domain
        scene.surfaces[surface_id] = SurfaceDef(
            id=surface_id,
            surface_type="plane",
            frame=SurfaceFrameDef(origin, u_axis, v_axis, normal),
            source={"kind": "catch_box_shell", "side": label},
        )
        scene.boundaries[boundary_id] = _rect_boundary(boundary_id, surface_id, u0, u1, v0, v1)
        scene.panels[panel_id] = PanelDef(
            id=panel_id,
            panel_type="flat",
            surface_id=surface_id,
            boundary_id=boundary_id,
            thickness=ThicknessDef(value_mm=thickness),
            solidization=SolidizationDef(),
        )
        scene.face_regions[face_id] = FaceRegionDef(
            id=face_id,
            surface_id=surface_id,
            panel_id=panel_id,
            boundary_id=boundary_id,
            cabin_id=None,
            surface_side="-N",
            side_role="inner",
            mountable=True,
            aliases=[f"BOX_{label}_INNER"],
        )
        scene.aliases[f"BOX_{label}_INNER"] = face_id


def _rect_boundary(boundary_id: str, surface_id: str, u0: float, u1: float, v0: float, v1: float) -> BoundaryDef:
    vertices = {
        "A": VertexDef((u0, v0)),
        "B": VertexDef((u1, v0)),
        "C": VertexDef((u1, v1)),
        "D": VertexDef((u0, v1)),
    }
    edges = [
        EdgeDef("E_AB", "A", "B", CurveDef("line")),
        EdgeDef("E_BC", "B", "C", CurveDef("line")),
        EdgeDef("E_CD", "C", "D", CurveDef("line")),
        EdgeDef("E_DA", "D", "A", CurveDef("line")),
    ]
    return BoundaryDef(id=boundary_id, surface_id=surface_id, role="physical_panel_full_boundary", outer_loop=LoopDef(vertices, edges))


def _map_legacy_install_face(mount: dict[str, Any], scene: GeometryScene) -> str | None:
    raw = str(mount.get("install_face_id") or "").lower()
    candidates = {
        "xmin": "FR_BOX_XMIN_INNER",
        "xmax": "FR_BOX_XMAX_INNER",
        "ymin": "FR_BOX_YMIN_INNER",
        "ymax": "FR_BOX_YMAX_INNER",
        "zmin": "FR_BOX_ZMIN_INNER",
        "zmax": "FR_BOX_ZMAX_INNER",
    }
    for token, face_id in candidates.items():
        if token in raw and face_id in scene.face_regions:
            return face_id
    return None


def _build_conversion_report(spec: dict[str, Any], scene: GeometryScene) -> dict[str, Any]:
    warnings = list(scene.derived.warnings)
    exact_step_count = sum(1 for component in spec["components"] if component.get("real_cad", {}).get("step_path"))
    return {
        "source_schema_version": spec.get("schema_version"),
        "component_count": len(spec["components"]),
        "equipment_count": len(scene.equipment),
        "mount_success_count": len(scene.mounts),
        "mount_failed_count": len(spec["components"]) - len(scene.mounts),
        "exact_step_count": exact_step_count,
        "warning_count": len(warnings),
        "step_paths": {component["id"]: component.get("real_cad", {}).get("step_path") for component in spec["components"]},
        "warnings": warnings,
    }


def _mount_warning(component: dict[str, Any], scene: GeometryScene) -> dict[str, Any]:
    mount = component.get("mount") or {}
    return {
        "code": "legacy_mount_mapping_failed",
        "severity": "warning",
        "component_id": component["id"],
        "legacy_install_face_id": mount.get("install_face_id"),
        "legacy_component_face_id": mount.get("component_face_id"),
        "reason": "legacy install_face_id did not contain a supported box side token",
        "candidate_face_regions": sorted(scene.face_regions),
        "failed_field": "mount.install_face_id",
        "suggested_fix": "Map the legacy face id to one of xmin/xmax/ymin/ymax/zmin/zmax or provide an explicit FaceRegion.id.",
    }


def _face_boundary_center(scene: GeometryScene, face_region_id: str) -> tuple[float, float]:
    face = scene.face_regions[face_region_id]
    boundary = scene.boundaries[face.boundary_id]
    assert boundary.outer_loop is not None
    points = [vertex.uv for vertex in boundary.outer_loop.vertices.values()]
    return (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )


def _footprint_size(mount: dict[str, Any], default: tuple[float, float]) -> tuple[float, float]:
    footprint = mount.get("footprint_bbox_2d")
    if isinstance(footprint, list) and len(footprint) == 2:
        try:
            return (
                min(abs(float(footprint[1][0]) - float(footprint[0][0])), 20.0),
                min(abs(float(footprint[1][1]) - float(footprint[0][1])), 20.0),
            )
        except Exception:
            return default
    return default


def _find_catch_spec() -> Path:
    search_roots = [Path.cwd(), *Path(__file__).resolve().parents]
    for root in search_roots:
        candidate = root / CATCH_SPEC_RELATIVE_PATH
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Could not find CATCH CAD build spec at {CATCH_SPEC_RELATIVE_PATH}")
