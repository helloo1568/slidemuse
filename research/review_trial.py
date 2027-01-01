"""Reproduce the four-way verification order and review rules on arbitrary example IDs."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from collections import Counter

ARMS = ("disjoint", "adaptive", "weak", "solo")
SQUARE = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
SEED = "v2/order/20270101"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def schedule(ids):
    ids = sorted(ids)
    if not ids or len(set(ids)) != len(ids) or not all(ids):
        raise ValueError("Supply unique, nonempty sample IDs")

    def rank(key):
        return digest((SEED + "|" + key).encode())

    label = {k: sorted(ARMS, key=lambda m: rank(k + "|" + m)) for k in ids}
    items = []
    for turn, order in enumerate(SQUARE, 1):
        for k in sorted(ids, key=lambda key: rank(str(turn) + "|" + key)):
            for pos, j in enumerate(order, 1):
                m = label[k][j]
                items.append(
                    {
                        "index": k,
                        "method": m,
                        "turn": turn,
                        "position": pos,
                        "id": f"{k}-{turn}-{m}",
                    }
                )
    assert len({r["id"] for r in items}) == 16 * len(ids)
    for k in ids:
        chosen = [r for r in items if r["index"] == k]
        assert len({(r["method"], r["position"]) for r in chosen}) == 16
        edges = Counter(
            (a["method"], b["method"])
            for a, b in itertools.pairwise(chosen)
            if a["turn"] == b["turn"]
        )
        assert len(edges) == 12 and all(
            v == 1 and e[0] != e[1] for e, v in edges.items()
        )
    return items


def add_weak(row):
    if (
        row["route"] == "local"
        and row["members"] > 1
        and row["unclaimed"] >= 3
        and row["inside"] >= 3
        and row["strong"] < 3
    ):
        return {**row, "route": "check_weak"}
    return row


def simple(row):
    if row["inside"] >= 3:
        return "local"
    return "outside" if row["inside"] + row["unclaimed"] >= 3 else "silent"


def confusion(truth, guess):
    if truth:
        return "tp" if guess else "fn"
    return "fp" if guess else "tn"


def simple_saving(docs, method="selective", reference="solo"):
    return 1 - sum(r[method] for r in docs) / sum(r[reference] for r in docs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="+")
    try:
        print(json.dumps(schedule(parser.parse_args().ids), indent=2))
    except ValueError as error:
        parser.error(str(error))
