using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace SteamIcons
{
    sealed class MainForm : Form
    {
        [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
        [DllImport("shell32.dll")] static extern void DragAcceptFiles(IntPtr hwnd, bool accept);
        [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
        static extern uint DragQueryFile(IntPtr drop, uint index, StringBuilder file, uint chars);
        [DllImport("shell32.dll")] static extern void DragFinish(IntPtr drop);

        [STAThread]
        static void Main(string[] args)
        {
            if (args.Length == 1 && (args[0] == "--cdn-apply" || args[0] == "--cdn-restore")) {
                Environment.ExitCode = CdnRepair.Helper(args[0] == "--cdn-restore");
                return;
            }
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var window = new MainForm()) {
                if (args.Length > 0) window.Shown += (s,e) => window.Drop(args);
                Application.Run(window);
            }
        }

        readonly Button cdn = new Button();
        readonly Label prompt = new Label(), hint = new Label();
        readonly TextBox status = new TextBox();
        readonly Queue<Action> pending = new Queue<Action>();
        readonly List<Report> retry = new List<Report>();
        bool busy, restore;
        const string Caption = "拖入 Steam 快捷方式";
        const string Tip = "支持 .url 和 .lnk，可一次拖入多个";

        MainForm()
        {
            Text = "Steam 图标修复 v" + ProductInfo.Version;
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96,96);
            Font = new Font("Microsoft YaHei UI",9f);
            ClientSize = new Size(392,224);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = ShowIcon = false;

            // Fixed dialog in logical pixels, scaled by WinForms at the selected DPI.
            var area = new Panel { BackColor = SystemColors.Window, BorderStyle = BorderStyle.FixedSingle };
            area.SetBounds(12,12,368,104);
            prompt.Text = Caption;
            prompt.Font = new Font(Font.FontFamily,12f,FontStyle.Bold);
            prompt.TextAlign = ContentAlignment.BottomCenter;
            prompt.Dock = DockStyle.Top;
            prompt.Height = 50;
            hint.Text = Tip;
            hint.Dock = DockStyle.Fill;
            hint.Padding = new Padding(0,6,0,0);
            hint.TextAlign = ContentAlignment.TopCenter;
            hint.ForeColor = SystemColors.GrayText;
            area.Controls.Add(hint);
            area.Controls.Add(prompt);
            cdn.SetBounds(12,126,368,36);
            UpdateButton();
            cdn.UseVisualStyleBackColor = true;
            cdn.Click += delegate { Run(RepairCdn); };
            status.ReadOnly = status.Multiline = true;
            status.SetBounds(12,170,368,42);
            status.TabStop = false;
            status.BorderStyle = BorderStyle.None;
            status.BackColor = SystemColors.Control;
            status.TextAlign = HorizontalAlignment.Center;
            status.Text = (restore ? "已启用系统 hosts 修复，关闭工具后仍生效。" :
                "CDN 修复仅在需要时修改系统 hosts，可还原。") +
                "\r\n缺少图标标识时，向 api.steamcmd.net 查询 AppID。";
            Controls.AddRange(new Control[]{area,cdn,status});
            FormClosing += (s,e) => {
                if (busy && e.CloseReason == CloseReason.UserClosing) {
                    e.Cancel = true;
                    status.Text = "正在处理，完成后即可关闭。";
                }
            };
            AllowDrop = true;
            DragEnter += (s,e) => {
                bool ok = e.Data.GetDataPresent(DataFormats.FileDrop);
                e.Effect = ok ? DragDropEffects.Copy : DragDropEffects.None;
                if (ok) prompt.Text = "松开即可修复";
            };
            DragLeave += delegate { prompt.Text = Caption; };
            DragDrop += (s,e) => {
                prompt.Text = Caption;
                Drop(e.Data.GetData(DataFormats.FileDrop) as string[]);
            };
        }

        void UpdateButton()
        {
            restore = CdnRepair.Installed();
            cdn.Text = restore ? "还原 CDN" : "一键修复 CDN";
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            DragAcceptFiles(Handle,true);
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == 0x233) {
                var paths = new List<string>();
                try {
                    uint n = DragQueryFile(m.WParam,UInt32.MaxValue,null,0);
                    for (uint i=0; i<n; ++i) {
                        uint size = DragQueryFile(m.WParam,i,null,0)+1;
                        var b = new StringBuilder((int)size);
                        if (DragQueryFile(m.WParam,i,b,size)>0) paths.Add(b.ToString());
                    }
                } finally { DragFinish(m.WParam); }
                Drop(paths.ToArray());
                return;
            }
            base.WndProc(ref m);
        }

        void Display(string text, bool error = false)
        {
            if (InvokeRequired) { BeginInvoke(new Action<string,bool>(Display),text,error); return; }
            status.ForeColor = error ? Color.Maroon : SystemColors.ControlText;
            status.ScrollBars = error ? ScrollBars.Vertical : ScrollBars.None;
            status.TextAlign = error ? HorizontalAlignment.Left : HorizontalAlignment.Center;
            status.Text = text;
            status.Select(0,0);
            status.ScrollToCaret();
        }

        void Run(Action work)
        {
            if (busy) { pending.Enqueue(()=>Run(work)); return; }
            busy = true;
            cdn.Enabled = false;
            var thread = new Thread(() => {
                try { work(); }
                catch (Exception e) { Display(e.Message,true); }
                finally {
                    BeginInvoke(new Action(()=> {
                        busy = false;
                        cdn.Enabled = true;
                        if (pending.Count > 0) pending.Dequeue()();
                    }));
                }
            });
            thread.SetApartmentState(ApartmentState.STA);
            thread.Start();
        }

        void Drop(string[] paths)
        {
            if (paths == null || paths.Length == 0) return;
            Run(() => {
                var steam = new Steam();
                var input = paths.Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
                var errors = new List<string>();
                int repaired = 0;
                retry.Clear();
                for (int i = 0; i < input.Length; i++) {
                    string path = input[i];
                    Display("正在处理 " + (i+1) + " / " + input.Length);
                    try {
                        var item = steam.Inspect(Path.GetFullPath(path),true);
                        if (item.Failed) {
                            errors.Add(Path.GetFileName(item.Path) + " · " + item.Detail);
                            if (item.CanFix && item.Candidate == null) retry.Add(item);
                        } else if (item.Status == "已修复") repaired++;
                    } catch (Exception ex) { errors.Add(ex.Message); }
                }
                string summary = "已修复 " + repaired + " 项，保留 " + (input.Length-repaired-errors.Count) + " 项";
                if (errors.Count > 0) {
                    Display(summary + "，未完成 " + errors.Count + " 项\r\n" + String.Join("\r\n",errors),true);
                } else Display(summary + "。可继续拖入。");
            });
        }

        void RepairCdn()
        {
            bool undo = restore;
            Display(undo ? "正在移除本工具添加的 hosts 记录…" : "正在验证 Steam 图标下载…");
            string result;
            try { result = CdnRepair.Run(undo); }
            finally { BeginInvoke(new Action(UpdateButton)); }
            if (undo || retry.Count == 0) { Display(result); return; }
            var steam = new Steam(true);
            int count = retry.Count;
            var errors = new List<string>();
            foreach (var item in retry.ToArray()) {
                if (steam.Fix(item).Failed) errors.Add(Path.GetFileName(item.Path) + " · " + item.Detail);
                else retry.Remove(item);
            }
            Display(result + "\r\n重试成功 " + (count-retry.Count) + " / " + count +
                    (errors.Count == 0 ? "" : "\r\n"+String.Join("\r\n",errors)),errors.Count!=0);
        }
    }
}
