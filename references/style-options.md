# 四套六宫格风格预览

仅用于未确定风格或用户要求比较的任务。已经指定风格或模板时直接按 Prompt 2 制作，除非用户明确要求比较。

用同一组页面比较四种视觉方向。每套由图像模型一次生成一张 16:9 总览，内排 3 列 × 2 行。每个缩略页等大、完整、保持 16:9，标出实际页码。

## 选取代表页

- 总页数达到 6 页时，选 6 张有代表性的页面，按原页序放入六宫格。尽量覆盖封面、正文、数据或证据、流程或对比、案例、结论等实际存在的页型。
- 总页数少于 6 页时，把全稿按页序放入前几格，其余格留白。
- 四套沿用同一组页码、页型、标题、关键数据、核心内容和信息层级。优先展示配色、字体、材质、版式和图形语言的差异，每套内部使用统一的视觉系统。缩略页保留正文、图示和证据各自的位置，细部可在正式页核对。

## 生成与展示

- 按 [Prompt 1B](prompts.md#prompt-1b四套风格预览)调用已获授权的模型，保存 01–04 的原图、名称和调用记录。四套正常共四次生图，返修沿用原编号，只处理有问题的方案。
- 给每张总览写入编号和名称。在同一条消息展示四套对比图，并提供 01–04 四张独立总览的查看入口，让用户能放大查看各页缩略图。用户按编号、名称或附件选择。
- WorkBuddy 用下方命令生成 `styles/compare-4-styles.png` 和同名 HTML。一次调用 `present_files`，在 `files` 中依次传 `html_preview` 的绝对路径和配套 PNG 路径。面板打开时可从 `previewed` 核对回执。面板未打开时，可用同一张 PNG 查看对比。只有备用 PNG 已生成且回执显示本次未附上它时，才单独用 `present_files` 补发该 PNG。四张独立总览的查看入口放在消息里。
- 把用户选中的独立总览及编号、名称写入 `style.tokens.reference_images` 的首项、`style.option` 和 `style.choice`。风格确定后进入逐页高清制作。

```sh
python slidemuse.py style-overview --compare styles/01.png styles/02.png styles/03.png styles/04.png styles/compare-4-styles.png --html
```

`01.png` 等文件是用 `--option` 和 `--name` 标注的独立总览。对比图以 2×2 排列四套总览，HTML 内嵌同一张 PNG，可离线打开。

## 从选中图保留真实视觉参考

打开 `style.tokens.reference_images[0]` 中的实际文件，从选中的六宫格选一张能代表风格的缩略页，量取像素框并按原比例裁出。参考图用于继承选中的风格，正式页按目标画幅单独生图。已有独立风格卡可用 `--style-sample`，用户明确锁定的独立页面可直接沿用，或用 `--single-page` 登记。

```sh
python slidemuse.py style-reference work/page-spec.json --box 100 150 448 252 --output styles/02-reference.png
```

用实测值替换示例坐标。相对输出路径按 Page Spec 所在目录解析。工具登记 `style.generation_reference`，记录源图、裁切框、参考图及哈希。选定方案或源图变化时，按当前选中图重新登记。

主 `produce request` 与完整后端 `generate prepare --page-spec` 共用这一参考。每页提供当前页和同一视觉基准，并实际附上参考图。工具无法附图时，采用确实支持附图且已获授权的方式，或报告阻塞。

先完成一张代表性正式页，与参考并排核对配色、字体层级、背景、图形语言、留白和版式。用 `style_consistency` 记录观察与参考身份，校准通过后继续其余页面。

## 本地重排

用本地工具为总览加编号和名称，并以原比例缩放。原图另存，PNG 中的编号和名称供 Page Spec 核对。

```sh
python "<skill-dir>/scripts/build_style_overview.py" "<work>/styles/02-original.png" "<work>/styles/02-建筑图册.png" --option 2 --name 建筑图册
```

需要 4K 预览画布时，标注命令可加 `--width 3840`。`pixels` 是画布尺寸，`source_pixels` 是原图尺寸。较小原图以原像素居中展示。

总览的排列、裁切或尺寸有误时，用 `build_style_overview.py` 将已有的单页图或实测裁切区域重排成 16:9 的 3×2 总览。

使用旧总览或长图时，先查看图片，再在 EXIF 校正后的坐标中实测每张完整页的 `[x, y, width, height]`。裁框应包含页面文字、图表和页脚。

在任务目录保存如下 `overview-layout.json`，其中坐标仅为格式示例，执行前换成实测值：

```json
{
  "title": "02 · 建筑图册",
  "width": 1600,
  "height": 900,
  "slide_aspect_ratio": [16, 9],
  "require_native_aspect": true,
  "slides": [
    {"slide_id": "s01", "file": "styles/initial.png", "box": [0, 0, 1600, 900], "label": "01"},
    {"slide_id": "s02", "file": "styles/initial.png", "box": [0, 920, 1600, 900], "label": "02"},
    {"slide_id": "s03", "file": "styles/initial.png", "box": [0, 1840, 1600, 900], "label": "03"}
  ]
}
```

独立单页可省略 `box`，可用 `font` 指定本地字体。布局 JSON 中使用其目录内的相对路径，导出到新文件。确需替换先前的导出时可用 `--overwrite`。

```sh
python "<skill-dir>/scripts/build_style_overview.py" "<work>/overview-layout.json" "<work>/styles/01-sorter-local.png"
```

输出后打开查看。需要加入四套对比图时，给重排结果补上原编号和名称。
