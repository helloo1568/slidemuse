**默认不生成人物。** 四套风格预览、首张试做、正式页、单图、组件和返修都遵守。用实物、场景、图表或工作成果说明内容。团队页保留姓名、职务、分工等原文。不要为填满版面添加头像、剪影、背影、路人、人形图标、手或身体局部。检查背景、屏幕和反光处，发现误画只修受影响的图。参考模板有人、正文提及角色、团队介绍、授权代拟或确认画风均不算要求画人。只有明确仿版且人物是画面主体、用户还没决定时，才合并问一次保留人物还是换成符合主题的物件。已明确保留、替换或只参考画风时不再问。

仅当用户明确要求新画人物时，按其指定的页和范围画。把该句原话记到相应页的 people_request，整套明确要求时才写到文稿顶层，某页关闭用 false。指定保留的真实照片直接使用原件，原样还原沿用原图，不新增或重画人物。旧稿续作先检查旧的画面要求，清理冲突后重新准备出图任务，保留已通过的无关页面。

## 豆包任务模式看图选风格

- **默认提供四套六宫格。** 按生图接入（guide provider）运行 `generate preview`。当前工具用 `--export-plan`，外部接口按许可执行。每套独立生成一张横版 16∶9 总览，3 列 × 2 行，共 4 张。每格是一张完整的横版缩略页。四套使用同一组代表页、原页序、标题、关键数字和信息层级。总页数不足 6 页就全部放入，其余格留空。不同方案展示不同构图、字体、材质与图形语言，保持每套内部统一。
- 对照原稿逐格核实，运行 `gallery --check-layout`，比较相同位置的正文页。展示一张 2×2 对比图、四张独立六宫格和离线放大页。选择完成后只取选中方案的一格作为风格参考，禁止把整张拼图交给正式页模型。
- **先发图片，不弹文字选项。** 有 present_files 或等价的附件工具时，先发送“四套风格.png”，再发 01.png 到 04.png，并附“放大查看.html”。有图片消息能力时直接内嵌四图。助手自己看到了图片、写好了网页、调用了打开命令，都不能证明用户已看到。
- 没有可验证的展示结果时，补发能打开的 PNG 附件和离线网页，等用户说看到或看图后指明编号。只发文件路径、只列名字、只弹选择框都不算。用户说看不到时立即补图，不继续制稿。
- 用 `display` 登记本轮真实附件回执或用户确认看到图的原话。随后用普通对话说“看完图片，直接回复喜欢的编号或名称即可。”若没有附件回执，可提示用户在放大图里点“复制选择”，把结果贴回对话。用户已看图并选择就不再问。用 `select` 写本人原话及唯一选择。换图必须重发。不要代造回执。

需要比较时，先按生图接入（guide provider）准备 styles.json，使用所选工具完成四张六宫格，保留原图及 grid.json。选用当前工具时先生成各套任务单。

```sh
python "<技能目录>/scripts/slidemuse.py" generate preview --draft ./draft.json --styles ./styles.json --out ./previews --export-plan
```

按 01 至 04 的顺序分别核对每格页码、标题、数字、核心内容和画风。确认无误后生成附件。风格名与 styles.json 的实际名称一致。

```sh
python "<技能目录>/scripts/slidemuse.py" gallery ./styles --grid ./previews/grid.json --images ./previews/01.png ./previews/02.png ./previews/03.png ./previews/04.png --names 深海蓝图 工程白皮书 纪实摄影 东方青绿 --check-layout --cache ./cache
python "<技能目录>/scripts/slidemuse.py" preview ./styles
```

打开 layout 目录中的版面规划.html，在独立阅读和现场投影之间切换，逐页看原文、实际行数、版面、字体和拆分建议。没有插图时保留预估图幅。已有无字图片时给 plan 加 `--artwork ./figures`。检查 layout_plan.composition 里的 side_pages、fixed_sides 和 advice。pilot 是建议先核对的正文页。排版用本机可用字体测量，plan 不会替用户改稿或自动增加页数。字体未安装或缺字时检查替代字形，禁止从参考文件里私自安装字体。

