#!/usr/bin/env python3
import argparse
import hashlib
import json
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from build_pptx_from_manifest import TEXT_ALIGNMENTS, TEXT_VERTICAL_ALIGNMENTS, normalize_manifest, slide_xml
from native_charts import Presentation, chart_errors
from _input_normalization import approved_content_contract, approved_notes_contract, notes_body_text
from approved_content import check_approved_slide
from original_assets import preserved_original_error


NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}

ALLOWED_SOURCE_TYPES = {
    "asset-sheet-separated",
    "imagegen",
    "latex-rendered-formula",
    "user-provided",
    "user-approved-rasterization",
}
REQUIRED_QUALITY_CHECKS = {
    "font_size_calibrated",
    "visual_inventory_matched",
    "background_strategy_checked",
    "shape_corner_geometry_checked",
}
FOREGROUND_TERMS = {
    "badge",
    "decorative",
    "foreground",
    "hand-drawn",
    "icon",
    "illustration",
    "image block",
    "logo",
    "mark",
    "photo",
    "pictogram",
    "screenshot",
    "semantic",
    "sticker",
    "symbol",
    "trend",
    "visual object",
    "前景",
    "图标",
    "照片",
    "截图",
    "徽章",
    "贴纸",
    "语义",
    "视觉对象",
}
NON_FOREGROUND_TERMS = {
    "background",
    "clean base",
    "formula",
    "latex",
    "native structural",
    "structural shape",
    "背景",
    "公式",
    "结构",
}
ASSET_SHEET_TERMS = {
    "asset-sheet",
    "asset sheet",
    "asset_sheet",
    "image edit",
    "imagegen",
    "separated",
    "source-faithful",
    "source faithful",
    "split",
    "分离",
}
FORBIDDEN_FOREGROUND_FALLBACK_TERMS = {
    "approximate",
    "approximation",
    "approximated",
    "crop",
    "cropped",
    "direct crop",
    "direct source",
    "emoji",
    "fallback",
    "native approximation",
    "source crop",
    "source snippet",
    "text symbol",
    "warning only",
    "warning_only",
    "近似",
    "裁切",
    "裁剪",
    "降级",
}


def read_manifest(path):
    if not path:
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def contains_any(text, terms):
    # English terms are words, not substrings (e.g. mark != benchmark).
    return any(re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text.lower()) for term in terms)


def visual_item_path(item):
    for key in ("path", "asset", "asset_path", "image", "image_path", "corresponding_asset"):
        value = item.get(key) if isinstance(item, dict) else None
        if isinstance(value, str) and value.strip():
            return Path(value).as_posix()
    return None


def is_foreground_visual_item(item):
    if isinstance(item, dict):
        role = item.get("role")
        if role in {"foreground", "background", "structure", "formula"}:
            return role == "foreground"
        # Free-form notes, file names and provenance explanations are not types.
        text = str(item.get("object_type") or item.get("description") or "")
    else:
        text = str(item)
    if contains_any(text, NON_FOREGROUND_TERMS):
        return False
    return contains_any(text, FOREGROUND_TERMS)


def has_forbidden_decision(decision):
    # Legacy decisions may describe the method in prose; ignore simple negative
    # statements, but never mine arbitrary notes for forbidden keywords.
    text = str(decision).lower()
    terms = "|".join(re.escape(term) for term in sorted(FORBIDDEN_FOREGROUND_FALLBACK_TERMS, key=len, reverse=True))
    text = re.sub(r"\b(?:no|not|without|never)(?:\s+using)?\s+(?:" + terms + r")(?![a-z0-9])", "", text)
    text = re.sub(r"(?:没有|未使用|不使用|无需|禁止)(?:" + terms + r")", "", text)
    return contains_any(text, FORBIDDEN_FOREGROUND_FALLBACK_TERMS)


