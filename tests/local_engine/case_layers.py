import io
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches
from pro_common import digest, sha, write
from pro_ghost import nearby, nearby_opaque_pixels
from pro_layer import (
    complete_patch,
    detect_effects,
    match_plate,
    object_pixels,
    text_masks,
)
from pro_ocr import doctor
from pro_probe import perform
from pro_qa import compare_layout, linked, promise_checks
from pro_rebuild import (
    decisions,
    load_checkpoint,
    page_id,
    recover_layers,
    remember_failure,
)
from pro_scan import reconcile, sources, verified
from render_process import diagnostics


def row(k, s, b, score=0.96):
    return {"id": k, "text": s, "ocr_box_px": b, "confidence": score}


def test_dual_ocr_recovers_unit_and_preserves_disagreement():
    a = row("R01", "263", [30, 40, 120, 50])
    units = row("R02", "个", [47, 97, 30, 30])
    result = reconcile([a], [a, units])
    assert (
        len(result) == 2
        and result[1]["text"] == "个"
        and "单字符" in result[1]["flags"]
    )
    wrong = row("R01", "28.3", [30, 40, 120, 50])
    read = reconcile([a], [wrong])[0]
    assert read["alternative"] == "28.3" and "数字或符号分歧" in read["flags"]


def test_merge_smaller_type_as_separate_native_words():
    a = row("R01", "3.5%", [0, 1, 114, 40])
    parts = [row("R01", "3.5", [3, 2, 74, 40]), row("R02", "%", [83, 13, 29, 26])]
    assert [r["text"] for r in reconcile([a], parts)] == ["3.5", "%"]


def test_missing_models_is_not_success(monkeypatch):
    import pro_ocr

    def missing():
        raise RuntimeError("损坏")

    monkeypatch.setattr(pro_ocr, "model_paths", missing)
    report = doctor(True)
    assert (
        not report["ready"]
        and "损坏" in report["message"]
        and "修复" not in report.get("smoke", "")
    )


def test_real_text_removal_preserves_untouched_regions():
    im = Image.new("RGB", (660, 210), "#142838")
    brush = ImageDraw.Draw(im)
    font_path = (
        Path(__file__).resolve().parents[2] / "scripts/data/SlidemuseTech-Bold.ttf"
    )
    font = ImageFont.truetype(str(font_path), 86)
    brush.text((64, 30), "219.4", font=font, fill="#fce6af")
    brush.rectangle([529, 40, 608, 150], fill="#34859c")
    src = np.asarray(im)
    keep = np.zeros(src.shape[:2], bool)
    keep[35:160, 520:630] = True
    masks, ink, rows = text_masks(src, [row("R01", "219.4", [54, 24, 298, 120])], keep)
    plate = complete_patch(src, masks)
    assert rows[0]["light"] and ink.sum() > 400
    assert np.array_equal(src[~masks.astype(bool)], plate[~masks.astype(bool)])
    assert np.array_equal(src[keep], plate[keep])
    assert plate[ink.astype(bool)].max() < 85
    with pytest.raises(ValueError, match="保护"):
        text_masks(src, [row("R01", "219.4", [54, 24, 298, 120])], ink.astype(bool))


def test_reject_shifted_or_unauthorized_plate():
    a = np.zeros((200, 320, 3), np.uint8)
    a[10:80, 20:90] = 255
    b = a.copy()
    b[48:72, 50:92] = 10
    mask = np.zeros(a.shape[:2], np.uint8)
    mask[45:74, 48:98] = 1
    protect = np.zeros_like(mask, bool)
    assert match_plate(a, b, mask, protect)["unexpected"] == 0
    with pytest.raises(ValueError):
        match_plate(a, np.roll(a, 3, axis=1), mask, protect)
    protect[49, 54] = True
    with pytest.raises(ValueError, match="受保护"):
        match_plate(a, b, mask, protect)


