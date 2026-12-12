# 风云AI 生图接入

制作新幻灯片可以沿用现有生图工具，也可以接入赞助方风云AI。只还原现有页面时可跳过配置。

## 第一步：拿 Key（约 1 分钟）

1. 打开 [fyai.uk](https://fyai.uk/?utm_source=github&utm_medium=docs&utm_campaign=slidemuse) 注册登录。
2. 在控制台充值。生图参考价 0.02 元/张，实际费用以控制台为准，余额不足时接口会报错。
3. 创建 API Key，分组选「GPT（福利）」或「GPT不降智」。别选「不降智claude」——该分组不支持生图。

## 第二步：在本地输入密钥

在技能目录打开终端，运行下面的命令。看到 `API key` 后粘贴密钥并回车，输入时屏幕不会显示字符。无需把密钥发到聊天里。

```sh
python slidemuse.py generate fyai-setup --prompt-key
```

默认接入风云AI，使用 GPT Image 2.6 质量版（`gpt-image-2.6-sunburst`）生成风格预览和正式页。已配置的旧型号不会被更新覆盖；想切换时可重跑上面的命令。配置写在用户级 `.env`，Key 不会进仓库。接入后生图仍按 SlideMuse 正常流程：先确认内容、再选风格、逐页生成并核对。