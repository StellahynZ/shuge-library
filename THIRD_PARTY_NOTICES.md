# 第三方组件与许可声明

星流书阁（Xingliu Shuge）项目自身的源代码、文档与自绘资源自 V2.5.20270101.28 起采用 **GNU AGPL-3.0-only**，见根目录 `LICENSE`（许可见 `LICENSING.md`；历史版本曾为 MIT，变更不追溯）。

发布包或构建过程中涉及的第三方组件如下。它们均为开源许可组件（其中 7-Zip 为 LGPL-2.1 + unRAR restriction + BSD 的混合许可，详见下文）；项目不包含闭源专有组件。第三方组件与项目 AGPL-3.0 为聚合分发关系，各自保留原许可。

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

## 4. 7-Zip 26.07（Igor Pavlov）

- 位置：`vendor/7zip/win64/`、`vendor/7zip/win32/`、`vendor/7zip/linux-x64/`
- 文件：Windows 为 `7z.exe` + `7z.dll`，Linux 为 `7zz`；均为官方发行包原样提取，**未修改**。
- 许可：主要代码 GNU LGPL 2.1；部分代码 GNU LGPL 并带 unRAR license restriction；部分代码 BSD 3-clause / BSD 2-clause。完整许可文本见各目录 `License.txt`。
- 来源：<https://github.com/ip7z/7zip/releases/tag/26.07>（`7z2607-x64.exe`、`7z2607.exe`、`7z2607-linux-x64.tar.xz`）。
- 用途：随绿色包内置的压缩/解压引擎，处理 RAR / 7Z / 加密 ZIP 与 CBR / CB7 漫画；运行时不联网、不下载、不调用系统预装的 WinRAR / UnRAR / 7-Zip。用户可自行替换 `vendor/7zip/` 下的同版本官方二进制；源代码见 7-Zip 官方发布页。

## 5. Eruditio（DevExzh）

- 位置：`vendor/eruditio/win64/eruditio-convert.exe`、`vendor/eruditio/linux-x64/eruditio-convert`
- 版本 / 来源：上游 `https://github.com/DevExzh/eruditio`，提交 `59d715c891101be283fda44ca705f88c4b7cf903`（0.1.0，2026-12-21）。
- 许可：Apache License 2.0；完整许可证见 `vendor/eruditio/LICENSE`，构建与合规改动见 `vendor/eruditio/README.txt`。
- 用途：随包冷门电子书格式解析引擎，处理 LRF / SNB / PML / PMLZ / CHM / DjVu 文字层 / PDB 子格式 / TXTZ / HTMLZ / OEB / FBZ 等；完全离线运行。
- 修改声明（Apache-2.0 §4(b)）：应星流书阁“不破解商业 DRM”的产品口径，已在上游 `crates/eruditio/src/formats/lit/mod.rs` 中裁剪 LIT DRM Level 1/3 的密钥推导与解密逻辑（`derive_book_key` 恒返回 `Ok(None)`）；其余解析逻辑未改动。随包编译未启用上游 CBR/CB7（C++ unrar）特性，漫画解压统一由随包 7-Zip 负责。

## 6. ebook-rs（SV-Stark）

- 位置：`vendor/ebook-rs/win64/ebook-rs.exe`、`vendor/ebook-rs/linux-x64/ebook-rs`
- 版本 / 来源：上游 `https://github.com/SV-stark/ebook-rs`，提交 `9129cfe`（0.24.0，2026-12-29）。
- 许可：MIT License；完整许可证见 `vendor/ebook-rs/LICENSE`，构建说明见 `vendor/ebook-rs/README.txt`。
- 用途：随包 LIT / RB / KFX 解析与 AZW4 内嵌 PDF 文字提取引擎，只用 `convert` 子命令；只调用 convert 子命令，不启动其 HTTP / MCP 服务，不联网。
- 修改说明：默认按上游源码编译；Windows 交叉构建时仅调整 `Cargo.toml` 的 crate-type 及可选依赖 `unpdf` 的 crate-type 以兼容链接器，解析逻辑未改动。上游对 DRM 文件直接拒绝，星流书阁亦不传入任何解密/口令参数。

## 7. 图标 / 字体 / PDF 辅助资源

- `web/icons/*.png`、`desktop/shuge.ico` 为星流书阁项目自绘图标，随项目以 AGPL-3.0-only 发布（品牌使用另见 `TRADEMARK.md`）。
- 星流书阁界面本身使用系统已安装的字体（如宋体 / 微软雅黑等），不随包分发中文字体。
- 随 `web/pdfjs/` 原样内置的 PDF 渲染辅助资源（许可证文本均保留在对应目录）：
  - `standard_fonts/LiberationSans-*.ttf`：Liberation Sans，SIL Open Font License 1.1（见 `web/pdfjs/standard_fonts/LICENSE_LIBERATION`）；
  - `standard_fonts/Foxit*.pfb`：PDFium/Foxit 固定宽度、衬线、符号与装饰字体，BSD 类许可（见 `web/pdfjs/standard_fonts/LICENSE_FOXIT`）；
  - `cmaps/`：Adobe CMap 字符映射表，BSD 类许可（见 `web/pdfjs/cmaps/LICENSE`）。
- 以上资源均为 pdf.js 运行所必需，星流书阁未修改其版权与许可声明。

## 8. 测试 / 红队语料

- `scripts/redteam_corpus/` 下的样本文件（畸形 EPUB/ZIP/PDF、注入文本、fuzz JSON 等）均为确定性生成的合成数据，不含任何真实书籍正文、封面、个人信息或受版权保护内容；生成逻辑见 `scripts/redteam_corpus/make_corpus.py`。