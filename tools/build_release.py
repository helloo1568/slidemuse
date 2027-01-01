"""Package only the public manifest. Run from a checkout with PyYAML installed."""

from __future__ import annotations

import argparse
import hashlib
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 15_000_000


def release_bytes(path):
    """Match .gitattributes on checkouts made before LF was pinned."""
    data = path.read_bytes()
    if (
        path.name.endswith(("-OFL.txt", "-License.txt"))
        or path.suffix
        in {".ttf", ".xz", ".bin", ".png", ".jpg", ".jpeg", ".webp", ".pdf", ".pptx"}
        or b"\0" in data
    ):
        return data
    return data.replace(b"\r\n", b"\n")


def release_files(root, manifest):
    seen = set()
    for name in manifest["files"]:
        entry = PurePosixPath(name)
        path = root / entry
        if (
            not entry.parts
            or entry.is_absolute()
            or entry.as_posix() != name
            or ":" in name
            or "\\" in name
            or ".." in entry.parts
            or not path.resolve().is_relative_to(root)
            or not path.is_file()
            or path.is_symlink()
            or name.casefold() in seen
        ):
            raise ValueError(f"Unexpected manifest entry {name!r}")
        seen.add(name.casefold())
        yield name, path


def build(folder):
    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_text(encoding="utf8"))
    version = manifest["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid version")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf8")
    section = changelog.split(f"## [{version}]", 1)[1].split("\n## [", 1)[0]
    notes = "\n".join(section.splitlines()[1:]).strip()
    if not notes or f"# SlideMuse · {version}" not in (ROOT / "SKILL.md").read_text(
        encoding="utf8"
    ):
        raise ValueError("Release notes or skill version missing")
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / f"Slidemuse PPT-{version}.zip"
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        output = Path(temp) / archive.name
        with zipfile.ZipFile(output, "w") as bundle:
            for name, path in sorted(
                release_files(ROOT, manifest), key=lambda p: (p[0] != "SKILL.md", p[0])
            ):
                info = zipfile.ZipInfo(
                    "slidemuse/" + name, date_time=(2027, 1, 1, 0, 0, 0)
                )
                info.create_system = 3
                content = release_bytes(path)
                executable = name.endswith(".sh") or content.startswith(b"#!")
                info.external_attr = (0o100755 if executable else 0o100644) << 16
                compress = (
                    zipfile.ZIP_STORED if name.endswith(".xz") else zipfile.ZIP_DEFLATED
                )
                bundle.writestr(info, content, compress_type=compress, compresslevel=9)
        if output.stat().st_size >= LIMIT:
            raise ValueError(
                f"Skill ZIP exceeds the upload limit ({output.stat().st_size} bytes)"
            )
        with zipfile.ZipFile(output) as bundle:
            if failed := bundle.testzip():
                raise ValueError(f"ZIP check failed for {failed}")
        output.replace(archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (folder / "SHA256SUMS.txt").write_text(
        f"{digest}  {archive.name}\n", encoding="utf8", newline="\n"
    )
    (folder / "release-notes.md").write_text(
        notes + "\n", encoding="utf8", newline="\n"
    )
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    archive = build(parser.parse_args().out)
    print(archive, archive.stat().st_size)
