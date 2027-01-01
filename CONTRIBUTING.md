# 参与贡献 / Contributing

感谢愿意改进星流书阁（Xingliu Shuge）！

## 0. 先约定许可（重要）

- 本项目自 V2.5.20270101.28 起以 **GNU AGPL-3.0-only** 发布（见 `LICENSE`、`LICENSING.md`）。
- 提交贡献前请阅读 **[`CLA.md`](CLA.md)**：你保留自己贡献的著作权，但授予维护者永久、可再分发/再许可的许可，以便项目持续分发并在未来必要时采用其他许可条款（当前**不提供**商业双许可）。
- 在 Pull Request 中写明一句：`I have read and agree to the CLA (CLA.md)`（或使用 PR 模板里的确认项），即视为同意 CLA。
- 行为准则见 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)；治理与决策见 [`GOVERNANCE.md`](GOVERNANCE.md)；品牌使用见 [`TRADEMARK.md`](TRADEMARK.md)。

## 1. 基本流程

1. Fork 本仓库，从 `main` 新建分支；一个 PR 尽量聚焦一件事。
2. 先看 `ROADMAP.md` 与 Issues，避免重复或与“明确不做”的方向冲突。
3. 本地验证（见第 3 节），界面改动请附截图（1600×900 或 1920×1080）。
4. 提交 Pull Request，填写模板：说明问题、改法、测试方式、风险与回滚。

## 2. 不可破坏的约束（红线）

- **离线红线**：运行时不发起任何外部网络请求，不引入 CDN、遥测、在线刮削、云同步、云端 AI、插件市场或公网穿透；唯一的网络功能是可选的「局域网共享」，只允许回环/私网地址，默认关闭。新增代码会由 `scripts/audit_no_outbound.py` 审计。
- **绿色便携**：Windows 版保持解压即用；不写死本机路径，不要求管理员权限，不写系统目录。
- **数据安全**：不物理删除原书；批量/整理类操作先预览、可撤销、另存或移动前备份；不静默覆盖；不提交用户书库、数据库、封面、备份、日志、`config.json` 或任何个人路径。
- **不提交构建产物**：`星流书阁.exe`、`runtime/`、`dist/`、`build/`、`signed/`、`*.zip` 等不进入仓库。
- **第三方组件**：新增第三方代码或资源必须使用 OSI 认可的开源许可证，并在 `THIRD_PARTY_NOTICES.md` 中登记（位置、版本、许可、是否修改）；禁止加入闭源专有组件（会影响 SignPath Foundation 开源签名资格）。
- **签名政策**：不修改 `SIGNING_POLICY.md` 中与签名范围/流程相关的承诺，除非同步更新 SignPath 项目配置并经过维护者审核。
- **版本一致**：改版本时同步 `server.py VERSION`、`web/index.html` 的 `?v=`、`web/sw.js` 缓存名、`desktop/ShugeShell.cs` 程序集版本、`CHANGELOG.md` 与 README；`scripts/build-windows.ps1` 会做一致性门禁。
- **离线说明书单一事实源**：改了 `使用说明书.md`、`docs/星流书阁讲解稿.md` 或 `docs/护读增强说明.md` 后，运行 `python scripts/docs2help.py` 重新生成 `web/help-data.js` 并一起提交（CI 会检查是否过期）。

## 3. 提交前至少运行

```powershell
# 语法（全部 Python 模块 + 脚本）
python -m compileall -q server.py shuge_*.py upgrade_portable.py scripts

# 前端语法（如改了 web/*.js）
node --check web/app.js
node --check web/enhance.js
node --check web/sw.js
node --check web/help-data.js

# 零外联审计
python scripts/audit_no_outbound.py

# 离线说明书生成物新鲜度
python scripts/docs2help.py   # 然后确认 git diff web/help-data.js 为空

# 基本冒烟（自建临时库，不碰你的正式书库）
python server.py --data-dir .\build\dev-data --library .\build\dev-library --port 18765 --no-browser
```

回归脚本（需 Playwright/Chromium 或按脚本说明）位于 `scripts/regression_*.py`，例如：
`regression_v32.py`（边界/偏好）、`regression_v33.py`（后端契约）、`regression_v56_enhance.py`（护读/轮盘/返回栈/无痕/沉浸）。Windows 真机与 Linux CI 都建议至少跑与你改动相关的脚本，并在 PR 中写明结果。

## 4. 代码与文档风格

- Python 仅用标准库；不引入新的运行时依赖；不写 eval/exec；SQL 使用参数化；错误提示用中文人话 + `SH-` 错误码。
- 前端只用同源相对路径；不加载外链字体/脚本/图片；新增全局快捷键/按钮/入口要同步进 `docs/护读增强说明.md`（再跑 `docs2help.py`）。
- 用户可见变化写进 `CHANGELOG.md`（日期用当天，版本号遵循 `大版本.小版本.YYYYMMDD.小小版本`）；界面文案以中文为主，README 提供英文摘要。
- 新功能遵循“真实场景 / 不臃肿 / 可关闭 / 可撤销”门槛；先开 Issue 讨论方向可减少返工。

## 5. 文档语言

面向用户的文档以中文为主；README 提供英文摘要（`README_EN.md`）。欢迎修正错别字、补充截图与翻译，请尽量保持术语一致。

再次感谢你的时间与耐心。个人维护项目响应可能不快，但每一条认真提交的 Issue/PR 都会被看到。
