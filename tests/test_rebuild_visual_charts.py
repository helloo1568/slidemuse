import hashlib
import json

import pytest
import rebuild_visual_review as review
from finalize_deck_run import recorded_deck
from PIL import Image
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
from test_editable_backend import invoke
from test_rebuild_contract_guards import (
    approved_job,
    manifest_for,
    record_page,
    success,
    write_json,
)


def chart_manifest(job):
    manifest = manifest_for(job)
    manifest["text_boxes"][0]["id"] = "title"
    manifest["tables"] = [{"id": "metrics", "box_px": [30, 120, 280, 150],
                           "cells": [["Region", "Revenue", "YoY"], ["North", "2,100", "+15%"],
                                     ["South", "780", "−8%"]]}]
    manifest["charts"] = [{"id": "growth", "metric": "Year-over-year change", "unit": "%",
                           "source_evidence": "The source displays a percentage axis and signed data labels",
                           "box_px": [330, 120, 280, 175], "chart_type": "column",
                           "categories": ["North", "South"], "series": [
                               {"name": "YoY", "values": [.15, -.08], "point_colors": ["#BE1731", "#467389"]}],
                           "source_table": {"id": "metrics", "category_column": 0, "value_columns": [2]},
                           "number_format": "+0%;-0%;0%", "axis_number_format": "0%",
                           "data_labels": True, "data_labels_by_point_color": True}]
    manifest["visual_anchors"] = [{"object": "title", "source_box_px": [30, 30, 570, 60]},
                                  {"object": "metrics", "source_box_px": [30, 120, 280, 150]},
                                  {"object": "growth", "source_box_px": [330, 120, 280, 175]}]
    return manifest


def test_amount_column_cannot_supply_a_percentage_chart(tmp_path):
    job = approved_job(tmp_path, visual_review=True)
    manifest = chart_manifest(job)
    page = job / "pages/page_001"
    manifest["charts"][0]["source_table"]["value_columns"] = [1]
    write_json(page / "manifest.json", manifest)
    result = invoke("--offline", "page", "build", page)
    assert result.returncode != 0
    assert "percentage charts require explicit percent signs" in result.stderr


def test_integer_workbook_format_survives_real_native_chart_roundtrip(tmp_path):
    from native_charts import check_workbook

    job = approved_job(tmp_path, visual_review=True)
    manifest = chart_manifest(job)
    chart = manifest["charts"][0]
    chart.update(metric="Revenue", unit="USD", chart_type="bar",
                 number_format="0", axis_number_format="0",
                 source_evidence="Revenue column in the source table",
                 series=[{"name": "Revenue", "values": [2100, 780]}],
                 data_labels_by_point_color=False)
    chart["source_table"]["value_columns"] = [1]
    record_page(job, manifest)
    slide = Presentation(job / "pages/page_001/page.pptx").slides[0]
    shape = next(s for s in slide.shapes if s.has_chart)
    workbook = shape.chart.part.chart_workbook.xlsx_part.blob
    assert check_workbook(workbook, chart)
    assert not check_workbook(workbook, {**chart, "number_format": "0%"})
    assert not check_workbook(workbook, {**chart, "series": [{"name": "Revenue", "values": [780, 2100]}]})


def test_finalize_publishes_the_reviewed_native_percentage_chart(tmp_path, monkeypatch):
    job = approved_job(tmp_path, visual_review=True)
    manifest = chart_manifest(job)
    record_page(job, manifest)
    deck, jobs = review.load_deck(job), review.load_jobs(job)
    assembly = recorded_deck(job, deck, jobs)
    assert deck["visual_review_required"] is True
    assert "run review" in invoke("--offline", "run", "finalize", job).stderr

    def renderer(candidate, frames, width, backend, selected):
        assert selected == [1]
        slide = Presentation(candidate).slides[0]
        shape = next(shape for shape in slide.shapes if shape.has_chart)
        assert shape.chart.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED
        assert shape.chart.series[0].values == (.15, -.08)
        assert shape.chart.value_axis.tick_labels.number_format == "0%"
        assert shape.chart.plots[0].data_labels.number_format == "+0%;-0%;0%"
        frames.mkdir()
        Image.new("RGB", (640, 360), "white").save(frames / "001.png")
        return "powerpoint"

    monkeypatch.setattr(review, "render_selected", renderer)
    output = review.prepare_review(job, assembly, "auto")
    report = json.loads((output / "visual-review.json").read_text(encoding="utf-8"))
    assert isinstance(report["pages"][0]["review_regions"], list)
    assert not report["pages"][0]["anchor_issues"]
    assert review.prepare_review(job, assembly, "powerpoint") == output
    with pytest.raises(ValueError, match="requested libreoffice"):
        review.prepare_review(job, assembly, "libreoffice")
    assert "submit observations" in invoke("--offline", "run", "finalize", job).stderr
    observations = json.loads((output / "observations-template.json").read_text(encoding="utf-8"))
    observations["pages"][0].update(status="pass", note="Checked original against the rendered slide")
    with pytest.raises(ValueError, match="cover every page"):
        review.verify_observations(report, {**observations, "pages": []})
    receipt = job / "observations.json"
    write_json(receipt, observations)
    success(invoke("--offline", "run", "review", job, "--observations", receipt))
    success(invoke("--offline", "run", "finalize", job))
    delivered = job / deck["output"]
    assert hashlib.sha256(delivered.read_bytes()).hexdigest() == report["candidate_sha256"]

    paired = output / report["pages"][0]["comparison"]
    paired.write_bytes(b"replaced comparison")
    assert "evidence has changed" in invoke("--offline", "run", "finalize", job).stderr
    assert hashlib.sha256(delivered.read_bytes()).hexdigest() == report["candidate_sha256"]


def test_source_anchor_detects_shift_even_when_manifest_matches_the_slide(tmp_path):
    job = approved_job(tmp_path, visual_review=True)
    manifest = chart_manifest(job)
    manifest["text_boxes"][0]["box_px"] = [88, 30, 500, 60]
    record_page(job, manifest)
    candidate = Presentation(job / "pages/page_001/page.pptx")
    errors = review.anchor_issues(candidate.slides[0], manifest)
    assert len(errors) == 1 and errors[0].startswith("title: exported box differs")


@pytest.mark.parametrize("pages", [None, 1, {}, [None], ["pass"]])
def test_malformed_observations_have_actionable_errors(pages):
    report = {"candidate_sha256": "abc", "pages": [{"page_id": "page_001"}]}
    with pytest.raises(ValueError, match="cover every page|page_001"):
        review.verify_observations(report, {"candidate_sha256": "abc", "pages": pages})
