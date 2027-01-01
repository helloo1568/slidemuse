<div align="center">

# SlideMuse

**从文稿生成幻灯片，把已有页面还原成可编辑 PPTX。**

给一份 PDF、论文或笔记，生成风格统一的图片版 PPT。<br>
已有幻灯片截图？可将文字、表格与独立图件还原为能在 PowerPoint 里直接修改的对象。

[![Version](https://img.shields.io/badge/version-5.0.0-79e9d1?labelColor=14243c)](CHANGELOG.md)
[![CI](https://github.com/helloo1568/slidemuse/actions/workflows/ci.yml/badge.svg)](https://github.com/helloo1568/slidemuse/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-f2c98a?labelColor=14243c)](LICENSE)

**已被 [Agentic Awesome Skills](https://github.com/sickn33/agentic-awesome-skills) · [VoltAgent / Claude Code Skills](https://github.com/VoltAgent/claude-code-skills) · [Awesome AI for Science](https://github.com/ai4s-research/awesome-ai-for-science) 收录。**

**简体中文** · [English](README.en.md)

**5.0 全面开源**　[下载安装包](https://github.com/helloo1568/slidemuse/releases/latest) · [本地使用](docs/本地引擎.md) · [选版源码](scripts/engine/layout_selection.py) · [全部操作指引](https://github.com/helloo1568/slidemuse/tree/main/references/local) · [待更新清单](docs/待更新清单.md)

原 4.23.0 的制作能力已并入本仓库。写稿指引、选版、识字和可编辑还原都在本机运行，无需激活或连接专用服务。

[优秀作品](#showcase) · [可编辑展示](#editable) · [竞赛答辩](#competition) · [快速开始](#quick-start) · [使用指南](docs/guide.md)

</div>

<div align="center">

<a href="https://fyai.uk/?utm_source=github&utm_medium=readme&utm_campaign=slidemuse"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/sponsor/fengyun-ai.jpg" alt="风云AI" width="72"></a>

**本项目由 [风云AI](https://fyai.uk/?utm_source=github&utm_medium=readme&utm_campaign=slidemuse) 赞助** · [两步接入生图](docs/fyai-quickstart.md)<br>
制作新页面可沿用现有工具，也可接入风云AI。只还原已有页面，无需配置生图。<br>
生图参考价 **0.02 元/张** · GPT 调用低至 **0.08 倍率** · 实际费用以控制台为准

</div>

<a id="showcase"></a>

## 优秀作品展示

14 套作品，共 186 页。点击海报可放大查看，展开下方目录可浏览其余 9 套。

<table>
<tr>
<td width="50.0%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-04-songjian.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-04-songjian.webp" alt="松间集 · 山居民宿品牌提案 · 14 页" width="100%"></a><br>
<strong>松间集</strong><br><sub>山居民宿品牌提案 · 14 页</sub>
</td>
<td width="50.0%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-09-tingxin.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-09-tingxin.webp" alt="听芯智检 · 工科竞赛答辩 · 20 页" width="100%"></a><br>
<strong>听芯智检</strong><br><sub>工科竞赛答辩 · 20 页</sub>
</td>
</tr>
</table>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-05-juli.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-05-juli.webp" alt="聚力攻坚，乘势而上 · 个人年终工作总结 · 18 页" width="100%"></a><br>
<strong>聚力攻坚，乘势而上</strong><br><sub>个人年终工作总结 · 18 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-01-jinzhi.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-01-jinzhi.webp" alt="锦织金陵 · 南京云锦文化汇报 · 15 页" width="100%"></a><br>
<strong>锦织金陵</strong><br><sub>南京云锦文化汇报 · 15 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-06-tide-notes.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-06-tide-notes.webp" alt="Tide Notes · 海岸写生手记 · 英文 · 15 页" width="100%"></a><br>
<strong>Tide Notes</strong><br><sub>海岸写生手记 · 英文 · 15 页</sub>
</td>
</tr>
</table>

<details>
<summary><strong>再看 9 套作品 · 空间设计、职业规划、插画与更多风格</strong></summary>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-10-muxu.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-10-muxu.webp" alt="木序 · 创新工作室空间设计 · 15 页" width="100%"></a><br>
<strong>木序</strong><br><sub>创新工作室空间设计 · 15 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-03-shuhai.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-03-shuhai.webp" alt="书海寻路，以智为灯 · 大学生职业规划大赛 · 14 页" width="100%"></a><br>
<strong>书海寻路，以智为灯</strong><br><sub>大学生职业规划大赛 · 14 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-11-meigui.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-11-meigui.webp" alt="玫瑰来信 · 复古插画成长手记 · 12 页" width="100%"></a><br>
<strong>玫瑰来信</strong><br><sub>复古插画成长手记 · 12 页</sub>
</td>
</tr>
</table>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-02-meikai.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-02-meikai.webp" alt="梅开两盏 · 白瓷对杯设计提案 · 12 页" width="100%"></a><br>
<strong>梅开两盏</strong><br><sub>白瓷对杯设计提案 · 12 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-07-vesper.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-07-vesper.webp" alt="Vesper · 复古版画作品集 · 英文 · 10 页" width="100%"></a><br>
<strong>Vesper</strong><br><sub>复古版画作品集 · 英文 · 10 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-12-yihu.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-12-yihu.webp" alt="一湖四时 · 青绿水墨湖畔手记 · 6 页" width="100%"></a><br>
<strong>一湖四时</strong><br><sub>青绿水墨湖畔手记 · 6 页</sub>
</td>
</tr>
</table>

<table>
<tr>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-14-denghuo.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-14-denghuo.webp" alt="灯火迎春 · 红金国风新春贺词 · 9 页" width="100%"></a><br>
<strong>灯火迎春</strong><br><sub>红金国风新春贺词 · 9 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-08-halos.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-08-halos.webp" alt="Halos · 落日光晕 · 英文 · 16 页" width="100%"></a><br>
<strong>Halos</strong><br><sub>落日光晕 · 英文 · 16 页</sub>
</td>
<td width="33.3%" align="center" valign="top">
<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/work-13-bloom-fm.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/work-13-bloom-fm.webp" alt="繁花电台 · 潮流花卉视觉设计 · 10 页" width="100%"></a><br>
<strong>繁花电台</strong><br><sub>潮流花卉视觉设计 · 10 页</sub>
</td>
</tr>
</table>

</details>

<a id="editable"></a>

## 好看，也能继续编辑

先生成页面图片，再还原为可编辑的 PPTX。下面是 **Microsoft PowerPoint 和 WPS 演示** 中全选对象的截图。选框标出了可以单独修改的文字和替换的图片。

<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/editable-01-sijian-toc.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/editable-01-sijian-toc.webp" alt="《丝鉴》路演目录页：PowerPoint 全选可编辑对象实拍" width="100%"></a>

<sub>《丝鉴》路演目录页：标题、副标题、4 处椭圆图窗与分组图文均为独立可编辑对象。</sub>

<br><br>

<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/editable-03-songjian-brand.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/editable-03-songjian-brand.webp" alt="《松间集》第 7 页，WPS 演示中选中的品牌拼贴图、图标和文本框" width="100%"></a>

<sub>《松间集》第 7 页「品牌提案」—— 中央拼贴图和两侧的 4 个图标可单独替换，各栏的标题和正文可分别修改。</sub>

<br><br>

<a href="https://github.com/helloo1568/slidemuse/blob/main/docs/assets/portfolio/editable-04-juli-duties.webp"><img src="https://raw.githubusercontent.com/helloo1568/slidemuse/main/docs/assets/portfolio/editable-04-juli-duties.webp" alt="《聚力攻坚，乘势而上》第 5 页，WPS 演示中选中的组合图和岗位职责文本框" width="100%"></a>

<sub>《聚力攻坚，乘势而上》第 5 页「我的岗位职责」—— 左侧组合图可整体替换，右侧 3 项职责的标题和正文可分别修改。</sub>

[了解可编辑对象](docs/guide.md#每个元素可编辑是什么意思)

<a id="competition"></a>

## 竞赛答辩，讲清创新、技术与成果

把项目书、论文、调研报告与赛事要求交给 SlideMuse，围绕问题、方案、创新与验证组织答辩页面：

- **内容组织**：结合赛事要求与现有材料，安排问题、方案、创新与验证的叙事顺序。
- **图解表达**：用技术路线、系统架构、方案对比和数据结果，支撑项目的核心结论。
- **现场讲述**：按汇报时长安排逐页内容，按需提供讲解提纲、讲稿与演讲备注。

[查看完整赛事与答辩场景](https://github.com/helloo1568/slidemuse/blob/main/docs/competition-scenarios.md)

<details>
<summary><strong>展开 / 收起 36 项适用赛事与答辩场景目录</strong></summary>

| 赛事 / 场景 | 可组织的汇报内容 |
| :--- | :--- |
| [中国国际大学生创新大赛](https://hudong.moe.gov.cn/srcsite/A08/s5672/202607/t20260731_1445670.html) | 项目痛点、创新方案、应用验证、团队与发展规划。 |
| [“挑战杯”中国大学生创业计划竞赛](https://www.tiaozhanbei.net/focus) | 用户需求、产品方案、市场分析、商业模式与实施计划。 |
| [全国大学生电子商务“创新、创意及创业”挑战赛](https://www.3chuang.net/) | 电商场景、创意方案、运营实践、项目成果与商业价值。 |
| [iGEM 国际基因工程机器大赛](https://igem.org/) | 项目背景、生物设计（Parts）、实验与建模证据、安全伦理、Human Practices 与团队协作。 |
| [霍特奖 Hult Prize](https://www.hultprize.org/) | 社会问题定义、方案与商业模式、impact 量化、团队执行力与 pitch 表达。 |
| [微软 Imagine Cup](https://imaginecup.microsoft.com/) | 技术实现与 AI 应用、产品可用性、市场与团队、Demo 完成度。 |
| [“挑战杯”全国大学生课外学术科技作品竞赛](https://www.tiaozhanbei.net/focus) | 研究问题、技术方法、创新点、实验结果与应用价值。 |
| [中国大学生计算机设计大赛](https://jsjds.blcu.edu.cn/) | 作品定位、功能演示、技术实现、难度与工作量、现场问答。 |
| [中国软件杯大学生软件设计大赛](https://www.cnsoftbei.com/) | 6 分钟讲清赛题理解、架构设计、功能演示、代码与文档质量；预留 4 分钟问答。 |
| 中国大学生服务外包创新创业大赛 | 企业命题契合度、产品完成度、商业模式与落地数据、Demo、团队分工。 |
| [全国大学生信息安全竞赛（作品赛）](http://www.ciscn.cn/) | 技术创新性、系统实现与现场演示、实战或应用价值、答辩。 |
| [全国大学生集成电路创新创业大赛（集创赛）](https://univ.ciciec.com/) | 赛题指标达成、工程实现与测试数据、产业适配性、现场评审问答。 |
| [全国大学生嵌入式芯片与系统设计竞赛](https://www.socchina.net/) | 芯片平台应用、系统集成与演示、方案文档、答辩。 |
| 全国大学生机械创新设计大赛 | 选题新颖实用、结构设计与理论方法、制作工艺与功能、实物演示与现场答辩。 |
| [全国大学生交通运输科技大赛（交科赛）](http://www.nactrans.net/) | 交通问题、方案设计、技术路线、实验或应用验证与创新价值。 |
| 全国大学生化工设计竞赛 | 工艺流程与绿色低碳、能量与物料集成、经济性分析、口头报告与两轮答辩。 |
| 世界职业院校技能大赛 | 围绕项目设计、工作流程、核心技能与主要成果组织现场讲解，结合技能操作展示实物与测试数据；辅助 PPT 按当届赛道要求制作。 |
| [全国大学生结构设计竞赛](http://www.structurecontest.com/) | 理论方案与计算书、模型制作与加载表现、现场陈述答辩、团队协作。 |
| [全国大学生节能减排社会实践与科技竞赛](https://jienengjianpai.cn/) | 能耗与排放问题、技术或社会实践方案、实测数据、减排效益核算、可推广性。 |
| [全国三维数字化创新设计大赛（3D 大赛）](https://3dds.3ddl.net/) | 数字建模与创新、工程实用性、商业或社会价值、路演与评委问辩。 |
| [全国大学生广告艺术大赛（大广赛·策划案类）](https://www.sun-ada.net/) | 品牌与人群洞察、创意与命题契合、策划案逻辑与可执行、现场提案表达。 |
| [睿抗机器人开发者大赛（RAICOM）](https://www.raicom.com.cn/) | 赛项任务完成、设计创意、PPT 答辩表达。 |
| [中国研究生创新实践系列大赛](https://cpipc.acge.org.cn/) | 技术创新、工程实现与效果、应用价值；按具体子赛、届次与阶段确定匿名要求及汇报、问答时长。 |
| [“正大杯”全国大学生市场调查与分析大赛](https://www.china-cssc.org/show-568-1912-1.html) | 调研问题、调查设计、数据分析、主要发现与建议。 |
| [全国大学生生命科学竞赛](https://www.culsc.cn/) | 科学问题、实验设计与技术路线、数据与统计学、结论可靠性、答辩问答。 |
| [中国大学生工程实践与创新能力大赛](http://www.gcxl.edu.cn/) | 任务拆解、方案对比、结构与控制设计、实测成绩、迭代改进。 |
| [中国研究生公共管理案例大赛](https://cpipc.acge.org.cn/cw/hp/8) | 案例典型性、理论框架、问题诊断、对策可行性、问答。 |
| [中国 MPAcc 学生案例大赛](http://alds.mpaccesc.ruc.edu.cn/) | 财务分析、问题诊断、方案落地、数据支撑、答辩。 |
| [IMA 校园管理会计案例大赛](https://casecompetition.imachina.org.cn/) | 管理会计工具应用、数据测算、方案可执行性、展示与问答。 |
| [CFA Institute Research Challenge](https://researchchallenge.cfainstitute.org/) | 估值模型、投资建议与目标价、行业与护城河、英文表达与问答、合规披露。 |
| [全国高校教师教学创新大赛](https://nticct.cahe.edu.cn/) | 教学痛点、创新点与课程重构、评价改革、证据链（数据与学生反馈）、推广性。 |
| [田家炳杯全国师范院校师范生教学技能竞赛](https://qgjxjn.zjnu.edu.cn/) | 教学目标与课标对应、学情分析、教学环节设计、板书与课件、课堂应变。 |
| 全国中小学实验教学说课活动 | 实验改进点、教学目标达成、安全与规范、说课表达。 |
| **大学生创新创业训练计划（大创）** | 立项答辩、中期汇报与结题答辩：项目目标、研究与实施方案、阶段进展、成果与后续计划。 |
| **论文答辩与组会汇报** | 研究问题、相关工作、方法设计、实验结果、主要贡献与后续研究。 |
| **校内或省级数模答辩、优秀论文交流** | 问题分析、假设与模型、求解方法、结果检验、灵敏度分析与模型评价。 |

</details>

<a id="quick-start"></a>

## 快速开始

**直接发 ZIP 安装**　从[发行页](https://github.com/helloo1568/slidemuse/releases/latest)下载 Slidemuse PPT 安装 ZIP，把原包发给支持注册技能并运行 Python 的助手，说“安装”即可。首次安装缺少依赖时会从软件源下载。扩展字库可按需取用，生图工具由你选择。

**从源码安装**　完整仓库还提供 60 款扩展字体和开发工具。装好后可用 `python slidemuse.py workflow --work ./deck --advance` 开始新稿。已有 Page Spec 和 Scene 项目可继续使用原命令。

将下面的话发给 **Codex / Claude Code / OpenCode / WorkBuddy / Trae / Qoder**：

```text
安装 SlideMuse，仓库是 https://github.com/helloo1568/slidemuse 。
请运行仓库自带的 install.py --with-local，注册 Skill、安装隔离依赖并完成自检。
如果检测到多个客户端，请用 --client 指定当前客户端。
```

安装后附上材料，直接说（Codex 也可使用 `$slidemuse`）：

**示例一：通用汇报**

```text
使用 slidemuse 技能，把这份报告做成 10 页项目汇报 PPT，受众是团队同事。
先给我逐页内容方案，再提供四套六宫格风格总览供我选择。
选定后制作图片版，并继续还原为可编辑 PPTX。
```

**示例二：竞赛答辩**

```text
使用 slidemuse 技能，根据这份项目书和赛事要求制作 8 分钟竞赛答辩 PPT。
重点讲清项目痛点、技术方案、创新点与验证结果，并给出逐页讲解提纲。
先给我逐页内容方案，再用同一组代表页展示四套六宫格总览供我选择。
选定后制作图片版，并继续还原为可编辑 PPTX。
```

<details>
<summary>手动安装与运行条件</summary>

需要 **Python 3.10+**；使用下面的克隆命令还需 Git。

```sh
git clone https://github.com/helloo1568/slidemuse.git slidemuse
python slidemuse/install.py --with-local
```

同时检测到多个客户端时，指定当前客户端，例如 `--client codex` / `workbuddy` / `trae` / `qoder`（国内版用 `trae-cn` / `qoder-cn`）。详见[客户端适配](docs/clients.md)与[使用指南](docs/guide.md#快速开始)。

</details>

## 从材料到交付

| 内容与风格 | 图片版 PPT | 可编辑还原（按需） |
| :--- | :--- | :--- |
| 提炼逐页内容，用六宫格比较四套视觉方向 | 逐页生成并核对，组装图片版 PPTX | 按图还原文字、形状、表格与独立图件，导出前逐页与原图对照 |
| 确定叙事与版式 | 得到完整图片和演示文稿 | 得到可继续修改的 PPTX |

## 文档与致谢

| 想做什么 | 从这里开始 |
| :--- | :--- |
| 安装、流程与配置 | [使用指南](docs/guide.md) · [客户端适配](docs/clients.md) · [生图配置](docs/fyai-quickstart.md) · [命令指南](docs/cli.md) · [Agent 技能](SKILL.md) |
| 生成、模板与还原 | [交付流水线](references/pipeline.md) · [参考模板](references/style-library.md) · [图片生成](references/generate-backend.md) · [可编辑重建](references/editable-backend.md) |
| 讲稿、图表与竞赛 | [演讲备注](references/speaker-notes.md) · [图表与数据](references/chart-reliability.md) · [竞赛场景参考](https://github.com/helloo1568/slidemuse/blob/main/docs/competition-scenarios.md) |
| 社区与历史记录 | [Discussions](https://github.com/helloo1568/slidemuse/discussions) · [贡献指南](CONTRIBUTING.md) · [更新记录](CHANGELOG.md) |

- **启发与参考（仅思路参考，未引入源码）**：感谢 [PPT Master](https://github.com/hugohe3/ppt-master)、[banana-slides](https://github.com/Anionex/banana-slides)、[PPTAgent](https://github.com/icip-cas/PPTAgent)、[baoyu-skills](https://github.com/JimLiu/baoyu-skills)、[Presenton](https://github.com/presenton/presenton)、[Paper2Slides](https://github.com/HKUDS/Paper2Slides)、[Presentation AI](https://github.com/allweonedev/presentation-ai)、[image2ppt](https://github.com/BrainChen/image2ppt)、[px-image2pptx](https://github.com/JadeLiu-tech/px-image2pptx) 及社区教程作者带来的启发，详见[来源与取舍](references/research.md)。
- SlideMuse 保留了 [codex-ppt-skill](https://github.com/ningzimu/codex-ppt-skill) 与 [image-to-editable-ppt-skill](https://github.com/ningzimu/image-to-editable-ppt-skill) 的 MIT 许可和署名。感谢 [python-pptx](https://github.com/scanny/python-pptx)、[RapidOCR](https://github.com/RapidAI/RapidOCR) / [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)。

<div align="center">

[MIT License](LICENSE) © 2026 风清云影（[helloo1568](https://github.com/helloo1568)）

</div>
