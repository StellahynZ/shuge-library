# 安全策略 / Security Policy

## 支持的版本

| 版本 | 是否接收安全修复 |
|---|---|
| 最新发布版本（当前 `V2.5.20261230.3`） | 是 |
| 更早版本 | 否，建议升级到最新版本 |

## 报告漏洞

请**不要**在公开 Issue 中发布可直接利用的漏洞细节、真实书库路径或个人信息。

优先使用 GitHub 的私密漏洞报告功能：打开本仓库的 **Security** 标签页 → **Report a vulnerability**（如果该入口在你的账号下不可用，请先在 Issues 中开一个不含细节的简短说明，请维护者提供私下联系方式）。

报告时请尽量包含：
- 受影响的版本（`VERSION`）与运行环境（Windows / Linux / Docker）；
- 复现步骤、预期行为与实际行为；
- 是否涉及本机/局域网安全边界（例如私网判定、CSRF、路径校验、压缩包处理）。

## 安全边界（设计承诺）

- 默认只监听 `127.0.0.1`；局域网共享默认关闭，显式开启后只接受回环与 RFC1918/链路本地地址，公网来源一律拒绝。
- 所有写请求校验 Origin / Sec-Fetch-Site / Content-Type / CSRF Token；密码使用 scrypt 哈希；会话 Cookie 为 HttpOnly。
- 不发起任何外部网络请求；不内置遥测、自动更新或云同步。
- 发布构建由 GitHub Actions 从公开标签构建；通过 SignPath Foundation 的开源签名流程后，发布包内的 `书阁.exe` 由 SignPath Foundation 证书签名（详见 `SIGNING_POLICY.md`）。