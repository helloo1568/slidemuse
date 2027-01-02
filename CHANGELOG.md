# Changelog

本项目的所有显著变更都记录在此文件中。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本遵循语义化版本。

## [Unreleased]

## [5.0.2] - 2027-01-02

### 恢复风云 AI 首次使用引导

- 本地引擎和技能入口现在显示相同的首次提示，包含风云 AI（FYAI）的生图参考价、计费说明和接入指南。
- 首次需要生图且尚未选择工具时，第一项为配置风云 AI，第二项为继续使用当前生图工具。已保存的选择保持不变。
- 仅还原已有图片或 PDF 时无需选择生图工具。选择工具不会自动授权付费生图。

## [5.0.1] - 2027-01-01

### 精简操作指引与命令帮助

- 默认帮助集中展示常用操作。运行 `python slidemuse.py --list-commands` 可查看全部 60 个命令和别名。已有命令、项目格式和安装方式保持不变。
- 缩短技能入口，按需查阅旧项目的详细步骤。17 个本地主题共用重复段落，命令返回的完整指引保持不变。
- 修复 Windows 上旧版渲染入口读取 GB18030 报错时中文路径显示乱码的问题。
- 两套制作流程共用绘图、对象检查、字体处理和渲染等代码。用合并表格示例核对，两条流程各自导出的 PPTX 内部文件与上版逐字节一致。
- 源码归档省去 10 个旧展示文件，未压缩内容减少约 33 MB。仓库保留原文件和历史链接。

## [5.0.0] - 2027-01-01

### SlideMuse 全面开源

- 合并公开版 2.33.0 之后的改动和 4.23.0 制作引擎。下载本页的 Slidemuse PPT 安装 ZIP，发给支持安装技能的助手并说“安装”即可。
- 选版、阅读空间判断、取景、相邻页去重、四套预览和 17 份操作指引都随源码提供。使用这些功能无需访问原服务、激活或签发。
- 安装可复用本机组件或从 Python 软件源准备依赖。仓库提供完整扩展字库，安装包内置四款中文字体。生图服务仍由用户选择。
- 统一入口支持新稿、原图还原、讲稿与校字迁移、批量改稿、实渲染与试改。保留已有的 Page Spec、Scene、generate 和 rebuild 命令。
- 三维柱形图会在试改报告里单列。保留它的图表与工作簿，同时验证同页其他对象。
- 修复英文 Windows 上帮助命令遇到中文入口退出、渲染报错中的中文路径显示为乱码的问题。

### 同步原公开主线已有更新

### Added

- `rebuild align` 新增按需识别手绘下划线、波浪等原生文字变形及前后斜面浮雕。
- `rebuild align` 可按需逐行校准混排，并试排原生上下弧形和立体字。普通页沿用原有渲染流程。
- 可编辑文本支持片段样式、字距、描边和双色渐变。`rebuild align` 仅对差异明显的单行文本试排，复核后保留有效修改。
- `rebuild align` 按需试排字号、字重、字体和行距，复用原渲染后端核对局部改动，普通页无需额外试排。
- `rebuild align` 可对照原图校正 Scene 文本框位置，仅重渲染尝试修改的页，未改善则撤回并标明剩余差异。
- `rebuild layers --auto` 支持图片目录。按需复用同批页面的文字识别和 LaMa 推理会话，按可用 CPU 数调整补全线程，上限 8。
- 人像分割成功后可自动补全底图。简单背景直接拟合，复杂照片按需调用可选的本地 LaMa，保留修补范围供核对。
- 自动分层可选用本地 YuNet 和 MODNet 提取独立人像及透明度遮罩。默认关闭，启用后先筛选图片纹理和人脸。
- 自动分层可估算多色配图的半透明边缘，减少换底后的白边。图文重叠的配图会标记复核，避免误拆成多个色块。
- 单张图片可用 `rebuild layers --auto` 在本地识别文字、单色图形和边界清楚的独立多色配图，按周围可见颜色、网格或同心纹理估算遮挡区域，输出补全遮罩供复核。
- `rebuild layers` 支持按标注区域从对齐底图或平滑背景分离独立图形，输出背景、透明图片和 Scene 定位信息。
- 可选安装 `--with-local-ocr`，用 `rebuild local-hints` 按页识别文字、测量字形和提示表格行列。已有原图和内容稿继续作为核对依据。
- 逐页对照图标出局部差异。原生图表可单独保留类别名、调整标签间距和加粗数值。
- 完整可编辑后端支持按原图指标重建带工作簿的原生图表。图表可绑定同页表格的准确数据列，并核对类别、数值、单位和嵌入的工作簿。
- `rebuild run review` 逐页对照原图与真实 Office 渲染，报告较大的位置偏差。新任务须先通过当前候选的逐页核对才能发布。
- `generate fyai-setup --prompt-key` 支持在本地终端隐藏输入密钥，保留原有命令行参数。

### Changed

- 中英文首页为偏好减少动态效果的读者提供静态预览。首次提示和首次生图选择分开判断，先还原再生图时仍会询问。
- 图片导出只缩小超过宽度上限的图片，未要求重新编码时保留符合尺寸且无需旋转的 JPEG 原始字节。

### Fixed

- 修复内嵌工作簿使用 Excel 内置整数格式时，原生图表被误判为数据不匹配的问题。
- 修复超宽图片缩小后高度可能为零、Windows 中文路径下还原校验结果无法解析的问题。
- 复用审阅结果时核对用户指定的渲染工具，并为格式异常的逐页记录给出具体错误。

## [2.33.0] - 2026-12-04

### Added

- `audit_page_content.py` 报告新增 `scope` 字段，区分整套核对与 `--slide` 子集核对；子集结果不再与整套 `pass` 混淆。
- `json_io.read_json` 新增 `expect_object` 参数，读入时校验 JSON 根为对象，避免非对象内容在后续属性访问时抛出未捕获异常。
- 新增 `.gitattributes`，把 pptx、png、jpg、jpeg、webp、pdf 标记为二进制，避免文本差异与行尾转换。

### Changed

- 图片版含 bar/column 图表时不再依赖 `content_policy: "1.1"` 才做图表几何核对；缺少 `content_policy` 的旧规格同样生成几何观测模板，未补齐实测时评分卡为 `incomplete` 而不是静默 `pass`。此前通过但未核对图表比例的交付需要补齐实测记录。
- 运行时依赖增加版本上限并统一重复声明：Pillow、python-pptx、jsonschema、PyYAML、numpy、requests、filelock、openai、PyMuPDF 均限定到已验证的下一个主版本，避免未来破坏性主版本静默失效。
- `doctor.py` 依赖解析支持 `>=x,<y` 写法；上限由 pip 在安装时约束，`doctor` 仍只判定当前环境是否满足下限。
- CI 增加并发组，同一分支的重复推送会取消在途作业；发布流程的校验作业同样限流，发布作业保持不可取消。
- `showcase/competition-portfolio` 三份图片版 PPTX 重新压缩，合计 41.70 MB 降至 12.76 MB；页数、画幅、文件名与下载链接不变。

### Fixed

- `overlay_text.py` 的 `background` 与 `output` 路径现在必须留在规格文件目录内，拒绝绝对路径与 `../` 逃逸。此前规格文件可让脚本在任意位置写出图片并创建中间目录。
- `audit_chart_geometry.py` 读入非对象观测文件（如 `[]`、字符串、数字）时给出受控错误，不再抛出未捕获的 `AttributeError`；`generation_delivery.py` 的审阅记录同样校验根类型、`slides` 元素和 `checks` 类型。
- `audit_chart_geometry.py --output` 不再覆盖 Page Spec 或观测证据文件，输入输出重合时直接拒绝。
- `run_deck.py` 在输入检查阶段失败时改写 `summary.json` 与 `summary.md` 为当前失败状态，上一次的通过摘要不再被当作当前结果；仅改写本任务已拥有的工作区，且不删除任何文件，外来工作区与保留路径上的用户证据保持原样。
- `run_deck.py`、`evaluate_delivery.py`、`audit_editability.py`、`audit_speaker_notes.py`、`generate_backend.py` 捕获损坏 PPTX 的 `BadZipFile` 与 `AttributeError`，以受控退出码结束而不是裸 traceback。
- `generation_delivery.py` 的页级 `notes` 改为严格字符串校验；`0.5`、`true` 或列表不再能满足「必须填写核对说明」。
- `audit_page_content.py` 的 `missing_numbers` 诊断不再把页面别处出现的同值数字当作已满足，缺失金额与百分比能正确定位为 `missing_numeric`。
- `audit_chart_geometry.py`、`audit_speaker_notes.py`、`run_deck.py` 的报告写入改为临时文件加原子替换，避免并发读者看到半截内容。

