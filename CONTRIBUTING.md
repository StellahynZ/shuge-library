# 参与贡献 / Contributing

感谢愿意改进星流书阁（Xingliu Shuge）。提交贡献即表示你同意以项目根目录的 MIT License 授权你的贡献。

## 基本流程

1. Fork 本仓库，从 `main` 新建分支。
2. 保持改动聚焦、可审查；涉及界面或行为的改动请在 PR 描述里说明原因与影响范围。
3. 提交前至少运行：
   ```powershell
   python -m py_compile server.py shuge_auth.py shuge_ext.py shuge_formats.py shuge_fts.py shuge_ops.py shuge_qr.py shuge_errors.py shuge_offline.py shuge_safety.py
   ```
   并在本地启动 `python server.py --data-dir .\build\dev-data --library .\build\dev-library --port 18765 --no-browser` 做基本冒烟。
4. 提交 Pull Request，说明测试方式和截图（如涉及界面）。

## 不可破坏的约束

- **离线红线**：运行时不发起任何外部网络请求，不引入 CDN、遥测、在线刮削、云同步或公网穿透；唯一的联网功能是可选的「局域网共享」，只允许本机回环与私网地址，默认关闭。
- **绿色便携**：Windows 版保持解压即用；不写死本机路径，不要求管理员权限。
- 不将用户书库、数据库、封面、备份、日志、`config.json` 或任何个人路径提交到仓库。
- 不提交构建产物（`星流书阁.exe`、`runtime/`、`dist/`、`build/`、`signed/`、`*.zip`）。
- 新增第三方代码或资源必须使用 OSI 认可的开源许可证，并在 `THIRD_PARTY_NOTICES.md` 中登记；禁止加入闭源专有组件（这会影响 SignPath Foundation 开源签名资格）。
- 不修改 `SIGNING_POLICY.md` 中与签名范围/流程相关的承诺，除非同步更新 SignPath 项目配置并经过维护者审核。

## 文档语言

面向用户的文档以中文为主；README 提供英文摘要。欢迎修正错别字与翻译，请尽量保持术语一致。