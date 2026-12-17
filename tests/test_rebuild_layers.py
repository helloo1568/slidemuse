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


def test_auto_separates_single_image_with_no_reference_and_keeps_gaps(tmp_path, monkeypatch):
    import auto_layers

    src = np.full((180, 360, 3), [240, 230, 225], dtype=np.uint8)
    src[36:60, 24:86:5] = [54, 43, 30]
    src[90:131, 222:240] = [151, 33, 19]
    src[100:120, 239:257] = [151, 33, 19]
    src[103:109, 226:234] = [240, 230, 225]
    source = tmp_path / "单图.png"
    Image.fromarray(src).save(source)
    monkeypatch.setattr(auto_layers, "load_engine", lambda detail: None)
    monkeypatch.setattr(auto_layers, "recognize", lambda *args: [
        {"id": "R01", "text": "Heading", "ocr_box_px": [19, 30, 76, 34], "confidence": .99},
        {"id": "R02", "text": "川", "ocr_box_px": [215, 78, 56, 72], "confidence": .71}])
    out = tmp_path / "detected"
    assert main(["--offline", "layers", "--auto", str(source), str(out)]) == 0
    report = read_json(out / "layers.json")
    assert report["review_required"]
    assert [line["id"] for line in report["text_candidates"]] == ["R01"]
    assert report["unresolved"][0]["id"] == "R02"
    bg, graphic = report["elements"]
    assert [graphic[k] for k in ("x", "y", "w", "h")] == [222, 90, 35, 41]
    with Image.open(out / graphic["path"]) as asset:
        assert asset.getpixel((6, 14))[3] == 0
    with Image.open(out / bg["path"]) as image:
        assert np.all(np.asarray(image) == [240, 230, 225])
    with Image.open(out / report["repair_mask"]) as image:
        mask = np.asarray(image)
        assert mask[40, 24] == mask[91, 224] == 255
        assert mask[73, 73] == 0
    assert np.array_equal(np.asarray(Image.open(source)), src)
    with pytest.raises(ValueError, match="new layer"):
        auto_layers.auto_layers(source, out)


def test_auto_does_not_relabel_unchanged_image_as_background(tmp_path):
    from auto_layers import decompose

    report = decompose(Image.new("RGB", (120, 80), "white"), [], tmp_path)
    assert not report["elements"] and not (tmp_path / "background.png").exists()
    assert report["unresolved"][-1]["reason"] == "no-confident-layers"


def test_single_image_repair_preserves_unmasked_pixels_and_grid(tmp_path):
    from auto_layers import decompose

    clean = np.full((160, 300, 3), 240, dtype=np.uint8)
    clean[::17, :] = 214
    source = clean.copy()
    source[34:98, 88:180] = [20, 92, 62]
    report = decompose(Image.fromarray(source), [], tmp_path)
    assert report["regions"][0]["method"] == "inpaint"
    restored = np.asarray(Image.open(tmp_path / "background.png"))
    mask = np.asarray(Image.open(tmp_path / "repair-mask.png")) > 0
    assert np.array_equal(restored[~mask], source[~mask])
    assert np.array_equal(restored[51, 90:178], clean[51, 90:178])


def test_radial_repair_uses_visible_arcs_and_rejects_noise():
    from auto_layers import restore_radial

    y, x = np.indices((205, 237))
    radius = np.hypot(x - 100.5, y - 91)
    clean = np.repeat((175 + 25 * np.cos(radius * .43))[:, :, None], 3, axis=2).astype(np.float32)
    mask = (x > 65) & (x < 90) & (y > 30) & (y < 160)
    src = clean.copy()
    src[mask] = 20
    output = src.copy()
    assert restore_radial(src, output, mask)
    assert np.array_equal(output[~mask], clean[~mask])
    assert np.abs(output[mask] - clean[mask]).mean() < 4
    noise = np.random.default_rng(7).uniform(0, 255, src.shape).astype(np.float32)
    assert not restore_radial(noise, output, mask)


