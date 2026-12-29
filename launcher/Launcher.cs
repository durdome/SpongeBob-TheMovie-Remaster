// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 durdome <https://github.com/durdome>
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

static class Program
{
    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new LauncherForm(AppDomain.CurrentDomain.BaseDirectory));
    }
}

static class Xor
{
    // потоковый XOR XorShift64*: защита встроенных ресурсов от простого извлечения
    public static void Apply(byte[] buf, int offset, int len, ref ulong state)
    {
        int i = offset, end = offset + len;
        while (i < end)
        {
            state ^= state >> 12; state ^= state << 25; state ^= state >> 27;
            ulong o = state * 0x2545F4914F6CDD1DUL;
            for (int b = 7; b >= 0 && i < end; b--, i++) buf[i] ^= (byte)(o >> (b * 8));
        }
    }
}

static class Gfx
{
    public static GraphicsPath Round(Rectangle r, int radius)
    {
        var p = new GraphicsPath();
        int d = radius * 2;
        if (d > r.Width) d = r.Width;
        if (d > r.Height) d = r.Height;
        if (d <= 0) { p.AddRectangle(r); return p; }
        p.AddArc(r.X, r.Y, d, d, 180, 90);
        p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
        p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
        p.CloseFigure();
        return p;
    }
}

class ThemedButton : Button
{
    bool hover, down;
    public bool Secondary;

    public ThemedButton()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.ResizeRedraw, true);
        BackColor = Color.FromArgb(20, 70, 100);
        FlatStyle = FlatStyle.Flat;
        FlatAppearance.BorderSize = 0;
        Font = new Font("Segoe UI", 12.5f, FontStyle.Bold);
        Cursor = Cursors.Hand;
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        using (var p = Gfx.Round(new Rectangle(0, 0, Width, Height), 14)) Region = new Region(p);
    }

    protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hover = false; down = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e) { if (e.Button == MouseButtons.Left) { down = true; Invalidate(); } base.OnMouseDown(e); }
    protected override void OnMouseUp(MouseEventArgs e) { down = false; Invalidate(); base.OnMouseUp(e); }
    protected override void OnGotFocus(EventArgs e) { Invalidate(); base.OnGotFocus(e); }
    protected override void OnLostFocus(EventArgs e) { Invalidate(); base.OnLostFocus(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var r = new Rectangle(0, 0, Width - 1, Height - 1);
        using (var path = Gfx.Round(r, 14))
        {
            if (Secondary)
            {
                using (var br = new SolidBrush(down ? Color.FromArgb(255, 6, 20, 42) : hover ? Color.FromArgb(255, 16, 48, 88) : Color.FromArgb(255, 10, 32, 62)))
                    g.FillPath(br, path);
                using (var pen = new Pen(Color.FromArgb(235, 240, 205, 110), 1.6f))
                    g.DrawPath(pen, path);
            }
            else
            {
                Color c1 = down ? Color.FromArgb(214, 150, 28) : hover ? Color.FromArgb(255, 226, 122) : Color.FromArgb(255, 210, 80);
                Color c2 = down ? Color.FromArgb(176, 114, 14) : hover ? Color.FromArgb(242, 174, 42) : Color.FromArgb(229, 152, 22);
                using (var br = new LinearGradientBrush(new Rectangle(0, -1, Width, Height + 2), c1, c2, 90f))
                    g.FillPath(br, path);
                using (var pen = new Pen(Color.FromArgb(255, 246, 205, 120), 1.6f))
                    g.DrawPath(pen, path);
                // glossy top highlight
                using (var hl = new SolidBrush(Color.FromArgb(down ? 20 : 70, 255, 255, 255)))
                using (var hp = Gfx.Round(new Rectangle(6, 4, Width - 12, Height / 3), 10))
                    g.FillPath(hl, hp);
            }
        }
        var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center };
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        Color tc = Secondary ? Color.White : Color.FromArgb(34, 22, 0);
        using (var br = new SolidBrush(tc))
            g.DrawString(Text, Font, br, new RectangleF(0, Secondary ? 0 : -1, Width, Height), sf);
        if (Focused && ShowFocusCues)
        {
            using (var pen = new Pen(Secondary ? Color.FromArgb(200, 255, 255, 255) : Color.FromArgb(160, 60, 36, 0), 1f))
            using (var fp = Gfx.Round(new Rectangle(6, 6, Width - 13, Height - 13), 9))
                g.DrawPath(pen, fp);
        }
    }
}

