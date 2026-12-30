# 第三方组件与许可声明

星流书阁（Xingliu Shuge）项目自身的源代码与文档采用 MIT License，见根目录 `LICENSE`。

发布包或构建过程中涉及的第三方组件如下。它们均使用 OSI 认可的开源许可证；项目不包含闭源专有组件。

## 1. pdf.js（Mozilla Foundation）

- 位置：`web/pdfjs/`（`pdf.js`、`pdf.worker.js`、`cmaps/`、`standard_fonts/`）
- 许可：Apache License 2.0
- 版权：Copyright 2023 Mozilla Foundation
- 完整许可文本见 `web/pdfjs/LICENSE`；源文件头部保留了原始版权与许可声明。
- 用途：在浏览器内离线渲染 PDF。星流书阁未修改 pdf.js 的二进制或压缩文件（仅原样内置）。

## 2. Python 3.12 Embeddable Runtime（Python Software Foundation）

- 位置：Windows 绿色包中的 `runtime/python/`（**不提交到本仓库**，由 `scripts/build-windows.ps1` 在构建时从 python.org 官方地址下载并原样解压）。
- 版本：3.12.10（`python-3.12.10-embed-amd64.zip`）
- 许可：Python Software Foundation License Version 2（PSF-2.0），另含其内置库各自的开源许可（见压缩包内 `LICENSE.txt` 及 `python312.zip` 中的许可文件）。
- 来源：<https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip>
- 用途：无需用户安装 Python 即可运行本地服务；星流书阁未修改 Python 运行时。

## 3. Microsoft .NET Framework 4.x（系统组件）

- 位置：`星流书阁.exe` 是由 Windows 自带 .NET Framework 4.x 的 C# 编译器从 `desktop/ShugeShell.cs` 编译出的轻量 WinForms 启动器。
- 星流书阁不随包分发 .NET Framework 安装程序；它使用 Windows 10/11 自带的系统组件，属于系统库。

## 4. 图标 / 字体 / PDF 辅助资源

- `web/icons/*.png`、`desktop/shuge.ico` 为星流书阁项目自绘图标，采用 MIT License。
- 星流书阁界面本身使用系统已安装的字体（如宋体 / 微软雅黑等），不随包分发中文字体。
- 随 `web/pdfjs/` 原样内置的 PDF 渲染辅助资源（许可证文本均保留在对应目录）：
  - `standard_fonts/LiberationSans-*.ttf`：Liberation Sans，SIL Open Font License 1.1（见 `web/pdfjs/standard_fonts/LICENSE_LIBERATION`）；
  - `standard_fonts/Foxit*.pfb`：PDFium/Foxit 固定宽度、衬线、符号与装饰字体，BSD 类许可（见 `web/pdfjs/standard_fonts/LICENSE_FOXIT`）；
  - `cmaps/`：Adobe CMap 字符映射表，BSD 类许可（见 `web/pdfjs/cmaps/LICENSE`）。
- 以上资源均为 pdf.js 运行所必需，星流书阁未修改其版权与许可声明。

## 5. 测试 / 红队语料

- `scripts/redteam_corpus/` 下的样本文件（畸形 EPUB/ZIP/PDF、注入文本、fuzz JSON 等）均为确定性生成的合成数据，不含任何真实书籍正文、封面、个人信息或受版权保护内容；生成逻辑见 `scripts/redteam_corpus/make_corpus.py`。