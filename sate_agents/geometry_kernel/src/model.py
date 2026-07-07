"""Core dataclasses for the GeometryScene data model."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, Literal, TypeVar, get_args, get_origin, get_type_hints


SCHEMA_VERSION = "geometry_scene/1.1"


@dataclass
class Units:
    length: str = "mm"
    mass: str = "kg"
    power: str = "W"


@dataclass
class CoordinateSystem:
    handedness: str = "right"
    up_axis: str = "z"
    length_axis: str = "z"


@dataclass
class SurfaceFrameDef:
    origin_3d: tuple[float, float, float]
    u_axis_3d: tuple[float, float, float]
    v_axis_3d: tuple[float, float, float]
    normal_axis_3d: tuple[float, float, float]


@dataclass
class SurfaceDef:
    id: str
    surface_type: Literal["plane", "cylinder"]
    frame: SurfaceFrameDef | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    source: dict[str, Any] = field(default_factory=dict)
    uv_domain_hint: dict[str, float] = field(default_factory=dict)


@dataclass
class VertexDef:
    uv: tuple[float, float]


@dataclass
class CurveDef:
    curve_type: Literal["line", "arc"] = "line"
    center_uv: tuple[float, float] | None = None
    radius_mm: float | None = None
    direction: Literal["cw", "ccw"] | None = None
    sweep_deg: float | None = None


@dataclass
class EdgeDef:
    id: str
    from_vertex: str
    to_vertex: str
    curve: CurveDef = field(default_factory=CurveDef)


@dataclass
class LoopDef:
    vertices: dict[str, VertexDef]
    edges: list[EdgeDef]
    winding: Literal["cw", "ccw"] = "ccw"


@dataclass
class BoundaryDef:
    id: str
    surface_id: str
    coordinate_space: Literal["surface_uv"] = "surface_uv"
    role: str = "face_region_boundary"
    outer_loop: LoopDef | None = None
    inner_loops: list[LoopDef] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ThicknessDef:
    value_mm: float
    mode: Literal["inward", "outward", "symmetric"] = "symmetric"


@dataclass
class SolidizationDef:
    method: str = "surface_uv_loop_extrusion"
    scope: str = "panel"
    split_face_regions_do_not_split_solid: bool = True


@dataclass
class PanelDef:
    id: str
    panel_type: Literal["flat", "cylindrical"]
    surface_id: str
    boundary_id: str
    thickness: ThicknessDef
    role: str = "structural_panel"
    material_id: str = "aluminum_6061"
    solidization: SolidizationDef = field(default_factory=SolidizationDef)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompartmentDef:
    id: str
    label: str = ""
    bbox: dict[str, list[float]] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RequestedFaceRegionDef:
    id: str
    panel_id: str
    compartment_id: str | None = None
    side: Literal["inner", "outer"] = "inner"
    mountable: bool = True
    alias: str | None = None
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class FaceRegionDef:
    id: str
    surface_id: str
    panel_id: str
    boundary_id: str
    cabin_id: str | None
    surface_side: Literal["+N", "-N"]
    side_role: Literal["inner", "outer", "partition_side", "tube_outer"] = "inner"
    mountable: bool = True
    requested_region_id: str | None = None
    aliases: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProxyGeometryDef:
    shape: Literal["box"] = "box"
    dims_mm: tuple[float, float, float] = (1.0, 1.0, 1.0)
    bbox: dict[str, list[float]] | None = None


@dataclass
class ExactGeometryDef:
    step: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ThermalDef:
    power_W: float | None = None
    mass_kg: float | None = None
    material_id: str | None = None
    contact_resistance: float | None = None
    include_in_simulation: bool | None = None


@dataclass
class EquipmentDef:
    id: str
    name: str = ""
    category: str = "general"
    proxy_geometry: ProxyGeometryDef = field(default_factory=ProxyGeometryDef)
    exact_geometry: ExactGeometryDef | None = None
    thermal: ThermalDef = field(default_factory=ThermalDef)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectorDef:
    id: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ContactPatchDef:
    patch_type: Literal["rect", "rectangle_uv"] = "rect"
    size_mm: tuple[float, float] = (1.0, 1.0)


@dataclass
class MountDef:
    id: str
    mounted_entity_id: str
    target_face_region_id: str
    mount_uv: tuple[float, float] = (0.0, 0.0)
    in_plane_rotation_deg: float = 0.0
    offset_mm: float = 0.0
    contact_patch: ContactPatchDef = field(default_factory=ContactPatchDef)
    opening_id: str | None = None
    connector_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class OpeningDef:
    id: str
    opening_type: Literal["circle", "rect"]
    panel_id: str
    center_uv: tuple[float, float] = (0.0, 0.0)
    radius_mm: float | None = None
    size_mm: tuple[float, float] | None = None
    purpose: str = "clearance"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ThermalBoundaryDef:
    id: str
    face_region_ids: list[str]
    boundary_type: Literal["heat_flux", "temperature", "radiation", "convection"] = "heat_flux"
    value: float | None = None
    units: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SimulationSelectionDef:
    id: str
    face_region_ids: list[str]
    purpose: str = "simulation_selection"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class JointDef:
    id: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DerivedGeometry:
    registry: dict[str, Any] = field(default_factory=dict)
    warnings: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class GeometryScene:
    schema_version: str = SCHEMA_VERSION
    units: Units = field(default_factory=Units)
    coordinate_system: CoordinateSystem = field(default_factory=CoordinateSystem)
    surfaces: dict[str, SurfaceDef] = field(default_factory=dict)
    boundaries: dict[str, BoundaryDef] = field(default_factory=dict)
    panels: dict[str, PanelDef] = field(default_factory=dict)
    compartments: dict[str, CompartmentDef] = field(default_factory=dict)
    requested_face_regions: dict[str, RequestedFaceRegionDef] = field(default_factory=dict)
    face_regions: dict[str, FaceRegionDef] = field(default_factory=dict)
    equipment: dict[str, EquipmentDef] = field(default_factory=dict)
    connectors: dict[str, ConnectorDef] = field(default_factory=dict)
    mounts: dict[str, MountDef] = field(default_factory=dict)
    openings: dict[str, OpeningDef] = field(default_factory=dict)
    thermal_boundaries: dict[str, ThermalBoundaryDef] = field(default_factory=dict)
    simulation_selections: dict[str, SimulationSelectionDef] = field(default_factory=dict)
    joints: dict[str, JointDef] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)
    derived: DerivedGeometry = field(default_factory=DerivedGeometry)


T = TypeVar("T")


def surface_uv_to_3d(surface: SurfaceDef, uv: tuple[float, float]) -> tuple[float, float, float]:
    if surface.surface_type == "plane":
        if surface.frame is None:
            raise ValueError(f"plane surface {surface.id} is missing frame")
        u, v = uv
        frame = surface.frame
        return tuple(
            frame.origin_3d[i] + u * frame.u_axis_3d[i] + v * frame.v_axis_3d[i]
            for i in range(3)
        )  # type: ignore[return-value]
    if surface.surface_type == "cylinder":
        radius = float(surface.parameters.get("radius_mm", 1.0))
        theta = float(uv[0])
        z = float(uv[1])
        origin = _triple(surface.parameters.get("origin_3d", (0.0, 0.0, 0.0)))
        return (
            origin[0] + radius * __import__("math").cos(__import__("math").radians(theta)),
            origin[1] + radius * __import__("math").sin(__import__("math").radians(theta)),
            origin[2] + z,
        )
    raise ValueError(f"unsupported surface type: {surface.surface_type}")


def to_plain(value: Any) -> Any:
    if is_dataclass(value):
        data = {item.name: getattr(value, item.name) for item in fields(value)}
        if isinstance(value, SurfaceDef):
            data["type"] = data.pop("surface_type")
        elif isinstance(value, CurveDef):
            data["type"] = data.pop("curve_type")
        elif isinstance(value, EdgeDef):
            data["from"] = data.pop("from_vertex")
            data["to"] = data.pop("to_vertex")
        elif isinstance(value, ContactPatchDef):
            data["type"] = data.pop("patch_type")
        elif isinstance(value, OpeningDef):
            data["type"] = data.pop("opening_type")
        return {key: to_plain(item) for key, item in data.items() if item is not None}
    if isinstance(value, tuple):
        return [to_plain(item) for item in value]
    if isinstance(value, list):
        return [to_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_plain(item) for key, item in value.items()}
    return value


def scene_to_dict(scene: GeometryScene) -> dict[str, Any]:
    return to_plain(scene)


def scene_from_dict(payload: dict[str, Any]) -> GeometryScene:
    if not isinstance(payload, dict):
        raise ValueError("GeometryScene JSON must be an object")
    if payload.get("schema_version") not in {SCHEMA_VERSION, "geometry_scene/1.0"}:
        raise ValueError(f"unsupported GeometryScene schema_version: {payload.get('schema_version')!r}")
    normalized_payload = dict(payload)
    normalized_payload["schema_version"] = SCHEMA_VERSION
    return _from_dict(GeometryScene, normalized_payload)


def _from_dict(cls: type[T], payload: Any) -> T:
    if not is_dataclass(cls):
        return payload
    if not isinstance(payload, dict):
        raise ValueError(f"{cls.__name__} must be an object")
    payload = _normalize_payload_keys(cls, payload)
    hints = get_type_hints(cls)
    values: dict[str, Any] = {}
    for item in fields(cls):
        if item.name not in payload:
            continue
        values[item.name] = _convert_value(hints.get(item.name, item.type), payload[item.name])
    return cls(**values)


def _convert_value(annotation: Any, value: Any) -> Any:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Literal:
        return value
    if origin is dict and args:
        value_type = args[1]
        return {str(key): _convert_value(value_type, item) for key, item in (value or {}).items()}
    if origin is list and args:
        return [_convert_value(args[0], item) for item in (value or [])]
    if origin is tuple and args:
        return tuple(value or ())
    if origin is None and is_dataclass(annotation):
        return _from_dict(annotation, value)
    if origin is not None and type(None) in args:
        if value is None:
            return None
        non_none = next(arg for arg in args if arg is not type(None))
        return _convert_value(non_none, value)
    return value


def _normalize_payload_keys(cls: type[Any], payload: dict[str, Any]) -> dict[str, Any]:
    data = dict(payload)
    if cls is SurfaceDef and "type" in data and "surface_type" not in data:
        data["surface_type"] = data.pop("type")
    if cls is CurveDef and "type" in data and "curve_type" not in data:
        data["curve_type"] = data.pop("type")
    if cls is EdgeDef:
        if "from" in data and "from_vertex" not in data:
            data["from_vertex"] = data.pop("from")
        if "to" in data and "to_vertex" not in data:
            data["to_vertex"] = data.pop("to")
    if cls is ContactPatchDef:
        if "type" in data and "patch_type" not in data:
            data["patch_type"] = data.pop("type")
        if "width_u_mm" in data and "height_v_mm" in data and "size_mm" not in data:
            data["size_mm"] = [data["width_u_mm"], data["height_v_mm"]]
    if cls is OpeningDef and "type" in data and "opening_type" not in data:
        data["opening_type"] = data.pop("type")
    if cls is PanelDef:
        if "base_surface_id" in data and "surface_id" not in data:
            data["surface_id"] = data.pop("base_surface_id")
        if "thickness_mm" in data and "thickness" not in data:
            data["thickness"] = {"value_mm": data.pop("thickness_mm"), "mode": data.pop("thicken_direction", "symmetric")}
    if cls is FaceRegionDef:
        if "compartment_id" in data and "cabin_id" not in data:
            data["cabin_id"] = data.pop("compartment_id")
        if "side" in data and "surface_side" not in data:
            data["surface_side"] = "-N" if data.get("side") == "inner" else "+N"
        if "boundary_id" not in data and "outer_loop" in data:
            data["boundary_id"] = str(data["outer_loop"])
    return data


def _triple(value: Any) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return (0.0, 0.0, 0.0)
    return (float(value[0]), float(value[1]), float(value[2]))
