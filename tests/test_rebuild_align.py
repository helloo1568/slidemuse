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


def test_native_inline_styles_preserve_text_and_line_breaks(tmp_path):
    from build_editable_ppt import build_deck

    e = {"id": "headline", "type": "text", "text": "记录 AI\n再出发", "font_size": 26,
         "font": "Microsoft YaHei", "x": 30, "y": 20, "w": 600, "h": 200,
         "spans": [{"start": 3, "end": 5, "font": "Arial", "bold": True,
                    "italic": True, "color": "#CA3020", "font_size": 33}],
         "tracking_pt": 2, "text_outline": {"color": "#224466", "width_pt": 1.5},
         "text_gradient": {"start": "#EE8040", "end": "#004488", "angle": 90}}
    scene = {"version": "1.0", "canvas": {"width": 800, "height": 450},
             "slides": [{"id": "cover", "elements": [e]}]}
    path = tmp_path / "scene.json"
    write_json(path, scene)
    build_deck(path, tmp_path / "out.pptx")
    shapes = Presentation(tmp_path / "out.pptx").slides[0].shapes
    assert len(shapes) == 1 and shapes[0].text == e["text"]
    first, second = shapes[0].text_frame.paragraphs
    span = first.runs[1]
    assert span.text == "AI" and span.font.name == "Arial" and span.font.size.pt == 33
    assert span.font.bold and span.font.italic and str(span.font.color.rgb) == "CA3020"
    assert span.font._rPr.get("spc") == "200"
    assert span._r.xpath("./a:rPr/a:ln")[0].get("w") == "19050"
    assert second.runs[0]._r.xpath("./a:rPr/a:gradFill/a:gsLst/a:gs/a:srgbClr")[0].get("val") == "EE8040"
    e["spans"].append({"start": 4, "end": 6, "bold": True})
    write_json(path, scene)
    with pytest.raises(ValueError, match="spans"):
        build_deck(path, tmp_path / "invalid.pptx")


def test_rich_color_and_effect_candidates():
    from rebuild_rich import screen_rich

    e = {"text": "甲乙丙丁", "color": "#202020"}
    pixels = np.full((80, 240, 3), 255, dtype=np.uint8)
    pixels[10:60, 20:220] = 32
    current = Image.fromarray(pixels)
    accent = pixels.copy()
    accent[10:60, 70:120] = [206, 47, 33]
    result = screen_rich(e, Image.fromarray(accent), current, 1.6, [])
    assert {"spans": [{"start": 1, "end": 2, "color": "#CE2F21"}]} in result["variants"]
    outline = pixels.copy()
    outline[9:12, 20:220] = [206, 47, 33]
    result = screen_rich(e, Image.fromarray(outline), current, 1.6, [])
    assert {"text_outline": {"color": "#CE2F21", "width_pt": 1.5}} in result["variants"]
    gradient = pixels.copy()
    gradient[10:60, 20:220, 0] = np.arange(40, 240)
    result = screen_rich(e, Image.fromarray(gradient), current, 1.6, [])
    assert any(v.get("text_gradient", {}).get("angle") == 0 for v in result["variants"])
    assert screen_rich(e, current, current, 1.6, []) is None


def test_effects_allow_only_exact_restoration_outside_box(tmp_path):
    frame = sample(tmp_path)
    old = frame(74)
    old.putpixel((250, 125), (30, 30, 30))
    old.save(tmp_path / "old.png")
    new = frame(60)
    move = {"check_px": [50, 50, 200, 100], "style": {"text_gradient": {}}}
    for color, expected in [(255, True), (254, False)]:
        new.putpixel((250, 125), (color, color, color))
        new.save(tmp_path / "new.png")
        assert bool(align.improves(tmp_path / "source.png", tmp_path / "old.png",
                                   tmp_path / "new.png", [move])) is expected