def foreground_asset_contract_violations(manifest, manifest_path=None):
    violations = []
    allowed_foreground_sources = {"asset-sheet-separated", "imagegen"}
    provenance_by_path = {
        Path(entry["path"]).as_posix(): entry
        for entry in manifest.get("asset_provenance", [])
        if isinstance(entry, dict) and entry.get("path")
    }
    preserved_paths = set()
    for index, entry in enumerate(manifest.get("asset_provenance", [])):
        if not isinstance(entry, dict) or "original_asset_id" not in entry:
            continue
        error = (preserved_original_error(entry, manifest_path) if manifest_path is not None
                 else "Original asset registration must be verified against the actual page manifest")
        if error:
            violations.append({"field": f"asset_provenance[{index}]", "reason": error})
        else:
            preserved_paths.add(Path(entry["path"]).as_posix())
    foreground_paths = set()

    for index, item in enumerate(manifest.get("visual_inventory", [])):
        field = f"visual_inventory[{index}]"
        if isinstance(item, dict) and "role" in item and item["role"] not in {"foreground", "background", "structure", "formula"}:
            violations.append({"field": field + ".role", "reason": "role must be foreground, background, structure, or formula"})
        if not is_foreground_visual_item(item):
            continue
        structured = isinstance(item, dict) and any(key in item for key in ("role", "object_type", "source_type"))
        decision = item.get("decision", "") if isinstance(item, dict) else item
        declared_source = item.get("source_type") if isinstance(item, dict) else None
        path = visual_item_path(item)
        allowed_sources = allowed_foreground_sources | ({"user-provided"} if path in preserved_paths else set())
        if (not structured and has_forbidden_decision(decision)) or (declared_source is not None and declared_source not in allowed_sources):
            violations.append({"field": field, "reason": "foreground visual decisions must not use direct crops, native approximations, emoji/text symbols, or warning-only fallbacks"})
        if path:
            foreground_paths.add(path)
            provenance = provenance_by_path.get(path)
            if not provenance or provenance.get("source_type") not in allowed_sources:
                violations.append({"field": field, "path": path, "reason": "foreground visual objects require generated/separated provenance or a verified original asset registration"})
            elif declared_source is not None and declared_source != provenance.get("source_type"):
                violations.append({"field": field + ".source_type", "path": path, "reason": "source_type must match the linked asset provenance"})
        elif structured:
            violations.append({"field": field, "reason": "structured foreground visual objects require an asset path linked to provenance"})
        elif not contains_any(str(decision), ASSET_SHEET_TERMS) or not any(
            entry.get("source_type") in allowed_foreground_sources for entry in provenance_by_path.values()
        ):
            # Legacy inventories sometimes summarize several assets without paths.
            # Keep them readable, but a claim of separation alone is not evidence.
            violations.append({"field": field, "reason": "legacy foreground visual objects require an asset-sheet separation decision and matching permitted asset provenance"})

    for index, entry in enumerate(manifest.get("asset_provenance", [])):
        if not isinstance(entry, dict):
            continue
        path = Path(entry.get("path", "")).as_posix()
        if ((path in foreground_paths or is_foreground_visual_item(entry))
                and entry.get("source_type") not in allowed_foreground_sources
                and not (path in preserved_paths and entry.get("source_type") == "user-provided")):
            violations.append({"field": f"asset_provenance[{index}]", "path": path, "reason": "foreground asset provenance must use asset-sheet-separated or imagegen"})
    return violations


def is_full_slide_image(item, slide):
    width = float(slide.get("width", 13.333))
    height = float(slide.get("height", 7.5))
    left = float(item.get("left", 0))
    top = float(item.get("top", 0))
    image_width = float(item.get("width", 0))
    image_height = float(item.get("height", 0))
    return (
        abs(left) <= 0.02
        and abs(top) <= 0.02
        and image_width >= width * 0.98
        and image_height >= height * 0.98
    )


def page_contract_violations(manifest):
    violations = []
    slide = manifest.get("slide", {})
    images = manifest.get("images", [])
    text_boxes = manifest.get("text_boxes", []) or manifest.get("tables", [])
    provenance_by_path = {
        Path(entry.get("path", "")).as_posix(): entry
        for entry in manifest.get("asset_provenance", [])
        if entry.get("path")
    }
    for image in images:
        path = Path(image.get("path", "")).as_posix()
        provenance = provenance_by_path.get(path, {})
        source_type = provenance.get("source_type")
        if is_full_slide_image(image, slide) and Path(path).name == "source.png" and text_boxes:
            violations.append(
                {
                    "field": "images",
                    "path": path,
                    "reason": "full-slide source.png background with editable text overlays causes baked-text overlap",
                }
            )
        if (
            is_full_slide_image(image, slide)
            and source_type in {"user-provided", "user-approved-rasterization"}
            and text_boxes
        ):
            violations.append(
                {
                    "field": "asset_provenance",
                    "path": path,
                    "reason": "full-slide raster background cannot be assembled with editable text",
                }
            )

    return violations