## [2.32.1] - 2026-12-03

### Added

- 新材料默认在封面后排一页议程页（`agenda`）：章节标题与页序取自正文实际结构，计入用户页数预算，总页数少于 5 页或用户明确不要时省略；技能入口、内容大纲、Prompt 1A、规格模板、Page Spec 说明、使用指南与中英文首页同步。
- `generate retry` 可单独重新排队阻塞页并保留失败历史；`rebuild preserve-asset` 登记用户原始素材及哈希，支持原样保留到可编辑页面。

### Fixed

- 恢复首次使用完整展示风云 AI 赞助引导、首次需要生图时等待用户选择的规则。提示展示和后端选择分别记录，先做还原或中途退出不会跳过后续生图选择。
- API 检查与后续生图按完整服务配置选择 Key、地址和模型，避免宿主环境覆盖显式选择或把其他服务的 Key 发往新地址；没有保存服务时仍支持环境变量配置。
- 原生 `generate prepare --spec` 的已批准风格图绑定实测文件哈希；替换风格图会阻止旧请求、审阅和交付继续使用。
- 制作写入先检查全部页面，其他页的 request/compose 不再覆盖未登记修改；恢复只重建缺失文件或已有归档的旧版本，未知修改原样保留。
- 整套和指定页渲染共用输出尺寸与 PNG 完整性检查。相同目录的渲染串行执行，输入变化或发布失败时保留此前的预览文件。
- 可编辑 API 按整组配置使用密钥、地址和模型。生图诊断只跟随同源重定向，并隐藏服务端错误正文。
- Windows 升级保留指向现有安装的目录链接。Page Spec 生图沿用已批准上屏文案的语言。
- 可编辑重建接受有独立原始素材登记和匹配哈希的用户原图，不再要求真实原图改成生图；未登记裁切和伪来源仍被拒绝。
- 单页可编辑 PPTX 先完成临时 ZIP 和 XML 检查再替换，素材缺失或构建失败不会截断已有文件。
- 最终可编辑 PPTX 的原生正文、表格和图表独立核对已批准 Page Spec；不能仅与工作者自行修改的 Manifest 自洽。栅格内容仍需实际视觉核对。
- `generate prepare --force` 保留未变且有效的完成记录，替换或删除页面前归档旧任务、原图和审阅；阻塞页重试不清空其他页。

## [2.32.0] - 2026-11-29

### Changed

- 恢复四套六宫格风格预览。每套使用同一组代表页，可单独放大，也可查看四套对比图。
- 将技能入口、提示词及配套指南中的重复禁令改写为具体操作。

### Fixed

- 渲染前检查输出与演示文稿、Page Spec 和参考图是否重合，渲染或对照图生成失败时保留上次结果。
- WorkBuddy 按当前渲染参数、实际后端和页面文件复核已审产物。Scene 和 Page Spec 的画幅一致后才能构建可编辑版。
- 内容验收在同一位置核对完整数字、符号和百分比单位。可编辑对象审查核对实际图型和条形方向。
- 图片版和可编辑版共用逐页视觉复核说明校验。损坏的默认视觉复核记录归档后回到待审，外部记录保留原样并更新失败摘要。
- 交付评分保护输入与渲染证据，并在评分卡完整写入后替换输出。

## [2.31.0] - 2026-11-28

### Changed

- 风云AI 生图默认改为 GPT Image 2.6 质量版（`gpt-image-2.6-sunburst`），风格预览与正式页共用；其他后端和已有显式模型配置不变。

### Added

- 指定文字区域的离线测量、风格预览可选 4K 画布、原生图表图例的颜色与位置控制。
- `style-overview --compare` 按编号合成四套风格图，`--html` 生成 WorkBuddy 可打开的离线预览。`render --slides` 支持按原始页码抽查相应源图与实际渲染。
- WorkBuddy 可按项目启用专用审阅与交付。程序核对原生预览回执并保留 PNG 备用入口；审阅只保留内部草稿和对照画面，正式 PPTX 在当前逐页验收和文件校验通过后生成。

### Fixed

- 四套样图仅用于选风格，独立风格卡或非 16:9 的区域均可登记；正式页交付校验不变。
- 图片版交付默认要求结构化条形/柱状图的实测比例；发现偏差时不重排成品。
- 并行请求登记有限等待；负号间距不再误报；限制拥挤表格的垂直内边距。
- LibreOffice 实渲染报告按页提示可能缺少的显式字体；逐页验收区分内容正确与版式质量。
- 可编辑还原先用代表页校准源图坐标，逐页对照版式与原生对象后交付，避免卡片和分栏被改成纵向流式布局。

## [2.30.0] - 2026-11-27

### Added

- 新增 `style-reference`，从选中风格总览的实测完整单页区域登记仅供生图参考的 PNG，绑定源图、裁切框和派生图哈希；明确锁定的独立单页可直接沿用。
- 有视觉参考的新任务增加 `style_consistency` 审阅，记录与正确参考图的实际比较，并在批准及交付时核对绑定。

### Fixed

- 修复选定四套风格中的一套后，首次正式生图丢弃视觉参考、只凭文字重新设计的问题；主 `produce` 和完整 `generate --page-spec` 共用参考解析，每页沿用同一选型基线。
- 后续已批准页面不再悄悄替代选中方案；参考身份、图片哈希和可恢复快照进入正式请求、审阅与制作历史。
- 明确锁定的独立单页参考不再因 `content_policy: 1.1` 被删除；完整六宫格和未选方案仍不作为单页生成输入。
- API 客户端识别带图的结构化请求，拒绝以纯文本 generate 吞掉引用；edit 检查实际附带图片，避免只有 JSON 路径却没有真实附图。

### Changed

- 同步技能入口、提示词、风格选型与制作说明，明确参考裁切不能冒充正式高清页，哈希检查不能代替实际视觉比较。
- 补充 WorkBuddy 的实际加载版本核对、从新下载目录升级和生成/重建阶段定位说明；保留旧批准记录可读，不伪造历史风格审阅。


## [2.29.0] - 2026-11-27

### Added

- 新增 `produce refine`，登记在已保留生图原件或成品上的局部文字、数字和素材修正。原始调用证据继续绑定真实原图，派生记录另行保存处理说明、输入及输出哈希，修正后重新审阅。

### Fixed

- 重建最终组装使用已登记并核验的页面 Manifest 和文件映射，避免验收新版后仍导出默认旧版。
- 最终 PPTX 验证核对实际页面内容、图片媒体和真实备注关联，拒绝正文缺失、脱落备注及页面映射不一致。
- LibreOffice 导出保留隐藏幻灯片，提取前核对 PDF 总页数；真实后端回归增加隐藏页整套及指定页身份检查。
- 默认图片导出正确应用 JPEG EXIF 旋转和镜像；图片版 PPTX 输入拒绝将隐藏图片对象提取为可见页面。
- 生产状态归档被删除页面及其来源、审阅与派生历史，支持稳定页 ID 的删除后恢复；数据草稿保留完整归档闭包。
- 重建准备在写入前保护已有任务目录，避免覆盖输入、重置活动任务或混入旧产物。
- 生图准备先验证和暂存整组文件，再同步提交提示、任务和内容合同；失败保留既有任务。远程图片 URI 不再被改写为本地路径。
- 生图结果及后续检查核对明确指定的样张模型，避免仅凭后端相同就声称整个生成方式匹配。
- 显式 API 请求尺寸与实际返回像素不一致时拒绝写出；交付图片按已声明画布核对清晰度，避免缩略图通过比例检查后被放大交付。
- AtlasCloud 批量客户端重试已接受任务的轮询与下载时保留任务 ID 和已完成结果，避免重新提交生成请求。

