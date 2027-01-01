"""OCR performed on a painted page must remain useful after PPTX stores its PNG."""

import pro_ocr
import pytest
from PIL import Image
from pro_common import digest, get, sha, write


def test_same_pixels_share_recognition_but_never_other_sizes_or_models(
    tmp_path, monkeypatch
):
    calls = []
    monkeypatch.setattr(
        pro_ocr, "lines", lambda img, mode: calls.append((img.size, mode)) or []
    )
    cache = tmp_path / "cache"
    a, b, c = [tmp_path / (v + ".png") for v in "abc"]
    im = Image.new("RGB", (100, 80), "#F2AB22")
    im.save(a, compress_level=0)
    im.save(b, compress_level=8)
    Image.new("RGB", (80, 100), "#F2AB22").save(c)
    assert sha(a) != sha(b)
    assert pro_ocr.cached(a, cache) == []
    assert pro_ocr.cached(b, cache) == []
    assert len(calls) == 1
    pro_ocr.cached(c, cache)
    pro_ocr.cached(b, cache, False)
    assert len(calls) == 3
    monkeypatch.setattr(pro_ocr, "OCR_VERSION", "newer")
    pro_ocr.cached(a, cache)
    assert len(calls) == 4
    Image.new("RGB", (100, 80), "#F2AB23").save(a)
    pro_ocr.cached(a, cache)
    assert len(calls) == 5


def test_legacy_ocr_migrates_only_verified_results(tmp_path, monkeypatch):
    file = tmp_path / "old.png"
    cache = tmp_path / "cache"
    Image.new("RGB", (20, 12), "#A90949").save(file)
    calls = []
    monkeypatch.setattr(
        pro_ocr, "lines", lambda image, mode: calls.append(True) or [{"text": "fresh"}]
    )
    identity = {
        "source": sha(file),
        "models": digest(pro_ocr.MODELS),
        "ocr": pro_ocr.OCR_VERSION,
        "detail": True,
    }
    old = cache / (digest(identity) + ".json")
    data = [{"text": "verified"}]
    write(
        old, {"identity": identity, "lines": data, "checksum": digest([identity, data])}
    )
    assert pro_ocr.cached(file, cache) == data
    assert not calls
    old.unlink()
    assert pro_ocr.cached(file, cache) == data
    fresh = next(cache.glob("*.json"))
    modified = get(fresh)
    modified["lines"][0]["text"] = "replaced"
    write(fresh, modified)
    assert pro_ocr.cached(file, cache) == [{"text": "fresh"}]
    assert len(calls) == 1


def test_changed_ocr_input_is_rejected(tmp_path, monkeypatch):
    f = tmp_path / "page.png"
    Image.new("RGB", (32, 16), "white").save(f)

    def changed(im, mode):
        Image.new("RGB", (32, 16), "red").save(f)
        return []

    monkeypatch.setattr(pro_ocr, "lines", changed)
    with pytest.raises(ValueError, match="已变化"):
        pro_ocr.cached(f, tmp_path / "cache")


def test_recognition_uses_the_orientation_shown_to_the_reviewer(tmp_path, monkeypatch):
    f = tmp_path / "rotate.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (32, 16), "white").save(f, exif=exif)
    monkeypatch.setattr(pro_ocr, "lines", lambda im, mode: [{"size": list(im.size)}])
    assert pro_ocr.cached(f, tmp_path / "cache") == [{"size": [16, 32]}]
