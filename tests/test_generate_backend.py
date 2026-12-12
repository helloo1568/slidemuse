import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import generate_backend
import pytest
from PIL import Image
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]


def invoke(*arguments):
    return subprocess.run([sys.executable, str(ROOT / "slidemuse.py"), "generate", *map(str, arguments)],
                          capture_output=True, encoding="utf-8", check=False)


def deck_spec(name="示例课件"):
    """A deck spec matching the vendored backend's documented job input."""
    return {
        "deck_name": name,
        "language": "Chinese",
        "goal": "解释核心论点并用两页展示证据。",
        "selected_image_backend": "built-in image tool",
        "style": {"name": "清爽专业风", "visual_direction": "calm professional explainer"},
        "slides": [
            {"number": 1, "title": "封面", "role": "cover", "intent": "开始汇报",
             "key_points": ["主题", "场合", "署名"]},
            {"number": 2, "title": "证据", "role": "data-evidence", "intent": "展示来源数据",
             "key_points": ["口径与比较", "图形表达的关系", "结论边界"],
             "core_message": "合成数据用于结构测试", "source_refs": ["合成测试 fixture"],
             "explanation": "检查数据文字是否完整传递"},
        ],
    }


def write_slide_image(path, size=(1600, 900)):
    Image.new("RGB", size, "#F8F5EB").save(path)


