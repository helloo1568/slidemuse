"""Regression checks for the source distribution. Never contact a model or layout service."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts/engine"


def test_migrated_workflow_cases(tmp_path):
    """Keep the Page Spec and local engine module namespaces independent."""
    cases = ROOT / "tests/local_engine"
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-m",
            "pytest",
            "--confcutdir",
            str(cases),
            "-o",
            "python_files=case_*.py",
            "--tb=short",
            "-q",
            str(cases),
        ],
        env=dict(
            os.environ,
            PYTEST_ADDOPTS="",
            SLIDEMUSE_PPT_HOME=str(tmp_path / "home"),
            SLIDEMUSE_PPT_DEPS=str(tmp_path / "deps"),
            SLIDEMUSE_FONT_LIBRARY=str(ROOT / "resources/fonts"),
            SLIDEMUSE_OFFLINE="1",
        ),
        check=True,
        timeout=300,
    )


def isolated(folder, code):
    # The local and Page Spec engines have a few equally named modules.
    # Isolate them just as the unified CLI does. Fail on *any* network attempt.
    harness = """
import sys
from pathlib import Path
ROOT = Path(sys.argv[1])
sys.path[:0] = [str(ROOT / 'scripts/engine'), str(ROOT / 'scripts')]
requests = []
def guard(event, values):
    if event in {'socket.getaddrinfo', 'socket.connect', 'socket.sendto'}:
        requests.append(event)
        raise AssertionError(event)
