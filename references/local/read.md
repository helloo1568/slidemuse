[人物保留与替换](shared/people.md)

## 整套审查与单页返修

design_review.similar_art_runs 根据遮去文字后的连续画面检查主体分布，包含左右翻转。正文排法已明显变化、同一物件需要多次对照时可以保留。遇到连续复用同一主图和位置的页面，检查任务单与实际图是否一致，再按文意调整相应页。

起稿时看 density_review.editorial，补上缺少的比较依据和影响。不同年份、对象或数值分别核对。四套预览按文意和素材区分阅读顺序、字体、材质与插图表现。看 style_review.similar_pairs 对应的实际格子，连同 observed_layout 核对左右镜像和只换颜色的情况。用户指定统一模板时保持原样。选定后将所选方案的 look 和与原图一致的 direction 写入 visual_spec，正式页只取选中的单格作为画风参考。

先按实际成图读回正文，再看图文关系。打开核对目录里的 看图核对.html 和 design-review.json。scope 为 partial 仅表示抽查。整套须为 full。逐页看 attention 和 consecutive_layouts，检查相邻页面为何重复、数据对应谁、图件与正文是否讲同一件事。numbers_to_check 指向待查的原句。识别错误对照原图写入 discrepancies，真实错漏修复后再查。把实际画面和判断记入 visual.attention_notes。不能按程序提示自动填通过，不能因为提醒就重画整套。

repeated_regions 列出连续三页起的实测近似分布。reflow_pages 给出优先调整的最少页码。先核对这几页的图文区域，按文意改变阅读顺序或主图与正文的组合。若原来已规划不同图区，按任务单的实际位置重新排字和配图。保留原图，用新目录汇合修订页和未变的页面，整套重新检查。局部抽查不能代替这一步。用户指定的固定布局、章节分隔页与原样还原不参与自动换版。

仅换一张图时，在独立目录保留其余原图。下面以 s05 为例，路径换成本次实际文件。

```sh
python "<技能目录>/scripts/slidemuse.py" revise-page ./deck/draft.json ./deck/jobs ./deck/art ./deck/review ./deck/revision-1 --page s05 --replacement ./fix/s05.png
python "<技能目录>/scripts/slidemuse.py" workflow --work ./deck --images ./deck/revision-1/art --review ./deck/revision-1/review
```

若修改了文字或素材，先按本次确认稿准备新任务目录。返修命令使用新任务和上一轮完整的原图、审核目录。只复用原图、任务、材料和观察都匹配的页面。看 needs_review 了解需要重核的页。再次修订以最新的 art 和 review 为准。整套重新装订和放映，随后按 verify_args 核对。

## 单页处理

一次检查后查看 progress.checks、continue_with 和 blocking。识别提示的 missing 有时只差一个字。先看对应行，不要因为识别不一致就重画整页。图和原稿相同，记录 discrepancies 后继续。发现整页构图通病就调整后续页。发现当前页的问题，按下方办法保留副本并继续其他页。

```sh
python "<技能目录>/scripts/slidemuse.py" queue ./draft.json ./jobs
```

- `continue_with` 表示还没做过画面检查的页。先看是否已有图片，有则直接核对，缺图才生图。`already_checked` 表示检查过，仍需核实内容。`needs_attention` 标出机器提醒，`avoid_redraw` 中的页停止整页重画。暂停后继续使用原来的 jobs，保留各版原图。
- `spot_checks` 标出行号、原图像素位置、疑似错字、原稿用字和上下文。看一次原图。仅当确认画面本身出现一个正文汉字错误、背景干净时，按对应值执行下方命令一次。示例的页号和文字都要换成实际结果。`--seen` 填图上实际看见的字，`--to` 填原稿中的字。原图还原任务禁用本命令。数字、日期、单位、地名和专有名称应结合材料核实。程序拒绝不匹配的改字和反复涂改。
- 支持一次局部校正，或者一次确有必要且获准的图示修订。若不适用、修后仍错、缺段或字太小，将该页标记为待修，先做其他页。保留原图的构图和图文关系，修复正文后重新核对整页图。检查可与最终整套复核合并，不反复裁图或单独识别。退出码 3 表示该页待修，继续其他页。单页任务直接修复这一页或核实缺少的素材。

