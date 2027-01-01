# Code signing policy / 代码签名政策

> 签名渠道备用：SignPath.io / SignPath Foundation（<https://signpath.org>）；当前未启用其免费签名，见下方状态说明。

星流书阁（Xingliu Shuge）项目已开源（**GNU AGPL-3.0-only**，见 `LICENSE` 与 `LICENSING.md`），并采用本代码签名政策。本文档描述本项目若未来通过 SignPath Foundation 免费开源代码签名（或改用付费代码签名证书）时的签名范围、流程与责任边界。

> **当前状态（2026-12-30）/ Current status:**
>
> - 星流书阁当前所有发布包与 `星流书阁.exe` **均未签名（unsigned）**，暂不提供任何已签名包。
> - 2026-12-30 向 SignPath Foundation 提交的首次免费开源代码签名申请**未获批准**。驳回原因是项目刚开源、公开可见度与外部声誉信号不足；**该判断针对项目公开度与声誉，不是对代码质量或安全性的评价**。
> - 现阶段后续路径：积累公开使用量与外部反馈后可再次提交 SignPath 申请，或改用付费代码签名证书订阅。仓库内保留 SignPath 政策、`signpath/artifact-configuration.xml` 与 CI 工作流作为备用。
> - 在此之前发布的构建一律标注 `unsigned`，文件名与 Release 说明如实写「未签名」，不做已签名宣传。
>
> **All current builds and `星流书阁.exe` are unsigned.** The first free open-source code-signing application submitted to SignPath Foundation on 2026-12-30 was **not approved** (newly open-sourced, insufficient public visibility / reputation signals; this reflects public exposure, not code quality or security). No signed build is provided for now; the SignPath policy, artifact configuration and CI workflow are retained as backup. After accumulating public usage and external feedback the application may be resubmitted, or a paid certificate subscription may be used. Every published build is labeled `unsigned` and is not advertised as signed.

## 1. 被签名的对象 / What is signed

- 仅签名星流书阁自己的 Windows 桌面启动器 **`星流书阁.exe`**，它由 `desktop/ShugeShell.cs`、`desktop/shuge.ico`、`desktop/app.manifest` 在本仓库的 GitHub Actions 工作流中从源码编译得到。
- 签名位置：GitHub Actions 上传的便携包目录中 `星流书阁/星流书阁.exe`（Artifact Configuration 见 `signpath/artifact-configuration.xml`）。
- 不会签名：
  - 从 python.org 原样下载的 Python 3.12 embeddable 运行时；
  - `web/pdfjs/` 中 Mozilla pdf.js 的原始文件；
  - 文档、图标、源码、规则包、批注导出文件；
  - 任何不是由本仓库 GitHub Actions 从被审核提交构建的产物。
- 不提供手工签名，也不接受从个人电脑上传的二进制文件。

## 2. 团队成员与职责 / Team members and roles