class ThemedCombo : Control
{
    readonly List<string> items = new List<string>();
    int sel = -1;
    ToolStripDropDown drop;
    ListBox list;
    public event EventHandler SelectedIndexChanged;

    public ThemedCombo()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.ResizeRedraw | ControlStyles.Selectable, true);
        BackColor = Color.FromArgb(10, 28, 54);
        TabStop = true;
        Cursor = Cursors.Hand;
        Font = new Font("Segoe UI", 11f);
    }

    public void AddItems(string[] arr)
    {
        items.AddRange(arr);
        if (sel < 0 && items.Count > 0) sel = 0;
        Invalidate();
    }

    public int SelectedIndex
    {
        get { return sel; }
        set
        {
            if (value >= 0 && value < items.Count && value != sel)
            {
                sel = value;
                Invalidate();
                var h = SelectedIndexChanged;
                if (h != null) h(this, EventArgs.Empty);
            }
        }
    }

    public string SelectedItem { get { return sel >= 0 && sel < items.Count ? items[sel] : ""; } }
    public int Count { get { return items.Count; } }
    public string this[int i] { get { return items[i]; } }
    public int IndexOf(string s) { return items.IndexOf(s); }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        using (var p = Gfx.Round(new Rectangle(0, 0, Width, Height), 10)) Region = new Region(p);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var r = new Rectangle(0, 0, Width - 1, Height - 1);
        using (var path = Gfx.Round(r, 10))
        {
            using (var br = new LinearGradientBrush(new Rectangle(0, 0, Width, Height + 1),
                       Color.FromArgb(255, 13, 34, 64), Color.FromArgb(255, 8, 24, 48), 90f))
                g.FillPath(br, path);
            using (var pen = new Pen(Focused ? Color.FromArgb(255, 240, 196, 80) : Color.FromArgb(255, 150, 128, 78), 1.5f))
                g.DrawPath(pen, path);
        }
        var sf = new StringFormat { Alignment = StringAlignment.Near, LineAlignment = StringAlignment.Center, Trimming = StringTrimming.EllipsisCharacter, FormatFlags = StringFormatFlags.NoWrap };
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        using (var br = new SolidBrush(Color.White))
            g.DrawString(SelectedItem, Font, br, new RectangleF(14, 0, Width - 42, Height), sf);
        using (var pen = new Pen(Color.FromArgb(255, 240, 220, 160), 1.9f))
        {
            pen.StartCap = LineCap.Round; pen.EndCap = LineCap.Round; pen.LineJoin = LineJoin.Round;
            float cx = Width - 20, cy = Height / 2f;
            g.DrawLines(pen, new[] { new PointF(cx - 5, cy - 2.5f), new PointF(cx, cy + 2.5f), new PointF(cx + 5, cy - 2.5f) });
        }
    }

    protected override bool IsInputKey(Keys keyData)
    {
        if (keyData == Keys.Up || keyData == Keys.Down || keyData == Keys.Left || keyData == Keys.Right) return true;
        return base.IsInputKey(keyData);
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        base.OnMouseDown(e);
        if (e.Button == MouseButtons.Left)
        {
            Focus();
            if (drop != null) { drop.Close(); return; }
            ShowDrop();
        }
    }

    protected override void OnMouseWheel(MouseEventArgs e)
    {
        base.OnMouseWheel(e);
        if (sel < 0 || items.Count == 0) return;
        int ns = sel + (e.Delta < 0 ? 1 : -1);
        if (ns >= 0 && ns < items.Count) SelectedIndex = ns;
    }

    protected override void OnKeyDown(KeyEventArgs e)
    {
        base.OnKeyDown(e);
        if (e.KeyCode == Keys.Up && sel > 0) { SelectedIndex = sel - 1; e.Handled = true; }
        else if (e.KeyCode == Keys.Down && sel < items.Count - 1) { SelectedIndex = sel + 1; e.Handled = true; }
        else if (e.KeyCode == Keys.Space || (e.KeyCode == Keys.Enter && drop == null)) { ShowDrop(); e.Handled = true; }
    }

    protected override void OnGotFocus(EventArgs e) { Invalidate(); base.OnGotFocus(e); }
    protected override void OnLostFocus(EventArgs e) { Invalidate(); base.OnLostFocus(e); }

    void ShowDrop()
    {
        if (items.Count == 0) return;
        list = new ListBox();
        list.DrawMode = DrawMode.OwnerDrawFixed;
        list.ItemHeight = 28;
        list.BorderStyle = BorderStyle.None;
        list.BackColor = Color.FromArgb(10, 28, 54);
        list.ForeColor = Color.White;
        list.Font = Font;
        list.IntegralHeight = false;
        list.Width = Width;
        list.Height = Math.Min(items.Count, 10) * 28 + 6;
        list.Items.AddRange(items.ToArray());
        list.SelectedIndex = sel;
        list.DrawItem += delegate(object s, DrawItemEventArgs de)
        {
            if (de.Index < 0) return;
            bool cur = de.Index == sel;
            bool hot = (de.State & DrawItemState.Selected) != 0;
            Color bg = cur ? Color.FromArgb(236, 182, 54) : hot ? Color.FromArgb(28, 62, 104) : Color.FromArgb(10, 28, 54);
            Color fg = cur ? Color.FromArgb(30, 20, 0) : Color.White;
            using (var br = new SolidBrush(bg)) de.Graphics.FillRectangle(br, de.Bounds);
            TextRenderer.DrawText(de.Graphics, list.Items[de.Index].ToString(), list.Font,
                new Rectangle(de.Bounds.X + 12, de.Bounds.Y, de.Bounds.Width - 12, de.Bounds.Height), fg,
                TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.NoPrefix);
        };
        list.MouseMove += delegate(object s, MouseEventArgs me)
        {
            int idx = list.IndexFromPoint(me.Location);
            if (idx >= 0 && idx != list.SelectedIndex) list.SelectedIndex = idx;
        };
        list.Click += delegate(object s, EventArgs ce)
        {
            int idx = list.IndexFromPoint(list.PointToClient(Cursor.Position));
            if (idx >= 0) SelectedIndex = idx;
            if (drop != null) drop.Close();
        };
        list.KeyDown += delegate(object s, KeyEventArgs ke)
        {
            if (ke.KeyCode == Keys.Escape) { if (drop != null) drop.Close(); }
            else if (ke.KeyCode == Keys.Enter)
            {
                if (list.SelectedIndex >= 0) SelectedIndex = list.SelectedIndex;
                if (drop != null) drop.Close();
            }
        };
        var host = new ToolStripControlHost(list);
        host.Margin = Padding.Empty;
        host.Padding = Padding.Empty;
        host.AutoSize = false;
        host.Size = list.Size;
        drop = new ToolStripDropDown();
        drop.Padding = Padding.Empty;
        drop.Margin = Padding.Empty;
        drop.AutoSize = false;
        drop.BackColor = Color.FromArgb(10, 28, 54);
        drop.Items.Add(host);
        drop.Size = list.Size;
        var d = drop;
        drop.Closed += delegate
        {
            drop = null;
            list = null;
            try { BeginInvoke(new Action(delegate { try { d.Dispose(); } catch { } })); } catch { }
        };
        drop.Show(this, new Point(0, Height + 3));
        list.Focus();
    }
}

