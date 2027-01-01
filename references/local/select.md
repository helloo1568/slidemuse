[人物保留与替换](shared/people.md)

## 豆包任务模式看图选风格

[六宫格展示与选择记录](shared/gallery.md)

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

[画风、配色和分栏核对](shared/style.md)
