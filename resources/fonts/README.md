# 扩展字库

这里的 `.bin` 都是字库数据。每个文件用 XZ 压缩，解压后的顺序为 `SMFONT1` 与换行、许可原文、一个零字节、TrueType 字体。文件名是压缩文件的 SHA-256 摘要。

- [来源和加工参数](../../tools/fonts/font-library.json)记录上游项目、授权、字重与选字范围。[许可说明](../../references/组件许可.txt)列出对应原文文件。
- [运行清单](../../scripts/data/font-cloud.json)按字体名记录压缩文件、字体与许可的长度和摘要。[读取程序](../../scripts/engine/skill_font_cloud.py)优先使用本地文件，解压后仅在技能的缓存目录使用。
- 在源码仓库根目录运行 `python tools/verify_fonts.py` 即可离线核对 60 套字体和许可。构建和安装方法见[开发说明](../../docs/开发说明.md)。
- 完整源码和从源码执行的 `--with-local` 安装均包含本目录。小型 ZIP 保留基础字库，可用 `SLIDEMUSE_FONT_LIBRARY` 指向本目录。
