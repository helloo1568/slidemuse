"""Export independent retry groups in one private document for static slides."""

from __future__ import annotations

from collections import Counter

import numpy as np
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.parts.slide import SlidePart

# Limit expansion of the in-memory python-pptx object graph. Larger cases still
# get the normal, original-page checks. Images and layouts are shared read-only.
MAX_EXTRA_XML = 32 * 1024 * 1024
MAX_EXTRA_SLIDES = 192


def _static(slide):
    if slide._element.xpath(
        ".//a:fld | .//p:timing | .//p:transition | .//p:oleObj | "
        ".//p:ph[@type='dt' or @type='sldNum'] | .//a:hlinkClick | .//a:hlinkHover"
    ):
        return False
    return all(
        not rel.is_external
        and rel.reltype in {RT.IMAGE, RT.SLIDE_LAYOUT, RT.NOTES_SLIDE}
        for rel in slide.part.rels.values()
    )


def _append(deck, source):
    """Duplicate the slide XML and preserve original IDs and stacking order."""
    part = source.part
    package = part.package
    uri = package.next_partname("/ppt/slides/slide%d.xml")
    duplicate = SlidePart.load(uri, part.content_type, package, part.blob)
    # Each slide owns its own relationship table. The table entries for images
    # and the layout refer to the same immutable parts in this same directory.
    for rid, rel in part.rels.items():
        if rel.reltype != RT.NOTES_SLIDE:
            duplicate.rels._rels[rid] = rel
    deck.slides._sldIdLst.add_sldId(deck.part.relate_to(duplicate, RT.SLIDE))
    return len(deck.slides)


def _prepare(deck, replacement, snapshots, batches, dest):
    from pro_probe import perform
    from skill_isolation import _verify

    pages_by_round = [sorted({key[0] for key in edits}) for edits in batches]
    visits = Counter(n for numbers in pages_by_round for n in numbers)
    repeat = {n: count for n, count in visits.items() if count > 1}
    if not repeat or sum(repeat.values()) > MAX_EXTRA_SLIDES:
        return None, "size"
    slides = list(deck.slides)
    if any(not _static(slides[n - 1]) for n in repeat):
        return None, "dynamic_or_linked_slide"
    if (
        sum(len(slides[n - 1].part.blob) * count for n, count in repeat.items())
        > MAX_EXTRA_XML
    ):
        return None, "size"

    expected = list(snapshots)

    def clone(n):
        expected.append(snapshots[n - 1])
        return _append(deck, slides[n - 1])

    # First group stays in its original position. Further groups need their own
    # copies. A separate untouched duplicate detects visual drift on each page.
    seen = set()
    slots = []
    targets = set()
    for numbers, edits in zip(pages_by_round, batches, strict=True):
        mapping = {n: clone(n) if n in seen else n for n in numbers}
        seen.update(numbers)
        slots.append(mapping)
        targets.update((mapping[n], *ident) for n, *ident in edits)
    controls = {n: clone(n) for n in repeat}
    pages = perform(deck, replacement, only=targets)
    deck.save(dest)
    issues = []
    _verify(Presentation(dest), expected, pages, issues)
    actual = {(p["page"], *e["object"]) for p in pages for e in p["edits"]}
    if issues or actual != targets:
        return None, "copy_check"
    return (slots, controls, pages), None


def render_batches(
    source, replacement, stage, frames, backend, width, snapshots, batches, render
):
    """Return per-round receipts or a reason to recheck in the original documents."""
    from pro_probe import read_frame
    from skill_brush import needs_proof

    if isinstance(replacement, dict) and replacement["overrides"]:
        return None, "page_specific_roles"
    if needs_proof(source):
        return None, "embedded_lettering"
    dest = stage.parent / "retry-groups.pptx"
    exported = stage.parent / "retry-frames"
    try:
        plan, reason = _prepare(
            Presentation(source), replacement, snapshots, batches, dest
        )
    except (AttributeError, KeyError, NotImplementedError, ValueError):
        return None, "unsupported_copy"
    if plan is None:
        return None, reason
    slots, controls, pages = plan
    numbers = sorted(
        [p for mapping in slots for p in mapping.values()] + list(controls.values())
    )
    try:
        actual = render(dest, exported, width, backend, numbers)
    except (ValueError, RuntimeError):
        return None, "combined_export_failed"
    if actual != backend:
        raise ValueError("补测使用的渲染程序与原图不同")
    for n, slot in controls.items():
        if not np.array_equal(read_frame(frames, n), read_frame(exported, slot)):
            return None, "control_changed"

    # Commit only after all controls agree. Downstream reports keep their exact
    # original filenames, original page numbers and per-round receipt schema.
    groups = []
    for seq, mapping in enumerate(slots, 1):
        folder = stage / f"isolated-{seq}"
        folder.mkdir()
        subset = []
        for n, slot in mapping.items():
            (exported / f"{slot:03}.png").rename(folder / f"{n:03}.png")
            subset.append({**pages[slot - 1], "page": n})
        groups.append(subset)
    return groups, None
