from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import yaml

import install as installer

ROOT = Path(__file__).resolve().parents[1]
FYAI_ANY_URL_RE = re.compile(r"https://fyai\.uk[^\s\"')<>，。；、]*")
QUICKSTART_GITHUB_URL = "https://github.com/helloo1568/slidemuse/blob/main/docs/fyai-quickstart.md"


def fyai_referral_url(medium: str) -> str:
    return f"https://fyai.uk/?utm_source=github&utm_medium={medium}&utm_campaign=slidemuse"


def extract_utm_mediums(text: str, *, allow_api_endpoint: bool = False) -> set[str]:
    mediums: set[str] = set()
    urls = FYAI_ANY_URL_RE.findall(text)
    for url in urls:
        if allow_api_endpoint and url.rstrip("/") == "https://fyai.uk/v1":
            continue
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        assert params.get("utm_source") == ["github"], f"Missing/wrong utm_source: {url}"
        assert params.get("utm_campaign") == ["slidemuse"], f"Missing/wrong utm_campaign: {url}"
        medium = params.get("utm_medium")
        assert medium and len(medium) == 1, f"Missing/wrong utm_medium: {url}"
        mediums.add(medium[0])
    return mediums


@pytest.mark.parametrize(
    ("filename", "quickstart_link"),
    [
        ("README.md", "docs/fyai-quickstart.md"),
        ("README.en.md", "docs/fyai-quickstart.en.md"),
    ],
)
def test_readme_sponsor_blocks_stay_above_showcase(filename: str, quickstart_link: str) -> None:
    text = (ROOT / filename).read_text(encoding="utf-8")
    referral = fyai_referral_url("readme")
    sponsor_logo = "docs/assets/sponsor/fengyun-ai.jpg"

    assert (ROOT / sponsor_logo).is_file()
    assert referral in text
    assert sponsor_logo in text
    assert quickstart_link in text
    assert "0.02" in text
    assert "0.08" in text

    sponsor_pos = text.index(referral)
    showcase_pos = text.index('<a id="showcase"></a>')
    assert sponsor_pos < showcase_pos, f"{filename} sponsor block must stay above showcase"
    assert extract_utm_mediums(text) == {"readme"}


