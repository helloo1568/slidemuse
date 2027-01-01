"""Source-only research tools must work without the original experiments."""

import json

import numpy as np
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from research.compare_edits import compare, signal
from research.review_trial import add_weak, schedule
from research.text_target import inspect_shapes
from tools.study_layout import run
from tools.study_report import collect


def test_legacy_image_pair_controls():
    a = np.zeros((9, 11, 3), np.uint8)
    b = a.copy()
    b[1:6, 3:9, 2] = 16
    full = [(1, 1, 9, 7)]
    assert signal(a, b, full)["pixels"] == 0
    b[1:6, 3:9, 2] = 255
    assert signal(a, b, full + full) == {
        "area": 48,
        "pixels": 30,
        "largest": 30,
        "cells": 6,
        "half": 6,
    }
    b = a.copy()
    for i in range(1, 4):
        b[i, i, 0] = 17
    result = signal(a, b, [(0, 0, 11, 9)])
    assert result == {"area": 99, "pixels": 3, "largest": 3, "cells": 20, "half": 0}
    b[0::2, 0::2] = 255
    a[1::2, 0::2] = 255
    assert signal(a, b, [(0, 0, 11, 9)])["half"] == 0
    assert signal(a, b, [])["pixels"] is None


def test_only_overlap_with_a_separate_edit_counts(tmp_path):
    a = np.full((20, 20, 3), 255, np.uint8)
    b = a.copy()
    b[1:5, 2:6] = 0
    b[15:19, 10:14] = 0
    c = a.copy()
    c[1:3, 2:6] = 0
    files = [tmp_path / (n + ".png") for n in ("before", "multi", "single")]
    for array, path in zip([a, b, c], files, strict=True):
        Image.fromarray(array).save(path)
    result = compare(
        files[0], files[1], [[0, 0, 50, 50], [50, 50, 50, 50]], [files[0], files[2]]
    )
    target, neighbour = result["against_single_edit"]
    assert target["visible"] and target["inside"] == target["outside"] == 16
    assert target["common_inside"] == 8
    assert not neighbour["visible"] and neighbour["common_inside"] == 0
    assert result["pixels"] == 32
    with pytest.raises(ValueError):
        compare(files[0], files[1], [[55, 40, 50, 60]])


def test_trials_are_balanced_and_weak_signals_redirect_only_one_target():
    rows = schedule(["X", "Y"])
    assert rows == schedule(["Y", "X"]) and len(rows) == 32
    with pytest.raises(ValueError):
        schedule(["X", "X"])
    row = {"route": "local", "members": 2, "unclaimed": 3, "inside": 3, "strong": 2}
    assert add_weak(row)["route"] == "check_weak" and row["route"] == "local"
    assert add_weak(dict(row, strong=3))["route"] == "local"
    assert add_weak(dict(row, members=1))["route"] == "local"


def test_split_phrase_and_duplicate_shapes_reported_separately():
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    for i, value in enumerate(["月收入", "１２万元", "月收入"]):
        page.shapes.add_textbox(
            Inches(i * 3), Inches(1), Inches(2), Inches(1)
        ).text = value
    whole = [0, 0, 1280, 720]
    assert inspect_shapes(deck, "月收入12万元", whole)[2] == "split"
    assert inspect_shapes(deck, "月收入", whole)[2] == "ambiguous"
    info, shape, reason = inspect_shapes(deck, "月收入", [0, 0, 410, 720])
    assert (
        reason == "matched"
        and shape.shape_id == page.shapes[0].shape_id
        and info["eligible"] == 1
    )
    assert inspect_shapes(deck, "12万元", [0, 0, 410, 720])[2] == "elsewhere"


def test_local_index_is_repeatable_and_excludes_slide_text(tmp_path):
    source = tmp_path / "decks"
    folder = source / "演示"
    folder.mkdir(parents=True)
    deck = Presentation()
    paragraph = "发车间隔缩短后，工作日乘客在站台等车的时间也随之缩短。" * 7
    for _ in range(3):
        page = deck.slides.add_slide(deck.slide_layouts[6])
        page.shapes.add_textbox(
            Inches(1), Inches(2), Inches(8), Inches(3)
        ).text = paragraph
    deck.save(folder / "one.pptx")
    (folder / "copy.pptx").write_bytes((folder / "one.pptx").read_bytes())
    (folder / "bad.pptx").write_bytes(b"invalid")
    measurements = tmp_path / "work"
    run(source, measurements)
    run(source, measurements)
    assert len((measurements / "本地测量.jsonl").read_text("utf8").splitlines()) == 3
    dest = tmp_path / "report"
    collect(source, measurements, dest)
    totals = json.loads((dest / "测量汇总.json").read_text("utf8"))["totals"]
    assert (
        totals["files"] == 3
        and totals["unique"]
        == totals["duplicate"]
        == totals["unreadable"]
        == totals["detailed"]
        == 1
    )
    html = (dest / "筛选本地样稿.html").read_text("utf8")
    assert "__LOCAL_DATA__" not in html and "发车间隔" not in html and "file:" in html