def quality_contract_violations(manifest, manifest_path=None):
    violations = []

    if "visual_inventory" not in manifest:
        violations.append(
            {
                "field": "visual_inventory",
                "reason": "page manifest must record the non-text visual inventory, even when it is empty",
            }
        )
    elif not isinstance(manifest.get("visual_inventory"), list):
        violations.append({"field": "visual_inventory", "reason": "visual_inventory must be a list"})

    background_strategy = manifest.get("background_strategy")
    if not background_strategy:
        violations.append(
            {
                "field": "background_strategy",
                "reason": "page manifest must record how the background was rebuilt or preserved",
            }
        )

    quality_checks = manifest.get("quality_checks")
    if not isinstance(quality_checks, dict):
        violations.append({"field": "quality_checks", "reason": "quality_checks must be an object"})
    else:
        for key in sorted(REQUIRED_QUALITY_CHECKS):
            if quality_checks.get(key) is not True:
                violations.append(
                    {
                        "field": f"quality_checks.{key}",
                        "reason": "required page QA check must be explicitly true",
                    }
                )

    for index, shape in enumerate(manifest.get("shapes", [])):
        is_round_rect = shape.get("type") == "roundRect" or shape.get("preset") == "roundRect"
        if is_round_rect and not shape.get("source_corner_radius_px"):
            violations.append(
                {
                    "field": f"shapes[{index}]",
                    "reason": "roundRect requires source_corner_radius_px; use rect for source straight-corner containers",
                }
            )
        if is_round_rect and shape.get("source_corner_radius_px") and shape.get("box_px"):
            box = shape.get("box_px")
            radius = float(shape.get("source_corner_radius_px") or 0)
            min_dim = max(1.0, min(float(box[2]), float(box[3])))
            if radius > min_dim / 2:
                violations.append(
                    {
                        "field": f"shapes[{index}].source_corner_radius_px",
                        "reason": "roundRect source radius cannot exceed half of the smaller shape dimension",
                    }
                )

    for index, text_box in enumerate(manifest.get("text_boxes", [])):
        align = str(text_box.get("align", "left") or "left").strip().lower()
        if align not in TEXT_ALIGNMENTS:
            violations.append(
                {
                    "field": f"text_boxes[{index}].align",
                    "reason": "text align must be left, center, right, or the equivalent DrawingML token l, ctr, r",
                }
            )
        valign = str(text_box.get("valign", "top") or "top").strip().lower()
        if valign not in TEXT_VERTICAL_ALIGNMENTS:
            violations.append(
                {
                    "field": f"text_boxes[{index}].valign",
                    "reason": "text valign must be top, middle, bottom, or the equivalent DrawingML token t, ctr, b",
                }
            )

    violations.extend(foreground_asset_contract_violations(manifest, manifest_path))
    return violations


def pixel_authoring_violations(manifest):
    violations = []
    source = manifest.get("source", {})
    if not source.get("width_px") or not source.get("height_px"):
        violations.append(
            {
                "field": "source.width_px/source.height_px",
                "reason": "page manifest must record the source image pixel size",
            }
        )

    for section in ("text_boxes", "images", "tables"):
        for index, item in enumerate(manifest.get(section, [])):
            if "box_px" not in item:
                violations.append(
                    {
                        "field": f"{section}[{index}].box_px",
                        "reason": "positioned text, image, and table objects must use source-image pixel coordinates",
                    }
                )

    for index, item in enumerate(manifest.get("shapes", [])):
        if item.get("type") == "line":
            if "points_px" not in item:
                violations.append(
                    {
                        "field": f"shapes[{index}].points_px",
                        "reason": "line shapes must use source-image pixel endpoints",
                    }
                )
        elif "box_px" not in item:
            violations.append(
                {
                    "field": f"shapes[{index}].box_px",
                    "reason": "positioned shapes must use source-image pixel coordinates",
                }
            )

    return violations


def normalize_for_validation(manifest):
    violations = pixel_authoring_violations(manifest)
    try:
        return normalize_manifest(manifest), violations
    except Exception as exc:
        violations.append({"field": "manifest", "reason": str(exc)})
        return manifest, violations


def line_geometry_violations(manifest, root):
    """Check actual slide objects, rather than trusting the page's QA flags."""
    if not any(item.get("type") == "path" or item.get("dash") or item.get("start_arrow") or item.get("end_arrow") or item.get("semantic_line_id")
               for item in manifest.get("shapes", [])):
        return []
    expected = ET.fromstring(slide_xml(normalize_manifest(manifest))).findall(".//p:sp", NS)
    actual = root.findall(".//p:sp", NS)
    if len(actual) != len(expected):
        return [{"field": "shapes", "reason": "slide object count differs from manifest; a line may be fragmented or missing"}]
    violations = []
    for index, (wanted, found) in enumerate(zip(expected, actual)):
        props = wanted.find("p:spPr", NS)
        name = wanted.find("p:nvSpPr/p:cNvPr", NS).get("name", "")
        if not name.startswith(("Path ", "Line ")) and not any(props.find(f"a:ln/a:{tag}", NS) is not None for tag in ("prstDash", "headEnd", "tailEnd")):
            continue
        # Whitespace and namespace prefix changes do not affect the structure.
        def structure(element):
            if element is None:
                return None
            return element.tag, sorted(element.attrib.items()), [structure(child) for child in element]

        if structure(props) != structure(found.find("p:spPr", NS)):
            violations.append({"field": f"slide.shapes[{index}]", "reason": "path geometry, position, dash or arrow properties differ from manifest"})
    return violations