| 角色 / Role | 成员 / Member | 职责 / Responsibilities |
|---|---|---|
| Author / Maintainer / Committer（作者、维护者、提交者） | [@StellahynZ](https://github.com/StellahynZ) | 修改源码、构建脚本和文档；审核并合并外部 Pull Request；创建发布标签（tag）。已启用双因素认证（2FA）。 |
| Reviewer（审核者） | [@StellahynZ](https://github.com/StellahynZ) | 审核来自非提交者的 Pull Request 与全部构建/发布变更；当前为单人维护项目，维护者直接提交的变更通过公开提交历史和 CI 检查留痕。已启用 2FA。 |
| Approver（签名批准者） | [@StellahynZ](https://github.com/StellahynZ) | 在 SignPath 中逐次审核签名请求：确认请求来自本仓库受保护标签的 GitHub Actions 构建、工作流未被篡改、待签名产物确为 `星流书阁.exe` 后批准或拒绝。已启用 2FA。 |

当前为单人维护项目；如果未来增加协作者，新成员必须通过 Pull Request 审核加入并启用 2FA，并在本文件与 SignPath 项目中登记角色。所有团队成员在 GitHub 与 SignPath 两边均需启用多因素认证（MFA）。

## 3. 构建与签名流程 / Build and signing process

1. 发布版本从受控标签 `v*`（例如 `v2.5.20261230.7`）触发 `.github/workflows/release.yml`；所有作业均运行在 GitHub 托管的 `windows-latest` 运行器上，不依赖自托管运行器或维护者个人电脑。
2. 工作流检出该标签对应的确切提交，执行：
   - 用 GitHub 托管的 Python 3.12 对全部 `.py` 文件做语法检查；
   - 调用 `scripts/build-windows.ps1`，使用 Windows 自带 .NET Framework 4.x 的 `csc.exe` 从 `desktop/ShugeShell.cs` 编译 `星流书阁.exe`；
   - 从 python.org 官方地址下载固定版本 `python-3.12.10-embed-amd64.zip` 并解压作为 `runtime/python`；
   - 按白名单复制本仓库源码、`web/`、文档与脚本到暂存目录；
   - 用 `actions/upload-artifact`（v4+）将 `build/stage`（包含 `星流书阁/` 文件夹）上传为 GitHub Actions 产物。
3. 工作流通过 [SignPath GitHub 集成](https://docs.signpath.io/trusted-build-systems/github)（`signpath/github-action-submit-signing-request@v3`）提交签名请求，指定：
   - 组织、项目、签名策略、Artifact Configuration（`signpath/artifact-configuration.xml`，slug 默认 `shuge-windows-portable`）；
   - 只对 `星流书阁/星流书阁.exe` 执行 `authenticode-sign`（含可信时间戳）。
4. 维护者在 SignPath 中批准请求；签名后的产物由 SignPath 返回工作流，再由工作流打包为 `XingliuShuge-<版本>-windows-portable-signed.zip` 并附到对应的 GitHub Release。
5. 如果未配置 SignPath 凭据、申请未获批或未配置付费签名证书，工作流只会发布同样流程构建的未签名包（文件名带 `unsigned`），并在 Release 说明中如实标注「未签名 / unsigned」。当前即处于这一状态。

SignPath 的 API Token 只保存在 GitHub 仓库 Secrets（`SIGNPATH_API_TOKEN`）中，不写入代码、日志或文档；签名私钥始终保存在 SignPath 的受管签名环境中。

## 4. 如何验证 / Verification

> 说明：当前发布的 `星流书阁.exe` **未签名**，下述有效签名结果仅在未来通过签名流程后才会出现。当前可先用哈希与源码比对（见末尾两条）核对下载包是否被改动。

- Windows PowerShell：
  ```powershell
  Get-AuthenticodeSignature .\星流书阁.exe | Format-List Status, StatusMessage, SignerCertificate, TimeStamperCertificate
  ```
  已签名版本应显示有效签名，签名者证书主体为 **SignPath Foundation**；发布者名称显示为 SignPath Foundation，而不是个人。
- 或使用 Windows SDK 的 `signtool.exe`：
  ```powershell
  signtool verify /pa /v 星流书阁.exe
  ```
- 将下载的 zip 的 SHA-256 与同一 GitHub Release 中的 `SHA256SUMS.txt` 比对。
- 源码与构建脚本全部公开，可自行从标签重新构建比对（构建结果可能因时间戳/zip 压缩差异导致哈希不同，但文件清单与 `星流书阁.exe` 的编译源一致）。

## 5. 安全报告 / Reporting

如发现签名异常、构建链问题或安全漏洞，请不要公开提交利用细节；参见 `SECURITY.md` 通过 GitHub 私下报告。

## 6. 隐私 / Privacy

本项目隐私政策见 [`隐私说明.md`](隐私说明.md)。

星流书阁是本地优先、完全离线的程序：不注册账号、零遥测、不向任何外部服务器上传数据；仅在用户主动开启「局域网共享」并访问本机/同一局域网地址时才在本地网络内提供访问。

**This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.**

## 7. 许可 / License

星流书阁项目代码采用 **GNU AGPL-3.0-only**（见 `LICENSE`），所有自有源代码均在本仓库公开；不含闭源专有组件。

- **当前不提供商业双许可**：项目只按 AGPL-3.0-only 发布。SignPath Foundation 的免费开源签名条款要求项目使用 OSI 认可的开源许可证且**不得有 commercial dual-licensing**（见 <https://signpath.org/terms.html> “OSS License: The project must use an OSI-approved Open Source license without commercial dual-licensing for all components.”），因此保留单一 AGPL-3.0 许可以维持未来重申免费签名或改用付费签名证书的资格。
- 外部贡献通过 `CLA.md` 授予维护者再许可权；若未来维护者决定启用商业双许可，将另行公告，并相应停止向 SignPath Foundation 申请免费签名（或改用允许商业许可的付费代码签名证书，如 OV 证书），且不追溯限制任何人已按 AGPL 获得的权利。详见 `LICENSING.md`。