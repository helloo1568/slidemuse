# 统一命令与环境诊断

**5.0 合并版**　安装完整本地引擎用 `python install.py --with-local`。新稿、原样还原、改稿与断网用法见[本地引擎](本地引擎.md)。下文保留原有项目的操作方法。

[首页](../README.md) · [English](cli.en.md)

`slidemuse.py` 是现有本地工具的统一入口，支持 Python 3.10+。在仓库或安装的 Skill 根目录运行；也可以从其他目录传入入口的完整路径。任务路径保持相对于当前工作目录。

```sh
python slidemuse.py --help
python slidemuse.py --list-commands
python slidemuse.py --version
python slidemuse.py doctor
```

入口优先使用自身目录下的 `.venv/Scripts/python.exe`（Windows）或 `.venv/bin/python`（其他平台），否则使用当前解释器。路径从当前安装位置计算，搬移目录后不依赖旧 `.skill-python` 路径；虚拟环境本身仍需与操作系统及基础 Python 兼容。无需激活环境或安装 uv、pipx、新 Python 库。

`--help` 显示常用任务，`--list-commands` 列出全部命令与别名。输入 `命令 --help` 查看参数。旧项目用 `doctor` 和 `generate`，本地引擎用 `local doctor` 和 `local generate`。

## 常用命令

