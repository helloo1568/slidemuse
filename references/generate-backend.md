# 完整图片生成后端

新稿默认使用此流程，适用于单助手及多助手。统一入口为 `slidemuse.py generate`，不用另外安装名为 `codex-ppt` 的全局命令。

上游为 `ningzimu/codex-ppt-skill`，完整安装用源码、文档、提示模板、12 套风格参考和测试随技能保留。[upstream.json](../vendor/codex-ppt/upstream.json)记录固定提交、原始文件哈希；[MIT 许可证](../vendor/codex-ppt/LICENSE)随包保留。上游 SKILL 是来源记录，当前任务仍以 SlideMuse 主入口、用户授权和宿主工具规则为准。SlideMuse 适配在 [upstream.json](../vendor/codex-ppt/upstream.json) 的 `patches` 中声明：风云AI默认使用 `gpt-image-2.6-sunburst`，其他兼容 API 不指定模型时仍使用 `gpt-image-2.6`，显式指定的模型优先。2.6 系列沿用 GPT Image 2 尺寸规则（最大边 3840px，支持 2K/4K）；xhigh/max 质量仍限 2.5 系列。原始上游哈希保留在 `files`，补丁哈希与理由记录在 `patches`，`capabilities --verify-source` 按补丁哈希校验。

## 安装和选择

```sh
python install.py --client codex
python slidemuse.py generate capabilities --verify-source
python slidemuse.py generate --help
```

普通安装包含任务调度、审阅与组装依赖。`core_ready` 表示核心依赖就绪，`dependencies_ready` 还检查可选的 OpenAI SDK。需要在技能环境直接调用兼容 API 时使用 `--with-generate`，或用技能解释器安装 `requirements-generate.txt`。`capabilities` 只检查可用性和来源，不读取凭证或测试外部服务。

通过 `fyai-setup` 或 `generate runtime bootstrap` 配置共享 API 环境后，`generate image` 自动使用同一 `CODEX_PPT_HOME/.venv` 解释器；没有共享环境时使用当前已安装生成依赖的解释器。配置诊断与实际调用不会各用一套依赖。

API 配置按服务成组选择：`CODEX_PPT_HOME/.env`（默认 `~/.codex-ppt-skill/.env`）保存了 Key 或服务地址时，诊断和生图优先使用这套配置，不从宿主的 `OPENAI_*` 环境变量补入另一套凭证或地址。未保存服务配置时，仍可只用 `OPENAI_API_KEY`、`OPENAI_BASE_URL` 和 `CODEX_PPT_IMAGE_MODEL` 环境变量；只有模型的配置文件不改变服务选择。保存的 Key 未指定地址表示官方 API，保存的地址缺 Key 则需要补齐后才能调用。`runtime config` 更换已有服务地址（包括 `--clear-base-url` 切回官方 API）时，必须同时传入对应的 `--api-key`；只更新同一服务的 Key 或模型可单独设置。图片命令的显式 `--model` 仍用于本次请求。

## 新稿默认入口

在独立工作目录中保留获批的 `page-spec.json`。先完成内容确认和风格选型。运行 `python slidemuse.py generate start "<work>/page-spec.json"`，输出 JSON 的 `engine` 决定后续命令。准备阶段不发送图片请求。

- `codex-ppt` 使用 `<work>/image-deck` 作为下文的任务目录。提示文件、任务状态和原图均在此目录。已有任务用 `generate status` 恢复，避免重复初始化。
- 默认 1 个执行者。单助手用 `--agent-id host` 登记自己正在执行的任务，结果和阻塞沿用同一 ID。宿主允许并行且有实际可用的子代理时，启动加 `--workers N` 并登记各自真实 ID。调度命令只登记和限制并发，实际调用由宿主负责。先验收一张代表页，再展开其余页。
- 默认内置工具，调用记录用 `built-in image tool`。已授权兼容 API 时启动加 `--backend api`，后端标签用 `scripts/image_gen.py`。逐页读取任务 JSON 的 prompt，按 input_images 顺序实际附图。缺少工具或附图能力时报告具体阻塞。
- `produce` 用于受保护证据、已有图和旧任务。需精确局部合成时加 `--local-composition`。按[图片制作](page-production.md)继续。
- 默认组装用 `generate assemble "<work>" image-deck.pptx`。输出 `image-deck/image-deck.pptx` 和 `image-deck.pages.json`，后者用于渲染对比和后续重建。保留原稿和整套审阅记录。下文 `prepare --spec` 仅用于已有独立生成规格。

## 能力覆盖