def table_structure_violations(manifest, root):
    """Verify native table geometry, cells, merges and formatting in the actual PPTX."""
    def frames(slide):
        return [frame for frame in slide.findall(".//p:graphicFrame", NS)
                if frame.find("a:graphic/a:graphicData/a:tbl", NS) is not None]

    actual = frames(root)
    if len(actual) != len(manifest.get("tables", [])):
        return [{"field": "tables", "reason": "native table count differs from manifest"}]
    if not actual:
        return []
    expected = frames(ET.fromstring(slide_xml(normalize_manifest(manifest))))

    def structure(node):
        if node is None:
            return None
        return (node.tag, sorted(node.attrib.items()), node.text if node.tag == f"{{{NS['a']}}}t" else None,
                [structure(child) for child in node])

    violations = []
    for index, (wanted, found) in enumerate(zip(expected, actual)):
        for path in ("p:xfrm", "a:graphic"):
            if structure(wanted.find(path, NS)) != structure(found.find(path, NS)):
                violations.append({"field": f"tables[{index}]", "reason": "native table geometry, content, merges or style differs from manifest"})
                break
    return violations


def sha256_text(value):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()


def flatten_required_text(value):
    """Return exact text strings that should be verified in the PPTX."""
    items = []
    if value is None:
        return items
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, (int, float)):
        return [str(value)]
    if isinstance(value, dict):
        if "required_text" in value:
            return flatten_required_text(value.get("required_text"))
        if "items" in value:
            return flatten_required_text(value.get("items"))
        if "texts" in value:
            return flatten_required_text(value.get("texts"))
        if "text" in value:
            return flatten_required_text(value.get("text"))
        return items
    if isinstance(value, (list, tuple, set)):
        for item in value:
            items.extend(flatten_required_text(item))
    return items


def required_texts_from_manifest(manifest):
    required = []
    required.extend(flatten_required_text(manifest.get("required_text", [])))
    required.extend(flatten_required_text(manifest.get("text_inventory", [])))
    for table in manifest.get("tables", []):
        for text in flatten_required_text(table.get("cells", [])):
            required.extend(line for line in text.splitlines() if line)
    return required


def collect_text(xml_bytes):
    root = ET.fromstring(xml_bytes)
    return "".join(node.text or "" for node in root.findall(".//a:t", NS))


def collect_paragraph_text(xml_bytes):
    root = ET.fromstring(xml_bytes)
    paragraphs = []
    for paragraph in root.findall(".//a:p", NS):
        text = "".join(node.text or "" for node in paragraph.findall(".//a:t", NS))
        if text:
            paragraphs.append(text)
    return "\n".join(paragraphs)


def relationships_for_part(z, part, names):
    rels_name = f"{posixpath.dirname(part)}/_rels/{posixpath.basename(part)}.rels"
    entries = relationship_targets(z, rels_name, names)
    by_id = {entry["id"]: entry for entry in entries}
    if len(by_id) != len(entries) or None in by_id:
        raise ValueError(f"Invalid or duplicate relationship IDs in {rels_name}")
    return by_id


def internal_relationship_part(entry, suffix, names):
    if (entry is None or entry["external"] or not entry["type"].endswith(suffix)
            or not entry["resolved"] or entry["resolved"] not in names):
        raise ValueError(f"Missing or invalid internal {suffix} relationship")
    return entry["resolved"]


def ordered_slide_parts(z, names):
    """Use the presentation's actual slide order, independent of part filenames."""
    presentation = ET.fromstring(z.read("ppt/presentation.xml"))
    relationships = relationships_for_part(z, "ppt/presentation.xml", names)
    slides = [internal_relationship_part(
        relationships.get(slide.get(f"{{{NS['r']}}}id")), "/slide", names)
        for slide in presentation.findall("p:sldIdLst/p:sldId", NS)]
    if not slides or len(slides) != len(set(slides)):
        raise ValueError("Presentation has no slides or references the same slide more than once")
    return slides


def object_structure(node):
    """Compare content/geometry while allowing harmless IDs and XML whitespace."""
    if node is None:
        return None
    ignored = {f"{{{NS['r']}}}embed"}
    if node.tag == f"{{{NS['p']}}}cNvPr":
        ignored.update({"id", "name"})
    attributes = sorted((key, value) for key, value in node.attrib.items() if key not in ignored)
    return (node.tag, attributes, node.text if node.tag == f"{{{NS['a']}}}t" else None,
            [object_structure(child) for child in node])