class ThemedCheck : Control
{
    bool hover, isChecked;
    public event EventHandler CheckedChanged;
    public ThemedCheck()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.ResizeRedraw | ControlStyles.Selectable, true);
        BackColor = Color.FromArgb(10, 28, 54);
        TabStop = true;
        Cursor = Cursors.Hand;
    }
    public bool Checked
    {
        get { return isChecked; }
        set { if (isChecked != value) { isChecked = value; Invalidate(); } }
    }
    protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hover = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e)
    {
        if (e.Button == MouseButtons.Left)
        {
            Focus();
            Checked = !Checked;
            var h = CheckedChanged;
            if (h != null) h(this, EventArgs.Empty);
        }
        base.OnMouseDown(e);
    }
    protected override void OnKeyDown(KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Space)
        {
            Checked = !Checked;
            var h = CheckedChanged;
            if (h != null) h(this, EventArgs.Empty);
            e.Handled = true;
        }
        base.OnKeyDown(e);
    }
    protected override void OnGotFocus(EventArgs e) { Invalidate(); base.OnGotFocus(e); }
    protected override void OnLostFocus(EventArgs e) { Invalidate(); base.OnLostFocus(e); }
    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var r = new Rectangle(1, 1, Width - 3, Height - 3);
        using (var path = Gfx.Round(r, 6))
        {
            using (var br = new LinearGradientBrush(new Rectangle(0, 0, Width, Height + 1),
                       Color.FromArgb(255, 13, 34, 64), Color.FromArgb(255, 8, 24, 48), 90f))
                g.FillPath(br, path);
            Color bc = Focused ? Color.FromArgb(255, 240, 196, 80) : hover ? Color.FromArgb(255, 240, 220, 160) : Color.FromArgb(255, 150, 128, 78);
            using (var pen = new Pen(bc, 1.6f))
                g.DrawPath(pen, path);
        }
        if (isChecked)
        {
            using (var pen = new Pen(Color.FromArgb(255, 240, 196, 80), 2.6f))
            {
                pen.StartCap = LineCap.Round; pen.EndCap = LineCap.Round; pen.LineJoin = LineJoin.Round;
                float w = Width, h = Height;
                g.DrawLines(pen, new[] { new PointF(w * 0.26f, h * 0.52f), new PointF(w * 0.44f, h * 0.70f), new PointF(w * 0.76f, h * 0.30f) });
            }
        }
    }
}

