// 星流书阁桌面壳（.NET Framework WinForms，绿色单文件，完全离线，不依赖 Electron/Tauri/联网）
// 功能：启动/复用本机星流书阁服务；托盘常驻与最小化；托盘菜单打开星流书阁/导入文件/注册文件关联/退出；
//       接收命令行传入的书籍路径（双击关联文件或拖拽文件到 exe），调用本机 /api/local_import 导入。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("星流书阁")]
[assembly: AssemblyDescription("星流书阁本地书库 - 绿色桌面启动器")]
[assembly: AssemblyConfiguration("")]
[assembly: AssemblyCompany("星流书阁")]
[assembly: AssemblyProduct("星流书阁")]
[assembly: AssemblyCopyright("Copyright © 2026 星流书阁")]
[assembly: AssemblyTrademark("")]
[assembly: AssemblyCulture("")]
[assembly: AssemblyVersion("2.5.0.29")]
[assembly: AssemblyFileVersion("2.5.0.29")]
[assembly: AssemblyInformationalVersion("V2.5.20270101.29")]
[assembly: ComVisible(false)]

namespace ShugeShell
{
    static class Program
    {
        static readonly string[] AssociateExts = new string[] { ".epub", ".txt", ".pdf", ".mobi", ".azw3", ".fb2", ".cbz", ".cbc", ".cbr", ".cb7", ".cbt", ".cba", ".umd", ".html", ".htm", ".docx", ".md" };
        static string BaseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        static int Port = 8765;
        static string Url = "http://127.0.0.1:8765/";
        static Process ServerProc = null;
        static NotifyIcon Tray = null;
        static StatusForm Panel = null;
        static bool Exiting = false;
        static Mutex SingleMutex = null;
        static Process BrowserProc = null;
        static IntPtr BrowserHwnd = IntPtr.Zero;
        static bool BossHidden = false;

        // 通知本地服务当前是否被老板键隐藏（页面轮询 /api/health 后暂停 / 恢复朗读）
        static void PostBossState(bool hidden)
        {
            try
            {
                ThreadPool.QueueUserWorkItem(delegate {
                    try
                    {
                        string csrf = GetCsrf();
                        if (csrf.Length > 0) HttpPostJson("api/client/boss_state", hidden ? "{\"hidden\":true}" : "{\"hidden\":false}", csrf);
                    }
                    catch (Exception) { }
                });
            }
            catch (Exception) { }
        }

        // 在已运行的 Edge/Chrome 窗口中按标题查找星流书阁应用窗口（--app 复用同一配置进程时新进程会立刻退出）
        static IntPtr FindAppWindow()
        {
            IntPtr found = IntPtr.Zero, foundFull = IntPtr.Zero;
            try
            {
                EnumWindows(delegate(IntPtr h, IntPtr l)
                {
                    try
                    {
                        StringBuilder sb = new StringBuilder(256);
                        GetWindowText(h, sb, sb.Capacity);
                        string title = sb.ToString();
                        // 只认桌面壳自己开的 --app 窗口（标题带「桌面阅读」），绝不把用户日常 Edge 的书阁标签页当成应用窗口
                        if (title.IndexOf("星流书阁", StringComparison.Ordinal) < 0) return true;
                        if (title.IndexOf("桌面阅读", StringComparison.Ordinal) < 0) return true;
                        uint pid; GetWindowThreadProcessId(h, out pid);
                        if (pid == 0) return true;
                        string pn = "";
                        try { pn = Process.GetProcessById((int)pid).ProcessName.ToLowerInvariant(); } catch (Exception) { return true; }
                        if (pn != "msedge" && pn != "chrome") return true;
                        found = h; foundFull = h;
                        return false;
                    }
                    catch (Exception) { }
                    return true;
                }, IntPtr.Zero);
            }
            catch (Exception) { }
            return foundFull != IntPtr.Zero ? foundFull : found;
        }

