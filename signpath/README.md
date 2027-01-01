# SignPath Foundation 接入说明（星流书阁）

本目录的 `artifact-configuration.xml` 用于 SignPath 对 GitHub Actions 产物里的 `星流书阁/星流书阁.exe` 做 Authenticode 签名（含时间戳）。GitHub 工作流定义在 `.github/workflows/release.yml`。

> **当前状态（2026-12-30）：未签名，申请未获批。**
> 2026-12-30 向 SignPath Foundation 提交的首次免费开源代码签名申请**未获批准**：项目刚开源，公开可见度与外部声誉信号不足；该判断针对公开度与声誉，**不是对代码质量或安全性的评价**。当前所有发布包与 `星流书阁.exe` 均为 **unsigned（未签名）**，暂不提供签名包。
>
> 下面的配置步骤保留为**备用**：待积累公开使用量与外部反馈后，可按本说明再次提交申请；也可改用付费代码签名证书订阅。在此之前，标签构建只发布文件名带 `unsigned` 的未签名包。
>
> 免费签名只适用于符合条件的开源项目；若未来获批，证书由 SignPath Foundation 签发，Windows 上显示的发布者是 **SignPath Foundation**。签名私钥由 SignPath 托管，星流书阁不保存任何证书私钥。

## 一、重申申请前已具备的事项（备用）

- [x] 仓库公开、许可证为 OSI 认可的 MIT（`LICENSE`）
- [x] 项目自有代码全部开源，无闭源专有组件（第三方组件见 `THIRD_PARTY_NOTICES.md`）
- [x] 有公开的代码签名政策（`SIGNING_POLICY.md`）和构建/发布工作流（`.github/workflows/release.yml`）
- [x] 所有构建均在 GitHub 托管 `windows-latest` 运行器上完成
- [x] 已有可下载的正式发布包（GitHub Releases，由同一条工作流构建）

## 二、重申申请与配置步骤（备用）

1. 再次提交时打开 <https://signpath.org/apply>，按 SignPath Foundation 的申请流程提交项目：
   - 项目主页 / 仓库：`https://github.com/StellahynZ/shuge-library`
   - 下载页：`https://github.com/StellahynZ/shuge-library/releases/latest`
   - 代码签名政策：`https://github.com/StellahynZ/shuge-library/blob/main/SIGNING_POLICY.md`
   - 隐私政策：`https://github.com/StellahynZ/shuge-library/blob/main/隐私说明.md`
   - 说明构建产物为 Windows 便携 ZIP 内的 `.NET Framework 4` 启动器 `星流书阁/星流书阁.exe`
   - 说明第三方组件：Mozilla pdf.js（Apache-2.0）与 Python 3.12 embeddable runtime（PSF-2.0），均为原样系统库/运行库
2. 获批后在 SignPath 控制台完成配置：
   - 项目 slug：`shuge`
   - 签名策略 slug：`release-signing`
   - Artifact configuration slug：`shuge-windows-portable`，内容直接粘贴 `signpath/artifact-configuration.xml`
     - 该配置要求传入参数 `version`（值为 `server.py` 中的 `VERSION`，如 `V2.5.20261231.13`），并强制校验 `星流书阁/星流书阁.exe` 的 `ProductName=星流书阁` 与 `ProductVersion=${version}`；`.github/workflows/release.yml` 已在提交签名请求时自动传入该参数。
   - Trusted Build System 选择 **GitHub.com** 并关联本仓库
   - 安装 SignPath GitHub App 到本仓库（`https://github.com/apps/signpath`）
3. 在 GitHub 仓库 `Settings → Secrets and variables → Actions` 中配置：
   - **Secret**：`SIGNPATH_API_TOKEN`（SignPath 中创建的 CI 提交者 API Token，只授予提交签名请求的权限，不需要批准权限）
   - **Variables**（如果 slug 与默认值不同才需要）：
     - `SIGNPATH_ORGANIZATION_ID`（必填）
     - `SIGNPATH_PROJECT_SLUG`（默认 `shuge`）
     - `SIGNPATH_SIGNING_POLICY_SLUG`（默认 `release-signing`）
     - `SIGNPATH_ARTIFACT_CONFIGURATION_SLUG`（默认 `shuge-windows-portable`）
4. 打标签并推送，例如：
   ```powershell
   git tag v2.5.20261230.7
   git push origin v2.5.20261230.7
   ```
   工作流会自动构建、上传待签名目录、提交 SignPath 签名请求；维护者在 SignPath 中批准后，工作流自动打包 `XingliuShuge-<版本>-windows-portable-signed.zip` 并发布到 GitHub Release。

## 三、未配置凭据 / 申请未获批时（当前状态）

- 当前即处于此状态：标签构建仍然会跑完整构建，并自动发布 `XingliuShuge-<版本>-windows-portable-unsigned.zip`（文件名明确写 `unsigned`），Release 说明里也会标注未签名。
- `workflow_dispatch` 手动触发只构建并保存工作流产物，不发布 Release。
- 只有 `v*` 标签且配置了 `SIGNPATH_API_TOKEN`（或未来改用付费签名证书凭据）时才会提交签名请求。

## 四、验证签名（未来获批后使用）

> 当前发布的 exe 未签名，下面的 `Status : Valid` 结果仅在未来签名后才会出现；现阶段可核对发布页 `SHA256SUMS.txt` 与本地哈希是否一致。

```powershell
Get-AuthenticodeSignature .\星流书阁.exe | Format-List Status, StatusMessage, SignerCertificate, TimeStamperCertificate
```

若未来获批，已签名时应显示 `Status : Valid`，证书主体为 `SignPath Foundation`。也可用 Windows SDK 的 `signtool verify /pa /v 星流书阁.exe`。