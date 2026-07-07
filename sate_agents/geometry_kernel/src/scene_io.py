"""Workspace paths and JSON persistence for GeometryScene."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from model import GeometryScene, scene_from_dict, scene_to_dict


def workspace_path(workspace_dir: str | Path) -> Path:
    return Path(workspace_dir).expanduser().resolve()


def input_dir(workspace_dir: str | Path) -> Path:
    return workspace_path(workspace_dir) / "00_inputs"


def geometry_dir(workspace_dir: str | Path) -> Path:
    return workspace_path(workspace_dir) / "01_geometry"


def scene_path(workspace_dir: str | Path) -> Path:
    return input_dir(workspace_dir) / "geometry_scene.json"


def normalized_path(workspace_dir: str | Path) -> Path:
    return geometry_dir(workspace_dir) / "geometry_scene.normalized.json"


def registry_path(workspace_dir: str | Path) -> Path:
    return geometry_dir(workspace_dir) / "geometry_scene_registry.json"


def checks_path(workspace_dir: str | Path) -> Path:
    return geometry_dir(workspace_dir) / "geometry_scene_checks.json"


def preview_glb_path(workspace_dir: str | Path) -> Path:
    return geometry_dir(workspace_dir) / "live_preview.glb"


def conversion_report_path(workspace_dir: str | Path) -> Path:
    return geometry_dir(workspace_dir) / "conversion_report.json"


def read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(text)
        temp_path = Path(handle.name)
    temp_path.replace(path)


def load_scene(workspace_dir: str | Path) -> GeometryScene:
    return scene_from_dict(read_json(scene_path(workspace_dir)))


def save_scene(workspace_dir: str | Path, scene: GeometryScene) -> Path:
    path = scene_path(workspace_dir)
    write_json_atomic(path, scene_to_dict(scene))
    return path


def output_paths(workspace_dir: str | Path) -> dict[str, str]:
    root = workspace_path(workspace_dir)
    paths = {
        "scene": scene_path(root),
        "normalized": normalized_path(root),
        "registry": registry_path(root),
        "checks": checks_path(root),
        "preview_glb": preview_glb_path(root),
    }
    return {key: str(path.relative_to(root)) for key, path in paths.items()}
