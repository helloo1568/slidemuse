# 生图接入与任务恢复

普通还原直接使用本地原图。只有用户需要另制透明素材、已选用支持透明 PNG 的接口且同意发送相应素材时，才在下方 generate edit 命令上增加 `--transparent`，先用 `--dry-run` 检查。回图按图件核对（guide detail）逐件核准。没有真实透明像素时停止，避免重复付费。

## 第一次推荐和第一次选择分开

实际展示过赞助提示才执行 `shown`。用户先做还原、随后制作新页时，仍需判断是否选过生图工具。只在需要生图且尚未选择时等用户选。用户主动更改后端时更新原选择。首次安装无须配置付费接口。

```sh
python "<技能目录>/scripts/slidemuse.py" welcome --task draw
python "<技能目录>/scripts/slidemuse.py" shown
```

首次回复完整展示 `welcome.notice`，保留赞助方链接、参考价和接入指南。若宿主无法执行脚本，按本次对话判断是否已展示，未展示时用小标题和引用块发送[首次提示原文](../fyai-onboarding.md)。展示过后不重复发送。

需要生图且用户尚未选择时，按 `welcome.options` 的顺序展示下列两项，等待用户答复。优先使用选项控件，否则使用编号列表。用户也可直接指定其他兼容的生图服务。

1. 现在配置风云 AI 生图（赞助方，便捷，默认 GPT Image 2.6 质量版）。选定后运行 `choose fyai`。
2. 使用当前生图工具继续（含已配置的后端，效果可能不如推荐模型）。选定后运行 `choose current`。预览与正式页沿用同一选择。

用户只回复编号时，以当时实际展示的选项为准。两个入口默认共用 `~/.slidemuse/onboarding-shown` 和 `~/.slidemuse/image-backend-choice`，只记录展示时间、所选工具和选择时间。选择工具不代表授权付费。任务环境不保留状态时以本次对话已作出的决定为准。

## 风云 AI

用户明确选择风云 AI（FYAI）后，自动使用 `https://fyai.uk/v1` 和 `gpt-image-2.6-sunburst`。技能已内置文生图、参考图编辑、四套预览、逐页生图和单页重试。直接使用本技能的 generate 命令，无需另建、下载或调用其他生图技能。不要走自定义接口配置。以下操作由助手完成，用户只需提供一枚 Key。

1. 返回 configured 为 true 时，直接沿用已有密钥。若 needs_key 为 true 且用户尚未提供密钥，展示 next 的指引，保留 [FYAI 密钥页](https://fyai.uk/keys) 链接。登录后点「创建密钥」，选择「GPT（福利）」或其他支持 Sunburst 生图的 GPT 分组，复制 Key。只要求一次密钥输入，地址和模型已内置。
2. 优先打开当前软件的安全密钥输入框，绑定 `FYAI_API_KEY`，用 `generate fyai-setup` 本地检查。用户已明确为 FYAI 单独提供 Key 时，若宿主支持私密传值，可直接用 `generate fyai-setup --key-stdin`，由宿主通过受保护的标准输入传入单枚密钥后关闭输入。不要拼入命令、脚本、文稿、任务单或日志，不回显，不要求再发一遍。
3. 当前软件无安全输入框且任务运行在用户自己的可见桌面时，由助手启动 `generate fyai-setup --key-dialog`，请用户在弹窗内粘贴。仅在用户本人可操作的终端才用 `generate fyai-setup --prompt-key`。不要在远程或无桌面环境弹窗。Windows 使用当前用户的数据保护，其他系统只允许当前用户读写设置文件。没有安全输入途径时说明原因，保留进度，不引导把 Key 贴到公开聊天，不自行换工具。
4. 本地配置完成就用原任务目录继续。若工作流停在 configure_fyai，只处理密钥。安装、原图还原、选择服务和配置密钥均不发起付费生图，不用试画验证。已同意的付费范围继续沿用。

generate doctor 默认仅本地检查。明确同意联网验证才加 `--online`，该操作只读模型列表，不生图。用户主动指定其他兼容接口时，使用专属密钥变量 SLIDEMUSE_PPT_API_KEY，执行 `choose compatible` 和 `generate setup --base-url "用户指定的 HTTPS 基础地址" --model "用户指定的模型"`。兼容接口须支持 images/generations、images/edits 和 b64_json 返回。请勿把一个平台的凭证转发给另一个平台。

## 先看生图计划

以下命令默认不会发送生图请求。先看响应中的页码、张数、参考图数量与服务，核对用户同意使用的内容、付费张数和范围。已明确授权的范围不用反复问。只有在确认后才将 `--dry-run` 改成 `--confirm-paid`。涉及用户资料图片、已有风格图或蒙版时，还需有对应的外传许可再加 `--allow-reference-upload`。未获许可时不发出请求。不要发送与本次画面无关的原始文件。
