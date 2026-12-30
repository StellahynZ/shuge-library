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

## 威胁模型

书阁是本地优先的个人书库工具，安全设计针对以下场景：

- 本机其他用户或浏览器页面在同一台电脑上访问本地服务（同源校验、CSRF、回环判定）；
- 局域网共享开启后，同一 Wi-Fi 内的手机/平板/电脑访问（私网来源校验、账号分权、访客只读）；
- 用户导入/上传的恶意书籍文件（文件头魔数校验、压缩包路径穿越/符号链接/数量与大小上限、XML 实体防护、JSON 长度与字段约束）；
- 登录凭证与会话保护（scrypt 加盐哈希、HttpOnly + SameSite Cookie、登录限流、会话失效）。

以下场景**不在**本项目的威胁模型与防护范围内：物理接触设备后的取证、操作系统或浏览器自身漏洞、被篡改或来源不明的二进制发布包、侧信道攻击，以及本机管理员主动绕过本机安全设置。

## 残余风险与免责

- 软件按 MIT 许可证「现状（AS IS）」提供，不保证不存在尚未发现的漏洞，也不承诺绝对安全、永不出错或零风险；下文的安全措施用于降低风险，而不是消除风险。
- 局域网共享为 HTTP 明文，仅应在可信内网（家里/宿舍）使用，不要在公共 Wi-Fi 开启；本地数据库与备份文件未加密，介意者请自行对 `data/` 目录加密或置于加密磁盘。
- 本项目为个人维护，不提供 SLA 级别的修复时效承诺；漏洞修复以公开仓库的提交与版本更新为准。

## 安全边界（设计承诺）

- 默认只监听 `127.0.0.1`；局域网共享默认关闭，显式开启后只接受回环与 RFC1918/链路本地地址，公网来源一律拒绝。
- 所有写请求校验 Origin / Sec-Fetch-Site / Content-Type / CSRF Token；密码使用 scrypt 哈希；会话 Cookie 为 HttpOnly。
- 不发起任何外部网络请求；不内置遥测、自动更新或云同步。
- 发布构建由 GitHub Actions 从公开标签构建；通过 SignPath Foundation 的开源签名流程后，发布包内的 `书阁.exe` 由 SignPath Foundation 证书签名（详见 `SIGNING_POLICY.md`）。
## 无外联架构不变量（v2.8 起，默认收紧外联）

书阁从设计上**不存在任何接入外网的接口**，不是“有一个开关但默认关”。由 `scripts/audit_no_outbound.py` 在每次发布前自动审计：

1. **服务端零出站客户端**：不引入 `requests / httpx / aiohttp / urllib.request / http.client / websocket / ftplib / smtplib / paramiko / boto3` 等网络客户端，不提供 URL 导入、URL 封面、URL 抓取、在线更新、遥测上报、错误上报、代理/转发/远程代理等任何可被利用做 SSRF 或外联的接口；内部自检（探测本机是否已有书阁实例）只连接显式回环 `127.0.0.1` 的原始 socket。
2. **浏览器侧收紧**：主页面响应头 CSP 为 `default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; media-src 'self' blob:; connect-src 'self'; worker-src 'self' blob:; frame-src 'self' blob: data:; manifest-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'`，无 `unsafe-eval`、无通配、无外域 script/style/font/frame；不引用任何 CDN/外部字体/外链资源；前端所有请求只用同源相对路径；离线包保持更严格的 `default-src 'none'; connect-src 'none'`。另加 `Cross-Origin-Resource-Policy: same-origin`、`X-Permitted-Cross-Domain-Policies: none`、`Permissions-Policy` 禁用摄像头/麦克风/定位等。
3. **Host 白名单**：只接受 `localhost`、回环/私网 IP 字面量、本机主机名或自身配置地址；拒绝缺失 Host、带 `@ / \` 等畸形 Host、公网域名（防 DNS rebinding）；HTTP/1.0 无 Host 同样 403。
4. **入口防护不放宽**：继续强制私网来源（`_lan_guard`）、严格同源 Origin、SameSite Cookie、CSRF、登录限流；不返回任何宽松 CORS（无 `Access-Control-Allow-Origin`，OPTIONS 不预检放行）。
5. **上传与导入**：校验 Content-Type、Content-Length（≤600MB）、文件名清洗（`safe_filename_part` + basename）、扩展名白名单、真实文件头魔数（HTML 冒充 EPUB 返回 `SH-UPLOAD-006`）；压缩包解压有路径穿越/盘符/符号链接/文件数与总大小上限；导入同步数据限制 64KB、书签数、book_id 正则与指纹。
6. **XML 安全**：所有 XML 解析统一走 `shuge_safety.xml_fromstring / xml_iterparse`，拒绝 `DOCTYPE / ENTITY`（XXE 与 Billion Laughs 实体膨胀），并有 64MB 大小上限。
7. **错误不泄露内部**：统一 `SH-<领域>-<3位>` 错误码 + 中文用户文案 + `rid`；堆栈/SQL/内部路径只写日志不返回给客户端。