def test_wider_latin_word_can_shift_the_trailing_chinese():
    from rebuild_rich import screen_rich

    pixels = np.full((70, 450, 3), 255, dtype=np.uint8)
    pixels[15:50, 10:410] = 32
    reference = pixels.copy()
    reference[15:35, 150:255] = 255
    reference[15:35, 300:409] = 255
    e = {"text": "城市 SOUND 计划", "color": "#202020", "font": "Microsoft YaHei"}
    job = screen_rich(e, Image.fromarray(reference), Image.fromarray(pixels), 1.6, [], ["Arial"])
    assert {"spans": [{"start": 3, "end": 8, "font": "Arial", "bold": True}]} in job["variants"]


def test_multiline_offsets_and_ambiguous_bands():
    from rebuild_rich import screen_rich

    e = {"text": "甲乙丙丁\n戊己庚辛", "color": "#202020"}
    pixels = np.full((140, 240, 3), 255, dtype=np.uint8)
    pixels[10:60, 20:220] = pixels[80:130, 20:220] = 32
    current = Image.fromarray(pixels)
    accent = pixels.copy()
    accent[10:60, 70:120] = [206, 47, 33]
    accent[80:130, 120:170] = [20, 120, 88]
    job = screen_rich(e, Image.fromarray(accent), current, 1.6, [])
    assert job["variants"][0]["spans"] == [
        {"start": 1, "end": 2, "color": "#CE2F21"},
        {"start": 7, "end": 8, "color": "#147858"}]
    assert job["cuts"] == [0, 70, 140]
    assert len(job["variants"]) == 2
    assert screen_rich(e, current, current, 1.6, []) is None
    accent[55:89, 30:50] = 32
    assert screen_rich(e, Image.fromarray(accent), current, 1.6, []) is None


