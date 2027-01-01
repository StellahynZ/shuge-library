# 星流书阁 · WebView2 自持壳评估（Spike 结论文档）

> 日期：2027-01-01；对应版本：V2.5.20270101.29。本文件是独立评估结论，不表示本轮已更换桌面壳。

## 1. 为什么评估

当前桌面壳 `desktop/ShugeShell.cs` 是 WinForms 托盘程序，负责启动本机 Python 服务、用系统 Edge/Chrome 的 `--app` 模式打开页面窗口、托盘菜单、文件关联与全局老板键（`RegisterHotKey` + `ShowWindow(SW_HIDE)`）。页面窗口属于 `msedge.exe`/`chrome.exe` 进程，**壳无法对该窗口调用 `SetWindowDisplayAffinity`**（本机实测返回“拒绝访问”），也无法做无边框/透明原生伴读小窗、窗口内老板键联动；因此系统级防屏捕与透明小窗只能通过 **WinForms + WebView2** 自持窗口实现。

## 2. 技术可行性与代价对比

| 能力 | 现有 Edge/Chrome `--app` 壳 | WinForms + WebView2 自持壳 |
|---|---|---|
| 页面渲染 / 离线 | 依赖本机已装 Edge/Chrome（Win10/11 基本自带） | 依赖 WebView2 Evergreen Runtime（Win11 自带，Win10 多数已装，仍需兜底检测） |
| 系统级防屏捕 `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` | 不可行（窗口不属于壳进程；实测拒绝访问） | 可行（Win10 2004+；旧系统 `WDA_MONITOR` 体验差） |
| 无边框 / 透明 / 自定义伴读小窗 | 不可行（浏览器页面做不到） | 可行（需处理 DPI、拖动、置顶、多窗同步） |
| 内置老板键（隐藏/恢复同进程窗口） | 已有（按标题 + 进程名 EnumWindows 查找） | 更简单直接（持有 HWND） |
| 体积 / 依赖 | 壳 exe ~188 KB，无额外 DLL | 需随包 WebView2Loader.dll / WinForms 包装或依赖系统运行时；体积与启动路径增加 |
| 离线 / 绿色便携 | 优（仅本机浏览器） | 需保证 Runtime 离线可用/给出检测与安装指引 |
| 签名 / 供应链 | 现为 unsigned，SignPath 申请未获批 | 引入微软 WebView2 分发条款与额外 DLL 清单（THIRD_PARTY_NOTICES 需更新） |
| 回归风险 | 已稳定，57 组回归 + 真机测试覆盖 | 需重写壳、重跑全部 UI/老板键/全屏/下载/文件选择路径与回归 |

## 3. 本轮已落实的替代方案

1. **诚实边界**：护读设置与文档继续明确写“系统级防屏捕不支持，页内毛玻璃不拦截系统截图”，不放永远失败的开关。
2. **伴读小窗 POC（已移除）**：`web/enhance.js` 的 Document PiP 只读镜像实现已移除，避免额外小窗干扰阅读；透明/无边框原生小窗留给 WebView2 决策。
3. **老板键稳定化**：保留并修好无窗口不弹窗、按标题找 Edge 窗口、热键占用提示、boss_state 暂停朗读。

## 4. 结论与建议

- **本轮不换壳**：收益（系统级防屏捕、透明小窗）明确，但代价涉及体积/运行时/签名/全量回归；在当前“零外联、绿色便携、unsigned”口径下风险大于收益。
- **建议后续立项条件**：① 有真实用户明确把“系统级防屏捕/透明小窗”列为刚需；② 目标机器 WebView2 Runtime 覆盖率达到 ≥95% 或愿意随包分发固定版本 Runtime；③ 完成一个独立 spike 分支验证：截屏/OBS/Win+Shift+S/QQ 截屏、DPI 缩放、老板键、单实例、升级路径、完整回归。满足后再决定是否替换壳；现有 `ShugeShell.cs` 保持主线。
