### 逐项试改和交付

有些文字框和图件的范围会重叠。试改证据不够时，程序会把互不重叠的对象分组，自动在新副本里单独试改。对照页可选“单独试改”查看结果。核对改动确实可见，且旁边未指定的内容保持原样。若改后只看到旁边对象在变，先检查遮挡、重复底图和分层关系，修复后再交付。试改仅使用副本。

`build` 前先核对缺项，防止整套只转文字。默认在 `build` 命令末尾加 `--inspect-out ./check1`。该目录与候选目录都要用新路径，彼此不能包含。检查结果见 `inspection`，通过后仍要查看还原对照并据实填写逐页记录。没有可用放映程序时只保留待核对候选。已有放映过的候选需要单独复查时，运行 `python "<技能目录>/scripts/slidemuse.py" inspect ./v1 ./recheck1`，不必重做候选。存档时指定本次实际核对的目录。

在同一任务目录中运行 `image-check` 与 `scan`，两条命令都用 `--cache ./cache`。已有任务沿用实际的识字目录。未指定时，默认使用各自输出目录上一级的识字缓存。更换过图片的页会按实际像素重新识别。核对正文、图件、箭头和数据时使用本次清单，段落编号变化时按原文和位置重新确认。

用下列命令可另查已有 PPTX。已有 scan 目录时用第二行，对比本次原图和实际分拆决定。只查看文件内部对象时可省略 --spec 和 --project。

```sh
python "<技能目录>/scripts/slidemuse.py" objects ./稿件.pptx --spec ./result/image-deck.pages.json
python "<技能目录>/scripts/slidemuse.py" objects ./v1/candidate.pptx --project ./scan --out ./对象核对.json
```

`text_only_pages` 是只有文字对象可改的页。原图确实纯文字时可保留。结合 `issues`、`retained_pages` 和每页实测对象判断。全页背景不算独立图片。原生图表需能核实工作簿。结构检查不能替代 inspect、实际放映或试改。核对节点和标签一起移动，图片移开后无原件残影，表格单元格、图表数据修改后可重开。按页修复，不要反复生图。

交付时先发通过验收的文件，简短说清可改的文字、可替换图件、能改数据的表图和保留项。只得到部分还原时标清页码与范围。未通过检查的只能称候选稿，不能改名绕过发布。

## 制作候选稿与实际试改

```sh
python "<技能目录>/scripts/slidemuse.py" build ./scan ./v1 --backend auto --rounds 2 --inspect-out ./check1
```

可先对最难一页试做。画面结构正常后再处理整套。候选稿中各页文件夹保留原图、去字底图、清除范围与分离素材，candidate-render 是真实渲染。inspect 输出“还原对照.html”、inspection.json 和 probe 下的试改副本。表图要核对数值、原点、柱长、单位和数据工作簿。实际试改会修改一处代表文字，移动或替换独立图片，改动原生表格或图表数据，再保存重开并渲染。外部已有稿可以单独运行 `python "<技能目录>/scripts/slidemuse.py" probe ./稿件.pptx ./试改`，需要指定替换图时用 --replacement。

打开对照页和高分辨率原图。先查自动提示与局部差异，再检查其余区域。注意旧字暗影、移走后还有一张图、擦掉徽标、照片下错图注、单位串列、末字单挂和符号方向。修正时只改有问题的页，再用新的输出目录。运行 `python "<技能目录>/scripts/slidemuse.py" build ./scan ./v2 --reuse ./v1 --backend auto --rounds 2 --inspect-out ./check2`，沿用同版、同设置下未改页的图层和校准，整套仍会重新渲染并自动试改。已有本轮检查结果时，无须再运行 inspect。遇到渲染中断且程序返回了恢复目录，用该目录替换 --reuse 后的路径。不要修改候选目录或验收证据绕过检查。

核对结果要和本轮候选稿配对。初稿使用 v1 和 check1，修订稿使用 v2 和 check2。下方存档示例以初稿为例，修订后同时替换两个目录。在本轮核对目录的 review.json 里逐页记录 observations，写出实际看到的特征、偏差与接受依据。核对正确后将 words_and_units、visual_match、removed_layers、caption_links、edits 对应项设为 true，全部完成才设 status 为 approved。禁止按计划稿生成观察记录或批量默认通过。

```sh
python "<技能目录>/scripts/slidemuse.py" publish ./v1 ./check1 ./成果-可编辑.pptx
```

交付主稿。按需要发预览或校验说明。对外如实说明可改对象、仍是位图的整体背景、需要原图才能继续细分的区域。