def slide_content_violations(manifest, manifest_path, root, z, slide_part, names):
    """Verify the delivered slide itself against the recorded page's content."""
    expected = ET.fromstring(slide_xml(normalize_manifest(manifest)))
    ignored = {f"{{{NS['p']}}}{name}" for name in ("nvGrpSpPr", "grpSpPr", "extLst")}

    def objects(slide):
        tree = slide.find("p:cSld/p:spTree", NS)
        return [] if tree is None else [child for child in tree if child.tag not in ignored
                                       and child.find(".//c:chart", NS) is None]

    wanted, actual = objects(expected), objects(root)
    violations = []
    if root.get("show", "1").lower() in {"0", "false"}:
        violations.append({"field": "slide", "reason": "recorded page was hidden in the final presentation"})
    if object_structure(expected.find("p:cSld/p:bg", NS)) != object_structure(root.find("p:cSld/p:bg", NS)):
        violations.append({"field": "slide.background", "reason": "background differs from manifest"})
    if len(wanted) != len(actual):
        violations.append({"field": "slide.objects", "reason": "actual object count differs from manifest"})
    for index, (reference, delivered) in enumerate(zip(wanted, actual)):
        if object_structure(reference) != object_structure(delivered):
            violations.append({"field": f"slide.objects[{index}]", "reason": "actual text, geometry, styling or visibility differs from manifest"})

    text = "".join(node.text or "" for node in root.findall(".//a:t", NS))
    for required in required_texts_from_manifest(manifest):
        if required.replace("\n", "") not in text:
            violations.append({"field": "required_text", "reason": "required text is missing from the actual slide", "text": required})

    # Resolve each visible picture's relationship rather than assuming that
    # imageN.ext or an unused ZIP media part belongs to this page.
    relationships = relationships_for_part(z, slide_part, names)
    image_by_id = {f"rId{index + 1}": item for index, item in enumerate(manifest.get("images", []), 1)}
    for index, (reference, delivered) in enumerate(zip(wanted, actual)):
        if reference.tag != f"{{{NS['p']}}}pic" or delivered.tag != reference.tag:
            continue
        expected_blip = reference.find("p:blipFill/a:blip", NS)
        actual_blip = delivered.find("p:blipFill/a:blip", NS)
        try:
            image = image_by_id[expected_blip.get(f"{{{NS['r']}}}embed")]
            relation = relationships.get(actual_blip.get(f"{{{NS['r']}}}embed")) if actual_blip is not None else None
            media_part = internal_relationship_part(relation, "/image", names)
            source = Path(image["path"])
            if not source.is_absolute():
                source = Path(manifest_path).parent / source
            if file_sha256(source) != hashlib.sha256(z.read(media_part)).hexdigest():
                raise ValueError("embedded image bytes differ from the recorded asset")
        except (OSError, ValueError, KeyError, AttributeError) as exc:
            violations.append({"field": f"slide.objects[{index}].image", "reason": str(exc)})
    return violations


def collect_notes_texts(z, names, slide_parts=None):
    notes = {}
    for index, slide_part in enumerate(slide_parts or ordered_slide_parts(z, names), 1):
        entries = [entry for entry in relationships_for_part(z, slide_part, names).values()
                   if entry["type"].endswith("/notesSlide")]
        if len(entries) > 1:
            raise ValueError(f"Slide {index} references more than one notes slide")
        if entries:
            part = internal_relationship_part(entries[0], "/notesSlide", names)
            notes[index] = notes_body_text(ET.fromstring(z.read(part)))
    return notes


