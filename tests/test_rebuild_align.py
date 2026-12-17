import numpy as np
import pytest
import rebuild_align as align
from json_io import read_json, write_json
from PIL import Image
from pptx import Presentation


def sample(tmp_path):
    pattern = np.random.default_rng(4).integers(0, 255, (26, 111, 3), dtype=np.uint8)

    def frame(x):
        pixels = np.full((180, 320, 3), 255, dtype=np.uint8)
        pixels[58:84, x:x+111] = pattern
        return Image.fromarray(pixels)

    frame(60).save(tmp_path / "source.png")
    scene = {"version": "1.0", "canvas": {"width": 320, "height": 180}, "slides": [
        {"id": f"s{n}", "source_image": "source.png", "elements": [
            {"id": "title", "type": "text", "text": "Verified title", "font_size": 18,
             "x": x, "y": 50, "w": 130, "h": 44}]} for n, x in enumerate([60, 74, 74])]}
    write_json(tmp_path / "input.json", scene)
    return frame


def test_only_offset_pages_retry_and_regression_rolls_back(tmp_path, monkeypatch):
    frame = sample(tmp_path)
    original = (tmp_path / "input.json").read_bytes()
    calls = []

    def render(deck, frames, width, backend, numbers):
        calls.append(numbers)
        frames.mkdir()
        doc = Presentation(deck)
        for n in numbers:
            shape = doc.slides[n-1].shapes[0]
            x = round(shape.left * 320 / doc.slide_width)
            assert shape.text == "Verified title"
            frame(110 if n == 3 and x == 60 else x).save(frames / f"{n:03d}.png")
        return "powerpoint"

    monkeypatch.setattr(align, "render_selected", render)
    dest = tmp_path / "result"
    report = read_json(align.align(tmp_path / "input.json", dest))
    assert calls == [[1, 2, 3], [2, 3], [2]]
    assert [row["alignment"] for row in report["pages"]] == ["unchanged", "corrected", "reverted"]
    assert [row["inspect"] for row in report["pages"]] == [False, False, True]
    assert (tmp_path / "input.json").read_bytes() == original
    assert report["sha256"] == align.sha256(dest / "editable.pptx")
    final = read_json(dest / "scene.json")
    assert [s["elements"][0]["x"] for s in final["slides"]] == [60, 60, 74]
    assert all((dest / slide["source_image"]).exists() for slide in final["slides"])
    assert (dest / "before/review.png").exists()
    with pytest.raises(ValueError, match="new alignment"):
        align.align(tmp_path / "input.json", dest)


def test_no_retry_on_exact_match(tmp_path, monkeypatch):
    frame = sample(tmp_path)
    calls = []

    def render(deck, frames, width, backend, numbers):
        calls.append(numbers)
        frames.mkdir()
        for n in numbers:
            frame(60).save(frames / f"{n:03d}.png")
        return "powerpoint"

    monkeypatch.setattr(align, "render_selected", render)
    result = read_json(align.align(tmp_path / "input.json", tmp_path / "dest"))
    assert calls == [[1, 2, 3]]
    assert not any(page["inspect"] for page in result["pages"])


def test_local_improvement_cannot_hide_changes_elsewhere(tmp_path):
    frame = sample(tmp_path)
    frame(74).save(tmp_path / "old.png")
    changed = frame(60)
    changed.putpixel((250, 125), (0, 0, 0))
    changed.save(tmp_path / "new.png")
    assert not align.improves(tmp_path / "source.png", tmp_path / "old.png", tmp_path / "new.png",
                              [{"check_px": [50, 50, 200, 100]}])