| 能力 | 命令 | 实际边界 |
|---|---|---|
| 逐页生图任务与提示 | `prepare` | 只写 `prompts/slide_NN.json`，确定性脚本，不调用生图模型 |
| 任务与运行状态汇总 | `status` | 读取 `slide_jobs.json`/`slide_run_state.json`；不判断图片好坏 |
| 分派登记与并发额度 | `dispatch` | 需要真实 worker 与提示文件；聊天记录不构成分派 |
| 结果登记与来源校验 | `result` | 复制选中图片到最终路径，记录后端来源与哈希；拒绝本地绘制类后端 |
| 阻塞登记 | `blocker` | 已完成页面拒绝改标阻塞 |
| 单页恢复 | `retry` | 仅重新排队已阻塞页，保留原分派、失败原因和请求快照；其他页及并发限额不变 |
| 图片版 PPTX 组装 | `assemble` | 按 `slide_NN` 页序充满整页，仅导出合同明确声明的讲稿；不替代真实渲染验收 |
| 纯色背景去底 | `chroma` | 本地像素处理，需核对 alpha 边缘 |
| 共享运行环境与 API 配置 | `runtime bootstrap/config/doctor` | 需要联网安装依赖并写用户级 `.env`；只在用户选定 API 后端时使用 |

## 逐页任务、分派与登记

按[风格预览](style-options.md)从选中六宫格实测裁出一张代表缩略页，登记为参考。`prepare --page-spec` 与 `produce` 共用此基准，保留源图、派生图及哈希。每次独立调用只提供当前页和锁定视觉规范。有单页参考时实际附图。明确锁定的独立页面直接沿用。先核对一张正式代表页。实际开始执行或分派后才记录 worker，同类失败连续两次时切换已授权且可用的方式，或登记阻塞。

用户已明确授权并配置兼容 API 后，可通过现有图像客户端发送独立单张请求（不隐式切换服务；`--offline` 禁止）：

```sh
python slidemuse.py generate image generate --prompt-file "<prompts/slide_NN.json 的实际路径>" --n 1 --no-augment --size 2560x1440 --out "<raw-page.png>"
python slidemuse.py generate image edit --prompt-file "<prompts/slide_NN.json 的实际路径>" --image "<input_images 中的实际路径>" --n 1 --no-augment --size 2560x1440 --out "<raw-page.png>"
```

有视觉参考时使用 `edit` 并实际附图，纯文本任务用 `generate`。`input_images` 和 `style_reference` 指向要上传的图片。按后端能力设定尺寸和模型。服务无法接收参考图时，使用已授权且支持附图的方式，或报告限制。生成后逐页看图并登记结果。

风格绑定任务的 `review` 还要求 `style_consistency`，对照正确参考的配色、字体层级、材质、图形语言和版式节奏，并绑定参考身份。缺失、失败、错误参考或参考字节变化都不能通过审阅/组装。工具检查记录与文件的关联，不自动证明审美一致。

- 主流程和完整后端均用授权的图像模型生成正式页的完整构图。程序处理用于局部精确图表、文字修正和证据合成。保留实际调用证据和原件，失败时登记阻塞。

```sh
python slidemuse.py generate prepare --spec "<work>/deck_spec.json" --out-dir "<work>"
python slidemuse.py generate status "<work>" --json
python slidemuse.py generate dispatch "<work>" --slide 3 --agent-id <真实worker-id> --prompt-file "<绝对提示路径>"
python slidemuse.py generate result "<work>" --slide 3 --agent-id <真实worker-id> --backend-used "built-in image tool" --selected-source "<生成图路径>" --generation-record "<实际调用记录.json>" --qa-note "<看图结论>"
python slidemuse.py generate blocker "<work>" --slide 3 --agent-id <真实worker-id> --reason "<缺失条件与证据>"
python slidemuse.py generate assemble "<base_dir>" "<deck>.pptx"
```

临时故障解决后，用 `generate retry "<work>" --slide 3 --reason "<实际恢复原因>"` 将该阻塞页重新排队，再按正常流程分派和登记结果。它不发起生图、不批准图片，也不重置其他页；正在执行或已完成的页不能用此命令重试。先前分派和 blocker 保留在该页的 `attempt_history`，实际提示文件快照保存在 `.generation-history/attempts/`。其他 worker 仍在执行时可重新排队，但后续 dispatch 继续遵守并发限额。

