# Page Spec、Scene 与原后端操作步骤

[返回技能入口](../SKILL.md) · [命令指南](../docs/cli.md) · [流水线](pipeline.md) · [审阅面板](review-panel.md) · [文字布局](text-layout.md)

已有任务从原进度继续，保留原文件名、工作目录、授权和状态记录。新任务仅在用户明确指定这条路径时使用。需求判断、首次生图选择、付费授权、内容确认和交付验收按技能入口执行。

任务文件放到独立工作目录。用 `deck-spec.md` 保存内容稿、任务规格、授权和进度。[规格模板](deck-spec-template.md)按任务规模选用。恢复旧任务或修改已有交付时读[变更与恢复](workflow-updates.md)。

WorkBuddy 中，使用 Page Spec / Scene 流水线时，按[项目交付检查](../docs/clients.md#workbuddy-项目交付检查)配置工具钩子并从同一个目录开启任务。检查已加载后再展示风格和正式交付。直接进入完整重建后端的 Manifest 任务沿用其自有的逐页验收。

## 1. 内容方案

读取 [Prompt 1A](prompts.md)、[内容深度](content-outline.md)与[密度规则](content-density.md)。论文、政策或长报告再按需读[材料审阅](material-reading.md)。

按[内容方案](../SKILL.md#1-内容方案)自检并展示逐页文稿。确认或明确委托后再进入风格阶段。

## 2. 风格和图片版

按[需求判断](../SKILL.md#0-智能需求判断)记录执行，用户后续改变要求时只更新对应决定。始终阅读 [Prompt 2](prompts.md)，先确定下列路径。

1. 明确要求比较方案时按要求比较，在已给定的配色、品牌或风格内设计。明确要求等用户选时再等待。
2. 指定模板、示例页或沿用上一版页面时，用 `locked-reference`。按[参考模板](style-library.md)读取实际页面。已有页码直接用，未指定页码时选最能代表风格的正文页并记录，只有关键参考互相冲突或无法取得时才询问。叠加用户给出的文字约束。
3. 明确给出风格名、风格库条目或可执行的视觉指令，用 `specified` 直接沿用。不生成四套、不让用户复述或再次确认风格。按[Page Spec](page-spec.md)补齐配色、字体、网格、留白、图像处理和不同页型的布局规则。不得覆盖用户的明确要求。
4. 仅给出抽象感受、场景或排除项时，保留约束并提供四套预览。不得将示例、被否定的风格或赛项惯例当作默认风格，不预设任何固定配色。明确跳过预览用 `skipped`。委托代选则按授权自行选定，不再询问。

仅需比较时阅读 [Prompt 1B](prompts.md)与[风格预览](style-options.md)。默认给四套风格，每套一次生图，生成一张 16:9 的 3×2 六宫格总览。四套使用同一组代表页，达到 6 页时选 6 页，少于 6 页时用全稿并留空余格。保留 01–04 四张可放大的独立总览，另合成一张 2×2 便于比较。WorkBuddy 按风格预览说明打开 HTML。用户明确锁定参考、跳过预览或委托代选时，按该决定执行。

内容与风格确定后，按 [Page Spec](page-spec.md) 创建 `page-spec.json`。新材料任务用 `content_policy: "1.1"`，将实际大纲定位、获授权的内容版本及风格决定分别记录。准确上屏文案写入文字元素，来源留在工作记录。待确认状态记录在 `deck-spec.md`，`content_approved: true` 只用于获授权版本。

```sh
python "<skill-dir>/slidemuse.py" validate "<work>/page-spec.json" --strict
```

按 [Prompt 2](prompts.md)逐页调用生图模型，输出完整的正式页面。仅从六宫格选型时，用 `style-reference --box` 从该套总览实测裁出一张代表缩略页，登记为单页生成的基准。明确锁定的独立单页参考直接沿用。文字指定风格时，逐页用同一套视觉规范。先制作并检查一张有代表性的正式内容页，核对风格、信息层级、图表、留白和可读性，合格后再做其余页。除非用户要求看样，不增加确认。

沿用 Page Spec 流程时读[生成后端](generate-backend.md)，用 Codex PPT 管理逐页任务。根据实际可用且获准的执行者数量设置 `--workers N`，默认 1。宿主内置生图用默认选项，已授权的兼容 API 加 `--backend api`。需要局部合成、Prompt 2A 或已配置 WorkBuddy 的旧版项目交付钩子时加 `--local-composition`。

```sh
python "<skill-dir>/slidemuse.py" generate start "<work>/page-spec.json"
```

- 返回 `codex-ppt` 时，查看 `generate status "<work>/image-deck" --json`。先核对一张正式代表页，再按可用名额逐页执行。单助手自己执行并登记真实宿主身份，多助手按授权分派。每页 `generate dispatch` 后使用该页任务和实际附图独立出图，核对后用 `generate result --generation-record` 登记。失败用 `generate blocker`，解决后用 `generate retry`。同类失败连续两次检查可用的授权方式，保留记录，不擅自换后端。
- 返回 `produce` 时，按[局部合成和旧任务](page-production.md)使用 `produce request`、`produce compose --generation-record`、`produce refine`、`produce failure` 与逐页验收。保留原始证据和 `image_origin`，沿用该流程的组装和渲染命令。不要混用两套状态。

默认流程全部登记后运行 `generate review "<work>/image-deck" --init`，查看每张原图，填写 `content-review.json`。核对文字、图表比例、证据和 `style_consistency`，按[图表可靠性](chart-reliability.md)处理失准。检查通过后组装并实渲染。

```sh
python "<skill-dir>/slidemuse.py" generate review "<work>/image-deck"
python "<skill-dir>/slidemuse.py" generate assemble "<work>" image-deck.pptx
python "<skill-dir>/slidemuse.py" render "<work>/image-deck/image-deck.pptx" "<work>/output/image-review" --page-spec "<work>/image-deck.pages.json"
```

保留原始 `page-spec.json`。本次交付和后续重建使用已绑定审核原图的 `image-deck.pages.json`，保留原文件名和同级任务目录。

用户要求可编辑版时接着还原，其他任务交付图片版。渲染器缺失时，交付说明只报告实际完成的检查。

## 3. 按需还原可编辑版

读取 [Prompt 3](prompts.md)、[重建与分层](reconstruction.md)和 [Scene 协议](scene-format.md)。已有图片或 PDF 直接还原、复杂曲线、表格或公式、文字测量及逐页恢复时，可选[完整重建后端](editable-backend.md)。用 `charts[]` 保留原图可核验的数据图表，按图上的指标和单位选择数据。导出前运行 `rebuild run review`，逐页看原图与实际 Office 渲染，提交本轮通过的对照记录后再 `finalize`。

以 Page Spec 为语义来源、已批准页面为视觉基准。复用已知的文字、数据、来源和稳定 ID，核验未确定项并应用已授权的差异。

按[逐页重建与对照检查](reconstruction.md)先重建并实渲染一页有卡片、分栏或图表的代表内容页。以原图坐标放置对象，布局对照通过后再继续其余页。每页必须通过版式对照和对象检查，才可作为完成版交付。

还原时沿用原图的视觉主次。直接还原图片、表格密集或文字框漏检时，若已安装本地识别，按[重建后端](editable-backend.md)使用 `rebuild local-hints` 补测需要的页。核对原图和已批准文稿，保留原始措辞、符号、单位与留白。检查实际渲染的差异框及整页。

原图还原的 Scene 草稿完成后，用 [rebuild align](reconstruction.md#文字位置自动校正) 按需校正文字位置、字号、加粗、字体、行距和[多行混排、手绘下划线、变形和浮雕标题等效果](reconstruction.md#局部混排与标题效果)，使用输出的 Scene 继续交付检查。

走 Scene 路径时，按[背景与分层](reconstruction.md)优先复用对齐的干净底图。只有一张原图且已安装本地识别时，可用 `rebuild layers --auto` 提取文字和配图候选并估算背景。多页可一次传入只含本次页面的图片目录，复用文字识别和补全模型。已配置人像模型时自动按需筛选，检查 `portrait.repair`。补全成功时已有独立人像，移开核对补全图，勿重复叠加。检查去掉前景的背景，再移动对象或改字复查残影和边缘。复杂遮挡、受保护素材和未对齐的底图按各自来源规则处理。

文字、简单形状、表格和有可靠数据的图表用原生对象。照片、人物及复杂插画用可独立移动的图片。清除背景上已转为原生对象的文字和已拆主体，保留纯净背景。整页原图用于对照。合并单元格和不等行高见[表格适配](upstream-editable.md)。

配置项目钩子的 WorkBuddy 任务统一走 `workbuddy review`。样页也用单独的审阅任务进行实渲染；用画面总览或审阅面板核对。`workbuddy publish` 通过当前验收后才写正式 PPTX。以下独立命令供其他客户端或本地调试使用。

```sh
python "<skill-dir>/scripts/build_editable_ppt.py" "<work>/scene.json" "<work>/output/editable.pptx" --page-spec "<work>/page-spec.json"
python "<skill-dir>/slidemuse.py" audit "<work>/output/editable.pptx" --scene "<work>/scene.json" --output "<work>/output/editability.json"
python "<skill-dir>/slidemuse.py" render "<work>/output/editable.pptx" "<work>/output/editable-review" --page-spec "<work>/page-spec.json"
```

逐页查看 `review.png` 的基准图和实际渲染，抽查用户需要的编辑操作。WorkBuddy 在专用入口中完成逐页验收，见[客户端交付检查](../docs/clients.md#workbuddy-项目交付检查)。数据修改时同步相关占比、差额、结论和讲稿，[数据依赖](data-bindings.md)可辅助；依赖未声明时仍需实际核对。局部修改复用有效页面，保留原版与失败记录。讲稿需求见[演讲备注](speaker-notes.md)。

## 项目交付文件

图片版附有序图片及 Page Spec，Scene 重建附 Scene、素材和对象检查结果，完整重建后端附对应 Manifest、任务记录和预览。辅助文件与原文件留在任务目录，便于恢复。