### Changed

- 同步中英文命令说明、修复场景回归测试、发布文件清单及两个内置后端的补丁哈希。

## [2.28.0] - 2026-11-27

### Fixed

- 主流程和完整生成后端均将真实生图记录绑定到独立请求与原图；合成、审阅及导出重新核对来源。明确区分用户既有图片导入，防止手改批准状态或换图后继续导出；导出使用已校验快照并保留失败前的文件。
- 修复默认安装后 API 配置环境与实际生图环境不一致；共享环境配置完成后实际调用使用同一解释器。
- 图片版 PPTX 重建应用真实裁剪范围并保留原始物理尺寸；直接图片和嵌入媒体按 EXIF 显示方向归一化。无法忠实提取的图片效果明确提示先渲染。
- Page Spec 显式讲稿完整进入重建备注清单，构建与最终验证独立核对哈希绑定的语义快照；保留空行与换行。所有新生成合同默认空备注，不再吸收遗留 `speech.md`。
- 重建默认模型、有效推荐及帮助统一为 `gpt-image-2.6`；保留用户配置与旧模型兼容能力。Page Spec 的 4:3 等画布完整传入生成任务、提示和组装。
- 数字检查正确区分 Unicode 负号与正数；数据更新草稿同步复制独立 `preserve_asset` 证据素材及经过校验的制作记录。仅讲稿变化复用图片批准，可见内容变化保留历史并回到待审状态。
- 覆盖渲染同时清除旧版面测量文件，避免不同渲染后端和已删除对象污染新结果。
- API 请求前检查单张、编辑和批量任务的输出冲突；空响应、错误数量、损坏编码或无效图像明确失败。并发分派在状态锁内执行额度限制。
- 安装器 `--json` 的标准输出仅含最终 JSON，依赖安装与验证日志进入标准错误。预览优化工作流正确提交新增 WebP 文件。
- 阻止图片构建输出覆盖输入规格、原图、证据素材或制作状态。

### Changed

- Release 复用同一提交的完整 CI，等待 Windows/Linux × Python 3.10/3.12/3.13、两个内置后端及真实 LibreOffice 渲染全部通过后发布。
- 更新来源记录、直接导入、运行环境与备注文档，补齐对应回归测试、发布清单和内置后端补丁哈希。

## [2.27.0] - 2026-11-27

### Added

- 新增 `produce request` 独立单页提示包与经审阅的高清单页风格锚点，隔离选型总览、其他风格和过时提示。
- 新增 `produce failure` 失败登记；同一页同一路径连续两次同类失败后阻止继续请求，要求切换真实隔离方式或报告阻塞。
- 新增 `generate image generate/edit` 独立 API 请求入口，离线模式禁止网络调用。

### Changed

- 新任务默认无讲稿及备注；未声明的备注按空验收，图片版与可编辑版不创建空备注内容，已明确声明的讲稿与旧格式兼容。
- 同步主技能、单页提示、选型与生成后端文档。禁止静默降级与局部精确修正规则保持不变。

## [2.26.1] - 2026-11-27

### Changed

- 统一生图模型推荐为 GPT Image 2.6，实际型号以宿主和已授权 API 支持为准。
- 在技能入口与生成、风格预览、逐页制作参考中明确禁止静默降级：新增页面与风格预览必须真实调用生图模型，保留调用证据与原件；继续允许精确图表、文字修正、局部证据合成和可编辑还原。

### Fixed

- Release 只在 main 的 manifest.yaml 发生版本变化时自动打包发布；同版本的清单修改跳过发布，普通提交继续运行 CI。保留手动发布和已发布版本内容一致性保护，并新增触发条件与版本同步回归测试。

## [2.26.0] - 2026-11-20

### Added

- 新材料 Page Spec 支持 `content_policy: "1.1"`。记录逐页稿对话定位、获授权版本和风格决策；逐字验收使用明确的上屏文案。局部改版可沿用未受影响页面的生产验收。旧规格继续可读。
- 风格预览可用 `build_style_overview.py --option N --name NAME` 添加固定编号和名称，保留原图与完整预览内容。

### Changed

- 风格预览改为固定 16:9 画布、3×2 共 6 个标准 16:9 缩略页；总页数不少于 6 页时选同一组 6 个代表页，少于 6 页时使用全部页面并在剩余格留空。移除风格候选清单、结构校验和逐张验收流程，风格图只用于展示风格；`build_style_overview.py` 同步固定 3×2 并最多接收 6 页。
- 页面不再显示数据来源标注：`source_refs` 仅作为内容记录，不再强制必填，也不进入生图提示和可见文字核对；来源仍可保留在 Page Spec、讲稿与导出备注中。
- 移除 `validate_style_options.py` 及其候选清单验证测试，减少风格阶段的额外核对开销。

### Fixed

- 风格预览按单页比例安排网格。长文稿默认对比同一组六个代表页。
- 单套预览有瑕疵时继续生成其他方案。将仅用于选型的图片标为风格参考，选定后再验收正式代表页。

## [2.25.6] - 2026-11-17

### Changed

- 风云AI 赞助链接加入 UTM 参数（`utm_source=github`、`utm_medium=readme|docs`），用于区分 GitHub 来源的访问。

## [2.25.5] - 2026-11-16

### Changed

- 风云AI生图价格统一更新为 0.02 元/张（1K/2K/4K 同价），同步中英文首页、接入教程、安装提示与首次使用引导。

## [2.25.4] - 2026-11-16

### Changed

- 风云AI赞助文案中的 GPT 调用倍率更新为 0.08，补充 Claude、GPT、Grok、Gemini 及国产模型支持与宣传说明；同步安装提示、首次使用引导和中英文首页。

### Fixed

- 将安装包、技能入口与中英文首页版本同步升级至 2.25.4，修复文案变更后沿用已发布版本而导致的自动发布失败。

## [2.25.3] - 2026-11-15

### Changed

- 首次使用引导改为展示后停下来给出选项并等待用户选择：① 现在配置风云AI生图（赞助方便捷，使用最强图片模型，可发挥最大能力）；② 使用当前生图工具继续（效果打折扣）。
- 接入引导聚焦风云AI，移除"其他 OpenAI 兼容服务"的表述与选项。
- 引导提示词中的官网与教程改为完整链接。

## [2.25.2] - 2026-11-15

### Added

- 新增风云AI赞助说明、中英文生图接入指南与安装后的可选接入提示。
- 新增 `generate fyai-setup` 一步配置命令，依次初始化生图后端、保存用户级配置并检查 API；支持覆盖默认服务地址和模型。
- 首次使用技能时展示生图接入引导，以用户级标记记录是否已展示，提示展示与环境初始化状态独立。

### Changed

- 中英文首页保留通用定位、15 种风格轮播和可编辑还原展示，在可编辑还原与快速开始之间增加竞赛精选，展示技术架构、创新对比、数据验证与应用落地。
- 赛事与答辩场景逐项展开，保留原有赛事跳转链接，并补充大创、论文与组会、校内或省级数模答辩场景。
- 快速开始同时提供通用汇报与竞赛答辩示例。
- 生图后端默认模型调整为 `gpt-image-2.6`；尺寸适配和对应测试以显式补丁记录在上游清单中，保留来源哈希与校验。

### Fixed

- 同步安装包、技能入口与中英文首页版本，修复打包内容变化后沿用已有 Release 版本而导致的发布失败。

## [2.25.1] - 2026-11-11

### Changed

