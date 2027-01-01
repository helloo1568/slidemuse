# Usage & technical guide

**5.0** · Use `python install.py --with-local` for the integrated engine. Run `python slidemuse.py local --help` for commands. The instructions below also support existing projects.

[← Back to home](../README.en.md) · [中文指南](guide.md)

## Current workflow contract

Provide the source to begin. The agent can read it before recommending a length. Defaults are no style reference, a recommended page count, a 16:9 image deck, the source language, and an agenda slide after the cover (omitted below 5 slides). Ask only about ambiguities that materially affect the result; users do not fill in a requirements form. State codes, logs and scorecards are managed by the agent.

- One main path: new source material must become an image deck before editable reconstruction. Do not replace the workflow with editable-first authoring.
- Content quality review: expand the outline into a slide-by-slide draft with claims, support, evidence, interpretation, and actual visible content. Fix content issues before style selection.
- Present the content plan and offer style choices only when needed. Honor existing approval or delegated authority without repeated questions. Internal checks do not create extra approval rounds.
- Use the requested visual style or template directly unless the user wants comparisons. Keep prior answers and ask only about unresolved decisions that materially affect the deck.
- Page Spec bridge: preserve approved text, data, sources, stable IDs, and semantic intent while generating images so reconstruction does not repeat OCR or guess known content.
- Existing authority: honor requests to skip previews or choose within their scope. Use the defaults above for unspecified details and state them with the plan; defaults need no separate approval.
- Image reconstruction: preserve visible content and layout while separating semantic elements.
- A versioned JSON scene with stable IDs, geometry, stacking, groups and provenance.
- Native text, shapes, arrows, nested groups, tables and charts with embedded workbooks.
- Deterministic asset extraction from supplied bounding boxes and optional masks.
- An editability audit that checks exported objects, image geometry/crops, and nested group transforms against the scene.
- GPT Image 2.6 guidance for style exploration, final slide generation and precision reference editing.
- Existing image-only export and raster text overlay commands remain available.