@pytest.mark.parametrize("rectangle", [True, False])
def test_multicolor_asset_round_trip(tmp_path, rectangle):
    from auto_layers import decompose

    y, x = np.indices((180, 320))
    clean = np.repeat((210 + x // 10)[..., None], 3, axis=2).astype(np.uint8)
    src = clean.copy()
    if rectangle:
        src[35:145, 140:270] = np.random.default_rng(13).integers(0, 180, (110, 130, 3))
        src[70:75, 180:190] = clean[70:75, 180:190]
    else:
        ring = (x - 205) ** 2 + (y - 90) ** 2
        src[(ring < 55**2) & (ring > 17**2)] = np.stack([x - 120, y, 180 - y], axis=2)[
            (ring < 55**2) & (ring > 17**2)]
    result = decompose(Image.fromarray(src), [], tmp_path)
    bg, obj = result["elements"]
    assert result["regions"][0]["method"] == "multicolor-mask"
    restored = Image.open(tmp_path / bg["path"]).convert("RGBA")
    assert np.abs(np.asarray(restored)[..., :3].astype(int) - clean).max() <= 1
    with Image.open(tmp_path / obj["path"]) as asset:
        probe = (181, 71) if rectangle else (205, 90)
        assert asset.getpixel((probe[0] - obj["x"], probe[1] - obj["y"]))[3] == (255 if rectangle else 0)
        restored.alpha_composite(asset, (obj["x"], obj["y"]))
    assert np.array_equal(np.asarray(restored.convert("RGB")), src)


def test_multicolor_rejects_text_and_unpredictable_background():
    from auto_layers import isolated_art

    src = np.full((150, 300, 3), 255, np.uint8)
    src[30:120, 90:210] = np.random.default_rng(5).integers(0, 180, (90, 120, 3))
    protected = np.zeros(src.shape[:2], bool)
    assert len(list(isolated_art(src, protected))) == 1
    protected[40:55, 100:140] = True
    assert not list(isolated_art(src, protected))
    src[:, ::12] = 40
    assert not list(isolated_art(src, np.zeros_like(protected)))


def test_soft_strands_recompose_and_move_to_dark_background(tmp_path):
    from auto_layers import decompose

    base = np.full((160, 300, 3), 244, dtype=np.uint8)
    source = base.copy()
    source[40:120, 80:190] = [34, 24, 14]
    source[70:100, 110:160] = [184, 104, 64]
    source[39, 80:190] = [139, 134, 129]
    source[36:39, 95:170:6] = [139, 134, 129]
    # Independent bright detail at the edge should not adopt the dark interior color.
    source[60, 80] = [255, 180, 33]
    report = decompose(Image.fromarray(source), [], tmp_path)
    bg, asset = report["elements"]
    assert report["regions"][0]["soft_edge_pixels"] >= 110
    with Image.open(tmp_path / asset["path"]) as layer:
        strand = layer.getpixel((95 - asset["x"], 36 - asset["y"]))
        assert strand[:3] == (34, 24, 14) and 127 <= strand[3] <= 128
        assert layer.getpixel((0, 60 - asset["y"])) == (255, 180, 33, 255)
        dark = Image.new("RGBA", layer.size, "black")
        dark.alpha_composite(layer)
        assert max(dark.getpixel((95 - asset["x"], 36 - asset["y"]))[:3]) <= 18
        restored = Image.open(tmp_path / bg["path"]).convert("RGBA")
        restored.alpha_composite(layer, (asset["x"], asset["y"]))
        assert np.max(np.abs(np.asarray(restored.convert("RGB")).astype(int) - source)) <= 1


def test_overlapping_text_flags_composite_and_blocks_flat_fragments(tmp_path):
    from auto_layers import decompose

    src = np.full((180, 320, 3), 240, dtype=np.uint8)
    src[30:140, 100:240] = [45, 75, 105]
    src[45:85, 125:210] = [200, 110, 15]
    src[100:125, 160:215] = [91, 177, 22]
    lines = [{"id": "R01", "text": "Title", "ocr_box_px": [110, 60, 80, 32], "confidence": .96}]
    report = decompose(Image.fromarray(src), lines, tmp_path)
    assert any(item["reason"] == "inspect-art-overlap" for item in report["unresolved"])
    assert not report["elements"]
    assert not np.asarray(Image.open(tmp_path / "repair-mask.png")).any()


def test_portrait_opt_in_simple_and_offline(tmp_path, monkeypatch):
    import auto_layers
    import portrait_layers as pl

    monkeypatch.delenv("SLIDEMUSE_PORTRAIT_MODELS", raising=False)
    monkeypatch.setattr(auto_layers, "load_engine", lambda detail: None)
    monkeypatch.setattr(auto_layers, "recognize", lambda *args: [])
    monkeypatch.setattr(pl, "model", lambda *args: pytest.fail("model loaded"))
    monkeypatch.setattr(pl, "install", lambda *args: pytest.fail("download attempted"))
    source = tmp_path / "page.png"
    plain = np.full((360, 640, 3), 238, np.uint8)
    plain[70:240, 150:330] = [40, 80, 90]
    Image.fromarray(plain).save(source)
    args = ["--offline", "layers", "--auto", str(source)]
    assert main(args + [str(tmp_path / "basic")]) == 0
    assert "portrait" not in read_json(tmp_path / "basic/layers.json")
    assert main(args + [str(tmp_path / "opt"), "--portrait-models", str(tmp_path)]) == 0
    report = read_json(tmp_path / "opt/layers.json")
    assert report.pop("portrait") == {"status": "skip-simple"}
    assert report == read_json(tmp_path / "basic/layers.json")


def test_portrait_skips_without_face_and_rejects_bad_weights(tmp_path, monkeypatch):
    import portrait_layers as pl

    rgb = np.random.default_rng(10).integers(70, 160, (256, 256, 3), dtype=np.uint8)
    monkeypatch.setattr(pl, "matte", lambda *args: pytest.fail("MODNet started"))
    (tmp_path / "yunet.onnx").write_bytes(b"bad")
    assert pl.propose(rgb, [], {}, tmp_path, tmp_path)["status"] == "model-unavailable"
    monkeypatch.setattr(pl, "detect", lambda *args: [])
    assert pl.propose(rgb, [], {}, tmp_path, tmp_path)["status"] == "skip-no-face"
    monkeypatch.setattr(pl, "detect", lambda *args: [(40, 30, 50, 50)] * 2)
    assert pl.propose(rgb, [], {}, tmp_path, tmp_path)["status"] == "review-group"


def test_portrait_crop_alignment_and_overlap(tmp_path, monkeypatch):
    import portrait_layers as pl

    rgb = np.random.default_rng(31).integers(70, 160, (256, 256, 3), dtype=np.uint8)
    monkeypatch.setattr(pl, "detect", lambda *args: [(100, 90, 50, 50)])
    mask = np.zeros((150, 140), np.float32)
    mask[16:135, 25:101] = 1
    mask[16:135, 24] = .5
    monkeypatch.setattr(pl, "matte", lambda *args: mask)
    report = {"elements": [{"role": "asset", "id": "art-2", "x": 60, "y": 55, "w": 140, "h": 150}]}
    line = {"ocr_box_px": [100, 80, 40, 25]}
    assert pl.propose(rgb, [line], report, tmp_path, tmp_path)["status"] == "review-text-overlap"
    assert not list(tmp_path.iterdir())
    result = pl.propose(rgb, [], report, tmp_path, tmp_path)
    assert result["source_layer"] == "art-2" and len(report["elements"]) == 1
    assert [result["element"][k] for k in ("x", "y", "w", "h")] == [84, 71, 77, 119]
    with Image.open(tmp_path / "portrait.png") as layer:
        assert layer.getpixel((0, 0))[3] == 128
    with Image.open(tmp_path / "portrait-mask.png") as full:
        assert full.size == (256, 256) and full.getpixel((84, 71)) == 128


def portrait_scene(tmp_path, complex_background, embedded=False):

    clean = np.full((160, 280, 3), 201, np.uint8)
    if complex_background:
        clean = np.random.default_rng(42).integers(20, 180, clean.shape, dtype=np.uint8)
    source = clean.copy()
    source[44:121, 120:170] = [150, 30, 70]
    mask = np.zeros(source.shape[:2], np.uint8)
    mask[44:121, 120:170] = 255
    Image.fromarray(mask).save(tmp_path / "portrait-mask.png")
    Image.fromarray(np.zeros_like(mask)).save(tmp_path / "repair-mask.png")
    report = {"elements": [], "unresolved": [{"reason": "no-confident-layers"}], "regions": [],
              "repair_mask": "repair-mask.png", "portrait": {
                  "status": "candidate", "mask": "portrait-mask.png", "requires_clean_background": True,
                  "source_layer": "photo" if embedded else "background",
                  "element": {"id": "portrait", "x": 120, "y": 44, "w": 50, "h": 77}}}
    if embedded:
        Image.fromarray(source[20:140, 75:225]).save(tmp_path / "photo.png")
        report["elements"] = [{"id": "background"}, {"id": "photo", "path": "photo.png",
                                                      "x": 75, "y": 20, "w": 150, "h": 120}]
    return source, clean, report


@pytest.mark.parametrize("embedded", [False, True])
def test_portrait_complex_repair_localized(tmp_path, monkeypatch, embedded):
    import portrait_repair as pr

    src, _, report = portrait_scene(tmp_path, True, embedded)
    calls = []

    def predict(crop, mask, folder, sessions):
        calls.append(crop.shape)
        return np.full_like(crop, 77)

    monkeypatch.setattr(pr, "inpaint", predict)
    (tmp_path / "lama.onnx").touch()
    result = pr.repair(src, [], report, tmp_path, tmp_path)
    assert result["status"] == "estimated" and result["method"] == "lama"
    assert not report["portrait"]["requires_clean_background"]
    assert [e["id"] for e in report["elements"]][-2:] == ["photo" if embedded else "background", "portrait"]
    with Image.open(tmp_path / result["path"]) as restored, Image.open(tmp_path / result["mask"]) as mask:
        area = np.s_[20:140, 75:225] if embedded else np.s_[:, :]
        missing = np.asarray(mask)[area] > 0
        assert calls == [src[area].shape]
        assert np.all(np.asarray(restored)[missing] == 77)
        assert np.array_equal(np.asarray(restored)[~missing], src[area][~missing])


def test_portrait_smooth_never_loads_model(tmp_path, monkeypatch):
    import portrait_repair as pr

    src, clean, report = portrait_scene(tmp_path, False)
    (tmp_path / "lama.onnx").touch()
    monkeypatch.setattr(pr, "inpaint", lambda *args: pytest.fail("unnecessary model"))
    result = pr.repair(src, [], report, tmp_path, tmp_path)
    assert result["method"] == "smooth"
    with Image.open(tmp_path / result["path"]) as repaired:
        assert np.array_equal(np.asarray(repaired), clean)


def test_portrait_repair_preserves_candidates_on_failure(tmp_path):
    from portrait_repair import repair

    src, _, report = portrait_scene(tmp_path, True)
    line = {"ocr_box_px": [118, 50, 2, 25]}
    assert repair(src, [line], report, tmp_path, tmp_path)["status"] == "review-text-overlap"
    assert repair(src, [], report, tmp_path, tmp_path)["status"] == "model-not-installed"
    (tmp_path / "lama.onnx").write_bytes(b"wrong")
    assert repair(src, [], report, tmp_path, tmp_path)["status"] == "model-unavailable"
    assert not report["elements"] and report["portrait"]["requires_clean_background"]
    assert not (tmp_path / "background.png").exists()


def test_layer_directory_reuses_ocr_and_releases_sessions(tmp_path, monkeypatch):
    import auto_layers
    import portrait_layers
    import portrait_repair

    source = tmp_path / "inputs"
    source.mkdir()
    for name, color in [("002.jpg", "black"), ("001.PNG", "white")]:
        Image.new("RGB", (256, 256), color).save(source / name)
    (source / "notes.txt").write_text("ignored", encoding="utf8")
    engines = []
    monkeypatch.setattr(auto_layers, "load_engine", lambda detail: engines.append(object()) or engines[-1])
    monkeypatch.setattr(auto_layers, "recognize", lambda *args: [])
    monkeypatch.setattr(portrait_layers, "model", lambda *args: pytest.fail("loaded an unused model"))
    monkeypatch.setattr(portrait_repair, "lama_session", lambda *args: pytest.fail("started LaMa"))
    for name in ("run-a", "run-b"):
        dest = tmp_path / name
        assert main(["--offline", "layers", "--auto", str(source), str(dest),
                     "--portrait-models", str(tmp_path)]) == 0
        pages = read_json(dest / "index.json")["pages"]
        assert [page["source"] for page in pages] == ["001.PNG", "002.jpg"]
        for page in pages:
            report = read_json(dest / page["report"])
            assert report["source_sha256"] == page["source_sha256"]
            assert report["portrait"]["status"] == "skip-simple"
    assert len(engines) == 2
    (source / "003.png").write_bytes(b"invalid")
    with pytest.raises(OSError):
        auto_layers.auto_layers(source, tmp_path / "partial")
    assert not (tmp_path / "partial").exists()


def test_lama_reuses_only_session_and_runs_each_input(tmp_path, monkeypatch):
    import portrait_repair as pr

    created = []

    class Session:
        def __init__(self, folder):
            created.append(folder)

        def run(self, outputs, feed):
            assert feed["image"].shape == (1, 3, 512, 512)
            assert feed["mask"].shape == (1, 1, 512, 512)
            return [feed["image"] * 255]

    monkeypatch.setattr(pr, "lama_session", Session)
    sessions = {}
    for color in (20, 90):
        src = np.full((90, 120, 3), color, np.uint8)
        assert np.array_equal(pr.inpaint(src, np.ones((90, 120), bool), tmp_path, sessions), src)
    assert created == [tmp_path]
    pr.inpaint(src, np.ones((90, 120), bool), tmp_path, {})
    assert created == [tmp_path, tmp_path]
