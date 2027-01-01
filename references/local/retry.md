[人物保留与替换](shared/people.md)

单图 generate、edit 仅在用户明确要求新画人物时传 --people-request 和该句原话。其余情况省略。

## 单图生成、局部编辑与重试

```sh
python "<技能目录>/scripts/slidemuse.py" generate image --prompt-file page.txt --out single.png --dry-run
python "<技能目录>/scripts/slidemuse.py" generate edit --prompt-file edit.txt --image source.png --mask area.png --out revised.png --dry-run
python "<技能目录>/scripts/slidemuse.py" generate retry --draft draft.json --jobs jobs --only s05 --out art --dry-run
```

--image 可重复，--mask 可选，需要与第一张图同尺寸、有透明通道的 PNG。选项 --size 支持 1536x864、2048x1152、2560x1440、3840x2160。默认 2048x1152，--quality 支持 low、medium、high、auto，默认 medium。

发生超时或服务错误时先查 status 和服务控制台。程序不会自动重复扣费。核实该页确需重发且仍有用户许可后，使用 retry 并附加 `--check-retry`、`--confirm-paid` 和必要的上传许可。预览只补一张时原 preview 命令加 `--only 2` 等真实编号。已成功的原图必须保留。修稿另建目录，仅重做变更页，复用未变页面后再次按真实图片检查。外部调用日志不存密钥和完整请求。导出的本地请求包含画面原文和参考图路径，只在任务目录中使用。

## 参考版式怎样用在新内容上

[分区和图文关系](shared/layout.md)