gallery 核对三列两行、等大横向页幅、留白、重复页和套号，按原页码加注并生成 2×2 对比图。--check-layout 按原页码逐格比较四套正文页的文字分布。查看 observed_layout.content_cells 的 basis。body 表示有正文可测，subheadings 表示只能按小标题判断，unknown 需要放大原图确认。same_side_pages 列出四套都偏向同侧的页，保留用户指定的位置。观察每张原图中的排版变化。自动边界有偏差时用 `--boxes ./boxes.json`，按套号字符串 01 到 04 为键，只为需要校正的套填写六个按行排列的原图像素框，每个框是左、上、宽、高组成的整数数组。优先用现有图片校正。单页不能当作六宫格，禁止把同一页重复填充。程序检查几何和文件一致性，实际内容由制作者逐格核对。

按 present_files.files 先发对比图，再发 01 至 04 的独立总览和离线放大网页。不能只回传路径或使用问卷代替图片。

有凭据后，以下变量使用真实值。via 取 attached_png 或 inline_four 时，receipt 记录真实的附件或图片消息编号。宿主没有返回编号时，等用户明确说已看到图片，用 user_saw_images 或 opened_gallery 登记原话。放大图中可以点“复制选择”再粘贴回对话，用户同一句明确说看到了并选了编号，可引用同一句。仅回复编号且没有展示凭据时，先确认用户看到的是本轮图。单有“生成成功”不算。回复有歧义时先补图或澄清。

```sh
python "<技能目录>/scripts/slidemuse.py" preview ./styles
python "<技能目录>/scripts/slidemuse.py" display ./styles --id "本轮实际的 preview_id" --via "真实展示渠道" --receipt "原始回执或本人原话"
python "<技能目录>/scripts/slidemuse.py" select ./styles --number "实际编号" --reply "用户原话"
```

select 从已选的无编号原图里取一张完整缩略页。默认选计划中的参考格，可用 `--slot 3` 指定有内容的格子，也可附 `--box 左 上 宽 高` 填原图实测像素。不要把编号栏、别的页面或空格放进参考图。将返回的 number、name、visual_spec 分别写入 draft.json 的 style.option、style.choice、style.visual_spec，style.decision 设为 selected，保留已确认的原文与素材。选图变化后重新 prepare。

```sh
python "<技能目录>/scripts/slidemuse.py" prepare ./draft.json ./jobs --gallery ./styles
```

## 视觉设计与按内容排版

整套共用颜色、笔触和字体。按各页 layout.art_direction.instruction 配合实际图文框安排主景。需要对照时保持两图同尺度，需要说明步骤时让动作按先后展开。底部通栏只放已测量且完整放得下的原文，数值、单位和对应条件放在一起。不要自行画出材料里没有的尺子、刻度或参数。

四套预览各自检查 style_review.within_sheet 提到的连续格子。放大核对图形轮廓、镜像和阅读顺序，再比较不同套的同一页。缩略图只用于选画风。正式页从原稿取全文，逐页核对图上实际文字。缩略图里的额外小字、数字、刻度不得进入正式稿。

四套六宫格比较同一组代表页，分别观察题字、画面主次、正文留白和图文位置。先展示真实图，再按用户原话登记。采用 select 返回的 style 或 record_style 返回的 suggested_style，保留用户已指定的颜色。sampled_colors 只取自选中的参考单格，颜色不稳定时可能为空。用户指定色可写在 style.colors，paper、ink、title、sub、accent 分别代表背景、正文、标题、小标题、强调色，使用 #RRGGBB。指定色与背景过近时先看实际效果，不能擅自换色。

按原文分节，用实际图片的宽高比填写 layout.figure_ratios。二至四节各配一图时可比较每图在所属小节上方的排法。只有明确指定这种排法时才锁定 layout.composition 为 aligned。看 layout.balance 的列宽和行数，长段可以占更宽的栏。复核数字范围、单位与比较条件是否读得连贯。排不下时调整图幅或分节，保留已确认正文。

实际成图后看每页的 appearance。按标出的行号检查正文是否贴边或被底纹遮挡，再对照整套内页的标题和正文字高。没有足够的识字结果时回看原图。程序的测量值不能代替用户对画风的选择。
