<div align="center">

# SlideMuse

**Turn a report into slides, or rebuild a deck for editing.**

Start with a PDF, paper, or notes to create a consistent image deck.<br>
Already have slides? Rebuild text, tables, and visual cutouts as editable PowerPoint objects.

[![Version](https://img.shields.io/badge/version-5.0.0-79e9d1?labelColor=14243c)](CHANGELOG.md)
[![CI](https://github.com/helloo1568/slidemuse/actions/workflows/ci.yml/badge.svg)](https://github.com/helloo1568/slidemuse/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-f2c98a?labelColor=14243c)](LICENSE)

**Listed in [Agentic Awesome Skills](https://github.com/sickn33/agentic-awesome-skills) · [VoltAgent / Claude Code Skills](https://github.com/VoltAgent/claude-code-skills) · [Awesome AI for Science](https://github.com/ai4s-research/awesome-ai-for-science).**

[简体中文](README.md) · **English**

**5.0 is fully open source** · [Install ZIP](https://github.com/helloo1568/slidemuse/releases/latest) · [Local layout code](scripts/engine/layout_selection.py) · [Maintenance tracker](docs/待更新清单.md)

This repository now includes the former 4.23.0 engine. Layout scoring, reading checks, all 17 guides, OCR and editable reconstruction run locally. No activation or proprietary layout service is required.

[Showcase](#showcase) · [Editable slides](#editable) · [Competition](#competition) · [Quick start](#quick-start) · [Guide](docs/guide.en.md)

</div>

<div align="center">

<a href="https://fyai.uk/?utm_source=github&utm_medium=readme&utm_campaign=slidemuse"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/sponsor/fengyun-ai.jpg" alt="FengYun AI" width="72"></a>

**Sponsored by [FengYun AI](https://fyai.uk/?utm_source=github&utm_medium=readme&utm_campaign=slidemuse)** · [Set up image generation](docs/fyai-quickstart.en.md)<br>
Use your current image tool or connect FengYun AI. Rebuilding existing slides needs no image generation.<br>
Sample pricing is **¥0.02 per image** with GPT rates from **0.08×**. Check the provider console for current rates.

</div>

<a id="showcase"></a>

## Featured Showcase

14 decks, 186 slides. Click a poster to enlarge it, or expand the gallery below for 9 more decks.

<table>
<tr>
<td width="50.0%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-04-songjian.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-04-songjian.webp" alt="Pine Retreat · Hospitality branding · 14 slides" width="100%"></a><br>
<strong>Pine Retreat</strong><br><sub>Hospitality branding · 14 slides</sub>
</td>
<td width="50.0%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-09-tingxin.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-09-tingxin.webp" alt="Chip Diagnostics · Engineering competition · 20 slides" width="100%"></a><br>
<strong>Chip Diagnostics</strong><br><sub>Engineering competition · 20 slides</sub>
</td>
</tr>
</table>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-05-juli.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-05-juli.webp" alt="Annual Review · Business report · 18 slides" width="100%"></a><br>
<strong>Annual Review</strong><br><sub>Business report · 18 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-01-jinzhi.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-01-jinzhi.webp" alt="Nanjing Brocade · Cultural heritage · 15 slides" width="100%"></a><br>
<strong>Nanjing Brocade</strong><br><sub>Cultural heritage · 15 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-06-tide-notes.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-06-tide-notes.webp" alt="Tide Notes · Coastal sketchbook · EN · 15 slides" width="100%"></a><br>
<strong>Tide Notes</strong><br><sub>Coastal sketchbook · EN · 15 slides</sub>
</td>
</tr>
</table>

<details>
<summary><strong>See 9 more decks · interiors, career planning, illustration and more</strong></summary>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-10-muxu.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-10-muxu.webp" alt="Wood & Space · Studio interior design · 15 slides" width="100%"></a><br>
<strong>Wood & Space</strong><br><sub>Studio interior design · 15 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-03-shuhai.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-03-shuhai.webp" alt="A Path Through Books · Career planning · 14 slides" width="100%"></a><br>
<strong>A Path Through Books</strong><br><sub>Career planning · 14 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-11-meigui.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-11-meigui.webp" alt="Letters from the Rose Garden · Illustrated journal · 12 slides" width="100%"></a><br>
<strong>Letters from the Rose Garden</strong><br><sub>Illustrated journal · 12 slides</sub>
</td>
</tr>
</table>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-02-meikai.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-02-meikai.webp" alt="Plum Teaware · Product design · 12 slides" width="100%"></a><br>
<strong>Plum Teaware</strong><br><sub>Product design · 12 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-07-vesper.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-07-vesper.webp" alt="Vesper · Printmaking portfolio · EN · 10 slides" width="100%"></a><br>
<strong>Vesper</strong><br><sub>Printmaking portfolio · EN · 10 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-12-yihu.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-12-yihu.webp" alt="A Lake in Four Seasons · Ink landscapes · 6 slides" width="100%"></a><br>
<strong>A Lake in Four Seasons</strong><br><sub>Ink landscapes · 6 slides</sub>
</td>
</tr>
</table>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-14-denghuo.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-14-denghuo.webp" alt="Spring Festival Lights · New Year greetings · 9 slides" width="100%"></a><br>
<strong>Spring Festival Lights</strong><br><sub>New Year greetings · 9 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-08-halos.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-08-halos.webp" alt="Halos · Light and color study · EN · 16 slides" width="100%"></a><br>
<strong>Halos</strong><br><sub>Light and color study · EN · 16 slides</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-13-bloom-fm.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-13-bloom-fm.webp" alt="Bloom FM · Visual identity · 10 slides" width="100%"></a><br>
<strong>Bloom FM</strong><br><sub>Visual identity · 10 slides</sub>
</td>
</tr>
</table>

</details>

<a id="editable"></a>

## Beautiful slides you can keep editing

SlideMuse turns slide images into editable PPTX files. These screenshots show all objects selected in **Microsoft PowerPoint and WPS Presentation**. The selection boxes show which text and images you can edit or replace separately.

<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/editable-01-sijian-toc.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/editable-01-sijian-toc.webp" alt="Editable agenda slide in PowerPoint with all objects selected" width="100%"></a>

<sub>Roadshow agenda slide: titles, subtitles, four oval image windows, and grouped cards are independently selectable and editable.</sub>

<br><br>

<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/editable-03-songjian-brand.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/editable-03-songjian-brand.webp" alt="Pine Retreat, slide 7, with the brand collage, icons and text boxes selected in WPS Presentation" width="100%"></a>

<sub>Pine Retreat, slide 7 · Replace the central collage or any of the four icons independently. Each section has separate text boxes for its heading and body.</sub>

<br><br>

<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/editable-04-juli-duties.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/editable-04-juli-duties.webp" alt="Annual Review, slide 5, with the photo collage and job descriptions selected in WPS Presentation" width="100%"></a>

<sub>Annual Review, slide 5 · Replace the photo collage on the left as one image. On the right, edit the heading and body text for each of the three responsibilities separately.</sub>

[Editable object types](docs/guide.en.md)

<a id="competition"></a>

## Competition presentations that explain innovation, technology, and results

Bring your proposal, paper, research report, and competition brief to SlideMuse to build a presentation around the problem, solution, innovation, and validation:

- **Content structure**: organize the problem, solution, innovation, and validation around the competition brief and supplied material.
- **Visual explanation**: support the main conclusions with technical workflows, system architecture, comparisons, and data.
- **Live presentation**: plan slide content for the allotted time, with speaking outlines, scripts, and speaker notes when requested.

[Explore competition scenarios](https://github.com/helloo1568/slidemuse/blob/main/docs/competition-scenarios.en.md)

<details>
<summary><strong>Expand / Collapse all 36 supported competitions & defense scenarios</strong></summary>

| Competition / scenario | Presentation focus |
| :--- | :--- |
| [中国国际大学生创新大赛](https://hudong.moe.gov.cn/srcsite/A08/s5672/202607/t20260731_1445670.html) | Problem, innovation, validation, team, and development plan. |
| [“挑战杯”中国大学生创业计划竞赛](https://www.tiaozhanbei.net/focus) | Customer needs, product, market, business model, and execution. |
| [全国大学生电子商务“创新、创意及创业”挑战赛](https://www.3chuang.net/) | E-commerce context, ideas, operations, project results, and value. |
| [iGEM](https://igem.org/) | Project background, biological design (Parts), evidence, safety and ethics, human practices, and team collaboration. |
| [Hult Prize](https://www.hultprize.org/) | Social problem, solution and business model, quantified impact, team, and pitch delivery. |
| [Microsoft Imagine Cup](https://imaginecup.microsoft.com/) | Technical implementation, product usability, market and team, and demo readiness. |
| [“挑战杯”全国大学生课外学术科技作品竞赛](https://www.tiaozhanbei.net/focus) | Research question, methods, novelty, results, and applications. |
| [中国大学生计算机设计大赛](https://jsjds.blcu.edu.cn/) | Positioning, feature demo, implementation, difficulty and workload, and on-site Q&A. |
| [中国软件杯大学生软件设计大赛](https://www.cnsoftbei.com/) | Six-minute brief interpretation, architecture, feature demo, and code and docs, with four minutes left for questions. |
| 中国大学生服务外包创新创业大赛 | Fit with the company brief, product completeness, business model and traction, demo, and team roles. |
| [全国大学生信息安全竞赛（作品赛）](http://www.ciscn.cn/) | Technical novelty, implementation and live demo, practical or applied value, and defense. |
| [全国大学生集成电路创新创业大赛](https://univ.ciciec.com/) | Task metrics achieved, engineering implementation and measurements, industrial fit, and judge Q&A. |
| [全国大学生嵌入式芯片与系统设计竞赛](https://www.socchina.net/) | Chip platform use, system integration and demo, documentation, and defense. |
| 全国大学生机械创新设计大赛 | Novel and practical topic, mechanism design and methods, manufacturing and function, live demo and defense. |
| [全国大学生交通运输科技大赛（交科赛）](http://www.nactrans.net/) | Transportation problem, solution design, technical route, validation, and innovation value. |
| 全国大学生化工设计竞赛 | Process design and decarbonization, energy and mass integration, economics, and oral report with two defense rounds. |
| 世界职业院校技能大赛 | Explain project design, workflow, core skills, and results alongside practical operations, physical evidence, and measured data; prepare supporting slides according to the current track's requirements. |
| [全国大学生结构设计竞赛](http://www.structurecontest.com/) | Theoretical scheme and calculations, model build and loading performance, on-site statement, and teamwork. |
| [全国大学生节能减排社会实践与科技竞赛](https://jienengjianpai.cn/) | Energy and emission problem, technical or social solution, measured data, reduction benefit, and scalability. |
| [全国三维数字化创新设计大赛（3D 大赛）](https://3dds.3ddl.net/) | Digital modeling and innovation, engineering usefulness, business or social value, and pitch with judge Q&A. |
| [全国大学生广告艺术大赛（大广赛·策划案类）](https://www.sun-ada.net/) | Brand and audience insight, creative fit with the brief, executable planning, and live proposal delivery. |
| [睿抗机器人开发者大赛（RAICOM）](https://www.raicom.com.cn/) | Task completion, design creativity, and slide-based defense. |
| [中国研究生创新实践系列大赛](https://cpipc.acge.org.cn/) | Technical novelty, implementation and results, and application value; determine anonymity requirements and presentation and Q&A durations for the specific contest, edition, and stage. |
| [“正大杯”全国大学生市场调查与分析大赛](https://www.china-cssc.org/show-568-1912-1.html) | Research questions, survey design, data analysis, findings, and recommendations. |
| [全国大学生生命科学竞赛](https://www.culsc.cn/) | Scientific question, experimental design, data and statistics, conclusion reliability, and Q&A. |
| [中国大学生工程实践与创新能力大赛](http://www.gcxl.edu.cn/) | Task breakdown, design comparison, structure and control, measured results, and iteration. |
| [中国研究生公共管理案例大赛](https://cpipc.acge.org.cn/cw/hp/8) | Case representativeness, theoretical framework, problem diagnosis, feasible measures, and Q&A. |
| [中国 MPAcc 学生案例大赛](http://alds.mpaccesc.ruc.edu.cn/) | Financial analysis, problem diagnosis, implementation, data support, and defense. |
| [IMA 校园管理会计案例大赛](https://casecompetition.imachina.org.cn/) | Application of management accounting tools, data modeling, feasibility, and presentation and Q&A. |
| [CFA Institute Research Challenge](https://researchchallenge.cfainstitute.org/) | Valuation model, recommendation and target price, industry and moat, English delivery, and disclosures. |
| [全国高校教师教学创新大赛](https://nticct.cahe.edu.cn/) | Teaching pain points, innovation and course redesign, assessment reform, evidence (data and student feedback), and scalability. |
| [田家炳杯全国师范院校师范生教学技能竞赛](https://qgjxjn.zjnu.edu.cn/) | Objectives aligned to standards, learner analysis, lesson design, board work and slides, and classroom adaptability. |
| 全国中小学实验教学说课活动 | Experiment improvement, objective attainment, safety and standards, and lesson presentation. |
| **大创 (undergraduate innovation and entrepreneurship training projects)** | Proposal defenses, progress reports, and final presentations: project objectives, methods, execution, progress, outcomes, and next steps. |
| **Thesis defenses and research group updates** | Research question, related work, methods, experiments, contributions, and future work. |
| **School or provincial mathematical-modeling defenses and paper presentations** | Problem analysis, assumptions and models, solution methods, validation, sensitivity analysis, and model evaluation. |

</details>

<a id="quick-start"></a>

## Quick start

Download the Slidemuse PPT ZIP from [Releases](https://github.com/helloo1568/slidemuse/releases/latest) and ask your skill-enabled assistant to install it. First-time setup may fetch Python dependencies. The full checkout provides 60 additional fonts locally. The compact ZIP can fetch selected fonts as needed. Image generation uses the tool you choose.

Run `python slidemuse.py workflow --work ./deck --advance` for a new deck or `python slidemuse.py local --help` to list the integrated tools. Use `SLIDEMUSE_OFFLINE=1` for the local engine with preinstalled dependencies. Existing Page Spec, Scene, generate and rebuild commands still work.

Send this to **Codex / Claude Code / OpenCode / WorkBuddy / Trae / Qoder**:

```text
Install SlideMuse from https://github.com/helloo1568/slidemuse .
Run the repository's install.py --with-local to register the skill, install isolated dependencies, and verify the setup.
If multiple clients are detected, pass --client for the one I am using.
```

Then attach your material and ask (Codex also accepts `$slidemuse`):

**Example 1: General presentations**

```text
Use the slidemuse skill to turn this report into a 10-slide project update for my team.
Show a slide-by-slide content plan, then four 3×2 style overviews for me to choose from.
After I choose a style, create the image deck and reconstruct an editable PPTX.
```

**Example 2: Competition presentations**

```text
Use the slidemuse skill to create an 8-minute competition presentation from this proposal and competition brief.
Focus on the problem, technical solution, innovation, and validation results, with a speaking outline for each slide.
Show a slide-by-slide content plan, then show the same representative slides in four 3×2 style overviews so I can choose.
After I choose a style, create the image deck and reconstruct an editable PPTX.
```

<details>
<summary>Manual installation and requirements</summary>

Requires **Python 3.10+**, plus Git for the clone command below.

```sh
git clone https://github.com/helloo1568/slidemuse.git slidemuse
python slidemuse/install.py --with-local
```

If multiple clients are detected, specify the current one (e.g. `--client codex`, `workbuddy`, `trae`, `qoder`, or `trae-cn` / `qoder-cn`). See [client setup](docs/clients.en.md) and the [installation guide](docs/guide.en.md).

</details>

## From source to delivery

| Content & style | Image deck | Editable reconstruction (optional) |
| :--- | :--- | :--- |
| Draft each slide and compare four visual directions in 3×2 overviews | Generate, review, and assemble an image-based PPTX | Rebuild text, shapes, tables, and cutouts; verify every rendered slide against its source before delivery |
| Set the story and layout | Get complete images and a presentation | Get a PPTX you can keep editing |

## Documentation & acknowledgments

| Your next step | Resource |
| :--- | :--- |
| Setup, workflow & CLI | [Guide](docs/guide.en.md) · [Client setup](docs/clients.en.md) · [Image setup](docs/fyai-quickstart.en.md) · [CLI guide](docs/cli.en.md) · [Agent skill](SKILL.md) |
| Generation, styles & rebuild | [Pipeline](references/pipeline.md) · [Style library](references/style-library.md) · [Generation backend](references/generate-backend.md) · [Reconstruction backend](references/editable-backend.md) |
| Notes, charts & competitions | [Speaker notes](references/speaker-notes.md) · [Charts & data](references/chart-reliability.md) · [Scenario reference](https://github.com/helloo1568/slidemuse/blob/main/docs/competition-scenarios.en.md) |
| Community & history | [Discussions](https://github.com/helloo1568/slidemuse/discussions) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) |

- **Inspiration & references (design ideas only; no source code imported)**: Thanks to [PPT Master](https://github.com/hugohe3/ppt-master), [banana-slides](https://github.com/Anionex/banana-slides), [PPTAgent](https://github.com/icip-cas/PPTAgent), [baoyu-skills](https://github.com/JimLiu/baoyu-skills), [Presenton](https://github.com/presenton/presenton), [Paper2Slides](https://github.com/HKUDS/Paper2Slides), [Presentation AI](https://github.com/allweonedev/presentation-ai), [image2ppt](https://github.com/BrainChen/image2ppt), [px-image2pptx](https://github.com/JadeLiu-tech/px-image2pptx), and community tutorial authors; see [sources and design decisions](references/research.md).
- SlideMuse retains the MIT license and attribution notices for [codex-ppt-skill](https://github.com/ningzimu/codex-ppt-skill) and [image-to-editable-ppt-skill](https://github.com/ningzimu/image-to-editable-ppt-skill). Thanks to [python-pptx](https://github.com/scanny/python-pptx) and [RapidOCR](https://github.com/RapidAI/RapidOCR) / [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR).

<div align="center">

[MIT License](LICENSE) © 2026 风清云影（[helloo1568](https://github.com/helloo1568)）

</div>
