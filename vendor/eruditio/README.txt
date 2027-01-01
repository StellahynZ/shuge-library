eruditio-convert（随包冷门电子书格式解析引擎）
================================================
上游项目：https://github.com/DevExzh/eruditio
许可证：Apache License 2.0（见同目录 LICENSE）
上游提交：59d715c891101be283fda44ca705f88c4b7cf903（2026-12-21）
版本：crates/eruditio 0.1.0

随包文件：
- win64/eruditio-convert.exe   Windows 64 位
- linux-x64/eruditio-convert   Linux 64 位（开发/CI 自测用）

构建方式（不启用 CBR/CB7 的 C++ 解包依赖，解压统一交给随包 7-Zip）：
cargo build --release -p eruditio --bin eruditio-convert \
  --no-default-features --features "native-fs,cli,parallel"

合规改动（Apache-2.0 第 4(b) 条已注明修改）：
- 在 crates/eruditio/src/formats/lit/mod.rs 中裁剪了 LIT DRM Level 1/3 的
  密钥推导与解密逻辑（derive_book_key 恒返回 Ok(None)）。星流书阁不破解任何
  商业电子书 DRM；带 DRM 的 LIT 会在正文阶段失败并给出中文提示。
- 未改动其余解析逻辑；未使用上游的 DRM 解密、CBR/CB7 解包代码。

用途：由 shuge_engines.py 在本地临时目录调用，解析 LRF / SNB / PML / PMLZ /
CHM / DjVu 文字层 / PDB 子格式 / TXTZ / HTMLZ / OEB / FBZ 等格式；不联网。
源码与完整许可证见上游仓库；Apache-2.0 允许再分发与修改，须保留本说明与 LICENSE。