- 首页轮播由每张 3 秒加快至 2 秒，完整一轮由 90 秒缩短至 60 秒；保留居中放大、两侧模糊与向左滑动效果。
- 卡通插画移至第 8 套风格，每套两张仍连续播放；保留其余风格的相对顺序与三组静态可编辑对照。
- 中英文首页同步播放节奏说明，并更新轮播图片的缓存版本。

## [2.25.0] - 2026-11-09

### Added

- 安装器新增 WorkBuddy、Trae、Qoder 客户端，以及独立的 `trae-cn`、`qoder-cn` 国内版选项；技能分别安装到各客户端的用户级目录。
- 自动检测新增客户端配置目录及命令行入口；国内版共用命令行入口时保留其国内版身份，多客户端仍要求明确指定，避免安装到错误目录。
- 安装结果输出当前客户端的调用方式；中英文 README、使用指南和新增客户端说明同步提供安装命令、目录与启用方式。
- 安装器的 JSON 结果采用 ASCII 转义，保证中文及特殊字符路径在 UTF-8 Agent 管道与 Windows GBK 终端之间正确传递。
- 增加五种新客户端目录的真实注册、升级、独立工作目录运行与示例校验回归，以及国内版识别和多客户端歧义检查。

## [2.24.4] - 2026-11-09

### Changed

- 重构中英文 README，以工作汇报、教学培训、学术分享、竞赛答辩、产品路演和创意展示等通用用途介绍 SlideMuse，保留竞赛特色与完整赛事参考。
- 首页展示 15 套风格、每套两张的成对轮播，下方静态展示卡通、黑金与建筑蓝图三组图片稿和可编辑还原对照。
- 首页轮动图与三张静态预览合计从 21.30 MiB 减至 6.15 MiB，高清 PNG 与三页可编辑 PPTX 继续提供下载。

### Fixed

- README 中未随精简安装包分发的作品、展示图片和赛事文档改用仓库在线链接，避免安装后的本地相对路径断链；展示素材不加入安装包。
- 同步安装包版本与更新记录，使文档更新满足现有 Release 的版本约束。

## [2.24.3] - 2026-11-03

### Removed

- 下线可编辑样板：删除 `showcase/editable-irena`（含 `sample.zip`、可编辑与图片版 PPTX、四份练习成品、`demo.mp4` 修改演示视频、previews、source、reproduce.py 与 scene/page-spec 输入），以及 `docs/editable-sample.md` 与英文版。
- 移除与之配套的能力：`slidemuse.py sample` 命令、`install.py --with-sample` 参数与 `sample_included` 安装标记、CI 的样板重建步骤、发布流程中的 `sample.zip` 打包与 Release 资产。
- 中英文 README、`SKILL.md`、`docs/cli.md`、`docs/guide.md` 中指向样板的说明与链接一并移除。

### Changed

- Release 资产现只含 `slidemuse-v<version>.zip` 与 `SHA256SUMS.txt`。

## [2.24.2] - 2026-11-01

### Removed

- README 移除“可编辑样板”板块（中英文），作品展示区直接从竞赛作品开始。IRENA 样板文件、docs/editable-sample 文档、install.py 的 --with-sample 参数与发布包中的 sample.zip 均保持不变。

### Fixed

- 修正世界职业院校技能大赛的规则说明：删除无官方依据的固定 5/45/10 分钟分配，按 2026 年实施方案说明总时长与现场展示形式。
- 将研创赛的匿名要求和答辩时长限定到具体子赛、届次与阶段，不再将 6+4 分钟作为整个系列的通用规则。
- 修正竞赛扩充清单的合计数量：三类共 33 项。

## [2.24.1] - 2026-11-01

### Added

- 补充世界职业院校技能大赛：2026 年实施方案要求同步进行技能操作和现场讲解，讲解主要介绍项目设计、工作流程、核心技能、主要成果等。争夺赛每个项目不超过 1 小时，由队伍根据项目实际需要确定；排位赛与冠军总决赛每个项目为 10 分钟，须有核心技能的实践操作。此前该赛事被误判为纯实操而排除。
- 补充挑战杯—彩虹人生（职业学校创新创效创业大赛）到第二优先清单，并标注届次待核实。
- 新增 4 个职业院校相关触发词：世校赛PPT、职业院校技能大赛PPT、世界职业院校技能大赛PPT、彩虹人生PPT。
- 新增"数模答辩（校内/省赛）"场景与叙事骨架：问题重述 → 假设与符号 → 模型建立 → 求解算法 → 结果与检验 → 灵敏度分析 → 模型优缺点。国赛不设全国答辩，该场景限校内选拔、优秀论文交流与省赛答辩；新增 3 个限定触发词（数模校内答辩PPT、数模省赛答辩PPT、数学建模预答辩PPT）。

### Changed

- 竞赛文档不再维护"不纳入"赛事清单，只保留实际纳入与第二优先的条目。
- 全国职业院校技能大赛不再单列：该赛事已于 2024 年升级为世界职业院校技能大赛。

## [2.24.0] - 2026-11-01

### Added

- 竞赛场景扩充：补充学科竞赛答辩、案例陈述答辩与教学说课三类赛事，均以"决赛或校内选拔确实要 PPT 答辩"为准入标准——计算机设计大赛、软件杯、服创大赛、信息安全竞赛作品赛、集创赛、嵌入式芯片赛、机创赛、化工设计竞赛、结构设计竞赛、节能减排、3D 大赛、大广赛（策划案类）、睿抗、研创赛、生命科学竞赛、MPA、MPAcc、IMA、CFA Research Challenge、iGEM、Hult Prize、Imagine Cup、教学创新大赛、田家炳杯等。
- 新增一批赛事触发词（计算机设计大赛PPT、软件杯PPT、集创赛PPT、嵌入式大赛PPT、机创赛PPT、化工设计大赛PPT、结构设计竞赛PPT、3D大赛PPT、大广赛PPT、睿抗PPT、研创赛PPT、案例大赛PPT、说课PPT 等）。
- 新增 [竞赛场景扩充建议](docs/competition-expansion-proposal.md)：现有覆盖盘点、分赛道赛事清单与答辩主线、第二优先赛事，以及官网链接实测记录。
- [内容大纲](references/content-outline.md)增加"可选叙事骨架"：学科竞赛答辩、案例陈述答辩、教学创新说课、国际与社会路演四种起稿顺序。

### Changed

- 竞赛表按赛道拆为三张（创新创业与团队路演 / 学科竞赛与案例答辩 / 教学与说课），中英文 README 同步；单表随赛事增多已不可读。
- 教学与说课单列为一类场景：教创赛官方要求提交"教学设计创新汇报 PPT"，属于纯 PPT 交付物，此前未覆盖。

### Fixed

- 修正竞赛场景的准入判断：CUMCM、MCM/ICM、华为杯研究生数模、MathorCup、APMCM 为"提交论文即完赛"，电子设计竞赛主赛道与智能汽车竞赛为"实物测评 / 竞速 + 技术报告"，均无全国统一答辩，不再作为答辩 PPT 场景宣传；蓝桥杯、成图大赛为机考，同样排除。
- 机械创新设计大赛缺少可验证的统一官方门户，赛事表中不再放链接；服创大赛与化工设计竞赛官网当天不可用，同样只保留赛事名。
- 信息安全竞赛官网改为 `http://`，其 https 入口不可用。

## [2.23.0] - 2026-10-22

### Changed

- Shorten the skill entrypoint and move legacy state codes to recovery guidance. Read supplied materials before recommending length; use stated defaults for unspecified style, page count and image delivery, and ask only about material ambiguities. Preserve content/style choices and honor existing delegation.
- Focus ordinary production and local edits on content, affected pages and actual rendering; formal scorecards, cost logs and multi-material benchmarks remain available when needed. Existing seals and benchmark records are unchanged.
- Omit showcase assets from the core release and IRENA from default installations. Publish the original self-contained `sample.zip` separately with its checksum; full checkouts can opt in with `install.py --with-sample`. Explain optional-sample retrieval instead of asking users to reinstall a healthy core skill.
- Document validation by change scope, retaining full release and compatibility checks where needed.
- Use a deterministic environment in simulated pipeline tests instead of repeatedly scanning machine fonts. Dedicated fingerprint invalidation tests and real-render controls remain in place.

