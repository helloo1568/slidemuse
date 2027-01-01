每页都给 visual_plan。kind 选 process、comparison、structure、mechanism、spatial、timeline、evidence。封面目录可用 overview，结尾用 closing。用户明确要求纯文字的简页可用 typography 并在 density.user_request 记录原话。relation 描述图怎么把事情讲清。parts 每项包含本页唯一的 id、位置 at、能直接画出的内容 draw 和对应上屏文案的 refs。正文至少两处有用细节，简页允许一处。

copy 未指定 id 时按顺序为 t1、t2 等，标题用 _title。正文要关联具体依据。多个地方共同解释同一句话时可引用同一编号，文字只在首次引用处印一次。数字与小单位最好各给一个编号。不同位置需要重复印同一单位，就在 copy 中分别登记。visual_brief 只补充整页构图，不能代替逐项设计。内部编号、资料路径、来源、备注和布局要求均不印在成图上。

**用户明确要求短标注时**，例如收到“只用短标签和数字”，才可用 `"density":{"mode":"visual","user_request":"只用短标签和数字"}`。保留比较的条件与单位，逐一关联两处图示。标题和小标题单独登记，正文用 claim、evidence、reason、action、boundary 或 body。小标题用 subheading。

**有内容参考图时**，例如为上面的旧班次提供参考，在该页添加如下字段。

```json
{
  "visual_materials": [
    {"part":"old","image":"材料/站台.png","focus":"入口、候车线和列车门之间的相对位置"}
  ]
}
```

文件在稿件目录内，支持静态 PNG、JPEG、WebP。part 对应本页观察点。把内容图按原次序交给已获准的生图能力，在它们之后再提供风格图。检查生成图与原件相符。涉及图表、显微图等原始证据时用原始图件并在 elements 登记。工具会核对原图文件是否被替换，无法判断画出来的事实是否正确。不要把文件名、图号和图里的其他文字带上页面。材料变更要重新 prepare。