def test_gradient_and_shadow_detected_only_with_support():
    array = np.zeros((130, 220, 3), np.uint8) + 40
    base = array.copy()
    ink = np.zeros(array.shape[:2], np.uint8)
    ink[15:115, 40:180] = 1
    array[7:123, 32:188] = 24
    array[15:115, 40:180, :] = np.linspace([253, 226, 177], [206, 162, 86], 100)[
        :, None, :
    ]
    value = {"light": True, "ink_box": [40, 15, 140, 100]}
    fx = detect_effects(array, base, ink, value)
    assert (
        fx["text_gradient"]["angle"] == 270 and 0.1 < fx["text_shadow"]["opacity"] < 0.5
    )
    array[ink.astype(bool)] = 240
    array[~ink.astype(bool)] = 40
    assert detect_effects(array, base, ink, value) == {}


def test_picture_cutouts_and_coordinates():
    a = np.full((270, 420, 3), 200, np.uint8)
    a[55:170, 73:203] = [60, 160, 200]
    points = [[1, 1], [95, 10], [110, 108], [8, 72]]
    _, rgba, repair = object_pixels(
        a,
        {"id": "plane", "mode": "polygon", "box": [70, 50, 142, 132], "points": points},
    )
    assert rgba.shape == (132, 142, 4) and rgba[0, -1, 3] == 0 and repair.sum() > 400
    with pytest.raises(ValueError):
        object_pixels(
            a,
            {"id": "bad", "mode": "polygon", "box": [70, 50, 20, 20], "points": points},
        )


@pytest.mark.parametrize("dx,dy", [(2, 0), (-2, 0), (4, -3), (0, 4), (-4, -4)])
@pytest.mark.parametrize("jpeg", [False, True])
def test_ghosts_even_if_shifted(dx, dy, jpeg):
    rng = np.random.default_rng(211)
    front = cv2.resize(
        rng.integers(0, 256, (41, 50, 3), np.uint8),
        (300, 250),
        interpolation=cv2.INTER_CUBIC,
    )
    under = np.roll(front, (dy, dx), axis=(0, 1))
    if jpeg:
        ok, data = cv2.imencode(".jpg", under, [cv2.IMWRITE_JPEG_QUALITY, 88])
        assert ok
        under = cv2.imdecode(data, cv2.IMREAD_COLOR)
    assert nearby(front, under) == (True, [dx, dy])
    alpha = np.zeros(front.shape[:2], np.uint8)
    cv2.ellipse(alpha, (150, 125), (98, 92), 32, 0, 360, 255, -1)
    combo = np.dstack([front, alpha])
    combo[alpha == 0, :3] = 0
    assert nearby_opaque_pixels(combo, under) == (True, [dx, dy])
    assert not nearby(front, np.flip(under, axis=1))[0]
    assert not nearby_opaque_pixels(combo, np.flip(under, axis=1))[0]


def test_low_contrast_does_not_claim_match():
    arr = np.full((140, 140, 3), 208, dtype=np.uint8)
    assert nearby(arr, arr)[0] is False
    assert (
        nearby_opaque_pixels(
            np.dstack([arr, np.zeros((140, 140), dtype=np.uint8)]), arr
        )[0]
        is False
    )


def test_location_and_overall_drift():
    def obj(x, y):
        return SimpleNamespace(shape_type=0, left=x, top=y, width=80, height=50)

    assert linked(obj(0, 0), obj(0, 61), "below")
    assert not linked(obj(0, 0), obj(200, 61), "below")
    assert linked(obj(0, 0), obj(114, 0), "right")
    assert not linked(obj(0, 0), obj(114, 80), "right")
    a = np.zeros((200, 312, 3), np.uint8)
    assert not compare_layout(a, a)["major_drift"]
    assert compare_layout(a, a + 120)["major_drift"]


def test_promised_photo_and_data_cannot_disappear():
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    page = {
        "id": "p1",
        "lines": [],
        "declared_assets": [{"id": "human"}],
        "data_objects": [{"id": "chart1", "kind": "chart"}],
    }
    faults, warnings = promise_checks(
        page, {"checked": "核对一张独立图和一张图表。"}, s, prs
    )
    assert (
        len(faults) == 2
        and any("human" in r for r in faults)
        and any("chart1" in r for r in faults)
    )
    assert not warnings