def write_generation_record(deck, number, source):
    """Declared synthetic call fixture; never evidence of a real model invocation."""
    label = f"slide_{int(number):02d}"
    record = source.with_suffix(".call.json")
    record.write_text(json.dumps({
        "version": "1.0", "slide_id": label,
        "request_sha256": hashlib.sha256((deck / f"prompts/{label}.json").read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "backend": "built-in image tool", "model": None,
        "result_ref": f"synthetic-test-fixture:{label}",
    }), encoding="utf-8")
    return record


def run_pipeline(tmp_path, name="示例课件"):
    deck = tmp_path / name
    (tmp_path / "deck_spec.json").write_text(json.dumps(deck_spec(name), ensure_ascii=False), encoding="utf-8")
    prepared = invoke("--offline", "prepare", "--spec", tmp_path / "deck_spec.json", "--out-dir", deck)
    assert prepared.returncode == 0, prepared.stdout + prepared.stderr
    return deck


def test_complete_sources_are_verified():
    result = generate_backend.capabilities(verify=True)
    assert result["source_integrity"]["checked"] >= 41
    assert not result["source_integrity"]["mismatches"]
    assert result["commit"] == "941dcafe2f23ea4ae61de99e9b22fb0ef3d9e06c"
    assert result["dependencies_ready"]
    assert "outline-driven-slide-jobs" in result["features"]


def test_slidemuse_model_adaptation_defaults_and_sizes():
    """Declared upstream patches: gpt-image-2.6 default with the GPT Image 2 size envelope."""
    scripts = str(ROOT / "vendor/codex-ppt/skills/codex-ppt/scripts")
    sys.path.insert(0, scripts)
    try:
        import codex_ppt_runtime
        import image_gen
        assert image_gen.DEFAULT_MODEL == "gpt-image-2.6"
        assert codex_ppt_runtime.DEFAULT_MODEL == image_gen.DEFAULT_MODEL
        for size in ("2560x1440", "3840x2160", "1536x1024"):
            image_gen._validate_size(size, "gpt-image-2.6")
        for size in ("4096x2160", "256x256", "1025x1024"):
            with pytest.raises(SystemExit):
                image_gen._validate_size(size, "gpt-image-2.6")
        with pytest.raises(SystemExit):
            image_gen._validate_quality("max", "gpt-image-2.6")
        image_gen._validate_size("3840x2160", "gpt-image-2")
        image_gen._validate_size("2560x1440", "gpt-image-2.5-flare")
    finally:
        sys.path.remove(scripts)


@pytest.mark.parametrize(("base_url", "explicit", "expected"), [
    ("https://fyai.uk/v1/", None, "gpt-image-2.6-sunburst"),
    ("https://example.test/v1", None, "gpt-image-2.6"),
    ("https://fyai.uk/v1", "gpt-image-2.6", "gpt-image-2.6"),
])
def test_image_default_respects_provider_and_explicit_choice(monkeypatch, base_url, explicit, expected):
    scripts = str(ROOT / "vendor/codex-ppt/skills/codex-ppt/scripts")
    monkeypatch.syspath_prepend(scripts)
    import image_gen

    monkeypatch.setenv("OPENAI_BASE_URL", base_url)
    if explicit is None:
        monkeypatch.delenv("CODEX_PPT_IMAGE_MODEL", raising=False)
    else:
        monkeypatch.setenv("CODEX_PPT_IMAGE_MODEL", explicit)
    assert image_gen._default_model() == expected
    for model in ("gpt-image-2.6-sunburst", "gpt-image-2.6-flare"):
        image_gen._validate_size("3840x2160", model)


def test_prepare_writes_per_slide_jobs_and_state(tmp_path):
    deck = run_pipeline(tmp_path)
    prompt = json.loads((deck / "prompts/slide_02.json").read_text(encoding="utf-8"))
    assert prompt["out"] == "slide_02.png"
    assert prompt["expected_backend"] == "built-in image tool"
    assert "图形表达的关系" in prompt["prompt"]
    jobs = json.loads((deck / "slide_jobs.json").read_text(encoding="utf-8"))
    assert [entry["status"] for entry in jobs["slides"]] == ["pending", "pending"]
    assert (deck / "origin_image").is_dir()
    status = invoke("--offline", "status", deck, "--json")
    assert status.returncode == 0, status.stderr
    summary = json.loads(status.stdout)
    assert summary["dispatchable_slides"] == ["slide_01", "slide_02"]
    assert summary["run_status"] == "jobs_prepared"


def test_dispatch_result_and_assemble_produce_deck_with_notes(tmp_path):
    spec = deck_spec()
    spec["slides"][0]["speaker_notes"] = "开场说明。"
    spec["slides"][1]["speaker_notes"] = "数据来自报告表 2。"
    source = tmp_path / "deck_spec.json"
    source.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    deck = tmp_path / spec["deck_name"]
    prepared = invoke("--offline", "prepare", "--spec", source, "--out-dir", deck)
    assert prepared.returncode == 0, prepared.stderr
    for number in (1, 2):
        slide_id = f"slide_{number:02d}"
        generated = tmp_path / f"{slide_id}-generated.png"
        write_slide_image(generated)
        dispatched = invoke("--offline", "dispatch", deck, "--slide", number, "--agent-id", "main")
        assert dispatched.returncode == 0, dispatched.stdout + dispatched.stderr
        recorded = invoke("--offline", "result", deck, "--slide", slide_id, "--agent-id", "main",
                          "--backend-used", "built-in image tool", "--selected-source", generated,
                          "--generation-record", write_generation_record(deck, number, generated),
                          "--qa-note", "文字与要点齐全")
        assert recorded.returncode == 0, recorded.stdout + recorded.stderr
    jobs = json.loads((deck / "slide_jobs.json").read_text(encoding="utf-8"))
    assert jobs["run_status"] == "slides_recorded"
    assert (deck / "origin_image/slide_02.png").is_file()
    # Synthetic observations test the review protocol, not actual image quality.
    from generation_delivery import CHECKS
    assert invoke("--offline", "review", deck, "--init").returncode == 0
    record = json.loads((deck / "content-review.json").read_text(encoding="utf-8"))
    contract = json.loads((deck / "slidemuse-content.json").read_text(encoding="utf-8"))
    for observation, page in zip(record["slides"], contract["pages"]):
        observation.update(observed_text="\n".join(page["expected_text"]),
                           notes="Synthetic protocol fixture only", checks=dict.fromkeys(CHECKS, "pass"))
        observation["checks"]["style_consistency"] = {
            "status": "pass", "notes": "Synthetic style observation; not actual visual approval", "targets": ["page"]}
    (deck / "content-review.json").write_text(json.dumps(record), encoding="utf-8")
    assembled = invoke("--offline", "assemble", tmp_path, f"{deck.name}.pptx")
    assert assembled.returncode == 0, assembled.stdout + assembled.stderr
    presentation = Presentation(tmp_path / deck.name / f"{deck.name}.pptx")
    assert len(presentation.slides) == 2
    assert "数据来自报告表 2" in presentation.slides[1].notes_slide.notes_text_frame.text


def test_dispatch_enforces_limit_and_releases_slot_after_blocker(tmp_path):
    spec = deck_spec()
    spec["max_concurrent_slides"] = 1
    source = tmp_path / "limited.json"
    source.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    deck = tmp_path / "limited"
    assert invoke("--offline", "prepare", "--spec", source, "--out-dir", deck).returncode == 0
    assert invoke("--offline", "dispatch", deck, "--slide", 1, "--agent-id", "first").returncode == 0
    before = (deck / "slide_jobs.json").read_bytes()
    rejected = invoke("--offline", "dispatch", deck, "--slide", 2, "--agent-id", "second")
    assert rejected.returncode != 0
    assert "No dispatch slots" in rejected.stderr
    assert (deck / "slide_jobs.json").read_bytes() == before
    assert invoke("--offline", "blocker", deck, "--slide", 1,
                  "--reason", "Synthetic unavailable worker").returncode == 0
    assert invoke("--offline", "dispatch", deck, "--slide", 2, "--agent-id", "second").returncode == 0


def test_result_rejects_local_rendering_as_final_image(tmp_path):
    deck = run_pipeline(tmp_path)
    write_slide_image(tmp_path / "local.png")
    assert invoke("--offline", "dispatch", deck, "--slide", 1, "--agent-id", "main").returncode == 0
    rejected = invoke("--offline", "result", deck, "--slide", 1, "--agent-id", "main",
                      "--backend-used", "Pillow script render", "--selected-source", tmp_path / "local.png",
                      "--qa-note", "本地绘制")
    assert rejected.returncode != 0
    assert "Forbidden backend" in rejected.stderr + rejected.stdout


def test_offline_blocks_networked_runtime_commands(tmp_path):
    blocked = invoke("--offline", "runtime", "doctor")
    assert blocked.returncode == 2
    assert "--offline does not support" in blocked.stderr


def test_offline_isolates_credentials_and_keeps_explicit_home(monkeypatch, tmp_path):
    calls = []

    def capture(command, **kwargs):
        calls.append(kwargs["env"])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(generate_backend.subprocess, "run", capture)
    monkeypatch.setenv("CODEX_PPT_HOME", str(tmp_path / "user-home"))
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")

    assert generate_backend.run_backend(["status", "deck"]) == 0
    assert calls[0]["CODEX_PPT_HOME"] == str(tmp_path / "user-home")
    assert calls[0]["OPENAI_API_KEY"] == "must-not-leak"

    assert generate_backend.run_backend(["status", "deck"], offline=True) == 0
    assert calls[1]["CODEX_PPT_HOME"] != str(tmp_path / "user-home")
    assert "OPENAI_API_KEY" not in calls[1]
    assert calls[1]["PYTHONUTF8"] == "1"


def test_unknown_command_reports_available_commands():
    result = invoke("not-a-command")
    assert result.returncode == 2
    assert "assemble" in result.stderr


def test_fyai_setup_offline_rejected():
    result = invoke("--offline", "fyai-setup", "--api-key", "x")
    assert result.returncode == 2
    assert "offline" in result.stderr.lower()


def test_fyai_setup_requires_api_key():
    result = invoke("fyai-setup")
    assert result.returncode != 0


@pytest.mark.parametrize(("extra", "base", "model"), [
    ([], "https://fyai.uk/v1", "gpt-image-2.6-sunburst"),
    (["--base-url", "https://fyai.uk/v1/"], "https://fyai.uk/v1/", "gpt-image-2.6-sunburst"),
    (["--base-url", "https://custom.test/v1"], "https://custom.test/v1", "gpt-image-2.6"),
    (["--model", "gpt-image-2.6"], "https://fyai.uk/v1", "gpt-image-2.6"),
])
def test_fyai_setup_runs_three_steps_without_printing_key(monkeypatch, capsys, extra, base, model):
    calls = []

    class Completed:
        returncode = 0

    def fake_run(cmd, env=None, check=False):
        calls.append(cmd)
        return Completed()

    monkeypatch.setattr(generate_backend.subprocess, "run", fake_run)
    assert generate_backend.fyai_setup(["--api-key", "SECRET-KEY-123", *extra]) == 0
    assert [cmd[2] for cmd in calls] == ["bootstrap", "config", "doctor"]
    assert "SECRET-KEY-123" in calls[1]
    assert calls[1][calls[1].index("--base-url") + 1] == base
    assert calls[1][calls[1].index("--model") + 1] == model
    assert "SECRET-KEY-123" not in capsys.readouterr().out


def test_fyai_setup_stops_at_first_failed_step(monkeypatch):
    calls = []

    class Completed:
        def __init__(self, returncode):
            self.returncode = returncode

    def fake_run(cmd, env=None, check=False):
        calls.append(cmd[2])
        return Completed(1 if cmd[2] == "config" else 0)

    monkeypatch.setattr(generate_backend.subprocess, "run", fake_run)
    assert generate_backend.fyai_setup(["--api-key", "k"]) == 1
    assert calls == ["bootstrap", "config"]


@pytest.mark.parametrize("name", ["普通 deck", "带 空格 的 deck"])
def test_deck_paths_with_spaces_and_unicode(tmp_path, name):
    deck = run_pipeline(tmp_path, name)
    assert (deck / "prompts/slide_01.json").is_file()
    assert len(os.listdir(deck / "origin_image")) == 0

def test_offline_blocks_image_api_and_direct_route_is_single_request(monkeypatch):
    assert generate_backend.run_backend(["image", "generate"], offline=True) == 2
    with pytest.raises(ValueError, match="one independent"):
        generate_backend.run_backend(["image", "generate-batch"])
    calls = []
    def fake_run(command, **kwargs):
        calls.append(command)
        return type("Result", (), {"returncode": 0})()
    monkeypatch.setattr(generate_backend.subprocess, "run", fake_run)
    assert generate_backend.run_backend(["image", "generate", "--prompt-file", "one-page.json", "--n", "1"]) == 0
    assert calls[0][-6:] == ["image_gen.py", "generate", "--prompt-file", "one-page.json", "--n", "1"] or calls[0][-5:] == ["generate", "--prompt-file", "one-page.json", "--n", "1"]


def test_prompt_key_rejects_piped_input_before_bootstrap(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(generate_backend.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected bootstrap"))
    with pytest.raises(SystemExit) as exc:
        generate_backend.fyai_setup(["--prompt-key"])
    assert exc.value.code == 2


def test_prompt_only_passed_to_config(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(generate_backend.subprocess, "run", run)
    assert generate_backend.fyai_setup(["--prompt-key"]) == 0
    assert [cmd[2] for cmd in calls if "--prompt-key" in cmd] == ["config"]
    assert all("--api-key" not in cmd for cmd in calls)