## [2.22.0] - 2026-10-19

### Added

- Add `produce` for resumable Page Spec image production: immutable original/output/intent/review snapshots, atomic state commits with recoverable output projection, single-page invalidation and protected-evidence composition.
- Bind thumbnail geometry to source crops and actual overview pixels; strict selection checks reject padded, incorrectly proportioned internal slides. Legacy outer-canvas checks explicitly remain unverified.
- Allow explicit semantic-to-display coverage so charts can carry claims without repeating every semantic field as literal bullets. Mandatory visible values remain checked; semantic coverage needs actual review.
- Record original/final resolution and explicit upscaling, separate measured phase durations and user waits, and preserve unknown historical timing.
- Reject numeric substring false positives such as treating 132% as the required 32%; keep notes-only changes from invalidating approved images.
- Align both README languages and user guides with role-aware density exceptions instead of a universal bullet quota.

## [2.21.0] - 2026-10-18

### Changed

- Replace the universal bullet quota with role-aware density defaults and explicit exceptions; reconcile prompts and remove the unsupported total-flow claim from the example.
- Add shared content checks, Page Spec adapters for generation/rebuilding, and hash-bound generated-image observations. These checks do not authenticate sources or prove visual quality.
- Guard generation assembly against unfinished/missing/extra pages, changed images/prompts, stale reviews and aspect-ratio changes; preserve exact embedded image bytes and notes, and retain prior PPTX on failure.
- Keep old frozen Page Specs readable. Legacy generation jobs without a content contract report that content was not checked.


## [2.20.0] - 2026-10-17

### Added

- Adopt a typed density floor for outlines: every page declares one of 12 layout roles, and every content page carries 3-5 distinct supporting points with per-role required content and a page-budget rule. Revises the previous "no bullet count is judged" statement, which was the main density gap.
- Add the matching Page Spec contract: `slides[].role` accepts the same 12-value enum and `slides[].key_points` accepts 3-5 unique non-empty strings. Older drafts and frozen samples without the fields stay readable and are not retroactively certified.
- Add a reusable style library: built-in styles ship under `vendor/codex-ppt/skills/codex-ppt/references/`, user styles live outside the skill install under `${CODEX_PPT_HOME:-~/.codex-ppt-skill}/references/`, both are discovered by directory scan, and a same-name user file takes priority.
- Integrate the complete pinned codex-ppt image-generation backend under `slidemuse.py generate` with `prepare`, `status`, `dispatch`, `result`, `blocker`, `assemble`, `chroma` and `runtime`. Upstream MIT attribution and pinned source hashes are verified by `generate capabilities --verify-source`.

### Changed

- The outline gate now requires reporting the outline location, page count, layout-role list and source-image-to-slide mapping, and stating that no slide image or PPTX exists yet. Page Specs, style overviews, generation prompts and final images stay forbidden until the content version is approved.
- Keep the Page Spec route unchanged; the generate backend is an alternative S5 pipeline with its own artifacts. One task uses one source of truth: `slide_jobs.json` is not a `page-spec.json`, `prepare` never calls an image model, and every final slide image still comes from the confirmed host image backend.
- Provide `--with-generate` for isolated optional dependencies, and `generate --offline` for local job, status, recording, assembly and chroma-key work that ignores user config and credentials.

### Fixed

- Mark `scripts/editable_backend.py` and `scripts/generate_backend.py` executable so Linux runners stop reporting `EXE001`; both files carried a shebang while committed as `100644`, which had kept the ubuntu lint step red since the reconstruction backend landed.
- Add `requirements-generate.txt` to the development requirements so the CI environment installs `filelock`; without it the generation-backend tests failed with `ModuleNotFoundError`.
- Re-record all vendored source hashes on an LF (git-blob) basis and verify them with newline normalization. The previous CRLF-basis hashes could never match on Linux checkouts, so every `capabilities --verify-source` integrity test failed on ubuntu while passing on Windows.
- Import `pymupdf` directly in the vendored PDF normalization instead of the deprecated `fitz` shim. Newer PyMuPDF versions print a deprecation warning into captured stdout, which made `rebuild prepare` misread the `deck_manifest.json` path and fail PDF normalization tests.
- Accept the standard `fonts-liberation` path in the vendored slide-layout test font lookup so Linux CI runners with that package installed always find a scalable font.

## [2.19.0] - 2026-10-17

### Added

- Integrate the complete pinned image-to-editable reconstruction backend under `slidemuse.py rebuild`, including input normalization, offline text measurements, optional OCR, native paths/tables, asset-sheet processing, formula assets and resumable page jobs. Upstream MIT attribution and pinned source hashes are verified by `rebuild capabilities --verify-source`.
- Add Scene table merges/row weights, saved-table grid and merge audits, and actual cell vertical-alignment/margin settings with a reproducible merged-table example.

### Changed

- Keep existing Scene/data-chart workflows; provide `--with-editable` for isolated optional dependencies and `rebuild --offline` for local processing.
- Apply Windows/Linux preview-font discovery and UTF-8 subprocess execution to the vendored backend with recorded patch hashes.
- Align guides and research notes with the offline core tools versus the optional networked OCR/image services of the complete backend.

## [2.18.0] - 2026-10-16

### Added

- An optional `preserve_asset` Page Spec contract binds independent evidence images to SHA-256 hashes and exact, aspect-preserving regions in final lossless slides. Validation rejects changed source files, altered evidence pixels, overlaps, cropping and transparent evidence.
- Image-deck exports with protected evidence reject downscaling and JPEG re-encoding. The release package includes the validator module and evidence-asset guide.
- Regression cases cover source drift, evidence-pixel changes, surrounding-page edits, aspect ratios, paths, overlap, transparency and preservation in exported PPTX media.

### Changed

- Research maps, experiment screenshots and precise charts default to original-asset preservation or data-driven plotting, with generated illustrations explicitly identified as such.
- Production calibrates one representative final slide before continuing, requires complete observations for critical visible text, and separates evidence fidelity, chart geometry and presentation readability checks.
- Timed presentations distinguish planned timing from actual rehearsal and distinguish short prompts from full speaker scripts. New production tasks record generation, failure and repair events as they occur.

### Scope

- Pixel checks cover only declared protected regions and do not authenticate the source or validate the underlying research. Existing Page Specs remain compatible and are not retroactively certified.
- Image-based production, the four-style selection workflow and optional editable reconstruction remain supported. Workflow changes do not claim a measured reduction in production time or error rate.

## [2.17.0] - 2026-10-08

### Added

- A dependency-free `slidemuse.py` entry point for common existing tools, preserving arguments, working directory and pipeline exit codes while selecting the local isolated Python.
- Read-only runtime diagnosis with structured JSON, minimum-version and bounded import checks, shared renderer discovery, and actionable repair commands even when dependencies are missing.
- Bilingual CLI documentation, structured bug/feature forms and a pull request template with reproduction, validation and compatibility context.

### Changed

- Installation includes the unified entry point and CLI guides; package and relocation regressions exercise the installed commands.

## [2.16.3] - 2026-10-07

### Changed

- Replace the README hero's transportation cover with Weld Inspect and its architecture slide with the second red-and-gold showcase image, the ceramic restoration process page.
- Keep Snowline Watch in the hero and update both READMEs' descriptions and image cache version for the new selection.

## [2.16.2] - 2026-10-07

### Changed

- Refresh the bilingual README hero with a light background, prominent SlideMuse wordmark and presentation cards based on the existing transportation, glacier-inspection and manufacturing showcases.
- Include the lossless WebP hero in the release package and update both READMEs to use the same asset.

## [2.16.1] - 2026-10-06