| 命令 | 原有工具 | 用途 |
|---|---|---|
| `generate fyai-setup --prompt-key` | `scripts/generate_backend.py` | 在交互式终端隐藏输入密钥，配置并验证[风云AI 生图](fyai-quickstart.md) |
| `init task --mode editable` | `scripts/init_deck.py` | 从已准备的规格生成任务，拒绝覆盖配置 |
| `check task/job.json task-output` | `scripts/run_deck.py --check` | 只读预检 |
| `run task/job.json task-output` | `scripts/run_deck.py` | 编译、渲染、评分或接续任务 |
| `render deck.pptx previews` | `scripts/render_deck.py` | 生成真实渲染预览 |
| `style-overview --compare 01.png 02.png 03.png 04.png comparison.png --html` | `scripts/build_style_overview.py` | 按编号合成四张已标注的六宫格总览，附离线 HTML 预览 |
| `workbuddy setup project` / `workbuddy review project` / `workbuddy publish project` | `scripts/workbuddy_delivery.py` | 配置项目检查、生成审阅画面并发布已验收的 PPTX |
| `validate page-spec.json --strict` | `scripts/validate_page_spec.py` | 验证规格 |
| `style-reference page-spec.json --box x y w h --output styles/reference.png` | `scripts/style_reference.py` | 从所选图登记风格参考与来源绑定 |
| `generate start page-spec.json` | `scripts/generate_backend.py` | 默认准备 Codex PPT 任务。单助手可直接运行，多助手按实际数量加 `--workers N`，已授权 API 加 `--backend api` |
| `produce prepare page-spec.json` | `scripts/page_production.py` | [图片制作与恢复](../references/page-production.md)：宿主原图归档、精确证据合成、逐页审阅和坐标修改 |
| `audit deck.pptx --scene scene.json` | `scripts/audit_editability.py` | 检查原生对象 |
| `review task/job.json task-output` | `scripts/review_panel.py` | 生成审阅面板或导入记录 |
| `rebuild <命令>` | `scripts/editable_backend.py` | [完整图片重建后端](../references/editable-backend.md)支持表格、图表、素材、公式和任务恢复。用 `install.py --with-editable` 安装 |
| `rebuild local-hints <run> [--page 3] [--detail]` | `scripts/local_ocr.py` | 用 `install.py --with-local-ocr` 安装完整后端和本地识别。新建任务可用 `rebuild prepare <input> --local-ocr` |
| `rebuild layers <spec.json> <新目录>` | `scripts/rebuild_layers.py` | 按标注框分离[干净背景与可移动对象](../references/reconstruction.md)。适用于对齐底图或已确认的平滑背景，需 NumPy |
| `rebuild align <scene.json> <新目录> [--page-spec <文件>] [--font <字体>]` | `scripts/rebuild_align.py` | [按需校正文字位置和排版](../references/reconstruction.md#文字位置自动校正)，支持[多行混排、字距、描边、渐变、弧形、波浪变形、浮雕及手绘下划线](../references/reconstruction.md#局部混排与标题效果)，输出经对比的 Scene、PPTX 和差异报告 |
| `rebuild layers --auto <单页图片或图片目录> <新目录>` | `scripts/auto_layers.py` | 用 `--with-local-ocr` 安装。可选 `--portrait-models <目录>` 启用[按需人像分割与背景补全](../references/reconstruction.md#可选人像分割)。离线提取文字、单色图形与独立多色配图候选，输出估算背景、补全遮罩与待核对区域 |
| `generate <命令>` | `scripts/generate_backend.py` | [完整图片生成后端](../references/generate-backend.md)：逐页任务与提示、分派/结果/阻塞登记、状态汇总、图片版组装和去底；扩展依赖使用 `install.py --with-generate` |

为表内命令添加 `python slidemuse.py` 前缀。各命令的参数原样交给对应脚本，`<命令> --help` 展示其原有帮助。其他高级工具仍可直接运行 `scripts/*.py`；安装版直接调用脚本时，使用 `.skill-python` 所记录的解释器或当前安装目录下的 `.venv` Python。

渲染使用 `--overwrite` 时，输出文件必须与演示文稿、Page Spec 和参考图分开。渲染和对照图生成成功后才替换上一次结果。可编辑任务的 Scene 和 Page Spec 必须使用相同画幅。WorkBuddy 发布前会复核当前渲染设置和逐页审阅记录。

图片版与可编辑版的逐页视觉复核都需要为通过或失败填写说明。默认复核文件格式错误时，流水线保存原文件到审阅历史并生成待审模板。指定外部复核文件时，流水线保留原文件并报告错误。评分卡输出必须使用与输入和渲染证据不同的路径。可编辑性审查也会核对实际图型和条形方向。

流水线原有退出码保持不变：0 表示本次命令成功（也可能只是保存了请求阶段），1 表示检查失败或输入阻塞，3 表示等待审阅。参数错误通常返回 2。`check` 只读，不会创建工作目录或批准素材；`run` 的 `--stop-after`、`--status` 等选项仍由原脚本解释。内容确认、风格选择和逐页视觉检查仍按 Skill 契约执行。

`style-overview --compare` 接收四张已用 `--option` 和 `--name` 标注的 PNG。WorkBuddy 用 `--html` 生成可打开的预览页。`render deck.pptx previews --page-spec page-spec.json --slides 3 5 11` 只渲染指定的原始页码，并与对应原图并排。整套交付时省略 `--slides`。

## 排查环境

```sh
python slidemuse.py doctor --json
python slidemuse.py doctor --require-renderer --backend powerpoint
```

诊断不安装软件、不联网、不启动 PowerPoint、不写入任务文件。它检查 Python 是否达到 3.10，以及依赖是否安装、满足最低版本、能够导入。导入探测每包最多 15 秒，缺少或损坏的依赖返回失败和修复命令。后端检查包括 PowerPoint 的 Windows 注册与 PowerShell，或 LibreOffice 和 Poppler 的 PATH；发现程序不等于真实渲染成功。

目前支持仓库的 `包名>=数字版本` 依赖格式；不确定的预发布版本或未来新增的未支持约束明确返回失败。默认缺少渲染器返回 `warning` 和退出码 0，便于仅做规格检查或编译；指定 `--require-renderer` 后缺少所选后端返回 `fail` 和退出码 1。参数错误返回 2。JSON 包含 `schema_version`、`skill_version`、`status`、`python`、`skill_root` 和逐项 `checks`。

如果隔离环境的 Python 本身无法启动，可使用已知可运行的 Python 执行 `python scripts/doctor.py --json`，诊断该解释器；隔离环境需通过重新运行仓库安装器修复。提交问题前检查日志中的本地路径并脱敏。

诊断不探测宿主 Agent 的读材料、视觉理解或生图能力。

### 2.21.0 content and delivery checks

`validate <page-spec> --content --strict` checks current role-aware content. `generate prepare --page-spec <page-spec> --out-dir <deck>` carries the same approved content to generation; `generate review <deck> --init` creates pending observations, and `generate review <deck>` verifies the completed record before guarded assembly. `rebuild --offline prepare --page-spec <page-spec> --job-dir <run>` carries approved text/data into rebuilding prompts. See [content-density.md](../references/content-density.md).

### 独立生图与结果登记（2.28.0）

`produce request <page-spec> --slide <id> --route host` 创建独立单页包，选型任务始终附同一已登记视觉参考；旧无视觉引用任务保留已批准单页兼容路径。实际调用成功后用 `produce compose <page-spec> --slide <id> --source <原图> --generation-record <真实调用记录.json>` 登记，记录绑定本次请求和原图哈希。完整后端 `generate result` 同样要求 `--generation-record`。用户提供的既有图片在 Page Spec 声明 `image_origin`，不伪造生图调用。字段及恢复方式见[图片制作](../references/page-production.md)。

调用失败用 `produce failure <page-spec> --slide <id> --route host --failure-kind multi-page --evidence <真实结果定位>` 登记。同一方式连续两次同类失败会阻止继续分派，应切换实际可用方式或报告阻塞。`generate image generate/edit` 使用用户已授权且配置的 API，`--offline` 拒绝联网；配置过共享 API 环境时，实际调用使用同一解释器。

`install.py --json` 的标准输出只有最终 JSON；依赖安装和验证日志输出到标准错误，可直接交给 JSON 解析器。

### 局部修正与任务恢复（2.29.0）

在已记录的原件或成品上完成获授权的局部修正后，使用 `produce refine <page-spec> --slide <id> --base-image <已保留的原件或成品> --source <独立修正图> --operation <处理说明>` 登记派生成品，再重新执行 `review-init` 和 `accept`。原始调用证据保持绑定原图；修正结果另存处理记录，不把本地修改伪报成新生图。直接替换成品会阻止制作写入，包括其他页面的命令；先把修改图移到独立路径，再用 `prepare` 恢复已提交成品、`refine` 登记实际修改。详见[图片制作](../references/page-production.md)。

删除页面后再次恢复同一页 ID 时，制作状态从保留的归档恢复或沿用历史。重建 `prepare --job-dir` 要求新建或空目录；已有任务使用其状态、结果登记和恢复命令继续处理。生图 `prepare --force` 的输入错误不会部分覆盖旧提示、任务或内容合同。

LibreOffice 后端需要 `soffice`、`pdftoppm` 和 `pdfinfo`。整套与指定页渲染保留隐藏页，PDF 总页数不符时停止。最终重建验证会检查实际 PPTX 的正文、图片与备注关联；仍需查看真实渲染结果。

`render --overwrite` 会在调用渲染器前，核对所有输出和旧预览清理路径是否与输入 PPTX、Page Spec 或参考图重叠；重叠时须使用独立预览目录。渲染、对照图和报告先在临时目录完整生成，再发布结果。渲染、输入校验或发布失败时保留已有预览；预览目录中的其他文件继续保留。

### 保持所选风格（2.30.0）

从选中的六宫格实测裁出一张缩略页，用 `style-reference <page-spec> --box <x> <y> <width> <height> --output <参考PNG>` 登记，同一参考随正式页请求实际附上。已有独立卡片可用 `--style-sample`，明确锁定的独立页面可用 `--single-page`。相对输出路径按 Page Spec 目录解析。详见[风格选型](../references/style-options.md)。

`produce request` 的 `request_reference` 和 `generate prepare --page-spec` 的逐页图片输入均绑定同一选型。调用图像模型时必须真正附图；带图片要求的结构化请求不能用纯文本 `generate image generate`，支持参考图的 API 使用 `generate image edit --image <实际参考>`。正式页审阅包含 `style_consistency`，必须实际对照正确参考，修改、缺失或错用参考会阻止新审阅及交付。

### 恢复阻塞的单页生图任务

临时故障解决后，运行 `generate retry <任务目录> --slide <页码> --reason <实际恢复原因>`，仅将该阻塞页重新排队，随后重新 dispatch。原分派、失败原因和请求快照保留，其他已完成页及活动 worker 不变，并发限额仍然生效。

`generate prepare --force` 保留请求及结果校验仍有效的未变页面，替换的旧任务、原图和审阅先归档；内容改变后重新审阅，仅修改并发设置不使未变图片的审阅失效。原生 `--spec` 的 `approved_style_reference.path` 必须是已确认的本地独立单页图，prepare 绑定实际哈希，后续门禁拒绝已替换的参考图。远程风格图先保存为本地文件，prepare 不负责下载。详见[完整图片生成后端](../references/generate-backend.md)。
