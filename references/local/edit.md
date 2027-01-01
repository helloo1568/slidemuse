### 在已有 PPTX 的副本上拆图或换图

```sh
python "<技能目录>/scripts/slidemuse.py" split-picture 稿件.pptx 拆分.json ./拆图
python "<技能目录>/scripts/slidemuse.py" replace-picture 稿件.pptx 新图.png ./换图 --page 2 --picture ink1 --backend auto
```

拆分计划填 page（从 1 数）、picture（独立图片编号）、canvas（整页测量宽高）、image_sha256（原稿里该图片原始字节的 SHA-256）和 parts。按未旋转、未裁切的不透明原图测量，所有路径点均以整页左上为原点，原图像素与测量画布一一对应。默认局部补底，也可按计划文件所在目录提供同宽高比的 underlay 和 underlay_sha256。下面是 parts 的写法，实际按原图量取。

```json
[{"id":"piece","kind":"picture","polygons":[[[805,270],[826,270],[826,291],[805,291]]]},{"id":"mark","kind":"leader","path":[[70,490],[410,490]],"color":"#063878","width_pt":1.5}]
```

picture 可用 holes 挖空，strokes 补细线。leader 是带圆点的引线，arrow 按闭合外轮廓画箭头。path 从一个点开始，直段填终点，曲段按顺序填两个控制点和终点共六个数。检查 layered.pptx 与 split.json。换图后看 adapted.pptx 和 contrast.json，逐项查看 manual_review 中的文字和实际放映。字色调整只在运行换图命令时生效。两个命令都保存副本，须另行复核再交付。