def test_installer_tip_and_cli_output_preserve_fyai_referral(tmp_path: Path) -> None:
    referral = fyai_referral_url("installer")
    tip = installer.IMAGE_BACKEND_TIP
    zh_text = "\n".join(tip["zh"])

    assert tip["url"] == referral
    assert "docs/fyai-quickstart.md" in tip["docs"]
    assert "docs/fyai-quickstart.en.md" in tip["docs"]
    assert referral in zh_text
    assert "0.02 元/张" in zh_text
    assert "0.08 倍率" in zh_text
    assert QUICKSTART_GITHUB_URL in zh_text
    assert extract_utm_mediums(zh_text) == {"installer"}

    text_home = tmp_path / "text-home"
    plain = subprocess.run(
        [
            sys.executable,
            str(ROOT / "install.py"),
            "--client",
            "codex",
            "--home",
            str(text_home),
            "--skip-deps",
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert referral in plain.stdout
    assert "0.02 元/张" in plain.stdout
    assert QUICKSTART_GITHUB_URL in plain.stdout

    json_home = tmp_path / "json-home"
    as_json = subprocess.run(
        [
            sys.executable,
            str(ROOT / "install.py"),
            "--client",
            "codex",
            "--home",
            str(json_home),
            "--skip-deps",
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    payload = json.loads(as_json.stdout)
    assert payload["image_backend_tip"]["url"] == referral
    assert referral in "\n".join(payload["image_backend_tip"]["zh"])


def test_skill_first_use_onboarding_stays_primary_and_actionable() -> None:
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## .+$", text, flags=re.MULTILINE)

    assert headings[0] == "## 首次使用（必做）"
    assert headings.index("## 首次使用（必做）") < headings.index("## 生图与素材处理")
    assert headings.index("## 生图与素材处理") < headings.index("## 开始任务")

    section = text.split("## 首次使用（必做）", 1)[1].split("\n## ", 1)[0]
    for required in (
        "首屏必做步骤",
        "~/.slidemuse/onboarding-shown",
        "references/fyai-onboarding.md",
        "完整展示",
        "实际展示后",
        "~/.slidemuse/image-backend-choice",
        "停下来等用户答复",
        "现在配置风云 AI 生图（赞助方，便捷，默认 GPT Image 2.6 质量版）",
        "使用当前生图工具继续（含已配置的后端，效果可能不如推荐模型）",
        "无需生图的任务展示过首次提示后可直接继续",
    ):
        assert required in section, f"Missing onboarding guard in SKILL.md: {required}"


def test_fyai_onboarding_reference_preserves_copy_choices_and_setup() -> None:
    text = (ROOT / "references/fyai-onboarding.md").read_text(encoding="utf-8")
    referral = fyai_referral_url("skill")

    for required in (
        "~/.slidemuse/onboarding-shown",
        "~/.slidemuse/image-backend-choice",
        referral,
        "0.02 元/张",
        "0.08 倍率",
        QUICKSTART_GITHUB_URL,
        "现在配置风云 AI 生图（赞助方，便捷，默认 GPT Image 2.6 质量版）",
        "使用当前生图工具继续（含已配置的后端，效果可能不如推荐模型）",
        "GPT（福利）",
        "GPT 不降智",
        "不降智claude",
        "generate fyai-setup --prompt-key",
        "https://fyai.uk/v1",
        "gpt-image-2.6-sunburst",
    ):
        assert required in text, f"Missing onboarding content: {required}"

    assert text.count(referral) >= 2
    assert extract_utm_mediums(text, allow_api_endpoint=True) == {"skill"}


@pytest.mark.parametrize(
    "filename",
    [
        "docs/fyai-quickstart.md",
        "docs/fyai-quickstart.en.md",
    ],
)
def test_fyai_quickstart_docs_preserve_docs_utm_and_default_model(filename: str) -> None:
    text = (ROOT / filename).read_text(encoding="utf-8")
    referral = fyai_referral_url("docs")

    assert referral in text
    assert "0.02" in text
    assert "generate fyai-setup --prompt-key" in text
    assert "gpt-image-2.6-sunburst" in text
    assert extract_utm_mediums(text) == {"docs"}


def test_fyai_channels_have_distinct_utm_mediums_and_are_packaged() -> None:
    channel_sources = {
        "readme": (ROOT / "README.md").read_text(encoding="utf-8"),
        "installer": "\n".join(installer.IMAGE_BACKEND_TIP["zh"]),
        "skill": (ROOT / "references/fyai-onboarding.md").read_text(encoding="utf-8"),
        "docs": (ROOT / "docs/fyai-quickstart.md").read_text(encoding="utf-8"),
    }
    observed: dict[str, set[str]] = {}
    for expected_medium, content in channel_sources.items():
        mediums = extract_utm_mediums(content, allow_api_endpoint=(expected_medium == "skill"))
        assert mediums == {expected_medium}
        observed[expected_medium] = mediums

    assert len({next(iter(values)) for values in observed.values()}) == 4

    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_text(encoding="utf-8"))
    packaged = set(manifest["files"])
    for required_file in (
        "README.md",
        "README.en.md",
        "SKILL.md",
        "install.py",
        "references/fyai-onboarding.md",
        "docs/fyai-quickstart.md",
        "docs/fyai-quickstart.en.md",
        "scripts/generate_backend.py",
    ):
        assert required_file in packaged, f"{required_file} missing from manifest.yaml"


def test_onboarding_keeps_prompt_and_backend_decisions_separate():
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8").split("## 生图与素材处理")[0]
    assert "首次只还原、后来才生图，也要执行第 3 步" in skill
    assert "即使已展示过提示或环境已配置" in skill
    assert "仅在收到明确选择后记录选项和时间" in skill
    guide = (ROOT / "references/fyai-onboarding.md").read_text(encoding="utf-8")
    prompt = guide.split("```text\n")[1].split("\n```")[0]
    assert prompt.replace("medium=skill", "medium=installer") == "\n".join(installer.IMAGE_BACKEND_TIP["zh"])


def test_static_preview_available_in_both_languages():
    from PIL import Image

    with Image.open(ROOT / "social-preview.jpg") as preview:
        assert preview.size == (1280, 640)
        preview.verify()

    featured = (
        "work-05-juli.webp",
        "work-09-tingxin.webp",
        "work-04-songjian.webp",
        "work-12-yihu.webp",
        "work-06-tide-notes.webp",
    )
    more_works = (
        "work-10-muxu.webp",
        "work-03-shuhai.webp",
        "work-11-meigui.webp",
        "work-02-meikai.webp",
        "work-07-vesper.webp",
        "work-08-halos.webp",
        "work-13-bloom-fm.webp",
    )
    editable = (
        "editable-01-sijian-toc.webp",
        "editable-03-songjian-brand.webp",
        "editable-04-juli-duties.webp",
    )
    for asset in featured + more_works + editable:
        path = ROOT / "docs/assets/portfolio" / asset
        assert path.is_file(), f"Missing README showcase asset: {path}"
        with Image.open(path) as image:
            image.verify()

    raw = "https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/"
    blob = "https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/"
    for name in ("README.md", "README.en.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "style-coverflow-light.webp" not in text
        gallery, demos = text.split('<a id="showcase"></a>')[1].split('<a id="editable"></a>')
        visible, collapsed = gallery.split("<details>")
        extra, remainder = collapsed.split("</details>")
        assert not remainder.strip()
        for block, expected in ((visible, featured), (extra, more_works), (demos, editable)):
            for attr, prefix in (("src", raw), ("href", blob)):
                assets = re.findall(fr'{attr}="{re.escape(prefix)}([^"]+)"', block)
                assert assets == list(expected), name
        counts = re.findall(r"<sub>[^<]* · (\d+) (?:页|slides)</sub>", gallery)
        assert len(counts) == 12 and sum(map(int, counts)) == 162
        if name == "README.md":
            assert "12 套作品，共 162 页" in visible and "其余 7 套" in visible
            assert "再看 7 套作品" in extra
        else:
            assert "12 decks, 162 slides" in visible and "for 7 more decks" in visible
            assert "See 7 more decks" in extra
        for section in ("showcase", "editable", "competition", "quick-start"):
            assert f'<a id="{section}"></a>' in text