class CardPanel : Panel
{
    public CardPanel()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.ResizeRedraw | ControlStyles.SupportsTransparentBackColor, true);
        BackColor = Color.FromArgb(170, 8, 26, 52);
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        using (var p = Gfx.Round(new Rectangle(0, 0, Width, Height), 18)) Region = new Region(p);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var r = new Rectangle(0, 0, Width - 1, Height - 1);
        using (var path = Gfx.Round(r, 18))
        {
            using (var br = new LinearGradientBrush(new Rectangle(0, 0, Width, Height + 1),
                       Color.FromArgb(196, 12, 34, 66), Color.FromArgb(160, 6, 20, 44), 90f))
                g.FillPath(br, path);
            using (var pen = new Pen(Color.FromArgb(225, 214, 164, 60), 2f))
                g.DrawPath(pen, path);
            using (var pen = new Pen(Color.FromArgb(38, 255, 255, 255), 1f))
            using (var ip = Gfx.Round(new Rectangle(4, 4, Width - 9, Height - 9), 14))
                g.DrawPath(pen, ip);
        }
        g.SmoothingMode = SmoothingMode.Default;
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        using (var fl = new Font("Segoe UI", 11f, FontStyle.Bold))
        using (var brW = new SolidBrush(Color.White))
        {
            g.DrawString("Разрешение:", fl, brW, 28, 31);
            g.DrawString("Масштабирование:", fl, brW, 28, 87);
            g.DrawString("Фикс освещения", fl, brW, 28, 136);
        }
        using (var fy = new Font("Segoe UI", 9f, FontStyle.Bold))
        using (var brY = new SolidBrush(Color.FromArgb(255, 226, 130, 44)))
            g.DrawString("(ЭКСПЕРИМЕНТАЛЬНО)", fy, brY, 28, 159);
        using (var fh = new Font("Segoe UI", 9.5f))
        using (var brH = new SolidBrush(Color.FromArgb(232, 240, 250, 255)))
            g.DrawString("Настройки также можно менять прямо в игре:\nНастройки → Разрешение / Масштабирование.", fh, brH, 28, 194);
    }
}