sys.addaudithook(guard)
"""
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-c",
            harness + textwrap.dedent(code) + "\nassert not requests, requests\n",
            str(ROOT),
        ],
        cwd=folder,
        capture_output=True,
        encoding="utf8",
        timeout=90,
        check=False,
        env=dict(
            os.environ,
            SLIDEMUSE_PPT_HOME=str(folder / "user"),
            SLIDEMUSE_PPT_DEPS=str(folder / "deps"),
            SLIDEMUSE_OFFLINE="1",
        ),
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_sources_and_guides_are_in_release(tmp_path):
    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_text(encoding="utf8"))
    names = set(manifest["files"])
    for directory in (ENGINE, ROOT / "scripts/data", ROOT / "references/local"):
        for file in directory.iterdir():
            if file.is_file():
                assert file.relative_to(ROOT).as_posix() in names
    assert not any(p.endswith((".pyc", ".pyz", ".sig", ".key", ".pem")) for p in names)
    isolated(
        tmp_path,
        """
        import skill_guidance as g
        import skill_offline
        import skill_runtime as rt
        from pro_common import VERSION
        import re
        assert "version: " + VERSION in (ROOT / "manifest.yaml").read_text("utf8").splitlines()
        assert len(g.TOPICS) == 17
        assert set(g.BY_STEP.values()) | set(g.BY_COMMAND.values()) <= set(g.TOPICS)
        for key in g.TOPICS:
            assert g.note(key) == (g.GUIDES / (key+".md")).read_text("utf8").strip()
        for platform in ("windows-313", "linux-314"):
            bundle = skill_offline.plan(rt.ROOT, rt.ROOT / "data" / (platform+".lock"))
            assert bundle["models"] == 2
        for p in (ROOT / 'scripts/engine').glob('*.py'):
            assert not re.search(r'layout_wire|skill_cloud|release_proof|/slidemuse/layout/',p.read_text("utf8"))
    """,
    )


def test_missing_guide_preserves_task_and_rereads_edits(tmp_path):
    isolated(
        tmp_path,
        """
        import skill_guidance as g
        g.GUIDES = Path.cwd()
        report = {"step":"draft", "receipt":"kept"}
        g.attach("workflow", report)
        assert report["task_notes_ready"] is False
        assert report["receipt"] == "kept"
        assert "write.md" in report["task_notes"]
        path = g.GUIDES/"write.md"
        for text in ["first", "changed"]:
            path.write_text(text, encoding="utf8")
            new = {"step":"draft"}
            g.attach("workflow", new)
            assert new["task_notes_ready"] and new["task_notes_source"] == "local"
            assert new["task_notes"] == text
        try:
            g.note("../write")
        except g.GuidanceUnavailable:
            pass
        else:
            raise AssertionError("unexpected topic accepted")
    """,
    )


def test_offline_layout_is_measured_and_respects_fixed_pages(tmp_path):
    isolated(
        tmp_path,
        """
        from layout_selection import affinity, admissible, reading_limits, varied_pool
        from pro_plan import plan_page
        page = {"role":"cover", "items":[{"role":"title","id":"_title","text":"版式 123"}],
                "visual_plan":{"kind":"typography"},
                "text_density":{"mode":"structure","body_units":0,"statements":0}}
        result = plan_page({}, {}, page)
        assert result["fits"] and result["flow"] == "text"
        assert result["boxes"][0]["lines"] == ["版式 123"]
        assert not any(k.startswith("_") for k in result)
        assert affinity("pair", "comparison", 2, False) > affinity("side", "comparison", 2, False)
        boxes = [{"role":"evidence","x":i*120,"w":110,"pt":16,"lines":["a"]*5} for i in range(3)]
        assert reading_limits(boxes,"frieze",[],1,0.3,False) == (True, False)
        rows = [{"family":k,"fits":True,"body_pt":20,"_edge":None} for k in ("side","hero","pair")]
        limits = [(True, False), (False, True), (False, False)]
        assert admissible(rows, limits, False) == [2]
        assert admissible(rows, limits, True) is None
        assert varied_pool(rows,[rows[0],rows[1],rows[0]],()) == [2]
        assert varied_pool(rows,[rows[0],rows[0]],{"hero"}) == [2]
        rows[2]["body_pt"] = 14
        assert not varied_pool(rows,[rows[0],rows[1],rows[0]],())
    """,
    )


def test_compact_zip_uses_known_fonts_even_without_system_or_extra_fonts(tmp_path):
    isolated(
        tmp_path,
        """
        import os
        os.environ["SLIDEMUSE_FONT_LIBRARY"] = str(Path.cwd() / "empty")
        import skill_font_catalog as fonts
        fonts.directories = lambda: ()
        from pro_type import type_choice
        face = type_choice("深空来信", "cover", "科技感，标题用几何黑体渐变", {})
        assert face["available"] and face["font"] == "Slidemuse Hei", face
        assert "Slidemuse Sprint" in " ".join(face["reason"]), face
        assert face["effect"] == "gradient"
        assert not fonts.cloud.cached("Slidemuse Sprint")
        """,
    )


def test_local_cli_and_preferences_need_no_service(tmp_path):
    for arguments in (["guide", "write"], ["local", "guide", "write"], ["verify"]):
        result = subprocess.run(
            [sys.executable, str(ROOT / "slidemuse.py"), *arguments, "--offline"],
            cwd=tmp_path,
            env=dict(os.environ, SLIDEMUSE_PPT_HOME=str(tmp_path)),
            check=True,
            capture_output=True,
            encoding="utf8",
        )
        report = json.loads(result.stdout)
        assert (
            report["ok"]
            and report.get("task_notes_source", report.get("source")) == "local"
        )
    isolated(
        tmp_path,
        """
        import skill_provider as provider
        assert provider.welcome("draw")["ask"]
        provider.choose("current")
        assert provider.selection() == "current" and not provider.welcome("draw")["ask"]
        try:
            provider.api("/models")
        except ValueError as exc:
            assert "离线" in str(exc)
        else:
            raise AssertionError("offline provider accepted network request")
    """,
    )


def test_3d_bar_does_not_block_edits_or_count_as_verified(tmp_path):
    isolated(
        tmp_path,
        """
        from io import BytesIO
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.oxml.ns import qn
        from pptx.util import Inches
        from PIL import Image
        from pro_probe import perform
        from skill_isolation import _snapshot, _verify
        deck = Presentation()
        page = deck.slides.add_slide(deck.slide_layouts[6])
        page.shapes.add_textbox(0,0,Inches(6),Inches(1)).text = "Review changes"
        stream = BytesIO()
        Image.new("RGB",(144,93),(215,151,46)).save(stream, "PNG")
        page.shapes.add_picture(stream, Inches(7), 0, Inches(2), Inches(1)).name = "photo"
        for i in range(2):
            data = CategoryChartData()
            data.categories = ["A", "B", "C"]
            data.add_series("Total", (9,2,4))
            shape = page.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(i*5), Inches(2),
                                          Inches(4), Inches(4), data)
            shape.name = "3D" if i else "2D"
        shape.chart._chartSpace.xpath(".//c:barChart")[0].tag = qn("c:bar3DChart")
        snapshots = [_snapshot(page, deck)]
        receipts = perform(deck)
        buf = BytesIO()
        deck.save(buf)
        reopened = Presentation(buf)
        errors = []
        _verify(reopened, snapshots, receipts, errors)
        assert not errors
        edits = receipts[0]["edits"]
        assert {e["action"] for e in edits} == {"text","replace_move","chart"}
        assert all(e["verified"] for e in edits)
        assert next(e for e in edits if e["action"]=="chart")["workbook_verified"]
        untested, = receipts[0]["untested_charts"]
        assert untested["preserved"] and not untested["verified"]
        assert untested["object"][1] == "3D"
        reopened.slides[0].shapes[-1].left += Inches(1)
        _verify(reopened, snapshots, receipts, errors)
        assert errors and not untested["preserved"]
    """,
    )
