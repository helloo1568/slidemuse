"""Read font naming tables only. Do not activate fonts, make copies or distribute paths."""

import argparse
import hashlib
import json
import logging
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont


def index(root, dest):
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    if not root.is_dir():
        raise NotADirectoryError(root)
    dest.parent.mkdir(exist_ok=True, parents=True)
    names = []
    seen = {}
    for path in sorted(root.rglob("*")):
        if (
            path.suffix.lower() not in (".ttf", ".ttc", ".otf")
            or path.is_symlink()
            or not path.is_file()
        ):
            continue
        entry = {"path": str(path.relative_to(root)), "size": path.stat().st_size}
        try:
            with path.open("rb") as source:
                h = hashlib.sha256()
                for chunk in iter(lambda: source.read(1 << 20), b""):
                    h.update(chunk)
                digest = h.hexdigest()
            if digest in seen:
                entry["same_file"] = seen[digest]
            else:
                with path.open("rb") as stream:
                    coll = stream.read(4) == b"ttcf"
                f = (
                    TTCollection(path, lazy=True)
                    if coll
                    else TTFont(path, lazy=True, fontNumber=0)
                )
                try:
                    metadata = []
                    for item in f.fonts if coll else [f]:
                        obj = item["name"]
                        vals = set()
                        for field in obj.names:
                            if field.nameID in {1, 4, 6, 16}:
                                try:
                                    text = field.toUnicode().strip()
                                    if text and len(text) < 132 and "\x00" not in text:
                                        vals.add(text)
                                except (ValueError, LookupError):
                                    pass
                        if vals:
                            metadata.append(sorted(vals))
                    entry["names"] = metadata
                    seen[digest] = len(names)
                finally:
                    f.close()
        except Exception as e:  # noqa: BLE001 - isolate unreadable font metadata
            entry["error"] = type(e).__name__
        names.append(entry)
    dest.write_text(json.dumps(names, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        len(names),
        len(seen),
        sum("error" in n for n in names),
        sum(len(n.get("names", [])) for n in names),
    )


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("root", type=Path)
    arg.add_argument("dest", type=Path)
    args = arg.parse_args()
    index(args.root, args.dest)
