ebook-rs（随包 LIT / RB / KFX / PDF 文字提取引擎）
==================================================
上游项目：https://github.com/SV-stark/ebook-rs
许可证：MIT License（见同目录 LICENSE）
上游提交：9129cfe（0.24.0，2026-12-29）

随包文件：
- win64/ebook-rs.exe   Windows 64 位
- linux-x64/ebook-rs   Linux 64 位（开发/CI 自测用）

构建方式：
cargo build --release --bin ebook-rs --no-default-features --features "server,pdf"

合规说明：
- 只使用 `ebook-rs convert <输入> <输出.txt>` 子命令，只调用 convert 子命令，不启动其 HTTP 服务 / MCP 服务。
- 上游对 DRM 加密的 MOBI/AZW3/KFX 直接拒绝（DrmProtected），不做解密；星流书阁
  的 shuge_engines.py 也不调用任何 passphrase/解密参数。
- Windows 交叉构建时临时将 Cargo.toml 的 crate-type 从 ["cdylib","rlib"] 调整为
  ["rlib"]，并调整可选依赖 unpdf 的 crate-type 以避免链接器对 .def 文件的兼容问题；
  解析逻辑与源码未改动。
- 用途：解析 LIT / RB / KFX，以及 AZW4 内嵌 PDF 的文字提取；不联网。

上游仓库与 MIT 许可证允许再分发与修改，须保留版权与许可声明。
