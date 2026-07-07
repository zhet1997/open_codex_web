from __future__ import annotations

import json
from pathlib import Path

import pytest

from geometry_kernel.preview import (
    CadQueryPreviewRequest,
    FreeCadGlbExportRequest,
    compile_cadquery_proxy_preview,
    export_freecad_glb_via_rpc,
    render_freecad_glb_export_script,
)


def test_compile_cadquery_proxy_preview_returns_worker_script(tmp_path: Path) -> None:
    output_path = tmp_path / "preview.step"

    payload = compile_cadquery_proxy_preview(
        CadQueryPreviewRequest(
            operations=[
                {"type": "box", "size": [10, 20, 30], "translate": [1, 2, 3]},
                {"kind": "cylinder", "radius": 4, "height": 8},
            ],
            output_path=output_path,
        )
    )

    assert payload["success"] is True
    assert payload["kind"] == "cadquery_proxy_preview"
    assert payload["output_path"] == str(output_path.resolve())
    assert payload["requires"] == ["cadquery"]
    assert "import cadquery as cq" in payload["script"]
    assert "cq.exporters.export" in payload["script"]
    assert '"type": "cylinder"' in payload["script"]


def test_compile_cadquery_proxy_preview_rejects_unknown_operation(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported CadQuery preview operation"):
        compile_cadquery_proxy_preview(
            {"operations": [{"type": "sphere"}], "output_path": tmp_path / "preview.step"}
        )


def test_render_freecad_glb_export_script_keeps_freecad_imports_inside_rpc(tmp_path: Path) -> None:
    source_path = tmp_path / "part.step"
    output_path = tmp_path / "part.glb"

    script = render_freecad_glb_export_script(
        source_path=source_path,
        output_path=output_path,
        document_name="demo doc",
    )

    assert "import FreeCAD" in script
    assert "importGLTF.export" in script
    assert str(source_path.resolve()) in script
    assert str(output_path.resolve()) in script
    assert "demo_doc" in script


def test_export_freecad_glb_via_rpc_uses_injected_executor(tmp_path: Path) -> None:
    source_path = tmp_path / "part.step"
    output_path = tmp_path / "part.glb"
    source_path.write_text("stub", encoding="utf-8")
    calls: list[tuple[str, int, str]] = []

    def fake_executor(host: str, port: int, code: str) -> dict[str, object]:
        calls.append((host, port, code))
        return {
            "success": True,
            "object_count": 1,
            "output_path": str(output_path.resolve()),
        }

    payload = export_freecad_glb_via_rpc(
        FreeCadGlbExportRequest(source_path=source_path, output_path=output_path),
        host="freecad.local",
        port=1999,
        executor=fake_executor,
    )

    assert payload["success"] is True
    assert payload["kind"] == "freecad_glb_export"
    assert payload["source_path"] == str(source_path.resolve())
    assert payload["output_path"] == str(output_path.resolve())
    assert calls and calls[0][0:2] == ("freecad.local", 1999)
    assert "FreeCAD" in calls[0][2]


def test_freecad_rpc_payload_can_be_json_output(tmp_path: Path) -> None:
    output_path = tmp_path / "part.glb"

    def fake_executor(_host: str, _port: int, _code: str) -> dict[str, object]:
        return json.loads(
            json.dumps(
                {
                    "success": True,
                    "kind": "freecad_glb_export",
                    "output_path": str(output_path.resolve()),
                }
            )
        )

    payload = export_freecad_glb_via_rpc(
        {
            "source_path": tmp_path / "part.step",
            "output_path": output_path,
            "document_name": "demo",
        },
        executor=fake_executor,
    )

    assert payload["kind"] == "freecad_glb_export"
    assert payload["output_path"] == str(output_path.resolve())