- 每张成品图必须由**已确认的生图后端**产出。默认入口在任务中锁定 `expected_backend`，把代表页实际使用的方法记录在工作日志中并交给后续执行者。独立规格可通过 `sample_generation_method` 额外约束模型；`result` 会拒绝把 Pillow、SVG、HTML/CSS、python-pptx 或手工拼图登记为成品图。
- 只有实际执行任务的宿主或子代理才能 `dispatch`；`status` 的 `dispatchable_slides` 与 `dispatch_slots_available` 决定还能分派几页，慢不代表失联。
- 每页围绕批准内容写提示。标题、要点及结论直接呈现在页面上，普通内容页默认有 3–5 条支撑，例外见 [密度规则](content-density.md)。
- 需要严格输入素材时，在 `required_images` 标记角色与保真要求，并在 S1 内容门禁处让用户核对素材图→页映射。
- 按 `slide_jobs.json` 记录检查每页状态，全部验收后组装。

新任务的 `result --generation-record` 使用与 [produce](page-production.md) 相同的七字段记录：`version`、`slide_id`、`request_sha256`、`source_sha256`、`backend`、`model`、`result_ref`。此处 `slide_id` 使用后端任务 ID（如 `slide_03`），请求哈希为实际 `prompts/slide_03.json` 的文件 SHA-256，后端名称与 `--backend-used` 一致。记录保存实际调用信息；`model` 未暴露时为 `null`。`review` 和 `assemble` 会重新核验记录及图片，不能靠手改完成状态跳过。`sample_approved` 仅用于明确带 `image_origin` 来源和图片哈希的既有导入样张，新生成样张同样登记真实调用。

样张方法明确指定 `model` 时，登记、审阅及组装均核对实际调用记录中的模型；不匹配或实际模型未暴露时拒绝。模型名只正规化已知的 `openai/gpt-image-*` 提供商前缀及 `/edit`、`/text-to-image` 后缀，不猜测不同版本等价。七字段记录不能证明生成模式、quality 或上下文处理细节；这些字段列入 `unverified_sample_method_fields`，不会仅凭后端名称相同就把整个 `sample_generation_method_matched` 设为 true，仍须按真实调用检查。

`dispatch` 在状态锁内执行 `max_concurrent_slides` 限额，重复登记同一活动任务不额外占位。API 生成在发出请求前检查预期输出文件是否冲突；返回空结果、数量不符、不可解码图片或与显式 `WIDTHxHEIGHT` 请求不一致的实际像素会失败，并保留原输出及其预览。`--size auto` 接受服务端选择的尺寸；需要放大或其他尺寸时应重新生成或明确调整已批准规格，不能把缩略图当作请求分辨率的成功结果。

`--prompt-file` 可以指定任务目录内的自定义 worker 交接文件；分派分别记录实际交接文件和批准任务 JSON 的哈希，结果登记、审阅和组装均校验它们未变。调用记录的 `request_sha256` 始终对应批准的任务 JSON，不误用交接说明文件的哈希。

`prepare --spec` 的输入是上游格式的 `deck_spec.json`（字段示例可用 `prepare --write-template <path>` 生成）。它由已确认的大纲填写，不替代 `deck-spec.md`：页面类型与 3–5 条要点仍以内容门禁批准的版本为准。

原生 `--spec` 中的 `approved_style_reference.path` 必须指向已确认的本地独立单页图。prepare 会读取实际字节并记录参考图哈希，建立与 `--page-spec` 相同的 `style_reference` 绑定；显式填写的 `sha256` 必须匹配实际文件。参考图被替换或丢失后，分派、结果登记、审阅和组装均拒绝沿用旧记录。远程风格图先按已授权流程保存到本地，再填写路径；prepare 本身不联网下载，也不把未经绑定的 URL 当作已锁定风格。

`prepare` 先完整验证和构造所有页的 prompt、jobs、内容合同及显式讲稿，再在同一任务锁中提交。输入错误不会改动旧文件；提交中断时，下一次 `status`、`prepare`、登记、审阅或组装先恢复上一组完整文件。`--force` 只允许刷新没有活动 worker 的任务；仍有 `dispatched` 页时，先登记其结果或明确记录 blocker，避免覆盖正在执行的输入。请求字节未变且图片与调用记录仍有效的已完成页保持原状态；未变的 blocked 页也保留阻塞，需用 retry 明确恢复。变更或删除页面前，旧任务、提示、调用记录、图片及已有审阅归档到 `.generation-history/preparations/`，删除页的图片随后从当前页面集合移出。内容合同改变时旧审阅保存在该归档中，完成新结果后重新运行 review --init；无关的并发设置变更不会使当前审阅失效。普通素材引用中的 URI 原样保留，相对本地路径按规格文件目录解析；风格基线执行上述本地字节绑定要求。

