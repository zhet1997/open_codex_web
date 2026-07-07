"""Preview compilation helpers for the geometry kernel.

This module is intentionally optional-dependency friendly: importing it does not
import CadQuery or FreeCAD. CadQuery and FreeCAD are loaded only inside generated
worker/RPC scripts.
"""

from __future__ import annotations

import json
import os
import struct
import textwrap
import xmlrpc.client
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping


JsonObject = dict[str, Any]
RpcExecutor = Callable[[str, int, str], JsonObject]


@dataclass(frozen=True)
class CadQueryPreviewRequest:
    """Input for compiling a lightweight CadQuery proxy preview."""

    operations: list[Mapping[str, Any]]
    output_path: Path | str
    module_name: str = "cadquery_preview"


@dataclass(frozen=True)
class FreeCadGlbExportRequest:
    """Input for exporting a GLB from a FreeCAD RPC process."""

    source_path: Path | str
    output_path: Path | str
    document_name: str = "geometry_kernel_preview"


def compile_cadquery_proxy_preview(request: CadQueryPreviewRequest | Mapping[str, Any]) -> JsonObject:
    """Compile a preview description to a CadQuery worker script.

    The returned payload is executable metadata rather than a direct CadQuery
    result so callers can decide whether to run it in-process, in a sandbox, or
    through a worker service.
    """

    normalized = _cadquery_request(request)
    operations = [_normalize_cq_operation(item) for item in normalized.operations]
    output_path = _runtime_path(normalized.output_path)
    script = render_cadquery_proxy_script(operations, output_path)
    return {
        "success": True,
        "kind": "cadquery_proxy_preview",
        "module_name": normalized.module_name,
        "output_path": output_path,
        "operations": operations,
        "script": script,
        "requires": ["cadquery"],
    }


def render_cadquery_proxy_script(operations: list[Mapping[str, Any]], output_path: str | Path) -> str:
    """Render the CadQuery-side script for proxy preview geometry."""

    encoded_operations = json.dumps(list(operations), ensure_ascii=False)
    encoded_output = json.dumps(_runtime_path(output_path))
    return textwrap.dedent(
        f"""
        from __future__ import annotations

        import json
        from pathlib import Path

        import cadquery as cq


        OPERATIONS = {encoded_operations}
        OUTPUT_PATH = Path({encoded_output})


        def _vector(value, default=(0.0, 0.0, 0.0)):
            if not isinstance(value, (list, tuple)) or len(value) != 3:
                return tuple(float(v) for v in default)
            return tuple(float(v) for v in value)


        def _workplane(op):
            plane = str(op.get("plane") or "XY")
            origin = _vector(op.get("origin"))
            return cq.Workplane(plane, origin=origin)


        def _build_shape(op):
            kind = str(op.get("type") or op.get("kind") or "").lower()
            wp = _workplane(op)
            if kind == "box":
                size = op.get("size") or op.get("dimensions") or [1.0, 1.0, 1.0]
                if not isinstance(size, (list, tuple)) or len(size) != 3:
                    raise ValueError(f"box operation requires size[3]: {{op!r}}")
                shape = wp.box(float(size[0]), float(size[1]), float(size[2]))
            elif kind == "cylinder":
                radius = float(op.get("radius", 0.5))
                height = float(op.get("height", 1.0))
                shape = wp.circle(radius).extrude(height)
            elif kind == "panel":
                points = op.get("points_3d") or []
                if not isinstance(points, list) or len(points) < 3:
                    raise ValueError(f"panel operation requires points_3d[3+]: {{op!r}}")
                thickness = float(op.get("thickness_mm") or 1.0)
                normal = _vector(op.get("normal_3d"), default=(0.0, 0.0, 1.0))
                wire = cq.Wire.makePolygon([cq.Vector(*_vector(point)) for point in points], close=True)
                face = cq.Face.makeFromWires(wire)
                shape = cq.Solid.extrudeLinear(face, cq.Vector(*(value * thickness for value in normal)))
            else:
                raise ValueError(f"unsupported CadQuery preview operation type: {{kind!r}}")
            translate = op.get("translate") or op.get("position")
            if translate is not None:
                shape = shape.translate(_vector(translate))
            return shape


        def build_preview():
            solids = [_build_shape(op) for op in OPERATIONS]
            if not solids:
                raise ValueError("CadQuery preview requires at least one operation")
            if len(solids) == 1:
                return solids[0]
            return cq.Compound.makeCompound(solids)


        def main():
            OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
            result = build_preview()
            cq.exporters.export(result, str(OUTPUT_PATH))
            payload = {{
                "success": True,
                "output_path": str(OUTPUT_PATH),
                "operation_count": len(OPERATIONS),
            }}
            print(json.dumps(payload, ensure_ascii=False))
            return payload


        if __name__ == "__main__":
            main()
        """
    ).strip() + "\n"