def test_native_photo_move_and_replacement():
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for i, color in enumerate(["white", "blue", "red"]):
        data = io.BytesIO()
        Image.new("RGB", (200, 113), color).save(data, "PNG")
        data.seek(0)
        obj = s.shapes.add_picture(
            data,
            Inches(i),
            Inches(1 if i else 0),
            Inches(1) if i else prs.slide_width,
            Inches(1) if i else prs.slide_height,
        )
        obj.name = "plate" if i == 0 else ("pic" + str(i))
    rows = perform(prs)[0]["edits"]
    assert len(rows) == 2
    for edit in rows:
        assert (
            edit["action"] == "replace_move"
            and edit["after"] != edit["before"]
            and edit["from"] != edit["to"]
        )


def test_duplicate_decisions_rejected():
    page = {"id": "s01", "lines": [row("R01", "图标", [12, 30, 18, 30])]}
    with pytest.raises(ValueError):
        decisions(page, {"ignore": {"R01": "重复"}, "remove": {"R01": "删除"}})
    with pytest.raises(ValueError):
        decisions(page, {"correct": {"R02": "不存在"}})


def test_input_reading_order_and_changed_inventory(tmp_path):
    for k in ("2", "10"):
        Image.new("RGB", (160, 90), f"#{int(k):02X}2222").save(tmp_path / f"{k}.png")
    assert [label for _, label, _ in sources(tmp_path, tmp_path)] == ["2.png", "10.png"]
    inv = {
        "pages": [
            {
                "id": "s01",
                "source": "2.png",
                "lines": [],
                "size": [160, 90],
                "sha256": sha(tmp_path / "2.png"),
            }
        ]
    }
    write(tmp_path / "inventory.json", inv)
    write(
        tmp_path / "decisions.json", {"inventory_id": digest(inv), "pages": {"s01": {}}}
    )
    verified(tmp_path)
    (tmp_path / "2.png").write_bytes(b"changed")
    with pytest.raises(ValueError):
        verified(tmp_path)


def test_recovery_requires_unaltered_images(tmp_path):
    import pro_common

    stage = tmp_path / "stage"
    (stage / "s01").mkdir(parents=True)
    (stage / "s01" / "plate.png").write_bytes(b"ABC")
    state = {"version": pro_common.VERSION, "pages": {"s01": {"input": "a"}}}
    with pytest.raises(RuntimeError, match="--reuse"):
        remember_failure(
            stage, tmp_path / "candidate", state, RuntimeError("Interrupted test")
        )
    root = next(tmp_path.glob("candidate-中断-*"))
    path, manifest, answer = load_checkpoint(root)
    assert answer == state
    dest = tmp_path / "next"
    dest.mkdir()
    recover_layers(path, dest, manifest, "s01")
    assert (dest / "s01" / "plate.png").read_bytes() == b"ABC"
    (path / "s01" / "plate.png").write_bytes(b"changed")
    with pytest.raises(ValueError):
        load_checkpoint(root)
    assert page_id({"id": "p1"}, {"checked": "已检查"}, tmp_path, [12, 12]) == page_id(
        {"id": "p1"}, {}, tmp_path, [12, 12]
    )
    assert page_id(
        {"id": "p1"}, {"correct": {"R01": "改字"}}, tmp_path, [12, 12]
    ) != page_id({"id": "p1"}, {}, tmp_path, [12, 12])


def test_renderer_diagnostics():
    s = "中文路径没有足够内存"
    assert diagnostics(s.encode("utf8")) == s
    assert diagnostics(s.encode("gb18030")) == s

    class WesternWindowsOutput(bytes):
        def decode(self, encoding="utf-8", errors="strict"):
            # A single-byte system code page can silently consume Chinese text.
            return super().decode("cp1252" if encoding == "mbcs" else encoding, errors)

    assert diagnostics(WesternWindowsOutput(s.encode("gb18030"))) == s
    assert diagnostics(WesternWindowsOutput(b"Caf\xe9 file")) == "Café file"
