[人物保留与替换](shared/people.md)

## 草稿示例

以下是假设练习数据。实际写稿只用本次材料。没有得到授权时，保留 content_approved 为 false，content_authorization 留空。确认或明确委托后记录原话，content_approved 改为 true。

```json
{
  "title": "早高峰候车观察",
  "content_approved": false,
  "content_authorization": "",
  "style": {
    "decision": "selected",
    "visual_spec": "象牙白底，深蓝黑体字。俯看同一站台，焦点用橙色，留出不遮挡车门和计时线的标注位置。"
  },
  "slides": [{
    "id": "s01",
    "role": "content",
    "title": "加开区间车后，早高峰平均候车少了 3 分钟",
    "copy": [
      {"id":"lead","role":"claim","text":"乘客能否提早到达单位，还要看省下的候车时间能不能让他们赶上更早的一班公交。"},
      {"id":"h1","role":"subheading","text":"同站、同时段比较"},
      {"id":"before","role":"evidence","text":"观察员在同一站台的工作日早高峰计时，从乘客进入队伍算起，到走进车厢为止。加车前，乘客平均要在站台等 10 分钟。"},
      {"id":"after","role":"evidence","text":"加开区间车后，平均候车时间降到 7 分钟，每趟少等 3 分钟，降幅为三成。"},
      {"id":"h2","role":"subheading","text":"换乘时间也要算"},
      {"id":"why","role":"reason","text":"如果仍然搭乘原来那班公交，乘客就会在换乘站多等 3 分钟。"},
      {"id":"next","role":"action","text":"要判断全程省了多久，还需比较同一批乘客到达单位的时间。平峰时段另测。"}
    ],
    "visual_brief": "同一站台的两次候车观察用相同视角和统一的时间尺度，用同一处橙色站台标记对齐两条计时线。",
    "visual_plan": {
      "kind": "comparison",
      "relation": "以同一站台入口为起点。两次候车的起点对齐，加车后车门更早打开，空出来的一段表示少等的时间。",
      "parts": [
        {"id":"old","at":"原班次候车带","draw":"站台标记对应同一车门位置，候车带贯穿全程，末端列车进站。","refs":["before"]},
        {"id":"new","at":"加车后候车带","draw":"加开列车提前抵达同一站台，尾端少掉的三成用短括线标明，与原班次终点对齐。","refs":["after","why"]}
      ]
    },
    "source_refs": ["内部练习数据"]
  }]
}
```

- 每一页有唯一 id，title 是实际要印的标题。copy 每一项只写实际可见文字。用 claim 写判断、evidence 写证据、reason 写解释、action 写建议、boundary 写范围或限制。label 和 unit 仅供标识，不能代替分析。role 为 cover、agenda、section-divider、qa、closing 可简写。可用其他语言的准确内容。讲稿放 speaker_notes，根级 notes_requested 为 true 才写入备注。
- 页面专属的图件、表格或图表用 elements 登记。独立图件用 {"kind":"image","id":"photoA","separate_asset":true,"role":"evidence"}。表图写 kind、id 和对应数据。要保留的原始素材应先记录文件，再逐项置入和核对，禁止重画实验结果。表格数据和图中必须显示的数值也写入 copy 或 required_visible_values。
- 默认没有可见署名。用户明确要求才在根级加 attribution 对象，show 为 true、request 为原话，并将批准的署名以 source 写入对应页的 copy。不要从材料页眉、文件名、备注、链接、页脚、source_refs 自动生成来源。
- 采用指定风格时 style.decision 写 specified，免选为 skipped，委托代选为 delegated。已指定实际参考图用 locked-reference，reference 写同任务内的相对路径。四种情况都应在 style.authorization 记录真实指令，visual_spec 描述字体、色彩、构图和留白。四套选定后用 selected 和可选的 option 编号，由程序核对真实选择。
- 做四套六宫格预览。每套一张横版总览，三列两行，所有方案展示同一组原页。稿件达到 6 页时取 6 页，否则把全稿按页序排入前几格，其余位置留空。版式、图示语言、字体层级、配色中至少有两项明显区别。确认风格后再用单独一张正文页核对完整原文。

## 由助手填写的逐页画面要求

[画面字段和参考图示例](shared/visual-plan.md)
