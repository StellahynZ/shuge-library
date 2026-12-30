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
[assembly: AssemblyVersion("2.5.0.6")]
[assembly: AssemblyFileVersion("2.5.0.6")]
[assembly: AssemblyInformationalVersion("V2.5.20261230.6")]
[assembly: ComVisible(false)]

namespace ShugeShell
{
    static class Program
    {
        static readonly string[] AssociateExts = new string[] { ".epub", ".txt", ".pdf", ".mobi", ".azw3", ".fb2", ".cbz", ".cbr", ".cb7", ".cbt", ".umd", ".html", ".htm", ".docx", ".md" };
        static string BaseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        static int Port = 8765;
        static string Url = "http://127.0.0.1:8765/";
        static Process ServerProc = null;
        static NotifyIcon Tray = null;
        static StatusForm Panel = null;
        static bool Exiting = false;
        static Mutex SingleMutex = null;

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
                if (showPanel) Panel.Show(); else OpenBrowser();
                Application.Run(Panel);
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

        static void OpenBrowser()
        {
            try { Process.Start(Url); } catch (Exception) { }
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
                dlg.Filter = "电子书与压缩包|*.epub;*.txt;*.pdf;*.mobi;*.azw3;*.fb2;*.cbz;*.cbr;*.cb7;*.cbt;*.umd;*.docx;*.html;*.zip;*.rar;*.7z|所有文件|*.*";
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
    }

    class StatusForm : Form
    {
        public StatusForm()
        {
            this.Text = "星流书阁 · 本地书库";
            this.Width = 460; this.Height = 240;
            this.StartPosition = FormStartPosition.CenterScreen;
            this.FormBorderStyle = FormBorderStyle.FixedSingle;
            this.MaximizeBox = false;
            this.BackColor = Color.FromArgb(24, 22, 20);
            this.ForeColor = Color.FromArgb(236, 226, 208);
            Label title = new Label();
            title.Text = "星流书阁正在运行"; title.Font = new Font("Microsoft YaHei UI", 16f, FontStyle.Bold);
            title.ForeColor = Color.FromArgb(232, 193, 104); title.Left = 24; title.Top = 20; title.Width = 400; title.Height = 34;
            Label desc = new Label();
            desc.Text = "本地服务：http://127.0.0.1:" + Program_Port + "/\r\n完全离线 · 零遥测 · 仅本机 / 同 Wi-Fi 局域网可访问\r\n关闭本窗口会最小化到右下角托盘，不会停止服务。";
            desc.Left = 24; desc.Top = 58; desc.Width = 408; desc.Height = 64; desc.Font = new Font("Microsoft YaHei UI", 9.5f);
            Button open = new Button(); open.Text = "打开星流书阁"; open.Left = 24; open.Top = 142; open.Width = 116; open.Height = 34;
            open.BackColor = Color.FromArgb(232, 193, 104); open.ForeColor = Color.FromArgb(26, 20, 10); open.FlatStyle = FlatStyle.Flat;
            open.Click += delegate { try { Process.Start(Program_Url); } catch (Exception) { } };
            Button imp = new Button(); imp.Text = "导入文件…"; imp.Left = 150; imp.Top = 142; imp.Width = 116; imp.Height = 34;
            imp.Click += delegate { Program_ImportDialogPublic(); };
            Button exit = new Button(); exit.Text = "退出星流书阁"; exit.Left = 276; exit.Top = 142; exit.Width = 116; exit.Height = 34;
            exit.Click += delegate { Program_ExitPublic(); };
            this.Controls.Add(title); this.Controls.Add(desc); this.Controls.Add(open); this.Controls.Add(imp); this.Controls.Add(exit);
            this.FormClosing += delegate(object s, FormClosingEventArgs e)
            {
                if (!Program_ExitingPublic && e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; this.Hide(); }
            };
        }
        public static int Program_Port { get { return ProgramPort; } }
        public static string Program_Url { get { return ProgramUrl; } }
        public static bool Program_ExitingPublic { get { return ProgramExiting; } }
        public static int ProgramPort = 8765;
        public static string ProgramUrl = "http://127.0.0.1:8765/";
        public static bool ProgramExiting = false;
        public static void Program_ImportDialogPublic() { Program.ImportDialogPublic(); }
        public static void Program_ExitPublic() { Program.ExitPublic(); }
    }
}