        [STAThread]
        static int Main(string[] args)
        {
            try
            {
                LoadConfig();
                if (args.Length > 0 && args[0] == "--register-associations") { RegisterAssociations(); return 0; }
                if (args.Length > 0 && args[0] == "--unregister-associations") { UnregisterAssociations(); return 0; }
                if (args.Length > 0 && args[0] == "--stop") { StopServer(false); return 0; }
                List<string> files = new List<string>();
                bool showPanel = false;
                for (int i = 0; i < args.Length; i++)
                {
                    if (args[i] == "--show-panel") showPanel = true;
                    else if (args[i] == "--import" && i + 1 < args.Length) { AddFile(files, args[++i]); }
                    else if (!args[i].StartsWith("--")) AddFile(files, args[i]);
                }
                bool created;
                SingleMutex = new Mutex(true, "ShugeDesktopShell_Local", out created);
                bool serverUp = HealthOk();
                if (!serverUp)
                {
                    StartServer();
                    serverUp = WaitHealth(30);
                    if (!serverUp)
                    {
                        MessageBox.Show("星流书阁本地服务启动失败。\n请确认程序目录完整（包含 runtime、server.py、config.json），或双击「启动星流书阁.bat」查看错误信息。", "星流书阁", MessageBoxButtons.OK, MessageBoxIcon.Error);
                        return 1;
                    }
                }
                if (files.Count > 0) ImportFiles(files);
                // 已有实例且只是打开/导入：处理完直接退出
                if (!created && !showPanel)
                {
                    if (files.Count == 0) OpenBrowser();
                    return 0;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                StatusForm.ProgramPort = Port; StatusForm.ProgramUrl = Url;
                SetupTray();
                Panel = new StatusForm();
                Application.ApplicationExit += delegate { CleanupTray(); };
                if (showPanel)
                {
                    Panel.Show();
                    Application.Run(Panel);
                }
                else
                {
                    // 正常启动不再弹出控制面板小窗：只保留托盘图标与阅读窗口。
                    // 访问 Handle 只为创建隐藏窗口句柄，让全局老板键 Ctrl+Alt+H 仍能注册并接收消息。
                    try { IntPtr hiddenHandle = Panel.Handle; } catch (Exception) { }
                    OpenBrowser();
                    Application.Run();
                }
                return 0;
            }
            catch (Exception ex)
            {
                try { MessageBox.Show("星流书阁桌面壳出错：" + ex.Message, "星流书阁", MessageBoxButtons.OK, MessageBoxIcon.Error); } catch (Exception) { }
                return 2;
            }
        }

        static void AddFile(List<string> files, string p)
        {
            try
            {
                string clean = p.Trim().Trim('"');
                if (clean.Length > 0 && File.Exists(clean)) files.Add(Path.GetFullPath(clean));
                else if (clean.Length > 0 && Directory.Exists(clean)) files.Add(Path.GetFullPath(clean));
            }
            catch (Exception) { }
        }

        static void LoadConfig()
        {
            try
            {
                string cfg = Path.Combine(BaseDir, "config.json");
                if (File.Exists(cfg))
                {
                    string s = File.ReadAllText(cfg, Encoding.UTF8);
                    Match m = Regex.Match(s, "\"port\"\\s*:\\s*(\\d+)");
                    if (m.Success) { int p; if (int.TryParse(m.Groups[1].Value, out p) && p > 0 && p < 65536) Port = p; }
                }
            }
            catch (Exception) { }
            Url = "http://127.0.0.1:" + Port + "/";
        }

        static bool HealthOk()
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(Url + "api/health");
                req.Timeout = 1200; req.ReadWriteTimeout = 1500; req.Proxy = null;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                using (StreamReader sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                {
                    string s = sr.ReadToEnd();
                    return resp.StatusCode == HttpStatusCode.OK && s.IndexOf("\"app\": \"shuge\"") >= 0;
                }
            }
            catch (Exception) { return false; }
        }