def validate_deck(args):
    deck_path = Path(args.deck_manifest).resolve()
    deck = read_manifest(deck_path)
    root = Path(deck.get("job_dir", deck_path.parent)).resolve()
    expected_pages = int(deck.get("page_count", len(deck.get("pages", []))))
    notes_manifest = {}
    notes_path = deck.get("notes_manifest")
    if notes_path:
        notes_file = Path(notes_path)
        if not notes_file.is_absolute():
            notes_file = root / notes_file
        if notes_file.exists():
            notes_manifest = read_manifest(notes_file)

    report = {
        "pptx": str(Path(args.pptx).resolve()),
        "deck_manifest": str(deck_path),
        "expected_pages": expected_pages,
        "slides": 0,
        "native_charts": 0,
        "page_manifests_missing": [],
        "page_validation_missing": [],
        "failed_page_validations": [],
        "page_contract_violations": [],
        "notes_expected": len(notes_manifest.get("notes", [])),
        "notes_found": 0,
        "notes_hash_mismatches": [],
        "notes_contract_errors": [],
        "approved_content_errors": [],
        "approved_content_checks": [],
        "missing_parts": [],
        "missing_relationship_targets": [],
        "warnings": [],
        "passed": False,
    }
    try:
        approved_content = approved_content_contract(deck, root)
        approved_notes = approved_notes_contract(deck, root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        approved_content = None
        approved_notes = None
        report["notes_contract_errors"].append(str(exc))
        report["approved_content_errors"].append(str(exc))

    geometry_manifests = []
    for page_index, page in enumerate(deck.get("pages", []), start=1):
        manifest_path = Path(page.get("manifest", ""))
        validation_path = Path(page.get("validation", ""))
        if not manifest_path.is_absolute():
            manifest_path = root / manifest_path
        if not validation_path.is_absolute():
            validation_path = root / validation_path
        if not manifest_path.exists():
            report["page_manifests_missing"].append(str(manifest_path))
        else:
            try:
                if "manifest_sha256" in page and file_sha256(manifest_path) != page["manifest_sha256"]:
                    raise ValueError("Page manifest differs from the recorded assembly input")
                raw_manifest = read_manifest(manifest_path)
                normalized_manifest, authoring_violations = normalize_for_validation(raw_manifest)
                if not authoring_violations:
                    geometry_manifests.append((page_index, raw_manifest, normalized_manifest, manifest_path))
                violations = (
                    authoring_violations
                    + page_contract_violations(normalized_manifest)
                    + quality_contract_violations(raw_manifest, manifest_path)
                )
                if violations:
                    report["page_contract_violations"].append(
                        {
                            "page_id": page.get("page_id"),
                            "manifest": str(manifest_path),
                            "violations": violations,
                        }
                    )
            except Exception as exc:
                report["page_contract_violations"].append(
                    {
                        "page_id": page.get("page_id"),
                        "manifest": str(manifest_path),
                        "violations": [{"field": "manifest", "reason": str(exc)}],
                    }
                )
        if not validation_path.exists():
            report["page_validation_missing"].append(str(validation_path))
        else:
            try:
                if "validation_sha256" in page and file_sha256(validation_path) != page["validation_sha256"]:
                    raise ValueError("Page validation differs from the recorded assembly input")
                page_report = read_manifest(validation_path)
                if page_report.get("passed") is not True:
                    report["failed_page_validations"].append(str(validation_path))
            except Exception as exc:
                report["failed_page_validations"].append(f"{validation_path}: {exc}")

    try:
        with zipfile.ZipFile(args.pptx) as z:
            names = z.namelist()
            if z.testzip() is not None or len(names) != len(set(names)):
                raise ValueError("PPTX contains damaged or duplicate ZIP parts")
            for part in ("[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels"):
                if part not in names:
                    report["missing_parts"].append(part)
            slide_parts = ordered_slide_parts(z, names)
            report["slides"] = len(slide_parts)
            if approved_content is not None:
                for page_index, (approved_slide, slide_part) in enumerate(zip(approved_content["slides"], slide_parts), 1):
                    slide_root = ET.fromstring(z.read(slide_part))
                    relationships = relationships_for_part(z, slide_part, names)
                    charts = [ET.fromstring(z.read(internal_relationship_part(
                        relationships.get(chart.get(f"{{{NS['r']}}}id")), "/chart", names)))
                        for chart in slide_root.findall(".//c:chart", NS)]
                    checked = check_approved_slide(approved_slide, slide_root, charts)
                    report["approved_content_checks"].append({"page_index": page_index,
                        "slide_id": approved_slide.get("id"), **checked})
                    report["approved_content_errors"].extend({"page_index": page_index,
                        "slide_id": approved_slide.get("id"), **error} for error in checked["errors"])
            native_deck = None
            for page_index, page_manifest, normalized, manifest_path in geometry_manifests:
                if page_index <= len(slide_parts):
                    slide_part = slide_parts[page_index - 1]
                    slide_root = ET.fromstring(z.read(slide_part))
                    report["native_charts"] += len(slide_root.findall(".//c:chart", NS))
                    violations = (line_geometry_violations(page_manifest, slide_root)
                                  + table_structure_violations(page_manifest, slide_root)
                                  + slide_content_violations(page_manifest, manifest_path, slide_root, z, slide_part, names))
                    if normalized.get("charts") or slide_root.find(".//c:chart", NS) is not None:
                        native_deck = native_deck or Presentation(args.pptx)
                        violations.extend({"field": "charts", "reason": reason}
                                          for reason in chart_errors(native_deck.slides[page_index - 1], normalized))
                    if violations:
                        report["page_contract_violations"].append({"page_index": page_index, "violations": violations})
            for rels in (name for name in names if name.endswith(".rels")):
                for entry in relationship_targets(z, rels, names):
                    if not entry["external"] and (not entry["resolved"] or entry["resolved"] not in names):
                        report["missing_relationship_targets"].append({"rels": rels, "id": entry["id"], "target": entry["target"]})
            notes_texts = collect_notes_texts(z, names, slide_parts)
            report["notes_found"] = len(notes_texts)
            expected_notes = set()
            for entry in notes_manifest.get("notes", []):
                page_index = int(entry.get("page_index", 0))
                if page_index in expected_notes or not 1 <= page_index <= expected_pages:
                    report["notes_contract_errors"].append("Notes manifest has a duplicate or invalid page index")
                expected_notes.add(page_index)
                expected_hash = entry.get("text_sha256", sha256_text(entry.get("text", "")))
                actual = notes_texts.get(page_index, "" if not entry.get("text") else None)
                if actual is None:
                    report["notes_hash_mismatches"].append({"page_index": page_index, "reason": "missing notes slide"})
                elif sha256_text(actual) != expected_hash:
                    report["notes_hash_mismatches"].append({"page_index": page_index, "reason": "text hash mismatch"})
            for page_index, text in notes_texts.items():
                if text and page_index not in expected_notes:
                    report["notes_hash_mismatches"].append({"page_index": page_index, "reason": "unexpected speaker notes"})
            if approved_notes is not None:
                for page_index, expected in approved_notes.items():
                    if notes_texts.get(page_index, "") != expected:
                        report["notes_contract_errors"].append(
                            f"Page {page_index}: speaker notes differ from the approved Page Spec")
    except Exception as exc:
        report["warnings"].append(f"Unable to read pptx: {exc}")

    report["passed"] = (
        report["slides"] == expected_pages
        and not report["page_manifests_missing"]
        and not report["page_validation_missing"]
        and not report["failed_page_validations"]
        and not report["page_contract_violations"]
        and not report["missing_parts"]
        and not report["missing_relationship_targets"]
        and not report["notes_hash_mismatches"]
        and not report["notes_contract_errors"]
        and not report["approved_content_errors"]
        and not report["warnings"]
    )
    if args.report:
        output = json.dumps(report, ensure_ascii=False, indent=2)
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(output + "\n", encoding="utf-8")
    # Keep piped JSON readable across Windows code pages.
    print(json.dumps(report, ensure_ascii=True, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


def rel_source_part(rels_name):
    if not rels_name.endswith(".rels"):
        return posixpath.dirname(rels_name)
    directory = posixpath.dirname(rels_name)
    if directory.endswith("/_rels"):
        directory = posixpath.dirname(directory)
    source = posixpath.basename(rels_name)[:-5]
    return posixpath.normpath(posixpath.join(directory, source))


def resolve_target(rels_name, target):
    if not target or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
        return None
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    source = rel_source_part(rels_name)
    return posixpath.normpath(posixpath.join(posixpath.dirname(source), target))


def relationship_targets(z, rels_name, names):
    if rels_name not in names:
        return []
    root = ET.fromstring(z.read(rels_name))
    targets = []
    for rel in root.findall("rel:Relationship", NS):
        mode = rel.attrib.get("TargetMode")
        target = rel.attrib.get("Target")
        resolved = resolve_target(rels_name, target)
        targets.append(
            {
                "id": rel.attrib.get("Id"),
                "type": rel.attrib.get("Type", ""),
                "target": target,
                "resolved": resolved,
                "external": mode == "External",
            }
        )
    return targets


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx")
    parser.add_argument("--manifest")
    parser.add_argument("--deck-manifest")
    parser.add_argument("--required-text", action="append", default=[])
    parser.add_argument("--report")
    args = parser.parse_args()

    if args.deck_manifest:
        validate_deck(args)

    raw_manifest = read_manifest(args.manifest)
    manifest, authoring_violations = normalize_for_validation(raw_manifest)
    manifest_base = Path(args.manifest).resolve().parent if args.manifest else Path.cwd()
    required = list(args.required_text)
    required.extend(required_texts_from_manifest(manifest))

    report = {
        "pptx": str(Path(args.pptx).resolve()),
        "zip_ok": False,
        "slides": 0,
        "images": 0,
        "editable_text_shapes": 0,
        "native_tables": 0,
        "native_charts": 0,
        "editable_table_cells": 0,
        "shape_count": 0,
        "all_text": "",
        "required_text": required,
        "missing_required_text": [],
        "missing_parts": [],
        "missing_relationship_targets": [],
        "missing_asset_provenance": [],
        "missing_manifest_images": [],
        "missing_provenance_sources": [],
        "invalid_asset_provenance": [],
        "media_hash_mismatches": [],
        "asset_provenance_checked": 0,
        "manifest_image_count": len(manifest.get("images", [])),
        "media_manifest_mismatch": False,
        "relationship_targets_checked": 0,
        "warnings": [],
        "page_contract_violations": [],
        "line_geometry_violations": [],
        "table_structure_violations": [],
        "chart_violations": [],
    }

    try:
        with zipfile.ZipFile(args.pptx) as z:
            bad = z.testzip()
            report["zip_ok"] = bad is None
            if bad:
                report["warnings"].append(f"Bad zip member: {bad}")
            names = z.namelist()
            required_parts = [
                "[Content_Types].xml",
                "_rels/.rels",
                "ppt/presentation.xml",
                "ppt/_rels/presentation.xml.rels",
            ]
            for part in required_parts:
                if part not in names:
                    report["missing_parts"].append(part)
            slide_names = ordered_slide_parts(z, names)
            report["slides"] = len(slide_names)
            report["images"] = len([n for n in names if n.startswith("ppt/media/")])
            report["media_manifest_mismatch"] = report["images"] != report["manifest_image_count"]
            for index, image in enumerate(manifest.get("images", []), start=1):
                image_path = image.get("path")
                if not image_path:
                    continue
                ext = Path(image_path).suffix.lower()
                if ext == ".jpeg":
                    ext = ".jpg"
                media_name = f"ppt/media/image{index}{ext}"
                source_path = Path(image_path)
                if not source_path.is_absolute():
                    source_path = manifest_base / source_path
                if media_name not in names:
                    report["media_hash_mismatches"].append(
                        {"path": image_path, "media": media_name, "reason": "missing media part"}
                    )
                    continue
                if source_path.exists():
                    manifest_hash = file_sha256(source_path)
                    media_hash = hashlib.sha256(z.read(media_name)).hexdigest()
                    if manifest_hash != media_hash:
                        report["media_hash_mismatches"].append(
                            {"path": image_path, "media": media_name, "reason": "hash mismatch"}
                        )
                else:
                    report["missing_manifest_images"].append(str(image_path))
            for slide_name in slide_names:
                rels_name = f"{posixpath.dirname(slide_name)}/_rels/{posixpath.basename(slide_name)}.rels"
                if rels_name not in names:
                    report["missing_parts"].append(rels_name)
            rel_files = [name for name in names if name.endswith(".rels")]
            for rels_name in rel_files:
                for target in relationship_targets(z, rels_name, names):
                    if target["external"] or not target["resolved"]:
                        continue
                    report["relationship_targets_checked"] += 1
                    if target["resolved"] not in names:
                        report["missing_relationship_targets"].append(
                            {
                                "rels": rels_name,
                                "id": target["id"],
                                "target": target["target"],
                                "resolved": target["resolved"],
                            }
                        )
            texts = []
            native_deck = None
            for index, slide_name in enumerate(slide_names):
                xml = z.read(slide_name)
                root = ET.fromstring(xml)
                report["native_charts"] += len(root.findall(".//c:chart", NS))
                if not authoring_violations:
                    report["line_geometry_violations"].extend(line_geometry_violations(manifest, root))
                    report["table_structure_violations"].extend(table_structure_violations(manifest, root))
                    if args.manifest and (manifest.get("charts") or root.find(".//c:chart", NS) is not None):
                        native_deck = native_deck or Presentation(args.pptx)
                        report["chart_violations"].extend(chart_errors(native_deck.slides[index], manifest))
                tables = root.findall(".//a:tbl", NS)
                report["native_tables"] += len(tables)
                report["editable_table_cells"] += sum(
                    1 for table in tables for cell in table.findall("a:tr/a:tc", NS)
                    if cell.get("hMerge", "0") not in ("1", "true")
                    and cell.get("vMerge", "0") not in ("1", "true")
                    and any(node.text for node in cell.findall(".//a:t", NS))
                )
                shapes = root.findall(".//p:sp", NS)
                report["shape_count"] += len(shapes)
                report["editable_text_shapes"] += sum(1 for shape in shapes if shape.findall(".//a:t", NS))
                texts.append(collect_text(xml))
            report["all_text"] = "\n".join(texts)
    except Exception as exc:
        report["warnings"].append(f"Unable to read pptx: {exc}")

    for text in required:
        if text and text not in report["all_text"]:
            report["missing_required_text"].append(text)

    provenance = {}
    for entry in manifest.get("asset_provenance", []):
        path = entry.get("path")
        if path:
            provenance[Path(path).as_posix()] = entry

    for image in manifest.get("images", []):
        image_path = image.get("path")
        if not image_path:
            continue
        key = Path(image_path).as_posix()
        entry = provenance.get(key)
        if not entry:
            report["missing_asset_provenance"].append(key)
            continue
        report["asset_provenance_checked"] += 1
        source_type = entry.get("source_type")
        provenance_note = entry.get("provenance_note")
        if source_type not in ALLOWED_SOURCE_TYPES:
            report["invalid_asset_provenance"].append(
                {"path": key, "field": "source_type", "value": source_type}
            )
        if not provenance_note:
            report["invalid_asset_provenance"].append(
                {"path": key, "field": "provenance_note", "value": provenance_note}
            )
        if source_type == "user-approved-rasterization" and not entry.get("approval_note"):
            report["invalid_asset_provenance"].append(
                {"path": key, "field": "approval_note", "value": entry.get("approval_note")}
            )
        source = entry.get("source")
        if not source:
            report["missing_provenance_sources"].append({"path": key, "source": source})
            continue
        source_path = Path(source)
        if not source_path.is_absolute():
            source_path = manifest_base / source_path
        if not source_path.exists():
            report["missing_provenance_sources"].append({"path": key, "source": str(source)})
    report["page_contract_violations"] = (
        authoring_violations + page_contract_violations(manifest) + quality_contract_violations(raw_manifest, args.manifest)
    )

    report["passed"] = (
        report["zip_ok"]
        and report["slides"] >= 1
        and not report["media_manifest_mismatch"]
        and not report["missing_parts"]
        and not report["missing_relationship_targets"]
        and not report["media_hash_mismatches"]
        and not report["missing_required_text"]
        and not report["missing_asset_provenance"]
        and not report["missing_manifest_images"]
        and not report["missing_provenance_sources"]
        and not report["invalid_asset_provenance"]
        and not report["page_contract_violations"]
        and not report["line_geometry_violations"]
        and not report["table_structure_violations"]
        and not report["chart_violations"]
        and (report["editable_text_shapes"] > 0 or report["editable_table_cells"] > 0 or not required)
    )

    if args.report:
        output = json.dumps(report, ensure_ascii=False, indent=2)
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(output + "\n", encoding="utf-8")
    # Keep piped JSON readable across Windows code pages.
    print(json.dumps(report, ensure_ascii=True, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
