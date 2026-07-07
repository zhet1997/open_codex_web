from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def run_cli(workspace: Path, *args: str) -> dict:
    result = subprocess.run(
        [sys.executable, "-m", "geometry_kernel.cli", *args, "--workspace-dir", str(workspace)],
        check=True,
        cwd=Path(__file__).resolve().parents[2],
        env={"PYTHONPATH": "src"},
        text=True,
        capture_output=True,
    )
    return json.loads(result.stdout)


def test_cli_hull_sync_inspect_check(tmp_path: Path) -> None:
    hull = run_cli(
        tmp_path,
        "hull",
        "set",
        "--template",
        "hex-prism",
        "--circumradius",
        "600",
        "--length-z",
        "900",
        "--panel-thickness",
        "12",
        "--central-tube-radius",
        "120",
        "--central-tube-thickness",
        "10",
    )
    assert hull["ok"] is True

    inspect = run_cli(tmp_path, "scene", "inspect", "--view", "summary")
    assert inspect["data"]["counts"]["surfaces"] == 9
    assert inspect["data"]["counts"]["boundaries"] == 22
    assert inspect["data"]["counts"]["panels"] == 9
    assert inspect["data"]["counts"]["face_regions"] == 16

    check = run_cli(tmp_path, "check", "--scope", "all")
    assert check["ok"] is True
    assert (tmp_path / "01_geometry/geometry_scene_checks.json").exists()
