## 交付与还原

所有新稿先生成完整的整页图，逐页核对后在任务目录组装并放映图片版。执行 verify_args 核对实际文件。用户中途明确指定交付版本时，用 --editable-reply 记录原话。沿用本轮 --work，非标准目录保留对应的文稿和路径参数。

- 已指定可编辑版时，先检查 image_deck_verified 为 true 和 step 为 continue_editable。此时 can_deliver 和 deliver_image_deck 均为 false，表示还要还原和试改。图片版留在工作目录，不发送中间文件、不再询问。核对完成后只交付可编辑版。
- “只要图片版和可编辑版各一份”“两个版本都要”都对应 output_choice 为 both。沿用已核对的整页图继续还原，可编辑版通过试改和放映核对后，再把两个版本一起交付。不要把“图片版或可编辑版”“两版都要多少钱”当作确认，不用这些话覆盖已有选择。
- 只要图片版时，can_deliver 和 deliver_image_deck 都为 true 才发图片版，发完即结束。
- 未指定时，只有 ask_editable 和 deliver_image_deck 都为 true 才发已通过核对的图片版，在交付消息末尾按 editable.question 询问一次。等用户明确同意再转换。实际询问后才用 --editable-asked 登记。等待期间不重复发送。只问价格、时间或能力时先答疑。

下面两条命令只用于实际发出询问后，分别登记询问和收到的明确答复。引号内改成用户原话。只有已询问时才可用简短的“好”作答复。

```sh
python "<技能目录>/scripts/slidemuse.py" workflow --work ./deck --editable-asked
python "<技能目录>/scripts/slidemuse.py" workflow --work ./deck --editable-reply "用户实际答复"
```

--editable-asked 不与 --advance 一起使用。只记录交付选择和是否询问，不保存聊天原文。每份成品单独核对。缺图、待修或未通过放映时不能开始还原或宣告完成。

进入 continue_editable 后，用 editable.scan_args 读取本轮 pages 和 image-deck.pages.json。已有 object-plan.json 就继续核对，保留原图，不重新生图或选风格。scope 为 objects 时逐项拆分文字、独立图件、流程和有数据的表图。只有用户明确要求只改字才使用 text_only 和“文字可编辑版”文件名。用 build --inspect-out 还原并试改副本，逐页核对实渲染、编辑结果与原图后再交付。

## 整稿核对

制作新稿时用 images 输出图片版。下例中的 result 必须替换为本次 images 的真实输出目录。若本次把修复后的原图汇集到了新目录，images 必须使用那一目录和对应的整套核对记录。

```sh
python "<技能目录>/scripts/slidemuse.py" workflow ./draft.json --jobs ./jobs --review ./verify --deck ./result/图片版.pptx
```

核对各页图片、原稿、画面任务、实际复核记录和放映结果。delivery.json 只保存在任务目录，不能手写。用户已指定可编辑版时，确认 image_deck_verified 为 true 后直接按原图还原。此时 can_deliver 为 false，不能将中间图片版发给用户。仅当 deliver_image_deck 和 can_deliver 都为 true 时才发送图片版。candidate_only 只说明候选稿已回读，必须注明尚未完成放映核对。missing_page_images 表示缺少完整整页图。图文检测只覆盖个别页、图像与审核记录不符，或仅靠代码拼出的原生图形文件，均不能宣告完成本技能的新稿流程。

用户直接提供图片或已有稿要求照原样还原时，独立执行原图还原（guide scan），不要求重新生成、选型或提供之前的图片版制作记录。