所有新任务默认空备注；讲稿仅从输入中显式声明的 `speaker_notes` 导出，不自动吸收工作目录遗留的 `speech.md`。Page Spec 的 `canvas` 同时传入任务、提示词与组装，4:3 等画幅不会被提示词固定为 16:9。显式画布要求正整数像素；审阅和组装拒绝任一边小于该画布的原图，既有导入样张也执行相同要求。组装时用 `--aspect-ratio 4:3` 等实际画幅参数，比例不符时拒绝拉伸。

随包保留的 AtlasCloud `generate-batch` 客户端在取得 prediction ID 后，轮询或下载重试会继续读取同一任务，并保留批内已完成图片；不因查询超时重新提交整组生成。尚未取得 ID 的提交错误与后续查询错误分开处理。公开 `generate image` 入口仍只支持单次 `generate` / `edit`。

## 离线执行

```sh
python slidemuse.py generate --offline prepare --spec "<work>/deck_spec.json" --out-dir "<work>"
python slidemuse.py generate --offline status "<work>" --json
```

`--offline` 写在 `generate` 后，隔离配置与凭证发现，并把 `CODEX_PPT_HOME` 指向临时目录；本地任务、状态、登记、组装和去底仍可用。`runtime` 需要建虚拟环境、写用户级 `.env` 或探测 API，`--offline` 下直接拒绝。Windows 子进程统一用 UTF-8。

## 风格库与上游参考

`prepare` 生成的提示与 `references/` 中的 12 套内置风格可直接作为视觉系统输入；用户自定义风格存放在 `${CODEX_PPT_HOME:-~/.codex-ppt-skill}/references/`，与 [style-library.md](style-library.md) 描述一致。字段与工作流细节读取上游文件：

- 大纲、风格与样张：[outline-style-and-sample.md](../vendor/codex-ppt/skills/codex-ppt/docs/outline-style-and-sample.md)
- 门禁与进度：[workflow-gates-and-progress.md](../vendor/codex-ppt/skills/codex-ppt/docs/workflow-gates-and-progress.md)
- 逐页分派：[slide-generation-and-subagents.md](../vendor/codex-ppt/skills/codex-ppt/docs/slide-generation-and-subagents.md)
- 素材与组装：[user-supplied-assets.md](../vendor/codex-ppt/skills/codex-ppt/docs/user-supplied-assets.md)、[project-assembly-and-reporting.md](../vendor/codex-ppt/skills/codex-ppt/docs/project-assembly-and-reporting.md)

这些参考中的裸命令（`scripts/prepare_slide_prompts.py`、`scripts/assemble_ppt.py` 等）均替换为 `python <skill-dir>/slidemuse.py generate <子命令>`。上游允许本地绘制或叠加文字的做法不适用：成品图必须来自已确认生图后端，准确文字兜底仍用 `overlay_text.py` 并按 Step 2 验收。

## 验证与交付

组装出的图片版 PPTX 仍需真实渲染核对：

```sh
python slidemuse.py render "<实际最终PPTX路径>" "<work>/office-review"
```

核对页数、页序、画幅、文字与裁切，再交付 PPTX、已确认大纲、`slide_jobs.json`、逐页任务与提示、`speech.md`（如有）和渲染预览。结构通过不等于视觉通过；无渲染器时只写“仅完成结构验证”。完整接入不表示每张生成的图片都无需复查。

## 2.21.0 内容与交付适配

`prepare` 在写任务前执行当前内容检查：普通内容页默认 3–5 条，例外带理由；内容页同时保留结论、解释和来源记录。`prepare --write-template <path>` 生成当前完整示例；不覆盖已有模板。也可直接使用 `prepare --page-spec <approved.json> --out-dir <deck>`，可见内容与稳定 ID 完整进入提示和 `slidemuse-content.json`。这是一份内容的适配投影，不把两种任务文件混为同一格式。

新任务在 `result` 登记后先运行 `generate review <deck> --init`，实际看图填写 `content-review.json` 并运行同一命令核对。组装检查当前合同、提示、观察和图片哈希、页面集合/顺序、完成状态、画幅及已声明的画布分辨率。普通图片直接保留原图字节，不自动压缩；带 EXIF 旋转或镜像的图片用无损 PNG 正规化后嵌入，原始图片及其来源哈希保持不变，最终包另核对派生媒体哈希。失败不会替换已有 PPTX。旧任务无内容合同会报告 `legacy_not_checked`，不意味着已通过新内容验收。详细命令及例外见[内容密度与画面验收](content-density.md)。