### Added

- A public six-slide editable IRENA sample with image/native decks, four independent editing exercises, source PDF, portable inputs, before/after previews and a PowerPoint-export comparison video.
- A complete sample archive containing pinned runtime scripts and a reproduction command that checks native objects, embedded chart workbooks and speaker notes.
- Bilingual guides and homepage download links, with historical independent acceptance and current rebuild verification recorded separately.
- The installer includes the public sample when present; packaged-install regression rebuilds all six decks from the installed files.

### Scope

- The sample covers selected 2024 statistics and the original 2025 report-time scenario. Edited table/chart pages explicitly identify synthetic values.
- Reproduction starts from approved images and structured inputs. Native fills and chart axes differ visually from the image version as documented.

## [2.16.0] - 2026-10-03

### Added

- Bounded renderer subprocesses with configurable timeout, limited safe retries and ownership-checked PowerPoint cleanup that preserves pre-existing interactive sessions.
- Automatic render-cache fingerprints for renderer executable bytes, installed fonts, system and Python dependency versions.
- Optional actual PowerPoint text/table bounds and text-overlap diagnostics, cached with page evidence and surfaced as actionable review tasks.
- Six-page real-backend regression controls and a dedicated LibreOffice/Poppler CI job with exported images.
- Append-only production event logs with explicit generation calls, revised pages, measured review time, wall time and preserved first/final delivery outcomes.

### Fixed

- A shared BOM-tolerant JSON reader keeps Page Spec, Scene, data bindings and review evidence consistent throughout validation and delivery.
- Visible numeric dependency changes invalidate only the relevant pages and their transitive provenance; unrelated rendered pages and genuinely recorded reviews remain reusable.

### Scope

- PowerPoint measurements are diagnostics, not automatic visual approval; grouped/rotated text and chart labels still require visual inspection.
- Production metrics cover explicitly recorded events only; missing times remain unknown, and repaired final success does not erase first-delivery failure.

## [2.15.0] - 2026-10-02

### Added

- Conservative native text layout estimates in editable compilation, object auditing and delivery scorecards, including individual table cells and grouped objects.
- Page/element-specific Chinese overflow tasks in pipeline summaries and the existing review panel. Explicit current visual review resolves tasks while retaining estimates in reports.

### Changed

- Reorganize both READMEs around installation and current capabilities, including speaker notes, linked data updates, resumable delivery, and optional review tooling.
- Document rendering prerequisites, prepared-task CLI usage, output files, and pending-review semantics; remove duplicated installation instructions and the fixed installation-time claim.
- Unresolved inheritance, auto-fit, transformed groups and unsupported text layouts remain explicitly unverified. Estimates neither modify content nor replace actual rendering and visual review.

## [2.14.1] - 2026-10-02

### Changed

- Clarify in both READMEs that the review panel is optional, records findings and issue locations, and does not require users to fill every page manually. Agents may record checks after actual visual inspection or use the existing JSON workflow.
- Document the exported-text fallback and the requirement to rerun evaluation after importing review records.

## [2.14.0] - 2026-10-02

### Added

- Offline per-page review panel with embedded source/render images, current tasks, visual notes, content observations, data subchecks and actual data-visual inventory.
- Download/load review drafts and explicitly import them through `review_panel.py`; exact current input/artifact/record bindings reject stale or concurrently changed evidence.
- Import archives prior records and invalidates the old scorecard. A checked journal completes interrupted two-file commits before subsequent scoring; external evidence remains read-only.

### Changed

- Pipeline summaries link to the current panel; pending and failed checks remain explicit and require a new evaluation after import.
- Pipeline JSON writes use deterministic LF bytes for cross-platform import recovery hashes.

## [2.13.0] - 2026-10-02

### Added

- `init_deck.py` generates portable image/editable job configuration with exclusive creation; existing jobs, source files and approval states are preserved.
- Read-only `run_deck.py --check` collects missing page images, approval states, invalid specifications/assets/notes, workspace ownership and renderer environment problems before execution.
- Chinese status labels, page-specific review tasks with current file/image paths, retained original diagnostics and a readable Chinese summary. Stable machine status/kind fields remain compatible.
- Actual per-stage tool timings for validation, build/object checks, rendering/template preparation and evaluation; preparation and human review are explicitly outside these timings.

### Fixed

- A stopped stage summary no longer describes the entire delivery as passed.
- UTF-8 BOM job files are accepted consistently with Page Spec inputs.
- Review-sheet thumbnails adapt to the actual page aspect ratio, making portrait source pages readable without a fixed landscape thumbnail box.

## [2.12.0] - 2026-10-02

### Added

- Unified `run_deck.py` command for validated image/editable builds, rendering, review templates, live evaluation and a consolidated action queue.
- Atomic checkpoints, process-released workspace locking, hash-verified artifacts and resumable stages, including recovery after actual process termination.
- Per-page render keys and conservative migration of genuine recorded reviews for unchanged pages. Changed pages stay pending; whole-deck scorecards are regenerated each run.
- Selected-slide PowerPoint export and selected-page LibreOffice rasterization, with full PDF conversion retained. Backend changes invalidate all cached renders.
- Read-only status, deliberate stage stops and forced rendering refresh after font or renderer environment changes.
- Pipeline configuration example and documentation covering approval prerequisites, cache boundaries, external evidence preservation and exit codes.

### Changed

- Runtime and schema changes invalidate cached work; speaker-note-only changes rebuild the deck and recheck notes while retaining unchanged page images.
- Superseded scorecards and review records are archived before replacement, so interrupted work does not leave an old pass as the current result.

## [2.11.0] - 2026-10-02

### Added

- Precise standalone grouped horizontal bar and vertical column figures with named series, legends, shared zero axes, signed values, bounded labels, atomic PNG writes and optional authorized region replacement.
- Independent observed endpoint checks for grouped bar/column charts; category and series identity and numeric-axis direction are checked. Existing single-series observations remain supported.
- Optional explicit numeric dependency contracts for Page Spec/Scene chart/table leaves, derived arithmetic, visible prose and speaker notes. Preview changes without writes, or export a separate asset-preserving review draft; reject stale bindings, cycles, unsafe expressions, zero division and nonfinite results.
- Optional `evaluate_delivery.py --data-bindings` checks with hash-bound contract/document evidence; inconsistent declared prose, data or notes fail delivery.
- A reproducible two-page synthetic transport example with grouped charts and 26 bindings, demonstrating a data change propagated to 14 targets.

### Changed

- Visible-content draft exports invalidate Page Spec approval and affected image status; old source files and quality records remain unchanged. Source/semantic review and fresh rendering are still required under the task's existing authorization.
- Standalone construction geometry uses region coordinates, while replaced-page geometry uses page coordinates. Construction values are not independent observations.

### Scope

- Stacked/logarithmic charts, external workbook formula evaluation and automatic semantic dependency discovery remain unsupported. New example figures are synthetic engineering checks, not a general first-pass reliability claim or new formal holdout acceptance.

## [2.10.0] - 2026-10-01

### Added

- Multi-material benchmark records with a frozen source registry and rubric, hash-bound evidence, append-only delivery history, separate first/final results, and all registered materials in the denominator. Actual delivery checks and editing exercises are rerun; missing or changed evidence cannot become a pass.
- A verified content-contract projection for independent review that excludes generation prompts and author work judgments. Review input isolation and actual source/visual judgments remain the reviewer's responsibility.

### Fixed

- Native chart auditing now checks the actual embedded workbook cells referenced by each series, category and label. Changing only the display cache cannot pass as an editable data update.
- Benchmark evidence includes reference images actually consumed by Scene auditing, including references used by editing exercises.
- Data-update review covers dependent differences, percentages, conclusions and presenter notes; native cell changes alone do not establish a consistent edited page.

### Scope

- These tools support evaluation; they do not prove semantic correctness or reviewer identity. A development prototype or passing software tests do not demonstrate the 30-material acceptance target.

## [2.9.0] - 2026-10-01

