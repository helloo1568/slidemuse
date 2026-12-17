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


def test_typography_screen_only_on_real_style_differences():
    from rebuild_typography import screen, script

    original = np.full((90, 300), 255, dtype=np.int16)
    original[10:30, 10:210] = 0
    original[50:70, 10:210] = 0
    e = {"text": "第一行\n第二行", "color": "#000000", "font": "Original", "line_spacing": 1.2}
    assert script(e["text"]) != script("Latin label")
    assert screen(e, original, original, []) is None
    assert screen(e, original, np.roll(original, 5, axis=0), []) is None
    assert screen(e, original, np.full_like(original, 255), []) is None
    shifted = original.copy()
    shifted[50:70] = 255
    shifted[42:62, 10:210] = 0
    job = screen(e, original, shifted, ["Other"])
    assert {"line_spacing": 1.5} in job["variants"]
    assert {"font": "Other", "line_spacing": 1.5} in job["variants"]
    shifted[:, 0:5] = 0
    assert screen(e, original, shifted, []) is None


def test_size_and_weight_candidates():
    from rebuild_typography import screen

    original = np.full((64, 340), 255, dtype=np.int16)
    original[6:54, 10:250] = 0
    rendered = np.full_like(original, 255)
    rendered[6:46, 10:210] = 0
    e = {"text": "Title", "font_size": 20, "color": "#000000"}
    samples = screen(e, original, rendered, [])
    assert {"font_size": 24, "bold": True} in samples["variants"]
    assert all("line_spacing" not in patch for patch in samples["variants"])


def test_typography_retries_only_bad_page_and_verifies_output(tmp_path, monkeypatch):
    import rebuild_typography as typography

    def frame(bold):
        rgb = np.full((900, 1600, 3), 255, dtype=np.uint8)
        for x in range(45, 320, 25):
            rgb[48:80, x:x+(12 if bold else 6)] = 0
        return Image.fromarray(rgb)

    frame(True).save(tmp_path / "ref.png")
    scene = {"version": "1.0", "canvas": {"width": 1600, "height": 900}, "slides": [
        {"id": f"s{n}", "source_image": "ref.png", "elements": [
            {"id": "title", "type": "text", "text": "Title", "font_size": 20, "bold": n == 1,
             "color": "#000000", "x": 30, "y": 30, "w": 300, "h": 80}]} for n in [1, 2]]}
    write_json(tmp_path / "input.json", scene)
    calls = []

    def render(deck, frames, width, backend, numbers):
        calls.append(numbers)
        frames.mkdir()
        doc = Presentation(deck)
        for n in numbers:
            bold = doc.slides[n-1].shapes[0].text_frame.paragraphs[0].font.bold
            frame(bold).save(frames / f"{n:03d}.png")
        return "powerpoint"

    def samples(jobs, canvas, root, backend):
        assert [job["page"] for job in jobs] == [1]
        assert {"bold": True} in jobs[0]["variants"]
        jobs[0]["patch"] = {"bold": True}

    monkeypatch.setattr(align, "render_selected", render)
    monkeypatch.setattr(typography, "choose", samples)
    report = read_json(align.align(tmp_path / "input.json", tmp_path / "corrected"))
    assert calls == [[1, 2], [2]]
    assert report["pages"][1]["moves"][0]["style"] == {"bold": True}
    assert report["pages"][1]["alignment"] == "corrected"
    calls.clear()
    align.align(tmp_path / "corrected/scene.json", tmp_path / "verified")
    assert calls == [[1, 2]]