def export_freecad_glb_via_rpc(
    request: FreeCadGlbExportRequest | Mapping[str, Any],
    *,
    host: str | None = None,
    port: int | None = None,
    executor: RpcExecutor | None = None,
) -> JsonObject:
    """Ask a FreeCAD RPC process to import a CAD file and export GLB.

    FreeCAD remains optional for the local process. If no RPC server is
    available, this raises RuntimeError with a connection-oriented message that
    callers may convert to a skipped preview.
    """

    normalized = _freecad_request(request)
    rpc_host, rpc_port = freecad_rpc_settings(host, port, start_path=Path(normalized.source_path))
    code = render_freecad_glb_export_script(
        source_path=normalized.source_path,
        output_path=normalized.output_path,
        document_name=normalized.document_name,
    )
    runner = executor or execute_freecad_rpc_code
    payload = runner(rpc_host, rpc_port, code)
    payload.setdefault("success", True)
    payload.setdefault("kind", "freecad_glb_export")
    payload.setdefault("source_path", _runtime_path(normalized.source_path))
    payload.setdefault("output_path", _runtime_path(normalized.output_path))
    return payload


def write_operations_glb(operations: list[Mapping[str, Any]], output_path: Path | str) -> JsonObject:
    """Write a small glTF binary mesh directly from preview operations.

    This is a dependency-light fallback for environments where CadQuery or the
    FreeCAD RPC bridge is not available. It still uses the same panel/equipment
    operations as the CAD path, so the GLB remains tied to scene geometry.
    """

    output = Path(output_path).expanduser().resolve()
    positions: list[tuple[float, float, float]] = []
    indices: list[int] = []

    for operation in operations:
        kind = str(operation.get("type") or operation.get("kind") or "").lower()
        if kind == "panel":
            _append_panel_mesh(positions, indices, operation)
        elif kind == "box":
            _append_box_mesh(positions, indices, operation)

    if not positions or not indices:
        raise ValueError("direct GLB preview requires at least one mesh primitive")

    binary = bytearray()
    position_offset = len(binary)
    for x, y, z in positions:
        binary.extend(struct.pack("<fff", float(x), float(y), float(z)))
    _align4(binary)
    index_offset = len(binary)
    for index in indices:
        binary.extend(struct.pack("<I", int(index)))
    _align4(binary)

    mins = [min(point[axis] for point in positions) for axis in range(3)]
    maxs = [max(point[axis] for point in positions) for axis in range(3)]
    gltf = {
        "asset": {"version": "2.0", "generator": "geometry_kernel.direct_glb_preview"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{
            "primitives": [{
                "attributes": {"POSITION": 0},
                "indices": 1,
                "mode": 4,
            }],
        }],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [
            {
                "buffer": 0,
                "byteOffset": position_offset,
                "byteLength": len(positions) * 12,
                "target": 34962,
            },
            {
                "buffer": 0,
                "byteOffset": index_offset,
                "byteLength": len(indices) * 4,
                "target": 34963,
            },
        ],
        "accessors": [
            {
                "bufferView": 0,
                "byteOffset": 0,
                "componentType": 5126,
                "count": len(positions),
                "type": "VEC3",
                "min": mins,
                "max": maxs,
            },
            {
                "bufferView": 1,
                "byteOffset": 0,
                "componentType": 5125,
                "count": len(indices),
                "type": "SCALAR",
            },
        ],
    }
    json_chunk = bytearray(json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    _align4(json_chunk, pad=b" ")

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as handle:
        total_length = 12 + 8 + len(json_chunk) + 8 + len(binary)
        handle.write(struct.pack("<4sII", b"glTF", 2, total_length))
        handle.write(struct.pack("<I4s", len(json_chunk), b"JSON"))
        handle.write(json_chunk)
        handle.write(struct.pack("<I4s", len(binary), b"BIN\0"))
        handle.write(binary)

    return {
        "success": True,
        "kind": "direct_glb_preview",
        "output_path": str(output),
        "operation_count": len(operations),
        "vertex_count": len(positions),
        "triangle_count": len(indices) // 3,
        "bytes": output.stat().st_size,
    }


def render_freecad_glb_export_script(
    *,
    source_path: Path | str,
    output_path: Path | str,
    document_name: str = "geometry_kernel_preview",
) -> str:
    """Render FreeCAD RPC code that imports STEP/BREP/STL-like geometry as GLB."""

    encoded_source = json.dumps(_runtime_path(source_path))
    encoded_output = json.dumps(_runtime_path(output_path))
    encoded_doc = json.dumps(_safe_doc_name(document_name))
    return textwrap.dedent(
        f"""
        from __future__ import annotations

        import json
        import os
        from pathlib import Path

        import FreeCAD
        import Import
        import Mesh

        SOURCE_PATH = Path({encoded_source})
        OUTPUT_PATH = Path({encoded_output})
        DOC_NAME = {encoded_doc}


        def _close_doc(name):
            try:
                FreeCAD.closeDocument(name)
            except Exception:
                pass


        def _document():
            for name in list(FreeCAD.listDocuments().keys()):
                if name == DOC_NAME:
                    _close_doc(name)
            doc = FreeCAD.newDocument(DOC_NAME)
            FreeCAD.setActiveDocument(doc.Name)
            return doc


        def _import_source(doc):
            suffix = SOURCE_PATH.suffix.lower()
            if suffix in (".step", ".stp", ".brep", ".iges", ".igs"):
                Import.insert(str(SOURCE_PATH), doc.Name)
                doc.recompute()
                return list(doc.Objects)
            if suffix in (".stl", ".obj", ".ply"):
                mesh = Mesh.Mesh(str(SOURCE_PATH))
                obj = doc.addObject("Mesh::Feature", SOURCE_PATH.stem or "mesh")
                obj.Mesh = mesh
                doc.recompute()
                return [obj]
            raise ValueError(f"unsupported FreeCAD preview source type: {{SOURCE_PATH.suffix}}")


        def main():
            if not SOURCE_PATH.exists():
                raise FileNotFoundError(str(SOURCE_PATH))
            OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
            doc = _document()
            objects = _import_source(doc)
            visible = [obj for obj in objects if obj is not None]
            if not visible:
                raise ValueError("no FreeCAD objects were imported")
            import importGLTF
            importGLTF.export(visible, str(OUTPUT_PATH))
            payload = {{
                "success": True,
                "kind": "freecad_glb_export",
                "source_path": str(SOURCE_PATH),
                "output_path": str(OUTPUT_PATH),
                "object_count": len(visible),
                "bytes": OUTPUT_PATH.stat().st_size if OUTPUT_PATH.exists() else 0,
            }}
            print(json.dumps(payload, ensure_ascii=False))
            return payload


        main()
        """
    ).strip() + "\n"


def freecad_rpc_settings(
    host: str | None = None,
    port: int | None = None,
    *,
    start_path: Path | None = None,
) -> tuple[str, int]:
    """Resolve FreeCAD RPC settings from args, env, or repo config."""

    if host and port:
        return host, int(port)
    config = _read_config(start_path)
    freecad = config.get("freecad") if isinstance(config.get("freecad"), dict) else {}
    workspace = config.get("workspace") if isinstance(config.get("workspace"), dict) else {}
    resolved_host = host or os.getenv("FREECAD_RPC_HOST") or str(
        workspace.get("rpcHost") or freecad.get("rpcHost") or "localhost"
    )
    resolved_port = port or os.getenv("FREECAD_RPC_PORT") or workspace.get("rpcPort") or freecad.get("rpcPort") or 9877
    return str(resolved_host), int(resolved_port)


def execute_freecad_rpc_code(host: str, port: int, code: str) -> JsonObject:
    """Execute code through the FreeCAD XML-RPC bridge and parse JSON output."""

    try:
        server = xmlrpc.client.ServerProxy(f"http://{host}:{port}", allow_none=True)
        result = server.execute_code(code)
    except Exception as exc:
        raise RuntimeError(f"Cannot connect to FreeCAD RPC server at {host}:{port}: {exc}") from exc
    if not isinstance(result, dict) or not result.get("success"):
        raise RuntimeError(f"FreeCAD RPC failed: {result!r}")
    return _json_payload_from_rpc_result(result)


def _json_payload_from_rpc_result(result: Mapping[str, Any]) -> JsonObject:
    text = str(result.get("message") or result.get("stdout") or "")
    candidates = [line.strip() for line in text.splitlines() if line.strip()]
    if "Output:" in text:
        candidates.insert(0, text.split("Output:", 1)[1].strip())
    for candidate in reversed(candidates):
        if not candidate.startswith("{"):
            continue
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    raise RuntimeError(f"FreeCAD RPC response did not contain JSON payload: {result!r}")


def _cadquery_request(request: CadQueryPreviewRequest | Mapping[str, Any]) -> CadQueryPreviewRequest:
    if isinstance(request, CadQueryPreviewRequest):
        return request
    operations = request.get("operations")
    if not isinstance(operations, list):
        raise ValueError("CadQuery preview request requires operations list")
    output_path = request.get("output_path") or request.get("path")
    if not output_path:
        raise ValueError("CadQuery preview request requires output_path")
    return CadQueryPreviewRequest(
        operations=operations,
        output_path=output_path,
        module_name=str(request.get("module_name") or "cadquery_preview"),
    )


def _freecad_request(request: FreeCadGlbExportRequest | Mapping[str, Any]) -> FreeCadGlbExportRequest:
    if isinstance(request, FreeCadGlbExportRequest):
        return request
    source_path = request.get("source_path") or request.get("input_path")
    output_path = request.get("output_path") or request.get("glb_path")
    if not source_path:
        raise ValueError("FreeCAD GLB export request requires source_path")
    if not output_path:
        raise ValueError("FreeCAD GLB export request requires output_path")
    return FreeCadGlbExportRequest(
        source_path=source_path,
        output_path=output_path,
        document_name=str(request.get("document_name") or "geometry_kernel_preview"),
    )


def _normalize_cq_operation(operation: Mapping[str, Any]) -> JsonObject:
    if not isinstance(operation, Mapping):
        raise ValueError(f"CadQuery preview operation must be an object: {operation!r}")
    kind = str(operation.get("type") or operation.get("kind") or "").lower()
    if kind not in {"box", "cylinder", "panel"}:
        raise ValueError(f"unsupported CadQuery preview operation type: {kind!r}")
    normalized: JsonObject = dict(operation)
    normalized["type"] = kind
    return normalized


def _append_panel_mesh(positions: list[tuple[float, float, float]], indices: list[int], operation: Mapping[str, Any]) -> None:
    points = operation.get("points_3d") or []
    if not isinstance(points, list) or len(points) < 3:
        return
    base = len(positions)
    for point in points:
        positions.append(_mesh_vector(point))
    for index in range(1, len(points) - 1):
        indices.extend([base, base + index, base + index + 1])


def _append_box_mesh(positions: list[tuple[float, float, float]], indices: list[int], operation: Mapping[str, Any]) -> None:
    size = operation.get("size") or operation.get("dimensions") or [1.0, 1.0, 1.0]
    center = operation.get("translate") or operation.get("position") or [0.0, 0.0, 0.0]
    sx, sy, sz = _mesh_vector(size)
    cx, cy, cz = _mesh_vector(center)
    half = (sx / 2.0, sy / 2.0, sz / 2.0)
    base = len(positions)
    positions.extend([
        (cx - half[0], cy - half[1], cz - half[2]),
        (cx + half[0], cy - half[1], cz - half[2]),
        (cx + half[0], cy + half[1], cz - half[2]),
        (cx - half[0], cy + half[1], cz - half[2]),
        (cx - half[0], cy - half[1], cz + half[2]),
        (cx + half[0], cy - half[1], cz + half[2]),
        (cx + half[0], cy + half[1], cz + half[2]),
        (cx - half[0], cy + half[1], cz + half[2]),
    ])
    for a, b, c in (
        (0, 1, 2), (0, 2, 3),
        (4, 6, 5), (4, 7, 6),
        (0, 4, 5), (0, 5, 1),
        (1, 5, 6), (1, 6, 2),
        (2, 6, 7), (2, 7, 3),
        (3, 7, 4), (3, 4, 0),
    ):
        indices.extend([base + a, base + b, base + c])


def _mesh_vector(value: Any) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return (0.0, 0.0, 0.0)
    return (float(value[0]), float(value[1]), float(value[2]))


def _align4(buffer: bytearray, pad: bytes = b"\0") -> None:
    while len(buffer) % 4:
        buffer.extend(pad)


def _runtime_path(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve())


def _safe_doc_name(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in str(value))
    return safe.strip("_") or "geometry_kernel_preview"


def _read_config(start_path: Path | None) -> JsonObject:
    config_path = os.getenv("CODEX_WEB_CONFIG_PATH")
    if not config_path and start_path is not None:
        repo_root = _find_repo_root(start_path)
        if repo_root is not None:
            config_path = str(repo_root / "config.json")
    try:
        payload = json.loads(Path(config_path).read_text(encoding="utf-8")) if config_path else {}
    except Exception:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _find_repo_root(start: Path) -> Path | None:
    current = start.expanduser().resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / "config.json").exists():
            return candidate
    return None