See the [official image guide](https://developers.openai.com/api/docs/guides/image-generation).
The host may not expose an image model selector. These recommendations are not a measured model benchmark.

## Editability contract

| Content | Export | Editing |
|---|---|---|
| Headings, body copy, labels | Native text boxes | Text, font, position, color |
| Geometry and diagrams | Native shapes, lines, groups | Geometry and style; ungroup to edit children |
| Tables | Native tables | Cells and formatting |
| Bar, column, line, pie, doughnut | Native charts with workbooks | Data and chart formatting |
| Photos and complex illustrations | Separate image objects | Move, crop, resize, replace |

Raster artwork does not become editable vector paths. Missing or occluded details cannot be recovered with guaranteed accuracy.
**The core Scene tools do not perform OCR, automatic segmentation or image understanding.** The host agent handles visual interpretation and background repair. The [complete reconstruction backend](../references/editable-backend.md) adds text measurements, asset sheets and optional online recognition. For offline recognition, install with `--with-local-ocr` and use `rebuild prepare <input> --local-ocr` or `rebuild local-hints <run> --page 3` on a prepared page. Check text and table hints against the source and preserve its visual hierarchy.

## Quick start

See the [CLI guide](cli.en.md) for the unified local entry point, runtime diagnosis and isolated interpreter selection. Existing scripts and workflow gates remain available.

### Recommended: let your agent install it

Send this to Codex, Claude Code, OpenCode, WorkBuddy, Trae, or Qoder:

```text
Install SlideMuse from https://github.com/helloo1568/slidemuse .
Run the repository's install.py to register the skill, install isolated dependencies, and verify the setup. If multiple clients are detected, pass --client for the one you are using.
```

### Manual install

Requires Python 3.10+. You do not need to create a virtual environment or install dependencies globally:

```sh
git clone https://github.com/helloo1568/slidemuse.git slidemuse
python slidemuse/install.py
```

The installer detects Codex / Claude Code / OpenCode / WorkBuddy / Trae / Qoder, including separate Trae CN and Qoder CN profiles. It auto-selects only when exactly one client is detected; multiple clients require an explicit `--client`. It then creates an isolated `.venv`, installs dependencies, and runs the strict Page Spec self-check:

```sh
python slidemuse/install.py --client codex
python slidemuse/install.py --client claude
python slidemuse/install.py --client opencode
python slidemuse/install.py --client workbuddy
python slidemuse/install.py --client trae
python slidemuse/install.py --client trae-cn
python slidemuse/install.py --client qoder
python slidemuse/install.py --client qoder-cn
```

It stages and validates the new version before replacing an existing installation, and restores the old version if final validation fails. If a skill with the previous name is present, the installer reports its location so you can remove it after confirming `$slidemuse` works.

After installation, say "Use the slidemuse skill". Codex accepts `$slidemuse`, Claude Code / Qoder accept `/slidemuse`, and WorkBuddy / Trae also provide skill selection panels. See [client setup](clients.en.md) for paths, CN variants, and activation. Keep task materials and outputs in a separate working directory.

## Runtime environments

| Environment | Image backend | Notes |
|---|---|---|
| Codex (recommended) | Codex image generation; prefer GPT Image 2.6 when selectable | For exploration, final slides and precision editing |
| Other agents | That agent's own native or connected image generation/editing capability | Keep the same state machine, prompts, and acceptance checks |
| Python only | No end-to-end image generation | Local scripts only assemble, overlay text, compile scenes, crop assets, and audit |

The skill does not install an image plugin for another agent, search for API keys, or silently switch to an external service. Stop and report the missing capability when the current agent cannot generate images.

## Example requests

```text
Use $slidemuse to turn this report into a 10-slide editable deck for a project pitch.
I have no style reference. Show the content outline and wait for approval, then show four slide-sorter directions. After selection, build the image deck and page-spec.json, then reconstruct the editable version.
```

```text
Use $slidemuse starting at Step 3 to reconstruct these existing slide images into editable PPTX.
Preserve wording, layout and page order. Separate every element I need to edit.
Remove duplicated content from the background and include the scene and assets.
```

## The one three-stage workflow

```text
Read the source and context, state defaults, clarify only material ambiguities
  ↓
Step 1A Draft each slide → review/fix content → present draft → wait if approval or authority is missing
  ↓
Step 1B Apply the specified style or template, or present four directions when needed
  ↓ explicit locked-reference/skip/delegation rules only
Step 2  page-spec.json → generate and validate every slide image → image-only PPTX
  ↓ only when editable reconstruction was explicitly requested
Step 3  Page Spec + slide images → scene.json → native editable PPTX → structural and visual review
```

Unspecified details use the defaults above without an extra approval round. Honor existing authority and do not expand a local edit into authority over every stage.

### How detailed should the outline be?

State the audience's central question, the answer supported by the material, and how the slides build that answer. New decks keep one `agenda` slide after the cover, listing chapter titles and order drawn from the actual structure; it carries no argument and counts toward the requested length. Skip it below five slides or when the user asks for no agenda. Declare one layout role per slide (`cover`, `agenda`, `section-divider`, `concept`, `process`, `comparison`, `timeline`, `data-evidence`, `architecture`, `case-study`, `summary`, `qa`). Ordinary content pages default to 3-5 distinct supporting points with a claim, interpretation and necessary qualifications; record sources in the draft and notes instead of placing source labels on the slide. Evidence-led, focused and dense reference pages declare a justified exception under the [density rules](../references/content-density.md). Specify the actual visible copy and chart content; do not repeat titles or add isolated numbers to satisfy a quota. Use `display.coverage` when charts carry semantic claims, and actually review the mapping and mandatory visible values. Notes cannot hide essential evidence. Covers and transitions follow their purpose; there is no fixed word count or text ratio. In S5, use [`produce`](../references/page-production.md) to archive originals, compose evidence and resume page reviews.

Review goal coverage, narrative progression, point density and layout roles, reasoning depth, factual scope, visible-content completeness, and fit within the requested length. Record the reviewed version, reasons, issue pages, and repairs. Stay in S1 while blocking issues remain; narrow unsupported claims rather than inventing mechanisms. Page Spec validation and delivery scoring do not establish narrative depth. See the [content-depth reference](../references/content-outline.md) and [draft template](../references/deck-spec-template.md) (Chinese).

Send the actual slide-by-slide copy, diagrams, and key numbers in the conversation. Include per-slide speaking times when the user has a time limit. Record the conversation reference and content version, then wait for approval of that version. Explicit content delegation allows the agent to continue after presenting the draft. A request to reuse existing slides can reference that version. For new-source work, Page Spec content policy 1.1 checks the recorded version against the live specification. Style overviews and final images preserve the copy and meaning the user approved.

### Style and image production

Generate one 16:9 overview per style, with a 3×2 grid of full-slide thumbnails. Use the same six representative slides in the same order for all four styles. For shorter decks, show every slide in order and leave the remaining cells blank.

Use `style-overview` to label the four overviews 01–04. Present the four full-size overviews for close inspection and a 2×2 comparison for quick selection. WorkBuddy can open the accompanying HTML preview. Save the selected overview, its number, and its name in the Page Spec. See [style previews](../references/style-options.md).

Use `style-reference --box` to register a measured crop of one representative thumbnail from the selected overview. Attach this image to each final-page generation call, then compare the result with the selected reference and record `style_consistency`.

For content policy 1.1, literal slide checks cover the title, explicit text elements, and required visible values. Keep provenance in the Page Spec and review how the visuals convey the recorded reasoning separately.
If text is still incorrect after two attempts, generate a text-free page retaining all subjects and graphics, then overlay accurate text. Subject removal belongs to Step 3.
Existing slide images or scanned PDF pages can enter Step 3 directly when reconstruction is the stated goal. Ordinary edits to an already-editable PPTX are outside this workflow.

Rebuild one representative content slide using source-image coordinates and render it in a presentation application to check columns, cards, charts, and type size. Then compare each slide with its source and repair any layout drift before delivery. See [reconstruction and layering](../references/reconstruction.md#合成检查).

Follow-up edits to this skill's existing Scene continue in S6. Save the baseline version and authorized differences, invalidate affected images, and use the [change and recovery rules](../references/workflow-updates.md) to avoid repeatedly asking about known differences from historical images.

## Commands and contract

- validate_page_spec.py: validate content approval, ordered pages, stable IDs, geometry hints, unresolved items, unique image paths, and approved image delivery/aspect ratios.
- build_style_overview.py: arrange a 3×2 preview, label each overview, and combine four options into a PNG and optional HTML.
- build_editable_ppt.py: validate a scene and compile native objects.
- audit_editability.py: inspect PPTX and optionally compare it with a scene; --strict fails on warnings.
- extract_assets.py: crop known regions, apply supplied masks, record coordinates and hashes.
- build_image_ppt.py: assemble only the approved images listed in Page Spec, preserving its page order and aspect ratio; legacy directory sorting remains supported.
- overlay_text.py: existing deterministic raster text overlay.
- render_deck.py: render a PPTX, optionally spot-check selected slide numbers, and compare with approved Page Spec images.
- audit_page_content.py: compare a hash-bound visual transcription with confirmed text and required visible values.
- plan_deck_update.py: snapshot approved inputs and plan which slides to reuse, review or regenerate after edits.
- evaluate_delivery.py: combine current PPTX content observations, rendered-slide review, and optional Scene editability checks into a hash-bound scorecard.

```sh
python scripts/build_image_ppt.py work/page-spec.json output/image-deck.pptx
python scripts/render_deck.py output/image-deck.pptx output/image-review --page-spec work/page-spec.json
python scripts/render_deck.py output/editable.pptx output/editable-review --page-spec work/page-spec.json
python scripts/audit_page_content.py work/page-spec.json work/observations-s02.json --init --slide s02
python scripts/plan_deck_update.py snapshot work/page-spec.json work/snapshots/baseline.json
```

Page Spec export runs strict image validation automatically. Extra drafts in the directory are ignored; duplicate paths, missing or unapproved images, and mismatched aspect ratios stop export without replacing an existing output. Current material and managed production also require the actual generation record, approval and final image hashes to match. Existing user images declare `image_origin` with their source locator and SHA-256. Export reads verified snapshots and rechecks the inputs before replacing the output. `--width` or `--height` adjusts physical size; if both are supplied, they must preserve the canvas ratio. For standalone merging without a Page Spec, the legacy command remains `python scripts/build_image_ppt.py work/slides output/image-deck.pptx`.
Raster text overlay now fails when a text box overflows; adjust its size or font before rerunning. The renderer uses PowerPoint on Windows when available, or LibreOffice plus Poppler (`soffice` and `pdftoppm`). Its output directory must be empty unless `--overwrite` is given. The comparison sheet shows source, rendered slide and pixel difference; the numeric difference is diagnostic and still needs visual review. Historical reference images marked `revision` are accepted for authorized editable changes.
After generating an observation template, fill `observed_text` with the text actually visible in the image and set `status` to `complete` only after a full transcription. Run `audit_page_content.py ... --require-complete --output work/content-audit.json`; a changed page image invalidates its old observation. The update planner only reports affected slides and does not change Page Spec approval. See [revision rules](../references/workflow-updates.md).
For regression or release checks, record observations and a visual review for every rendered slide, then run `evaluate_delivery.py` as described in the [delivery evaluation guide](../references/evaluation.md). An editable deliverable must include `--scene` to count editability in its scorecard.
Starting in 2.6.0, render reports and visual reviews also bind reference image hashes. Recreate and actually review legacy evidence. Charts and tables require separate per-element `data_reviews`; an overall visual pass cannot approve unchecked data. Appending or removing slides only regenerates affected pages; mark slides displaying total-page counts or depending on deck size with `depends_on_slide_count: true`.

[Page Spec](../references/page-spec.md) · [Scene format](../references/scene-format.md) · [Layer reconstruction](../references/reconstruction.md) · [Models](../references/models.md)

Scene coordinates are canvas pixels; fonts and strokes are points. Asset paths are relative to and confined to the scene directory.
Group children use full-slide coordinates. Array order determines stacking.
This version does not implement a generic SVG importer, merged table cells, automatic connector attachment, or inline rich text.

## Validation

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m pytest tests/ -q
```

CI covers Windows/Linux and Python 3.10/3.12/3.13.
Audit checks declared objects, not source-image completeness or visual similarity.
Render and inspect every slide before delivery. Portfolio images retain the source page dimensions; automated tests do not require PowerPoint.

## Credits

See the [three-slide acceptance record](acceptance-2026-09-18.md) for real rendering, data edits, object movement, and known limitations.

Research includes [PPT Master by Hugo He](https://github.com/hugohe3/ppt-master),
[banana-slides](https://github.com/Anionex/banana-slides) and [PPTAgent](https://github.com/icip-cas/PPTAgent).
The Scene v1 JSON compiler is independently implemented and does not copy those projects' source. The optional [complete reconstruction backend](../references/editable-backend.md) does retain the pinned MIT-licensed source of [ningzimu/image-to-editable-ppt-skill](https://github.com/ningzimu/image-to-editable-ppt-skill) with recorded hashes.
See [research notes](../references/research.md) for specific references and tradeoffs.

Early workflow inspiration: Xiaoheihe author 玩家22186848 and Bilibili creator 一往无前河井.

Core Scene tools perform no network requests and need no API key. Host AI services may receive supplied content. The optional complete reconstruction backend can call user-configured OCR/image services, and `rebuild --offline` isolates external config and credential discovery.
Exclude private source documents and credentials from shared outputs.

[MIT](../LICENSE) © 2026 风清云影（helloo1568）

## Chart reliability (2.8.0)

Review numeric labels and geometry separately. Stop repeating image repairs after two consecutive checks fail for the same geometric issue. The precise horizontal-bar region fallback respects host image-edit permissions; the geometry audit checks independently recorded bar/column endpoints without performing image recognition. See [chart reliability](../references/chart-reliability.md).

Full scorecards use visual review v1.2 with source/value, label/unit, scale/geometry or table alignment checks plus a per-page data-visual inventory. Recheck the new items when migrating historical v1.1 reviews. Point colors, negative inversion, label placement, plot layout and doughnut settings are now declared and audited in [Scene](../references/scene-format.md).

## Speaker notes and material-specific review (2.9.0)

Speaker notes default to empty; only when explicitly requested or authorized, preserve them in Page Spec/Scene `speaker_notes`. New generation contracts also use explicit notes only and ignore a leftover `speech.md`. Both PPTX exports retain declared notes; editable `--page-spec` verifies upstream order and notes, and the complete reconstruction backend compares them with a hash-bound semantic snapshot during build and final validation. Delivery evaluation reads actual PPTX notes. Notes-only edits rebuild exports while reusing images. `export_speaker_notes.py` optionally writes a source-referenced Markdown companion; see [speaker notes](../references/speaker-notes.md).

Paper review covers formula variables, input/operation/output, experimental scope and source conflicts. Long-form review distinguishes targets, actions, support conditions and observed effects; see [material reading](../references/material-reading.md). Note fidelity does not prove semantic depth.

## Multi-material evaluation (2.10.0)

Freeze the source registry and rubric before execution. Preserve each complete delivery attempt and report first and final results separately. Missing, changed or unreviewed cases remain in the denominator; repairs require new attempts. `evaluate_benchmark.py review-contract` exports a content contract without generation prompts and verifies its binding to the source. Separate objective invocation transactions from author quality judgments before independent review; see [benchmark records](../references/benchmark.md).

Native chart auditing checks both display caches and embedded workbook cells so Edit Data cannot silently restore older values. Tool checks and software tests do not replace actual source, visual or reviewer-independence judgments.

## Complete image-to-editable backend (2.19.0)

Beyond the Scene route, S6 can optionally use the [complete reconstruction backend](../references/editable-backend.md): input normalization, offline text-geometry hints, native paths and tables, transparent/chroma asset-sheet splitting, formula assets and resumable page jobs, all under `slidemuse.py rebuild`. Install the extra dependencies with `install.py --with-editable`; `rebuild --offline` isolates external config and credentials. The backend retains the upstream pinned MIT source with recorded hashes, and the [upstream adaptation boundary](../references/upstream-editable.md) explains how the Scene route reuses its measurement and table methods. Geometry hints, structural checks and diagnostic previews are not text recognition or Office layout; render the PPTX for real before accepting it.

## Complete image-generation backend (2.20.0)

Beyond the Page Spec route, S5 can optionally use the [complete image-generation backend](../references/generate-backend.md): per-slide generation jobs and prompts, dispatch/result/blocker recording, run-status summary, image-deck assembly and chroma-key removal, all under `slidemuse.py generate`. Install the extra dependencies with `install.py --with-generate`; `generate --offline` isolates config and credentials. The backend retains the upstream pinned MIT source, docs, prompts and 12 style references with recorded hashes. Keep one source of truth per task: `slide_jobs.json` from `prepare` is not a `page-spec.json`. `prepare` writes deterministic job files only and never calls an image model; the host agent still generates every slide image, and the assembled PPTX still needs a real render before delivery.
