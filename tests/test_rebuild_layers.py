import json

import numpy as np
import pytest
from build_editable_ppt import build_deck
from editable_backend import main
from json_io import read_json, write_json
from PIL import Image
from pptx import Presentation
from rebuild_layers import split_layers


def fixture(root, texture):
    y, x = np.indices((90, 160))
    base = np.stack([50 + x, 100 + y, 180 - y], axis=2)
    if texture:
        base[(x + y) % 6 == 0] = [201, 138, 51]
    alpha = np.zeros((90, 160))
    alpha[25:48, 28:45] = 1
    alpha[25:48, 45] = .5
    alpha[28:32, 52:55] = 1
    alpha[38:41, 32:35] = 0
    source = np.rint(base + alpha[..., None] * (np.array([231, 38, 20]) - base))
    source[30:44, 95:128:5] = [21, 25, 38]
    source[80, 145] = [2, 3, 4]  # artwork outside the requested rectangles
    Image.fromarray(base.astype(np.uint8)).save(root / "clean.png")
    Image.fromarray(source.astype(np.uint8)).save(root / "source.png")
    spec = {"source": "source.png", "regions": [
        {"id": "symbol", "kind": "object", "box": [17, 14, 50, 46], "color": "#E72614"},
        {"id": "heading", "kind": "native", "box": [80, 20, 60, 36]}]}
    if texture:
        spec["clean_background"] = "clean.png"
    write_json(root / "spec.json", spec)
    return spec


@pytest.mark.parametrize("texture", [True, False])
def test_clean_background_and_independent_scene_objects(tmp_path, texture, capsys):
    fixture(tmp_path, texture)
    output = tmp_path / "layers"
    assert main(["--offline", "layers", str(tmp_path / "spec.json"), str(output)]) == 0
    report = read_json(output / "layers.json")
    assert json.loads(capsys.readouterr().out) == report
    assert report["review_required"] and bool(report["clean_background_sha256"]) == texture
    background, icon = report["elements"]
    assert [icon[k] for k in ("x", "y", "w", "h")] == [28, 25, 27, 23]
    with Image.open(output / background["path"]) as bg, Image.open(tmp_path / "clean.png") as clean:
        assert bg.crop((0, 0, 160, 75)).tobytes() == clean.crop((0, 0, 160, 75)).tobytes()
        assert bg.getpixel((145, 80)) == (2, 3, 4)
    with Image.open(output / icon["path"]) as asset:
        assert asset.getpixel((5, 14))[3] == 0
        assert 125 <= asset.getpixel((17, 8))[3] <= 130
        assert asset.getpixel((25, 4)) == (231, 38, 20, 255)
    assert not (output / "object-heading.png").exists()
    title = {"id": "heading", "type": "text", "text": "Editable", "font_size": 14,
             "x": 80, "y": 20, "w": 60, "h": 36}
    scene = {"version": "1.0", "title": "Layer test", "canvas": {"width": 160, "height": 90},
             "slides": [{"id": "s1", "background": "#FFFFFF", "elements": [background, icon, title]}]}
    write_json(output / "scene.json", scene)
    build_deck(output / "scene.json", output / "test.pptx")
    objects = Presentation(output / "test.pptx").slides[0].shapes
    assert len(objects) == 3 and objects[2].text == "Editable"
    assert objects[1].image.blob == (output / icon["path"]).read_bytes()
    with pytest.raises(ValueError, match="new layer"):
        split_layers(tmp_path / "spec.json", output)


@pytest.mark.parametrize("case,reason", [
    ("texture", "border"), ("overlap", "overlaps"), ("repeat", "no separated"),
    ("wrong-color", "foreground color"), ("scale", "same canvas"),
    ("escape", "inside scene"), ("duplicate", "duplicate"), ("out-of-bounds", "inside the slide"),
])
def test_ambiguous_inputs_publish_no_partial_layers(tmp_path, case, reason):
    spec = fixture(tmp_path, True)
    first, second = spec["regions"]
    if case == "texture":
        del spec["clean_background"]
    elif case == "overlap":
        second["box"][0] = 52
    elif case == "repeat":
        spec["clean_background"] = spec["source"]
    elif case == "wrong-color":
        first["color"] = "#001122"
    elif case == "scale":
        Image.new("RGB", (45, 70)).save(tmp_path / "clean.png")
    elif case == "escape":
        spec["clean_background"] = "../outside.png"
    elif case == "duplicate":
        second["id"] = "SYMBOL"
    elif case == "out-of-bounds":
        second["box"][2] = 190
    write_json(tmp_path / "spec.json", spec)
    with pytest.raises(ValueError, match=reason):
        split_layers(tmp_path / "spec.json", tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_multicolor_difference_mask_keeps_holes_and_disconnected_parts(tmp_path):
    spec = fixture(tmp_path, True)
    del spec["regions"][0]["color"]
    write_json(tmp_path / "spec.json", spec)
    report = split_layers(tmp_path / "spec.json", tmp_path / "out")
    assert report["regions"][0]["method"] == "difference-mask"
    with Image.open(tmp_path / "out/object-symbol.png") as asset:
        assert asset.getpixel((5, 14)) == (0, 0, 0, 0)
        assert asset.getpixel((25, 4))[3] == 255
