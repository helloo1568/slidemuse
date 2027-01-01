import numpy as np
from PIL import Image
from pro_fit import propose, space_headline
from pro_layer import complete_patch, lettering_surface
from pro_rebuild import text_surface


def title():
    return {
        "text": "货物转运全过程",
        "font_size": 60,
        "bold": True,
        "text_outline": {"width_pt": 1.4},
        "tracking_pt": -4.5,
    }


def test_calibrate_after_mixed_1671_and_1672_pixel_pages():
    element = dict(title(), x=1323, y=918, w=347.175063, h=22.000063)
    metric = {
        "status": "measured",
        "expected": [1339, 920, 317, 21],
        "actual": [1333, 918, 317, 21],
        "offset": [6, 2],
    }
    row = propose(element, {}, metric, (1, 1), (1672, 941))
    assert row["x"] + row["w"] <= 1672 and row["y"] + row["h"] <= 941


def test_headline_auto_spacing_and_explicit_overrides():
    result = space_headline(title(), {})
    assert result["tracking_pt"] == 0 and 55 < result["font_size"] < 60
    assert result["text_outline"]["width_pt"] < 1
    assert space_headline(result.copy(), {}) == result
    for arg in ["tracking_pt", "text_outline", "font_size", "spans"]:
        assert space_headline(title(), {arg: True}) == title()


def test_fit_does_not_affect_normal_tags_or_values():
    for a in (
        {"text": "目录"},
        {"text": "24,000"},
        {"bold": False, "tracking_pt": 0.1},
        {"font_size": 20, "tracking_pt": -0.5},
        {"tracking_pt": 0.25},
    ):
        assert space_headline({**title(), **a}, {}) == {**title(), **a}


def test_compact_caption_keeps_readable_spacing():
    row = {
        "text": "公里看路有多长，吨看货物有多重。",
        "font_size": 17.62,
        "tracking_pt": -3.81,
    }
    out = space_headline(row, {})
    assert out["tracking_pt"] == 0 and 13.7 < out["font_size"] < 14.5


def test_fit_measures_against_independent_picture_pixels(tmp_path):
    layer = tmp_path / "p"
    layer.mkdir()
    Image.new("RGB", (200, 100), (5, 10, 9)).save(layer / "plate.png")
    Image.new("RGBA", (60, 60), (255, 10, 9, 128)).save(layer / "blue.png")
    meta = {
        "id": "p",
        "pictures": [{"x": 40, "y": 10, "w": 60, "h": 60, "path": "p/blue.png"}],
        "measurements": [{"ink_box": [80, 45, 45, 30]}],
    }
    under = text_surface(tmp_path, meta)
    assert tuple(under[30, 90]) == (130, 10, 9) and tuple(under[35, 120]) == (5, 10, 9)
    assert np.all(np.asarray(Image.open(layer / "plate.png")) == [5, 10, 9])


def test_headline_and_tag_do_not_bleed_into_each_other():
    blue, gold = [5, 30, 69], [250, 206, 90]
    clean = np.full((130, 300, 3), blue, dtype=np.uint8)
    clean[72:126, 13:270] = gold
    mask = np.zeros(clean.shape[:2], np.uint8)
    mask[12:68, 40:77] = 1
    mask[78:119, 48:84] = 1
    page = clean.copy()
    page[mask > 0] = 233
    before = page.copy()
    assert np.array_equal(complete_patch(page, mask, lettering=True), clean)
    assert np.array_equal(before, page)


def test_textured_edges_keep_the_original_interpolation_input():
    sample = np.random.default_rng(733).integers(0, 256, (90, 80, 3), dtype=np.uint8)
    holes = np.zeros(sample.shape[:2], np.uint8)
    holes[15:75, 20:60] = 1
    assert lettering_surface(sample, holes, holes > 0) is sample
    assert np.array_equal(
        complete_patch(sample, holes, lettering=True), complete_patch(sample, holes)
    )
