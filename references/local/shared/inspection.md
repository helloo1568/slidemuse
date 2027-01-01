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
