"""Load the portable scene contract and validate geometry and local assets."""

from __future__ import annotations

from pathlib import Path

from scene_contract import (
    SHAPE_TYPES,
    SceneContract,
    _finite,
    asset_path,
    check_scene_canvas,
    scene_asset_names,
    walk,
)

__all__ = [
    "SCHEMA",
    "SHAPE_TYPES",
    "_finite",
    "asset_path",
    "check_scene_canvas",
    "load_scene",
    "scene_asset_names",
    "validate_scene",
    "walk",
]

SCHEMA = Path(__file__).resolve().parents[1] / "references" / "scene.schema.json"
_contract = SceneContract(SCHEMA, soft_breaks=False)
validate_scene = _contract.validate_scene
load_scene = _contract.load_scene