class LauncherForm : Form
{
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int val, int size);

    // курируемый список самых востребованных разрешений, 800x600 .. 2560x1440 (как в игре)
    static readonly string[] ResNames = { "800x600", "1024x768", "1280x720", "1280x1024", "1366x768", "1440x900", "1600x900", "1680x1050", "1920x1080", "1920x1200", "2560x1440" };
    // старый формат cfg ("<номер> <режим>") — прежний список из 7 разрешений
    static readonly string[] OldRes = { "800x600", "1024x768", "1280x720", "1366x768", "1600x900", "1920x1080", "2560x1440" };
    static readonly string[] ModeNames = { "Во весь экран (без рамки)", "Оконный" };
    readonly string dir;
    ThemedCombo cbRes, cbMode;
    ThemedCheck chkLight;
    bool cfgLight;
    int cfgMs = 100, cfgCs = 100;   // хвост cfg: скорость мыши, масштаб курсора

    public LauncherForm(string gameDir)
    {
        dir = gameDir;
        Text = "Губка Боб Квадратные Штаны — Обновленное издание";
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.Manual;
        ClientSize = new Size(800, 600);
        var wa = Screen.PrimaryScreen.WorkingArea;
        Location = new Point(wa.X + (wa.Width - Width) / 2, wa.Y + (wa.Height - Height) / 2);
        Font = new Font("Segoe UI", 10f);
        BackColor = Color.FromArgb(10, 48, 96);
        DoubleBuffered = true;
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

        BackgroundImage = MakeBackground(800, 600);
        BackgroundImageLayout = ImageLayout.None;

        // кликабельная ссылка на GitHub под строкой автора
        var lnkGit = new LinkLabel();
        lnkGit.Text = "https://github.com/durdome";
        lnkGit.Font = new Font("Segoe UI", 8.5f, FontStyle.Regular);
        lnkGit.AutoSize = true;
        lnkGit.BackColor = Color.Transparent;
        lnkGit.LinkColor = Color.FromArgb(255, 170, 232, 255);
        lnkGit.VisitedLinkColor = Color.FromArgb(255, 170, 232, 255);
        lnkGit.ActiveLinkColor = Color.White;
        lnkGit.LinkBehavior = LinkBehavior.AlwaysUnderline;
        lnkGit.LinkArea = new LinkArea(0, lnkGit.Text.Length);
        lnkGit.LinkClicked += delegate { try { Process.Start(new ProcessStartInfo("https://github.com/durdome") { UseShellExecute = true }); } catch { } };
        Controls.Add(lnkGit);
        int lw = TextRenderer.MeasureText(lnkGit.Text, lnkGit.Font).Width;
        lnkGit.Location = new Point(732 - lw, 540);

        var card = new CardPanel();
        card.Location = new Point(56, 142);
        card.Size = new Size(442, 246);
        Controls.Add(card);

        cbRes = new ThemedCombo();
        cbRes.Location = new Point(184, 24);
        cbRes.Size = new Size(242, 34);
        cbRes.AddItems(ResNames);
        card.Controls.Add(cbRes);

        cbMode = new ThemedCombo();
        cbMode.Location = new Point(184, 80);
        cbMode.Size = new Size(242, 34);
        cbMode.AddItems(ModeNames);
        card.Controls.Add(cbMode);

        chkLight = new ThemedCheck();
        chkLight.Location = new Point(192, 134);
        chkLight.Size = new Size(28, 28);
        card.Controls.Add(chkLight);

        var btnPlay = new ThemedButton();
        btnPlay.Text = "Играть";
        btnPlay.Location = new Point(212, 436);
        btnPlay.Size = new Size(220, 54);
        btnPlay.Click += OnPlay;
        Controls.Add(btnPlay);

        var btnExit = new ThemedButton();
        btnExit.Text = "Выход";
        btnExit.Secondary = true;
        btnExit.Font = new Font("Segoe UI", 11f, FontStyle.Bold);
        btnExit.Location = new Point(448, 436);
        btnExit.Size = new Size(140, 54);
        btnExit.Click += delegate { Close(); };
        Controls.Add(btnExit);

        AcceptButton = btnPlay;
        CancelButton = btnExit;

        LoadCfg();
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        try { int v = 1; DwmSetWindowAttribute(Handle, 20, ref v, 4); } catch { }
    }

    static Image LoadFrame()
    {
        try
        {
            var asm = Assembly.GetExecutingAssembly();
            using (var s = asm.GetManifestResourceStream("frame.dat"))
            {
                if (s == null) return null;
                byte[] d = new byte[s.Length];
                int off = 0, n;
                while (off < d.Length && (n = s.Read(d, off, d.Length - off)) > 0) off += n;
                if (off < 16) return null;
                ulong st = 0x9E3779B97F4A7C15UL;
                Xor.Apply(d, 0, off, ref st);
                using (var ms = new MemoryStream(d, 0, off)) using (var tmp = Image.FromStream(ms)) return new Bitmap(tmp);
            }
        }
        catch { return null; }
    }

    static Bitmap MakeBackground(int w, int h)
    {
        var bmp = new Bitmap(w, h, PixelFormat.Format32bppRgb);
        using (var g = Graphics.FromImage(bmp))
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            // deep sea gradient
            using (var br = new LinearGradientBrush(new Rectangle(0, 0, w, h),
                       Color.FromArgb(9, 42, 92), Color.FromArgb(16, 112, 152), 90f))
                g.FillRectangle(br, 0, 0, w, h);
            using (var br = new LinearGradientBrush(new Rectangle(0, h / 2, w, h - h / 2),
                       Color.FromArgb(0, 40, 180, 200), Color.FromArgb(95, 120, 225, 230), 90f))
                g.FillRectangle(br, 0, h / 2, w, h - h / 2);
            using (var br = new LinearGradientBrush(new Rectangle(0, 0, w, h),
                       Color.FromArgb(70, 4, 20, 52), Color.FromArgb(0, 4, 20, 52), 90f))
                g.FillRectangle(br, 0, 0, w, 200);

            // light rays from the surface
            using (var ray = new SolidBrush(Color.FromArgb(13, 210, 245, 255)))
            {
                float[][] rays = {
                    new[] { 330f, -20f, 370f, -20f, 620f, 620f, 470f, 620f },
                    new[] { 400f, -20f, 440f, -20f, 790f, 620f, 690f, 620f },
                    new[] { 250f, -20f, 290f, -20f, 330f, 620f, 160f, 620f },
                    new[] { 180f, -20f, 210f, -20f, 60f, 620f, -40f, 620f }
                };
                foreach (var r in rays)
                {
                    var pts = new PointF[4];
                    for (int i = 0; i < 4; i++) pts[i] = new PointF(r[i * 2], r[i * 2 + 1]);
                    g.FillPolygon(ray, pts);
                }
            }

            // bubbles
            var rnd = new Random(7421);
            for (int i = 0; i < 46; i++)
            {
                float rad = 3f + (float)rnd.NextDouble() * 13f;
                float x = 46 + (float)rnd.NextDouble() * (w - 92);
                float y = 48 + (float)rnd.NextDouble() * (h - 96);
                var rect = new RectangleF(x - rad, y - rad, rad * 2, rad * 2);
                using (var br = new SolidBrush(Color.FromArgb(26 + rnd.Next(26), 190, 235, 255)))
                    g.FillEllipse(br, rect);
                using (var pen = new Pen(Color.FromArgb(85, 225, 248, 255), 1.2f))
                    g.DrawEllipse(pen, rect);
                using (var br = new SolidBrush(Color.FromArgb(105, 255, 255, 255)))
                    g.FillEllipse(br, x - rad * 0.5f, y - rad * 0.55f, rad * 0.55f, rad * 0.42f);
            }

            // frame with logo from the game
            var frame = LoadFrame();
            if (frame != null)
            {
                g.DrawImage(frame, 0, 0, w, h);
                frame.Dispose();
            }

            // caption
            using (var f1 = new Font("Segoe UI", 20f, FontStyle.Bold))
            using (var shadow = new SolidBrush(Color.FromArgb(170, 0, 8, 24)))
            using (var gold = new SolidBrush(Color.FromArgb(255, 222, 86)))
            {
                g.DrawString("Настройки запуска", f1, shadow, 68, 66);
                g.DrawString("Настройки запуска", f1, gold, 66, 64);
            }
            using (var f2 = new Font("Segoe UI", 11f, FontStyle.Regular))
            using (var sub = new SolidBrush(Color.FromArgb(240, 232, 244, 255)))
            using (var subs = new SolidBrush(Color.FromArgb(170, 0, 12, 34)))
            {
                g.DrawString("Обновленное издание игры 2004 года", f2, subs, 69, 106);
                g.DrawString("Обновленное издание игры 2004 года", f2, sub, 68, 105);
            }

            // footer plate: keeps copyright, version and author readable over the bright water
            using (var path = Gfx.Round(new Rectangle(50, 493, 704, 66), 14))
            {
                using (var br = new SolidBrush(Color.FromArgb(112, 5, 18, 42)))
                    g.FillPath(br, path);
                using (var pen = new Pen(Color.FromArgb(85, 220, 176, 96), 1.2f))
                    g.DrawPath(pen, path);
            }

            // copyright (under the buttons) and version (bottom-right)
            using (var f3 = new Font("Segoe UI", 8f, FontStyle.Regular))
            using (var cp = new SolidBrush(Color.FromArgb(255, 246, 250, 255)))
            using (var cs = new SolidBrush(Color.FromArgb(215, 0, 14, 36)))
            {
                string c1 = "Все права на игру и персонажей принадлежат Nickelodeon, Viacom International Inc., THQ и их правообладателям.";
                string c2 = "Обновленное издание не является официальным продуктом правообладателей.";
                g.DrawString(c1, f3, cs, 69, 501);
                g.DrawString(c1, f3, cp, 68, 500);
                g.DrawString(c2, f3, cs, 69, 516);
                g.DrawString(c2, f3, cp, 68, 515);
            }
            using (var f4 = new Font("Segoe UI", 9.5f, FontStyle.Bold))
            using (var f5 = new Font("Segoe UI", 8.5f, FontStyle.Regular))
            using (var vr = new SolidBrush(Color.FromArgb(255, 255, 240, 196)))
            using (var au = new SolidBrush(Color.FromArgb(240, 228, 242, 255)))
            using (var sf = new StringFormat { Alignment = StringAlignment.Far })
            {
                g.DrawString("Версия 1.0", f4, vr, new RectangleF(0, 510, 734, 18), sf);
                g.DrawString("Автор обновленного издания: durdome", f5, au, new RectangleF(0, 527, 734, 16), sf);
            }
        }
        return bmp;
    }

    static bool TryParseRes(string s, out int w, out int h)
    {
        w = 0; h = 0;
        string[] p = s.Split('x');
        return p.Length == 2 && int.TryParse(p[0], out w) && int.TryParse(p[1], out h) && w > 0 && h > 0;
    }

    void LoadCfg()
    {
        int w = 0, h = 0, mode = -1;
        bool hasRes = false;
        try
        {
            string p = Path.Combine(dir, "sb4hd.cfg");
            if (File.Exists(p))
            {
                string[] t = File.ReadAllText(p).Trim().Split(new char[] { ' ', '\t', '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
                if (t.Length >= 3)
                {
                    // новый формат: "W H mode [ms cs]"
                    if (int.TryParse(t[0], out w) && int.TryParse(t[1], out h) && int.TryParse(t[2], out mode) && w > 0 && h > 0) hasRes = true;
                    int v;
                    if (t.Length >= 5 && int.TryParse(t[3], out v) && v >= 20 && v <= 200) cfgMs = v;
                    if (t.Length >= 5 && int.TryParse(t[4], out v) && v >= 50 && v <= 200) cfgCs = v;
                    if (t.Length >= 6 && int.TryParse(t[5], out v)) cfgLight = (v != 0);
                }
                else if (t.Length == 2)
                {
                    // старый формат: индекс разрешения + режим
                    int idx, m;
                    if (int.TryParse(t[0], out idx) && int.TryParse(t[1], out m) && idx >= 0 && idx < OldRes.Length)
                    {
                        TryParseRes(OldRes[idx], out w, out h);
                        hasRes = true;
                        mode = m;
                    }
                }
            }
        }
        catch { }
        if (mode < 0 || mode >= ModeNames.Length) mode = 0;
        if (hasRes)
        {
            string name = w + "x" + h;
            int idx = cbRes.IndexOf(name);
            if (idx < 0)
            {
                // разрешения нет в системном списке — добавляем, чтобы не потерять выбор
                cbRes.AddItems(new[] { name });
                idx = cbRes.IndexOf(name);
            }
            cbRes.SelectedIndex = idx;
        }
        else
        {
            // по умолчанию — наибольшее разрешение, помещающееся на экран
            Rectangle wa = Screen.PrimaryScreen.WorkingArea;
            int res = 0;
            for (int i = 0; i < cbRes.Count; i++)
            {
                int rw, rh;
                if (TryParseRes(cbRes[i], out rw, out rh) && rw <= wa.Width && rh <= wa.Height) res = i;
            }
            cbRes.SelectedIndex = res;
        }
        cbMode.SelectedIndex = mode;
        chkLight.Checked = cfgLight;
    }

    void OnPlay(object sender, EventArgs e)
    {
        string exe = Path.Combine(dir, "sb4.exe");
        if (!File.Exists(exe) || !File.Exists(Path.Combine(dir, "D3D8.dll")) || !File.Exists(Path.Combine(dir, "dgVoodoo.conf")))
        {
            MessageBox.Show("В папке лаунчера не найдены файлы игры (sb4.exe, D3D8.dll, dgVoodoo.conf).\nЗапустите установщик из комплекта «Обновленное издание».", "Губка Боб — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        try
        {
            int w, h;
            if (!TryParseRes(cbRes.SelectedItem, out w, out h)) { w = 800; h = 600; }
            int mode = cbMode.SelectedIndex < 0 ? 0 : cbMode.SelectedIndex;
            File.WriteAllText(Path.Combine(dir, "sb4hd.cfg"), w + " " + h + " " + mode + " " + cfgMs + " " + cfgCs + " " + (chkLight.Checked ? 1 : 0) + "\r\n", Encoding.ASCII);
            ProcessStartInfo psi = new ProcessStartInfo(exe);
            psi.WorkingDirectory = dir;
            psi.UseShellExecute = true;
            Process.Start(psi);
            Close();
        }
        catch (Exception ex)
        {
            MessageBox.Show("Не удалось запустить игру:\n" + ex.Message, "Губка Боб — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