        static bool WaitHealth(int seconds)
        {
            DateTime end = DateTime.Now.AddSeconds(seconds);
            while (DateTime.Now < end)
            {
                if (HealthOk()) return true;
                Thread.Sleep(350);
            }
            return false;
        }

        static void StartServer()
        {
            string py = Path.Combine(BaseDir, @"runtime\python\python.exe");
            string server = Path.Combine(BaseDir, "server.py");
            if (!File.Exists(py) || !File.Exists(server)) return;
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = py;
            psi.Arguments = "\"" + server + "\" --no-browser";
            psi.WorkingDirectory = BaseDir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            try { ServerProc = Process.Start(psi); } catch (Exception) { ServerProc = null; }
        }

        // 优先用 Edge/Chrome 的“应用窗口”模式打开阅读窗口（独立配置目录，便于老板键隐藏/恢复）；
        // 找不到浏览器时退回系统默认浏览器。
        static string FindBrowserExe()
        {
            string pf86 = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86);
            string pf = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA") ?? "";
            string[] cands = new string[] {
                Path.Combine(pf86, @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(pf, @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(local, @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(pf, @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(pf86, @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(local, @"Google\Chrome\Application\chrome.exe")
            };
            for (int i = 0; i < cands.Length; i++) { try { if (File.Exists(cands[i])) return cands[i]; } catch (Exception) { } }
            return "";
        }

        static bool TryOpenAppWindow()
        {
            IntPtr existing = FindAppWindow();
            if (existing != IntPtr.Zero)
            {
                BrowserHwnd = existing; BossHidden = false;
                try { ShowWindow(BrowserHwnd, 9 /*SW_RESTORE*/); SetForegroundWindow(BrowserHwnd); } catch (Exception) { }
                PostBossState(false);
                return true;
            }
            string exe = FindBrowserExe();
            if (exe.Length == 0) return false;
            try
            {
                string profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"XingliuShuge\ReaderProfile");
                try { Directory.CreateDirectory(profile); } catch (Exception) { }
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = exe;
                psi.Arguments = "--app=\"" + Url + "?desktop=1\" --user-data-dir=\"" + profile + "\" --window-size=1440,920 --no-first-run --no-default-browser-check --disable-features=msEdgeMouseGestureSupported,msEdgeMouseGestureDefaultEnabled --enable-features=kEdgeMouseGestureDisabledInCN";
                psi.UseShellExecute = false;
                BrowserProc = Process.Start(psi);
                if (BrowserProc == null) return false;
                for (int i = 0; i < 50; i++)
                {
                    Thread.Sleep(150);
                    try
                    {
                        BrowserProc.Refresh();
                        if (BrowserProc.HasExited)
                        {
                            IntPtr f0 = FindAppWindow();
                            if (f0 != IntPtr.Zero) { BrowserHwnd = f0; BossHidden = false; PostBossState(false); return true; }
                            break;
                        }
                        if (BrowserProc.MainWindowHandle != IntPtr.Zero)
                        {
                            BrowserHwnd = BrowserProc.MainWindowHandle;
                            BossHidden = false;
                            PostBossState(false);
                            return true;
                        }
                    }
                    catch (Exception) { }
                }
                if (BrowserHwnd == IntPtr.Zero || !IsWindow(BrowserHwnd))
                {
                    IntPtr f1 = FindAppWindow();
                    if (f1 != IntPtr.Zero) { BrowserHwnd = f1; BossHidden = false; PostBossState(false); return true; }
                }
            }
            catch (Exception) { }
            return BrowserHwnd != IntPtr.Zero;
        }

        static void OpenBrowser()
        {
            try
            {
                if (BrowserHwnd == IntPtr.Zero || !IsWindow(BrowserHwnd)) BrowserHwnd = FindAppWindow();
                if (BrowserHwnd != IntPtr.Zero && IsWindow(BrowserHwnd))
                {
                    bool wasHidden = BossHidden || !IsWindowVisible(BrowserHwnd);
                    ShowWindow(BrowserHwnd, 9 /*SW_RESTORE*/);
                    SetForegroundWindow(BrowserHwnd);
                    BossHidden = false;
                    if (wasHidden) PostBossState(false);
                    return;
                }
            }
            catch (Exception) { }
            if (TryOpenAppWindow()) return;
            try { Process.Start(Url); } catch (Exception) { }
        }

        static void ToggleBoss()
        {
            try
            {
                if (BrowserHwnd == IntPtr.Zero || !IsWindow(BrowserHwnd)) BrowserHwnd = FindAppWindow();
                if (BrowserHwnd == IntPtr.Zero || !IsWindow(BrowserHwnd))
                {
                    // 没有阅读窗口时不再反向弹窗：仅提示用户先打开
                    if (Tray != null) Tray.ShowBalloonTip(1800, "星流书阁", "当前没有可隐藏的阅读窗口。请先点“打开星流书阁”。", ToolTipIcon.Info);
                    return;
                }
                if (BossHidden || !IsWindowVisible(BrowserHwnd))
                {
                    ShowWindow(BrowserHwnd, 9 /*SW_RESTORE*/);
                    SetForegroundWindow(BrowserHwnd);
                    BossHidden = false;
                    PostBossState(false);
                }
                else
                {
                    PostBossState(true);
                    ShowWindow(BrowserHwnd, 0 /*SW_HIDE*/);
                    BossHidden = true;
                }
            }
            catch (Exception) { }
        }

        static string HttpGet(string path)
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(Url + path);
            req.Timeout = 4000; req.Proxy = null;
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            using (StreamReader sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                return sr.ReadToEnd();
        }

        static string HttpPostJson(string path, string json, string csrf)
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(Url + path);
            req.Method = "POST"; req.Timeout = 12000; req.Proxy = null;
            req.ContentType = "application/json; charset=utf-8";
            if (!String.IsNullOrEmpty(csrf)) req.Headers["X-CSRF-Token"] = csrf;
            byte[] data = Encoding.UTF8.GetBytes(json);
            req.ContentLength = data.Length;
            using (Stream s = req.GetRequestStream()) s.Write(data, 0, data.Length);
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            using (StreamReader sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                return sr.ReadToEnd();
        }

        static string EscapeJson(string s)
        {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '\\') sb.Append("\\\\");
                else if (c == '"') sb.Append("\\\"");
                else if (c == '\n') sb.Append("\\n");
                else if (c == '\r') sb.Append("\\r");
                else if (c == '\t') sb.Append("\\t");
                else if (c < 32) sb.Append("\\u" + ((int)c).ToString("x4"));
                else sb.Append(c);
            }
            return sb.ToString();
        }

        static string GetCsrf()
        {
            try
            {
                string s = HttpGet("api/auth/state");
                Match m = Regex.Match(s, "\"csrf\"\\s*:\\s*\"([^\"]+)\"");
                if (m.Success) return m.Groups[1].Value;
            }
            catch (Exception) { }
            return "";
        }

        static void ImportFiles(List<string> files)
        {
            if (files == null || files.Count == 0) return;
            try
            {
                string csrf = GetCsrf();
                StringBuilder sb = new StringBuilder();
                sb.Append("{\"paths\":[");
                for (int i = 0; i < files.Count; i++)
                {
                    if (i > 0) sb.Append(",");
                    sb.Append("\"" + EscapeJson(files[i]) + "\"");
                }
                sb.Append("]}");
                string resp = HttpPostJson("api/local_import", sb.ToString(), csrf);
                if (Tray != null)
                {
                    int n = files.Count;
                    try { Match m = Regex.Match(resp, "\"(?:added|count|imported)\"\\s*:\\s*(\\d+)"); if (m.Success) n = int.Parse(m.Groups[1].Value); } catch (Exception) { }
                    Tray.ShowBalloonTip(2200, "星流书阁", "已提交导入 " + n + " 个文件，星流书阁会把它整理进书库。", ToolTipIcon.Info);
                }
            }
            catch (Exception ex)
            {
                if (Tray != null) Tray.ShowBalloonTip(2500, "星流书阁导入失败", ex.Message, ToolTipIcon.Warning);
            }
        }

        static void ShowPanel()
        {
            if (Panel == null) return;
            Panel.Show(); Panel.WindowState = FormWindowState.Normal; Panel.Activate();
        }

        static void ImportDialog()
        {
            using (OpenFileDialog dlg = new OpenFileDialog())
            {
                dlg.Title = "选择要导入星流书阁的文件（可多选）";
                dlg.Multiselect = true;
                dlg.Filter = "电子书与压缩包|*.epub;*.txt;*.pdf;*.mobi;*.azw3;*.fb2;*.cbz;*.cbc;*.cbr;*.cb7;*.cbt;*.cba;*.umd;*.docx;*.html;*.zip;*.rar;*.7z|所有文件|*.*";
                if (dlg.ShowDialog() == DialogResult.OK)
                {
                    List<string> fs = new List<string>();
                    for (int i = 0; i < dlg.FileNames.Length; i++) AddFile(fs, dlg.FileNames[i]);
                    ThreadPool.QueueUserWorkItem(delegate { ImportFiles(fs); });
                }
            }
        }

        static void SetupTray()
        {
            Tray = new NotifyIcon();
            Tray.Text = "星流书阁 · 本地书库";
            try
            {
                string png = Path.Combine(BaseDir, @"web\icons\icon-192.png");
                if (File.Exists(png))
                {
                    using (Bitmap bmp = new Bitmap(png))
                    { Tray.Icon = Icon.FromHandle(bmp.GetHicon()); }
                }
            }
            catch (Exception) { }
            if (Tray.Icon == null) Tray.Icon = SystemIcons.Application;
            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("打开星流书阁", null, delegate { OpenBrowser(); });
            menu.Items.Add("老板键：隐藏 / 显示阅读窗口（Ctrl+Alt+H）", null, delegate { ToggleBoss(); });
            menu.Items.Add("显示控制面板", null, delegate { ShowPanel(); });
            menu.Items.Add("导入文件到星流书阁…", null, delegate { ImportDialog(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("注册双击打开（.epub/.txt/.pdf 等，写入当前用户）", null, delegate { RegisterAssociations(); Tray.ShowBalloonTip(2000, "星流书阁", "文件关联已注册：双击书籍文件即用星流书阁打开。", ToolTipIcon.Info); });
            menu.Items.Add("取消文件关联", null, delegate { UnregisterAssociations(); Tray.ShowBalloonTip(2000, "星流书阁", "已取消星流书阁文件关联。", ToolTipIcon.Info); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("退出星流书阁（停止本地服务）", null, delegate { ExitAll(); });
            Tray.ContextMenuStrip = menu;
            Tray.DoubleClick += delegate { OpenBrowser(); };
            Tray.Visible = true;
            Tray.ShowBalloonTip(2500, "星流书阁已启动", "本地服务运行中：127.0.0.1:" + Port + "（仅本机 / 局域网，完全离线）。右键托盘图标可导入文件、注册双击打开或退出。", ToolTipIcon.Info);
        }

        static void CleanupTray()
        {
            try { if (Tray != null) { Tray.Visible = false; Tray.Dispose(); Tray = null; } } catch (Exception) { }
        }

        public static void ImportDialogPublic() { ImportDialog(); }
        public static void ExitPublic() { ExitAll(); }
        public static void ToggleBossPublic() { ToggleBoss(); }
        public static void OpenBrowserPublic() { OpenBrowser(); }
        public static void NotifyHotkeyFail()
        {
            try { if (Tray != null) Tray.ShowBalloonTip(3200, "星流书阁", "老板键 Ctrl+Alt+H 注册失败（可能被其他程序占用）。仍可通过托盘菜单隐藏 / 显示阅读窗口。", ToolTipIcon.Warning); } catch (Exception) { }
        }

        static void ExitAll()
        {
            if (Exiting) return;
            Exiting = true; StatusForm.ProgramExiting = true;
            try { Panel.Hide(); } catch (Exception) { }
            StopServer(true);
            CleanupTray();
            Application.Exit();
        }

        static void StopServer(bool onlyOwned)
        {
            try
            {
                string csrf = GetCsrf();
                HttpPostJson("api/shutdown", "{}", csrf);
            }
            catch (Exception) { }
            Thread.Sleep(500);
            try
            {
                if (ServerProc != null && !ServerProc.HasExited) { ServerProc.Kill(); }
            }
            catch (Exception) { }
            if (!onlyOwned && ServerProc == null) { /* 由外部脚本启动的服务收到 /api/shutdown 会自行退出 */ }
        }

        static void RegisterAssociations()
        {
            string exe = Path.Combine(BaseDir, "星流书阁.exe");
            if (!File.Exists(exe)) { try { exe = Process.GetCurrentProcess().MainModule.FileName; } catch (Exception) { } }
            string progId = "Shuge.BookFile";
            using (RegistryKey cls = Registry.CurrentUser.CreateSubKey(@"Software\Classes\" + progId))
            {
                cls.SetValue("", "星流书阁电子书");
                using (RegistryKey icon = cls.CreateSubKey("DefaultIcon")) icon.SetValue("", "\"" + exe + "\",0");
                using (RegistryKey cmd = cls.CreateSubKey(@"shell\open\command")) cmd.SetValue("", "\"" + exe + "\" \"%1\"");
            }
            for (int i = 0; i < AssociateExts.Length; i++)
            {
                using (RegistryKey k = Registry.CurrentUser.CreateSubKey(@"Software\Classes\" + AssociateExts[i]))
                {
                    k.SetValue("", progId);
                }
            }
            // 通知资源管理器刷新关联
            try
            {
                SHChangeNotify(0x08000000, 0x0000, IntPtr.Zero, IntPtr.Zero);
            }
            catch (Exception) { }
        }

        static void UnregisterAssociations()
        {
            string progId = "Shuge.BookFile";
            for (int i = 0; i < AssociateExts.Length; i++)
            {
                try
                {
                    using (RegistryKey k = Registry.CurrentUser.OpenSubKey(@"Software\Classes\" + AssociateExts[i], true))
                    {
                        if (k != null && String.Equals(Convert.ToString(k.GetValue("")), progId, StringComparison.OrdinalIgnoreCase))
                            k.DeleteValue("", false);
                    }
                }
                catch (Exception) { }
            }
            try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\" + progId, false); } catch (Exception) { }
            try { SHChangeNotify(0x08000000, 0x0000, IntPtr.Zero, IntPtr.Zero); } catch (Exception) { }
        }

        [DllImport("shell32.dll")]
        static extern void SHChangeNotify(int eventId, int flags, IntPtr item1, IntPtr item2);
        delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
        [DllImport("user32.dll")]
        static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern int GetWindowText(IntPtr hWnd, StringBuilder sb, int maxCount);
        [DllImport("user32.dll")]
        static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
        [DllImport("user32.dll")]
        static extern bool IsWindow(IntPtr hWnd);
        [DllImport("user32.dll")]
        static extern bool IsWindowVisible(IntPtr hWnd);
        [DllImport("user32.dll")]
        static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
        [DllImport("user32.dll")]
        static extern bool SetForegroundWindow(IntPtr hWnd);
    }

    class StatusForm : Form
    {
        const int HOTKEY_ID = 0x5A47;
        const int WM_HOTKEY = 0x0312;
        bool hotkeyOk = false;
        Label bossLab = null;

        public StatusForm()
        {
            this.Text = "星流书阁";
            this.Width = 500; this.Height = 312;
            this.StartPosition = FormStartPosition.CenterScreen;
            this.FormBorderStyle = FormBorderStyle.FixedSingle;
            this.MaximizeBox = false;
            this.BackColor = Color.FromArgb(14, 13, 22);
            this.ForeColor = Color.FromArgb(242, 237, 228);
            this.DoubleBuffered = true;
            this.SetStyle(ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint, true);
            this.Paint += new PaintEventHandler(OnCardPaint);

            Label brand = new Label();
            brand.Text = "星流书阁"; brand.Font = new Font("Microsoft YaHei UI", 19f, FontStyle.Bold);
            brand.ForeColor = Color.FromArgb(242, 237, 228); brand.Left = 108; brand.Top = 30; brand.Width = 360; brand.Height = 38;
            brand.BackColor = Color.Transparent;
            Label sub = new Label();
            sub.Text = "星流礼赞 · 月夜藏书票 · 本地离线书库";
            sub.Font = new Font("Microsoft YaHei UI", 9f);
            sub.ForeColor = Color.FromArgb(199, 181, 255); sub.Left = 110; sub.Top = 70; sub.Width = 360; sub.Height = 22;
            sub.BackColor = Color.Transparent;
            Label desc = new Label();
            desc.Text = "本地服务运行中：http://127.0.0.1:" + Program_Port + "/\r\n完全离线 · 零遥测 · 仅本机 / 同 Wi-Fi 局域网可访问\r\n关闭本窗口会最小化到右下角托盘，不会停止服务。";
            desc.Left = 34; desc.Top = 112; desc.Width = 432; desc.Height = 60; desc.Font = new Font("Microsoft YaHei UI", 9f);
            desc.ForeColor = Color.FromArgb(185, 179, 201); desc.BackColor = Color.Transparent;
            bossLab = new Label();
            bossLab.Text = "老板键 Ctrl+Alt+H：随时隐藏 / 恢复阅读窗口 · 隐藏时朗读自动暂停";
            bossLab.Font = new Font("Microsoft YaHei UI", 8.5f);
            bossLab.ForeColor = Color.FromArgb(142, 136, 161); bossLab.Left = 34; bossLab.Top = 180; bossLab.Width = 440; bossLab.Height = 20;
            bossLab.BackColor = Color.Transparent;

            Button open = MakeButton("打开星流书阁", 34, 216, 168, true);
            open.Click += delegate { Program_OpenPublic(); };
            Button imp = MakeButton("导入文件…", 214, 216, 122, false);
            imp.Click += delegate { Program_ImportDialogPublic(); };
            Button exit = MakeButton("退出星流书阁", 348, 216, 122, false);
            exit.Click += delegate { Program_ExitPublic(); };

            this.Controls.Add(brand); this.Controls.Add(sub); this.Controls.Add(desc); this.Controls.Add(bossLab);
            this.Controls.Add(open); this.Controls.Add(imp); this.Controls.Add(exit);
            this.FormClosing += delegate(object s, FormClosingEventArgs e)
            {
                if (!Program_ExitingPublic && e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; this.Hide(); }
            };
        }

        Button MakeButton(string text, int left, int top, int width, bool primary)
        {
            Button b = new Button();
            b.Text = text; b.Left = left; b.Top = top; b.Width = width; b.Height = 40;
            b.FlatStyle = FlatStyle.Flat; b.Font = new Font("Microsoft YaHei UI", primary ? 10f : 9.5f, primary ? FontStyle.Bold : FontStyle.Regular);
            b.UseVisualStyleBackColor = false;
            if (primary)
            {
                b.BackColor = Color.FromArgb(199, 181, 255); b.ForeColor = Color.FromArgb(20, 17, 31);
                b.FlatAppearance.BorderSize = 0;
                b.FlatAppearance.MouseOverBackColor = Color.FromArgb(214, 200, 255);
            }
            else
            {
                b.BackColor = Color.FromArgb(23, 21, 34); b.ForeColor = Color.FromArgb(242, 237, 228);
                b.FlatAppearance.BorderSize = 1; b.FlatAppearance.BorderColor = Color.FromArgb(58, 53, 84);
                b.FlatAppearance.MouseOverBackColor = Color.FromArgb(34, 31, 50);
            }
            b.Cursor = Cursors.Hand;
            return b;
        }

        void OnCardPaint(object sender, PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            // 顶部淡紫微光
            using (System.Drawing.Drawing2D.LinearGradientBrush br = new System.Drawing.Drawing2D.LinearGradientBrush(new Rectangle(0, 0, this.Width, 100), Color.FromArgb(42, 34, 70), Color.FromArgb(14, 13, 22), 90f))
            {
                g.FillRectangle(br, 0, 0, this.Width, 100);
            }
            // 星徽圆章
            int cx = 62, cy = 56, r = 27;
            using (SolidBrush halo = new SolidBrush(Color.FromArgb(44, 199, 181, 255))) g.FillEllipse(halo, cx - r - 6, cy - r - 6, (r + 6) * 2, (r + 6) * 2);
            using (SolidBrush fill = new SolidBrush(Color.FromArgb(199, 181, 255))) g.FillEllipse(fill, cx - r, cy - r, r * 2, r * 2);
            PointF[] star = new PointF[10];
            for (int i = 0; i < 10; i++)
            {
                double ang = -Math.PI / 2 + i * Math.PI / 5;
                double rr = (i % 2 == 0) ? 14.0 : 6.0;
                star[i] = new PointF((float)(cx + rr * Math.Cos(ang)), (float)(cy + rr * Math.Sin(ang)));
            }
            using (SolidBrush ink = new SolidBrush(Color.FromArgb(20, 17, 31))) g.FillPolygon(ink, star);
            // 分隔线
            using (Pen line = new Pen(Color.FromArgb(40, 242, 237, 228))) g.DrawLine(line, 34, 104, this.Width - 34, 104);
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            try { hotkeyOk = RegisterHotKey(this.Handle, HOTKEY_ID, 0x0003 /*MOD_ALT|MOD_CONTROL*/, 0x48 /*H*/); } catch (Exception) { hotkeyOk = false; }
            if (!hotkeyOk)
            {
                try
                {
                    bossLab.Text = "老板键注册失败：Ctrl+Alt+H 被其他程序占用（可用托盘菜单隐藏 / 显示）";
                    bossLab.ForeColor = Color.FromArgb(240, 170, 140);
                }
                catch (Exception) { }
                Program.NotifyHotkeyFail();
            }
        }

        protected override void OnHandleDestroyed(EventArgs e)
        {
            try { if (hotkeyOk) UnregisterHotKey(this.Handle, HOTKEY_ID); } catch (Exception) { }
            base.OnHandleDestroyed(e);
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == WM_HOTKEY && m.WParam.ToInt32() == HOTKEY_ID)
            {
                try { Program.ToggleBossPublic(); } catch (Exception) { }
                return;
            }
            base.WndProc(ref m);
        }

        [DllImport("user32.dll")]
        static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk);
        [DllImport("user32.dll")]
        static extern bool UnregisterHotKey(IntPtr hWnd, int id);

        public static int Program_Port { get { return ProgramPort; } }
        public static string Program_Url { get { return ProgramUrl; } }
        public static bool Program_ExitingPublic { get { return ProgramExiting; } }
        public static int ProgramPort = 8765;
        public static string ProgramUrl = "http://127.0.0.1:8765/";
        public static bool ProgramExiting = false;
        public static void Program_ImportDialogPublic() { Program.ImportDialogPublic(); }
        public static void Program_ExitPublic() { Program.ExitPublic(); }
        public static void Program_OpenPublic() { Program.OpenBrowserPublic(); }
    }
}