```sh
python "<技能目录>/scripts/slidemuse.py" fix-word ./draft.json ./jobs ./art ./pilot ./fixed --page s05 --line R07 --seen 围 --to 国
```

fix-word 只在新目录保存该页副本和修改记录。复看修正处后把确认过的图片按原编号汇集到新的整稿目录，保留旧图。交付前修完待修项，执行整套 image-check。相同图片可用 --reuse 继承实测已通过的记录，换图的页重新看。

打开 pilot/看图核对.html。点“查看正文原稿”，对照实际图片逐段核实事实、单位、条件与影响。body_readback 中的 coverage 估计正文匹配程度，missing 列出需核对的语句。若 blocked 为 true，将其标记为待修，最终核对时确认缺段、错误字形和小字已解决。即使匹配度很高，也要放大核对地名、数字和标点。读完后可暂时遮字检查图示。点击右侧观察点，拖框选中真实对象，复制位置。review.json 的 visual.points 按原 id 顺序填写。每处 box_pct 是相对于图片的左、上、宽、高四个百分数。seen 写明那一处实际有什么，例如“白色车辆停在吊具正下方，车架上还没有箱子”。relationship 用一句话描述图中读到的关系。确认展示大小可读后才将 legible 改为 true。不要复制计划文字、圈同一物体、圈空白或只圈印刷文字。

visual_attention 和 similar_art 提醒检查小字、图形过少或跨页重复，实际判断写入 visual.attention_notes。遇到重复插图，确认是否确实在比较同一对象的两个状态。图意错误遵循上面的单页处理规则，保留上一次出图及核对目录。

```sh
python "<技能目录>/scripts/slidemuse.py" image-check ./draft.json ./jobs ./art ./verify --reuse ./pilot --cache ./cache
```

看 verify/actual.json 及真实图片，按页核对 verify/review.json。checked_words 对应文字、符号和单位，checked_meaning 对应信息与结论，checked_style 对应选定视觉，no_extra_attribution 对应未添加额外来源。notes 写本页实见细节。机器读取有差异时，在 discrepancies 具体列出机器读到了什么、图上实际是什么和判断依据。确有错误要改图并换新输出目录重跑 image-check。多余署名或空白识别会阻止组装。

```sh
python "<技能目录>/scripts/slidemuse.py" images ./draft.json ./jobs ./art ./verify ./result
```

image-check 的 readability 显示实际识字框在同一宽度下的高度、行距、过小的正文、低反差区域和计划与实图的位置差异。observed_layout 汇总实际正文分布。unknown 表示可定位的段落不足。数据用于找出需复看的地方，不能自动判断画面美感。

## 修复整页图

长文有遗漏时只修对应整页图。保留构图与原文，在原图副本上给正文留足空间，局部精排后渲染为整张图片，逐段核对。修复后的整页图须重新通过 image-check，不能将配图和文稿直接拼成可编辑稿。需要整段编辑时，在原图还原阶段核对并合并相邻正文行。

--reuse 可指定多个旧核对目录。无旧记录时省略。reused 为沿用的页，needs_review 是还须逐页观察的页，pending 是本次没有检查的页。整套交付前用不带 --only 的命令重新检查全部。单页的文字、图示计划、内容参考图、风格、成图或识别结果有变化，旧核对都不能代替新检查。只出一页的样张核对无法代替整套核对。

图片版位于 result/图片版.pptx。用户已要求可编辑版时，不发送中间图片版、不询问是否转换。核对通过后，把 result/pages 和 result/image-deck.pages.json 传给 scan，按原图还原。只交成品和用户要的文件，留存内部任务目录以便局部修订。

## 参考版式怎样用在新内容上

[分区和图文关系](shared/layout.md)

仿版与重构请并排看参考对照.html，按实图填写 reference_observed。扩页按 next_batch 出图，先完成 reference_sample 和 reference_review，再按计划试做正文。