### Added

- Optional Page Spec/Scene `speaker_notes` preserved in image and editable PPTX, checked after save/reopen. Editable compilation can verify upstream slide IDs/order and declared notes with `--page-spec`.
- Exact-note auditing of actual PPTX and optional Scene, integrated into delivery scorecards and object auditing. Explicit empty notes reject residual text; old Page Specs without declared notes remain compatible, and legacy Scene notes remain supported.
- A hash-bound Markdown speaker-note companion with recorded source references, preserving text without inferring presenter content from work records.
- Material-specific semantic review for research mechanisms/formulas, experiment scope, source conflicts, policy targets and observed effects, informed by official Slidev/Marp documentation.

### Changed

- Notes-only updates rebuild exports while reusing approved page images. Visible copy/layout changes retain the existing regeneration and approval rules.
- Production notes are separated from Page Spec work records. Notes fidelity is not a semantic depth score and does not replace required visible evidence or user approval.

## [2.8.0] - 2026-09-30

### Added

- Separate chart source/label/geometry checks and a per-page data-visual inventory in hash-bound visual review v1.2. Missing checks keep delivery incomplete; failed subchecks and unlisted data visuals fail delivery.
- A finite-retry chart repair workflow, a hash-bound audit of independently observed zero-based single-series bar/column geometry, and a precise horizontal-bar raster region fallback that preserves pixels outside an explicitly selected rectangle. Host image-edit authorization still applies.
- Scene-native chart point colors, negative-value inversion, label position/size, axis visibility/order, bar gaps, doughnut hole/angle, normalized inner plot layout, and rounded rectangle adjustment. Exported settings are audited without reapplying them.

### Changed

- Image prompts forbid decorative unsupported data visuals, including unlabeled curves/scatter/axes on research-proposal slides. Numeric labels and geometry are reviewed separately.
- Default presentation of artifacts avoids redisplaying tool-visible images, historical drafts, and intermediate repair previews; all inspection evidence remains saved.
- Legacy v1.1 reviews remain historical evidence and require actual additional checks in a new v1.2 template; no version-only migration. Content-depth and approval gates retain their scope.

## [2.7.0] - 2026-09-30

### Added

- Content-depth reference with a reviewable slide-by-slide draft, purpose-specific guidance, traceable evidence, interpretation boundaries, and a worked example of repairing an unsupported claim.
- A semantic content-quality review before style selection, with versioned findings and repairs recorded separately from user approval or explicit content delegation. It is not an automated depth score.

### Changed

- Step 1A and the deck specification now include the deck's central question and answer, narrative progression, actual visible copy/chart content, and optional speaker notes. Covers and transitions remain concise without universal word counts or text ratios.
- Style previews, Page Spec creation, and image prompts preserve approved supporting explanations and qualifications instead of reducing the draft to titles and large numbers. Content updates repeat only affected reviews and retain existing authorization.
- Bilingual documentation and the Codex starter prompt describe content review and the subsequent approval gate. The new reference is included in release packages and runtime installations.

## [2.6.1] - 2026-09-30

### Fixed

- Installer success output uses an ASCII status label so Windows GBK output does not raise a UnicodeEncodeError after a successful installation.
- Release archives include their manifest so the bundled installer can register every required runtime root. A regression test installs from the exact manifest-packaged ZIP rather than only from the source checkout.

## [2.6.0] - 2026-09-30

### Fixed

- Delivery evaluation verifies each current Page Spec reference image against the render report hash, rejecting replaced images even when new content observations are supplied with an old deck and review.
- Visual review v1.1 binds Page Spec, reference image hashes and the render backend as well as the deck and rendered PNGs. Legacy evidence must be recreated and reviewed instead of silently passing.

### Added

- Chart and table elements have independent data-review entries with required notes for pass/fail. Missing or pending data reviews keep delivery incomplete; failed data reviews fail delivery. Scorecards retain per-element findings.
- Optional Page Spec `depends_on_slide_count` marks pages displaying total-page counts or depending on deck size.

### Changed

- Appending or removing pages no longer regenerates every unchanged image. Updates target new pages, changed content/order and explicit total-count dependencies while still rebuilding exported decks.

## [2.5.0] - 2026-09-24

### Added

- `evaluate_delivery.py` combines hash-bound render output, complete content observations, per-slide visual review, and optional Scene editability audit into a repeatable delivery scorecard. Missing review evidence remains `incomplete`; stale artifacts are rejected.
- Render reports now record the PPTX, Page Spec, and per-slide PNG hashes so evaluation cannot silently reuse an earlier render.

## [2.4.0] - 2026-09-24

### Added

- `audit_page_content.py` compares hash-bound visual transcriptions with confirmed Page Spec text and explicitly required visible values. Incomplete or stale observations cannot pass its strict gate.
- `plan_deck_update.py` snapshots approved page and style-reference hashes, then reports slides to reuse, review or regenerate after content, order or style changes.
- Optional per-slide `required_visible_values` captures chart labels and other facts that must be readable in the final image.

## [2.3.0] - 2026-09-24

### Added

- `render_deck.py` renders every PPTX slide using PowerPoint or LibreOffice/Poppler, producing numbered PNGs, a review sheet, and a JSON report. With Page Spec it adds source/render/difference comparison, including historical `revision` references.
- Optional structured `style.tokens` in Page Spec records palette, typography, layout, image treatment and selected reference images; new tasks use it while older specs remain valid.

### Changed

- Raster text overlay fails instead of exporting a page when text exceeds its box. Documentation and skill steps now route image and editable PPTX through the same rendering review tool.

## [2.2.3] - 2026-09-23

### Fixed

- Windows 刚使用完虚拟环境时可能短暂锁定技能目录；安装器在目录切换时对该类错误进行有界重试，使完整安装与升级能继续完成。

## [2.2.2] - 2026-09-23

### Added

- Scene 图表新增数值轴范围、主网格线及其颜色、坐标轴标签颜色和数据标签颜色；导出和对象审查均支持这些设置。

### Changed

- 缩短技能入口描述，保留完整流程说明在正文中。
- 发布流程覆盖清单中的文件路径，并在同一版本的打包内容发生变化时要求升版。
- 文档中的反馈入口改为仓库已开放的 Discussions。

### Fixed

- 安装器在同时检测到多个受支持客户端时不再静默优先选择 Codex；现在会要求通过 `--client` 明确指定目标，避免安装到错误的 Skill 目录。
- 安装器现在也能发现旧 Codex 技能目录中的 `image-ppt`，在安装新名称后给出迁移提示。
- 安装与升级先在临时目录完成依赖安装和自检；新目录激活后再次验证，失败时恢复旧版，避免半更新状态。
- `--skip-deps` 升级不再沿用旧环境的 `.skill-python` 路径；CI 增加真实隔离安装与升级检查。

## [2.2.1] - 2026-09-20

### Changed

- 统一 GitHub 与技能元数据定位：以大学生竞赛 PPT 为重点，同时保留学术汇报、论文答辩、项目路演、课程展示、电影质感 PPT 与图片转可编辑 PPT 等通用场景。
- README 重点赛事补充全国大学生交通运输科技大赛（交科赛），并继续覆盖挑战杯（大挑/小挑）、中国国际大学生创新大赛、三创赛、正大杯和大创等场景。
- 中英文 README、SKILL.md、Agent 元数据与 manifest 同步更新；新增交科赛和课程展示相关触发词。


## [2.2.0] - 2026-09-20

### Changed

- 项目品牌由 image-ppt 升级为 **SlideMuse**；GitHub 仓库同步更名为 `helloo1568/slidemuse`，旧地址由 GitHub 重定向兼容。
- Skill 正式调用名改为 `$slidemuse`，并同步 README、OpenAI Agent 元数据、使用指南与发布包命名。
- README 首屏增加 30 秒安装入口，优先引导用户让 Agent 自动执行安装器。

### Added