def test_multiline_rejects_regression_in_one_line(tmp_path):
    source, before, after = [tmp_path / f"{name}.png" for name in ("source", "before", "after")]
    pixels = np.zeros((100, 100, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(source)
    pixels[:40] = 255
    Image.fromarray(pixels).save(before)
    pixels[:40] = 0
    pixels[60:62] = 255
    Image.fromarray(pixels).save(after)
    move = {"check_px": [0, 0, 100, 100], "line_cuts_px": [0, 50, 100]}
    assert not align.improves(source, before, after, [move])


@pytest.mark.parametrize("direction", ["up", "down"])
def test_native_art_and_curvature(tmp_path, direction):
    from build_editable_ppt import build_deck
    from rebuild_rich import screen_rich

    e = {"id": "art", "type": "text", "text": "SOUND", "color": "#202020",
         "x": 30, "y": 20, "w": 600, "h": 200}
    pixels = np.full((150, 240, 3), 255, dtype=np.uint8)
    pixels[50:80, 20:220] = 32
    current = Image.fromarray(pixels)
    arch = np.full_like(pixels, 255)
    for x in range(20, 220):
        y = 30 + (x-120)**2 // 150
        arch[y:y+30, x] = 32
    if direction == "down":
        arch = arch[::-1]
    job = screen_rich(e, Image.fromarray(arch), current, 1.6, [])
    assert {"text_arc": direction} in job["variants"]
    solid = pixels.copy()
    solid[80:84, 20:224] = solid[50:80, 220:224] = [206, 47, 33]
    depth = screen_rich(e, Image.fromarray(solid), current, 1.6, [])["variants"][0]["text_depth"]
    assert depth["direction"] == "BottomRight"
    scene = {"version": "1.0", "canvas": {"width": 800, "height": 450},
             "slides": [{"id": "cover", "elements": [dict(e, text_arc=direction),
                         dict(e, id="depth", y=230, text_depth=depth)]}]}
    path = tmp_path / "scene.json"
    write_json(path, scene)
    build_deck(path, tmp_path / "out.pptx")
    arc, side = Presentation(tmp_path / "out.pptx").slides[0].shapes
    assert arc.text == side.text == "SOUND"
    assert arc._element.xpath(".//a:prstTxWarp")[0].get("prst") == "textArch" + direction.title() + "Pour"
    assert side._element.xpath(".//a:camera")[0].get("prst") == "obliqueBottomRight"
    assert int(side._element.xpath(".//a:sp3d")[0].get("extrusionH")) == depth["depth_pt"] * 12700


def test_variable_width_brush_requires_isolated_curved_ink():
    from rebuild_rich import screen_rich

    e = {"text": "BRUSH", "color": "#202020"}
    pixels = np.full((120, 240, 3), 255, dtype=np.uint8)
    pixels[15:65, 20:220] = 32
    current = Image.fromarray(pixels)
    for curved in (False, True):
        reference = pixels.copy()
        for x in range(20, 220):
            y = 88 + (round(7*np.sin(x/20)) if curved else 0)
            reference[y:y+5+x//80, x] = (220, 50, 40)
        job = screen_rich(e, Image.fromarray(reference), current, 1.6, [])
        strokes = [p["brush_stroke"] for p in (job or {}).get("variants", []) if "brush_stroke" in p]
        assert bool(strokes) == curved
    assert strokes[0]["color"] == "#DC3228"
    assert 3 <= len(strokes[0]["points"]) <= 256
    reference[:, 0] = (0, 255, 0)
    assert screen_rich(e, Image.fromarray(reference), current, 1.6, []) is None


def test_wave_envelope_and_native_bevel(tmp_path):
    from build_editable_ppt import build_deck
    from rebuild_rich import depth_variants, screen_rich

    pixels = np.full((120, 240, 3), 255, dtype=np.uint8)
    pixels[35:85, 45:195] = 32
    reference = np.full_like(pixels, 255)
    for x in range(240):
        y = 21 + round(20*np.sin(x/38))
        reference[y:y+78, x] = 32
    e = {"id": "wave", "type": "text", "text": "RIPPLE", "color": "#202020",
         "x": 30, "y": 20, "w": 600, "h": 120}
    job = screen_rich(e, Image.fromarray(reference), Image.fromarray(pixels), 1.6, [])
    patch = {"text_warp": "wave1", "wave_adjust": 20000}
    assert patch in job["variants"]
    ext = np.array([1, 105])
    old = np.array([0, 100])
    args = (ext, ext, old, old, np.array([42, 20, 40]), 1.66667)
    assert all("bevel" not in v["text_depth"] for v in depth_variants(*args, False))
    relief = list(depth_variants(*args, True))
    assert len(relief) <= 8 and relief[0]["text_depth"]["bevel"] == "circle"
    stroke = {"color": "#CC3311", "points": [[.1, .9], [.6, .85], [.95, .96], [.5, .93]]}
    elements = [dict(e, **patch), dict(e, id="relief", y=160, **relief[0]),
                dict(e, id="brush", y=300, brush_stroke=stroke)]
    scene = {"version": "1.0", "canvas": {"width": 800, "height": 450},
             "slides": [{"id": "cover", "elements": elements}]}
    path = tmp_path / "scene.json"
    write_json(path, scene)
    build_deck(path, tmp_path / "out.pptx")
    wave, depth, brush, ink = Presentation(tmp_path / "out.pptx").slides[0].shapes
    assert wave.text == depth.text == brush.text == e["text"]
    assert wave._element.xpath(".//a:prstTxWarp")[0].get("prst") == "textWave1"
    assert wave._element.xpath(".//a:gd")[0].get("fmla") == "val 20000"
    for tag in ("bevelT", "bevelB"):
        assert depth._element.xpath(f".//a:{tag}")[0].get("prst") == "circle"
    assert ink._element.xpath(".//a:custGeom/a:pathLst")
    elements[0].update(text_arc="down")
    write_json(path, scene)
    with pytest.raises(ValueError, match="text_arc"):
        build_deck(path, tmp_path / "invalid.pptx")
