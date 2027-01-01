# 首先谢谢你愿意改星流书阁！

请确认以下内容（在方框里填 `x`）：

- [ ] 我已阅读并同意 [`CONTRIBUTING.md`](../CONTRIBUTING.md) 与 [`CLA.md`](../CLA.md)，并在本 PR 中写明：`I have read and agree to the CLA (CLA.md)`（如为小修正也请保留这句）
- [ ] 我没有加入任何联网请求、CDN、遥测、云同步、在线书源或公网穿透代码
- [ ] 我没有提交 `data/`、`config.json`、数据库、个人路径、构建产物（zip/exe/runtime）
- [ ] 如果新增了第三方代码/资源：许可证为 OSI 认可，并已更新 `THIRD_PARTY_NOTICES.md`
- [ ] 我已同步文档：如有用户可见变化，已更新 `CHANGELOG.md` / `README.md` / 相关说明；如改了 `使用说明书.md`、`docs/星流书阁讲解稿.md` 或 `docs/护读增强说明.md`，已运行 `python scripts/docs2help.py`

## 这个 PR 做了什么

<!-- 一两句话说明问题与改法；关联 Issue 请写 Closes #xxx -->

## 怎么验证的

<!-- 跑了哪些回归/检查；界面改动请附截图或说明 -->

- [ ] `python -m compileall -q server.py shuge_*.py upgrade_portable.py scripts`
- [ ] `node --check web/app.js`（如改了前端）
- [ ] `python scripts/audit_no_outbound.py`
- [ ] 相关回归脚本（请写脚本名与结果）：
- [ ] 如改了打包相关：本地跑过 `scripts/build-windows.ps1` 或说明原因未跑

## 风险与回滚

<!-- 是否涉及数据迁移/原书文件/用户偏好？失败时如何回滚或恢复？ -->