- 强化 `install.py`：自动识别 Codex / Claude Code / OpenCode，创建隔离虚拟环境、安装依赖、运行自检，并安全提示旧 `image-ppt` 安装目录。
- 增加安装器 dry-run 测试，确保 Codex 默认安装路径与新 Skill 名保持一致。

## [2.1.1] - 2026-09-18

### Fixed

- 风格阶段默认一次调用直接生成一套缩略总览，正常四套四次；新增本地缩略图排版工具，利用已有图片或明确裁切框完成缩放、网格和页码，不再为排版重复生图。
- 风格预览明确使用横向缩略网格，禁止纵向整页长图；新增当前四套候选清单与结构验证，阻止竖图、缺图、重复方案和将修正稿误计成额外方案。网格与文字内容仍需视觉核验。
- 图片版导出支持直接读取 Page Spec，仅按批准清单与页序合并，沿用画布比例，避免目录中的旧稿混入；验证失败保留既有输出。
- Page Spec 交付验证拒绝重复图片路径与错误画幅，允许单像素取整误差并应用 EXIF 方向。
- 可编辑性审查补齐图片位置、尺寸、裁切、翻转，以及嵌套组合的父子坐标变换和旋转检查。
- 文字兜底保留完整非文字主体，避免在 Step 2 提前移除 Step 3 才需拆分的素材。
- 统一内容代定授权后的继续规则；四套风格总览支持短稿、单页和任务指定比例。

### Changed

- 新增变更与恢复规则及规格记录：保存基准快照、版本和授权差异，按修改范围回退状态并使受影响产物失效。
- 中英文作品集统一为单列等宽大图，保持原始宽高比；取消双列缩略图与单张展开大图混排。
- 在中英文首页、应用场景和技能元数据中补充竞赛 PPT、电影质感 PPT、创新创业路演、学术汇报及图片转可编辑 PPT 等相关关键词。
- 重设计中英文 GitHub 首页：品牌横幅、项目徽章、作品画廊、六项核心优势、三步流程与可复制的上手提示。
- 将详细流程与技术命令整理到中英文使用指南，保留能力边界、验收方法和来源说明。

### Added

- 记录 2026-09-18 三页蓝图实战验收：133 项测试、PowerPoint 实际渲染、24→30 图表与工作簿更新、独立终端移动，以及 Scene 图表外观后处理的现有限制。
- 增加挑战杯两类赛事、中国国际大学生创新大赛、三创赛和正大杯的具体应用场景、常见搜索词及官方来源链接。
- 新增 SVG 品牌横幅和双语贡献指南，并将首页引用的新资源纳入分发清单。
- 在中英文 README 首屏增加两套真实作品展示，并将安全页面预览图纳入仓库。
- 红金案例作品集收录第 2–4 页。
- 作品集图片改用源页面的 1672×941 像素尺寸，不再生成缩小版。

### Removed

- 删除旧版历史视觉素材、可编辑示例 PPTX、示例场景及其 README 展示。

## [2.1.0] - 2026-09-16

### Changed

- 将 Step 1 拆为“内容大纲确认”和“风格方案确认”两个硬门禁；未确认内容时不得生成风格总览。
- 明确四套方案的确定性豁免：严格沿用指定参考、明确跳过预览或明确授权代选，Agent 不得自行推断。
- Step 3 改为 Page Spec 提供语义事实、页面图片提供视觉事实；已确认文字和数据不再通过 OCR 重新猜测。

### Added

- Page Spec v1、JSON Schema、示例和验证脚本，记录准确内容、来源、稳定元素 ID、原生/图片意图、位置提示与页面图片状态。
- Page Spec 的 Schema、唯一 ID、连续页码、画布边界、路径约束和交付图片测试。
- CI 增加 Page Spec 示例验证。

## [2.0.1] - 2026-09-16

### Changed

- 将入口规范为唯一三阶段流程：内容提炼与四套幻灯片浏览视图 → 图片版逐页生成 → 经明确授权后的可编辑 PPTX 还原。
- 恢复硬状态机与五项需求门禁；普通任务表达不再被解释为允许自主推断、代选或跳步。
- Scene v1、分层素材和原生对象编译固定为第三阶段能力，不再作为绕过图片版的“编辑优先”替代路线。
- 规范项目定位与平台说明：最佳推荐 Codex + GPT Image 2.5，其他 Agent 调用其自身生图/编辑能力；本地脚本不冒充图像后端。
- 同步更新制作规格、阶段提示词、中英文 README、技能元数据和模型使用说明。

### Compatibility

- 保留 2.0.0 的 Scene v1、原生编译、素材裁剪、审查脚本和文件格式，不影响已有 scene.json。
- 已有页面图片/扫描 PDF 的可编辑还原可按明确请求直接从第三阶段开始；已有可编辑 PPTX 的普通修改不进入本流程。

## [2.0.0] - 2026-09-15

### Changed

- 默认改为编辑优先：先规划原生信息，再生成独立视觉素材；图片版仍可单独使用。
- 移除普通请求强制确认四项需求及四轮风格门禁；用户要求风格选择时继续等待选型。
- 更新 GPT Image 2.5 Sunburst / Flare 指南，区分宿主工具与直接 API，不假定工具支持指定模型。
- 基于 PPT Master 等项目的公开方法补齐分层重建、背景清理、稳定坐标和逐元素验收规范。

### Added

- Scene v1 JSON Schema 与原生 PPTX 编译器，支持文字、形状、线/箭头、嵌套组合、独立图片、表格、五类图表及内嵌数据工作簿。
- 素材裁剪与可选遮罩工具，记录来源、实际 bbox、透明度与文件哈希。
- 可编辑性审查，检查原生对象、内容、数据、几何、层级、素材和原图残留。
- 三页可运行场景、PowerPoint 导出的示例与预览、重建与调研参考文档。
- 原生对象往返、编辑数据、错误场景、alpha、裁剪与兼容性测试；Windows/Linux CI。

### Compatibility

- 原有 build_image_ppt.py / overlay_text.py 命令和示例继续可用。
- 新脚本增加 jsonschema 依赖，要求 Python 3.10+。
- 本地脚本不自动识图、执行 OCR、调用生图 API 或推断隐藏信息；宿主 Agent 完成识别和生图。
- 复杂插画是独立可替换图片，不宣称所有像素或曲线均已原生化。

## [1.5.0] - 2026-09-05

### Fixed

- `build_image_ppt.py`：`--fit cover` 不再把图片以负坐标溢出画布，改为整页放置 + 居中裁剪。放映效果不变，但 PowerPoint 编辑视图里不再出现挂在画布外的图片。
- `build_image_ppt.py`：自动应用 EXIF 方向信息，带旋转元数据的照片不再出现宽高比计算错误。

### Added

- `build_image_ppt.py`：新增 `--max-width` 与 `--jpeg-quality`，嵌入前等比缩小 / 重编码 JPEG，大型图片版 PPT 的体积可降低一个数量级；透明图片会先合成到 `--background` 指定的背景色。
- 新增 `scripts/overlay_text.py`：按 JSON 规格将准确文字确定性叠加到背景图上（百分比坐标、自动换行、对齐、行距、加粗、纯色页），作为生图模型文字不可靠时的兜底，对应 SKILL.md Step 2 的混合制作方式。
- 新增 `tests/` pytest 测试套件（20 个用例）与 GitHub Actions CI（ruff lint + pytest，Python 3.10–3.13 矩阵）。
- 新增 `CHANGELOG.md`、`requirements-dev.txt` 与 `examples/overlay-spec.example.json`。

### Changed

- `build_image_ppt.py`：页面背景改用幻灯片背景填充替代整页矩形，减少编辑时可误选中的形状；图片形状以源文件名命名，便于在 PowerPoint 中识别与导航。
- 中文 README 效果展示补齐缺失图片并改用仓库内相对路径，不再依赖外部 CDN 热链。
- `manifest.yaml` 版本升至 1.5.0，文件清单与仓库实际内容同步。

## [1.4.0] 及更早

见提交历史。
