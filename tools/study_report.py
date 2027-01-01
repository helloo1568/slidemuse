"""Build a local reference catalogue from slide geometry and font names."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

LABELS = {"none": "无大图", "整图页": "整图页"}


def collect(source, run, dest):
    source = source.resolve(strict=True)
    font_file = run / "本地字体.json"
    faces = (
        json.loads(font_file.read_text(encoding="utf-8")) if font_file.is_file() else []
    )
    registry = defaultdict(set)
    for entry in faces:
        for group in entry.get("names", []):
            for name in group:
                registry[name.casefold()].add(entry["path"])
    groups = defaultdict(Counter)
    sizes = defaultdict(list)
    density = defaultdict(list)
    para = defaultdict(list)
    placements = defaultdict(Counter)
    titles = defaultdict(Counter)
    body = defaultdict(Counter)
    combinations = defaultdict(Counter)
    frequencies = defaultdict(Counter)
    docs = {}
    people = []
    missing = []
    with (run / "本地测量.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            item = json.loads(line)
            key = item["group"]
            count = groups[key]
            count["files"] += 1
            if "error" in item:
                count["unreadable"] += 1
                missing.append(
                    {"id": item["id"], "path": item["path"], "error": item["error"]}
                )
                continue
            if "duplicate" in item:
                count["duplicate"] += 1
                continue
            pages = item["pages"]
            count["unique"] += 1
            count["pages"] += len(pages)
            for index, p in enumerate(pages[1:-1], 2):
                if "error" in p:
                    count["page_errors"] += 1
                    continue
                count["inner"] += 1
                if p["placeholders"]:
                    count["placeholder_pages"] += 1
                    continue
                if p["body"] >= 50:
                    density[key].append(p["body"])
                if p["body"] < 120:
                    continue
                count["detailed"] += 1
                pos = LABELS.get(p["position"], p["position"])
                placements[key][pos] += 1
                if p["body_pt"] is not None:
                    sizes[key].append(p["body_pt"])
                para[key].append(p["paragraphs"])
                main, reading = p["title_family"], p["body_family"]
                if main:
                    titles[key][main] += 1
                if reading:
                    body[key][reading] += 1
                if main and reading:
                    combinations[key][main + " / " + reading] += 1
                    if main != reading:
                        count["distinct_families"] += 1
                    count["both_families"] += 1
                if p["groups"]:
                    count["grouped"] += 1
                if p["charts"] or p["tables"]:
                    count["data_object"] += 1
                if p["wordart"]:
                    count["warped"] += 1
                num = item["id"]
                path = (source / item["path"]).resolve()
                if not path.is_relative_to(source) or path.suffix.lower() != ".pptx":
                    raise ValueError("测量记录中的路径超出样稿目录")
                docs[num] = [item["path"], path.as_uri(), key]
                frequencies[key][num] += 1
                people.append(
                    [
                        num,
                        index,
                        pos,
                        p["body"],
                        p["paragraphs"],
                        p["photos"],
                        main,
                        reading,
                        p["body_pt"],
                        p["charts"],
                        p["tables"],
                    ]
                )
    names = sorted(groups)
    actual = {}
    for key in names:
        actual[key] = {
            "counts": groups[key],
            "density50_n": len(density[key]),
            "median_body_when_at_least_50": median(density[key])
            if density[key]
            else None,
            "median_paragraphs": median(para[key]) if para[key] else None,
            "explicit_pt_count": len(sizes[key]),
            "median_explicit_pt": median(sizes[key]) if sizes[key] else None,
            "placements": dict(placements[key].most_common()),
            "dense_decks": len(frequencies[key]),
            "title": dict(titles[key].most_common(10)),
            "body": dict(body[key].most_common(10)),
            "pairs": dict(combinations[key].most_common(10)),
        }
    freq = Counter()
    for key in names:
        freq.update(titles[key])
        freq.update(body[key])
    lookup = {key: sorted(registry.get(key.casefold(), ())) for key in freq}
    summary = {
        "groups": actual,
        "fonts": {
            "input": len(faces),
            "distinct": sum("names" in f for f in faces),
            "faces": sum(len(f.get("names", [])) for f in faces),
            "named_in_sample": len(freq),
            "matched_names": sum(bool(v) for v in lookup.values()),
        },
        "totals": {
            "files": 0,
            "unique": 0,
            "duplicate": 0,
            "pages": 0,
            "unreadable": 0,
            "detailed": 0,
            **sum(groups.values(), Counter()),
        },
    }
    # Prefer measured, text-rich cases with an identifiable headline, body and enough space.
    people.sort(
        key=lambda x: (
            docs[x[0]][2],
            x[6] is None or x[7] is None,
            x[8] is None or x[8] < 14,
            abs(x[3] - 200),
            -x[5],
            x[0],
            x[1],
        )
    )
    dest.mkdir(exist_ok=True, parents=True)
    (dest / "测量汇总.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8"
    )
    (run / "未读取的文件.json").write_text(
        json.dumps(missing, ensure_ascii=False, indent=2), encoding="utf8"
    )
    bundle = json.dumps(
        {
            "summary": summary,
            "docs": docs,
            "pages": people,
            "fonts": lookup,
            "home": str(source),
            "separator": os.sep,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    html = Path(__file__).with_name("study_report.html").read_text(encoding="utf8")
    (dest / "筛选本地样稿.html").write_text(
        html.replace("__LOCAL_DATA__", bundle), encoding="utf8"
    )
    print(summary["totals"], summary["fonts"], len(people), len(docs))
    print(
        [
            (
                key,
                actual[key]["counts"]["both_families"],
                actual[key]["counts"]["distinct_families"],
            )
            for key in names
        ]
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    for name in ("source", "run", "dest"):
        args.add_argument(name, type=Path)
    a = args.parse_args()
    collect(a.source, a.run, a.dest)
