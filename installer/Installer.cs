// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 durdome <https://github.com/durdome>
// Установщик «Губка боб The Movie — Обновленное издание».
// Визард в стиле лаунчера: лицензионное соглашение -> папка установки -> параметры (ярлыки,
// дополнительные библиотеки) -> распаковка data.bin -> готово. Ярлыки, запись в реестре
// (Установка и удаление программ), uninstall.lst для Uninstall.exe.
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
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Program
{
    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try
        {
            Application.Run(new SetupForm());
        }
        catch (Exception ex)
        {
            MessageBox.Show("Не удалось запустить установщик:\n" + ex.Message,
                "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}

static class Xor
{
    // потоковый XOR XorShift64*: защита ресурсов и данных установщика от простого извлечения
    public const ulong Key = 0xD1B54A32D192ED03UL;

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
        Font = new Font("Segoe UI", 11f, FontStyle.Bold);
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
    protected override void OnEnabledChanged(EventArgs e) { Invalidate(); base.OnEnabledChanged(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var r = new Rectangle(0, 0, Width - 1, Height - 1);
        bool dis = !Enabled;
        using (var path = Gfx.Round(r, 14))
        {
            if (Secondary)
            {
                using (var br = new SolidBrush(down ? Color.FromArgb(255, 6, 20, 42) : hover ? Color.FromArgb(255, 16, 48, 88) : Color.FromArgb(255, 10, 32, 62)))
                    g.FillPath(br, path);
                using (var pen = new Pen(Color.FromArgb(dis ? 255 : 235, dis ? 120 : 240, dis ? 108 : 205, dis ? 66 : 110), 1.6f))
                    g.DrawPath(pen, path);
            }
            else
            {
                Color c1 = dis ? Color.FromArgb(255, 148, 134, 94) : down ? Color.FromArgb(214, 150, 28) : hover ? Color.FromArgb(255, 226, 122) : Color.FromArgb(255, 210, 80);
                Color c2 = dis ? Color.FromArgb(255, 118, 104, 70) : down ? Color.FromArgb(176, 114, 14) : hover ? Color.FromArgb(242, 174, 42) : Color.FromArgb(229, 152, 22);
                using (var br = new LinearGradientBrush(new Rectangle(0, -1, Width, Height + 2), c1, c2, 90f))
                    g.FillPath(br, path);
                using (var pen = new Pen(Color.FromArgb(dis ? 255 : 255, dis ? 170 : 246, dis ? 150 : 205, dis ? 96 : 120), 1.6f))
                    g.DrawPath(pen, path);
                using (var hl = new SolidBrush(Color.FromArgb(dis ? 18 : down ? 20 : 70, 255, 255, 255)))
                using (var hp = Gfx.Round(new Rectangle(6, 4, Width - 12, Height / 3), 10))
                    g.FillPath(hl, hp);
            }
        }
        var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center };
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        Color tc = Secondary ? (dis ? Color.FromArgb(150, 255, 255, 255) : Color.White) : (dis ? Color.FromArgb(130, 40, 34, 20) : Color.FromArgb(34, 22, 0));
        using (var br = new SolidBrush(tc))
            g.DrawString(Text, Font, br, new RectangleF(0, Secondary ? 0 : -1, Width, Height), sf);
    }
}

class CheckItem : Control
{
    bool hover, isChecked;
    public event EventHandler CheckedChanged;
    public CheckItem()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.ResizeRedraw | ControlStyles.Selectable, true);
        BackColor = Color.FromArgb(12, 34, 66);
        TabStop = true;
        Cursor = Cursors.Hand;
        Font = new Font("Segoe UI", 10.5f);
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
        var r = new Rectangle(1, 2, 24, 24);
        using (var path = Gfx.Round(r, 6))
        {
            using (var br = new LinearGradientBrush(new Rectangle(1, 2, 24, 25),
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
                g.DrawLines(pen, new[] { new PointF(6.5f, 14.5f), new PointF(11f, 19f), new PointF(19.5f, 8.5f) });
            }
        }
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        using (var sf = new StringFormat { Alignment = StringAlignment.Near, LineAlignment = StringAlignment.Center, Trimming = StringTrimming.EllipsisCharacter, FormatFlags = StringFormatFlags.NoWrap })
        using (var br = new SolidBrush(Color.White))
            g.DrawString(Text, Font, br, new RectangleF(34, -1, Width - 34, Height), sf);
    }
}

class DarkBox : Panel
{
    public readonly TextBox Box = new TextBox();
    bool focused;
    public DarkBox()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
        BackColor = Color.FromArgb(10, 28, 54);
        Padding = new Padding(13, 9, 13, 9);
        Box.BorderStyle = BorderStyle.None;
        Box.BackColor = Color.FromArgb(10, 28, 54);
        Box.ForeColor = Color.White;
        Box.Font = new Font("Segoe UI", 10.5f);
        Box.Dock = DockStyle.Fill;
        Box.GotFocus += delegate { focused = true; Invalidate(); };
        Box.LostFocus += delegate { focused = false; Invalidate(); };
        Controls.Add(Box);
    }
    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        using (var p = Gfx.Round(new Rectangle(0, 0, Width, Height), 10)) Region = new Region(p);
    }
    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var p = Gfx.Round(new Rectangle(0, 0, Width - 1, Height - 1), 10))
        using (var pen = new Pen(focused ? Color.FromArgb(255, 240, 196, 80) : Color.FromArgb(255, 150, 128, 78), 1.5f))
            g.DrawPath(pen, p);
    }
}

class Prog : Control
{
    double val;
    public double Value
    {
        get { return val; }
        set { val = Math.Max(0, Math.Min(1, value)); Invalidate(); }
    }
    public Prog()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
        BackColor = Color.FromArgb(8, 22, 46);
    }
    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var r = new Rectangle(0, 0, Width - 1, Height - 1);
        using (var path = Gfx.Round(r, Height / 2))
        {
            using (var br = new SolidBrush(Color.FromArgb(9, 26, 52)))
                g.FillPath(br, path);
            int fw = (int)((Width - 4) * val);
            if (fw > 2)
            {
                using (var clip = Gfx.Round(new Rectangle(2, 2, Math.Max(fw, Height - 4), Height - 4), (Height - 4) / 2))
                {
                    g.SetClip(clip, CombineMode.Intersect);
                    using (var br = new LinearGradientBrush(new Rectangle(0, 0, Width, Height), Color.FromArgb(255, 246, 190, 70), Color.FromArgb(236, 170, 36), 90f))
                        g.FillRectangle(br, 0, 0, Width, Height);
                    using (var br = new SolidBrush(Color.FromArgb(46, 255, 255, 255)))
                        g.FillRectangle(br, 2, 2, Width, Height / 2);
                    g.ResetClip();
                }
            }
            using (var pen = new Pen(Color.FromArgb(255, 150, 128, 78), 1.5f))
                g.DrawPath(pen, path);
        }
    }
}

class Card : Panel
{
    public int Page;
    public string SpaceText = "", WarnText = "", LibText = "", LibColor = "";
    public Color LibColorValue = Color.White;
    public string StageText = "", FileText = "", CntText = "", PostText = "", FinPath = "";

    public Card()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                 ControlStyles.ResizeRedraw, true);
        BackColor = Color.FromArgb(170, 8, 26, 52);
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        using (var p = Gfx.Round(new Rectangle(0, 0, Width, Height), 18)) Region = new Region(p);
    }

    void Txt(Graphics g, string text, float size, bool bold, Color c, float x, float y, float w, float h, bool ellipsis)
    {
        if (text == null || text.Length == 0) return;
        using (var f = new Font("Segoe UI", size, bold ? FontStyle.Bold : FontStyle.Regular))
        using (var br = new SolidBrush(c))
        using (var sf = new StringFormat())
        {
            if (ellipsis) { sf.Trimming = StringTrimming.EllipsisCharacter; sf.FormatFlags = StringFormatFlags.NoWrap; }
            g.DrawString(text, f, br, new RectangleF(x, y, w, h), sf);
        }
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
        Color gold = Color.FromArgb(255, 226, 130, 44);
        Color white = Color.White;
        Color soft = Color.FromArgb(232, 240, 250, 255);
        if (Page == 0)
        {
            Txt(g, "Лицензионное соглашение", 13f, true, gold, 24, 12, 640, 30, false);
        }
        else if (Page == 1)
        {
            Txt(g, "Папка установки", 13f, true, gold, 24, 12, 640, 30, false);
            Txt(g, "Выберите папку, в которую будет установлена игра:", 10f, false, white, 24, 50, 640, 24, false);
            Txt(g, SpaceText, 9.5f, false, soft, 24, 132, 640, 24, false);
            Txt(g, WarnText, 9.5f, false, Color.FromArgb(255, 236, 170, 80), 24, 158, 640, 46, false);
            Txt(g, "Игра устанавливается в отдельную папку со всеми необходимыми файлами.\r\nПосле установки в папке появится Uninstall.exe для удаления игры.", 9f, false, Color.FromArgb(200, 220, 236, 250), 24, 212, 640, 48, false);
        }
        else if (Page == 2)
        {
            Txt(g, "Параметры установки", 13f, true, gold, 24, 12, 640, 30, false);
            Txt(g, "Ярлыки", 10.5f, true, white, 24, 50, 640, 24, false);
            Txt(g, "Дополнительные библиотеки", 10.5f, true, white, 24, 154, 640, 24, false);
            Txt(g, LibText, 9.5f, false, LibColorValue, 24, 182, 640, 50, false);
        }
        else if (Page == 3)
        {
            Txt(g, "Установка", 13f, true, gold, 24, 12, 640, 30, false);
            Txt(g, StageText, 10.5f, false, white, 24, 54, 640, 26, false);
            Txt(g, FileText, 9f, false, Color.FromArgb(215, 230, 245, 255), 24, 128, 640, 22, true);
            Txt(g, CntText, 9f, false, Color.FromArgb(215, 230, 245, 255), 24, 152, 640, 22, false);
            Txt(g, PostText, 9f, false, Color.FromArgb(200, 220, 236, 250), 24, 198, 640, 50, false);
        }
        else if (Page == 4)
        {
            Txt(g, "Установка завершена", 13f, true, gold, 24, 12, 640, 30, false);
            Txt(g, "Игра установлена в папку:", 10f, false, white, 24, 58, 640, 24, false);
            Txt(g, FinPath, 10.5f, true, white, 24, 86, 640, 26, false);
            Txt(g, "Запускайте игру с помощью ярлыка на рабочем столе или файла spongebob_launcher.exe в папке игры.\r\nУдалить игру можно через Uninstall.exe в папке игры или в разделе «Установка и удаление программ».", 9.5f, false, soft, 24, 130, 640, 54, false);
        }
    }
}

class ArcEntry
{
    public string Path;
    public long Size;
}

class Arc
{
    public readonly List<ArcEntry> Entries = new List<ArcEntry>();
    public long TotalSize;
    public string FilePath;
    public long DataOffset;

    public static Arc Load(string path)
    {
        var a = new Arc();
        a.FilePath = path;
        using (var fs = File.OpenRead(path))
        {
            byte[] hdr = new byte[12];
            ReadFull(fs, hdr, 12);
            if (Encoding.ASCII.GetString(hdr, 0, 8) != "SBHDARC1") throw new Exception("Файл данных установщика повреждён (data.bin).");
            int manLen = BitConverter.ToInt32(hdr, 8);
            if (manLen <= 0 || manLen > 64 * 1024 * 1024) throw new Exception("Файл данных установщика повреждён (data.bin).");
            byte[] man = new byte[manLen];
            ReadFull(fs, man, manLen);
            ulong st = Xor.Key;
            Xor.Apply(man, 0, manLen, ref st);
            string text = Encoding.UTF8.GetString(man);
            foreach (string line in text.Split(new char[] { '\n' }, StringSplitOptions.RemoveEmptyEntries))
            {
                int tab = line.IndexOf('\t');
                if (tab <= 0) continue;
                long size = long.Parse(line.Substring(0, tab));
                string p = line.Substring(tab + 1).TrimEnd('\r');
                a.Entries.Add(new ArcEntry { Path = p, Size = size });
                a.TotalSize += size;
            }
            a.DataOffset = 12 + manLen;
        }
        return a;
    }

    static void ReadFull(Stream s, byte[] buf, int len)
    {
        int off = 0, n;
        while (off < len && (n = s.Read(buf, off, len - off)) > 0) off += n;
        if (off < len) throw new Exception("Файл данных установщика повреждён (data.bin).");
    }

    public void Extract(string target, Action<long, long, int, int, string> progress)
    {
        long total = TotalSize, done = 0;
        using (var fs = File.OpenRead(FilePath))
        {
            fs.Seek(DataOffset, SeekOrigin.Begin);
            byte[] buf = new byte[1 << 16];
            ulong st = Xor.Key;
            for (int idx = 0; idx < Entries.Count; idx++)
            {
                ArcEntry e = Entries[idx];
                string dst = Path.Combine(target, e.Path.Replace('/', Path.DirectorySeparatorChar));
                string d = Path.GetDirectoryName(dst);
                if (!string.IsNullOrEmpty(d)) Directory.CreateDirectory(d);
                using (var o = new FileStream(dst, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 16))
                {
                    long rem = e.Size;
                    while (rem > 0)
                    {
                        int want = (int)Math.Min(buf.Length, rem);
                        int n = fs.Read(buf, 0, want);
                        if (n <= 0) throw new Exception("Файл данных установщика повреждён (data.bin).");
                        Xor.Apply(buf, 0, n, ref st);
                        o.Write(buf, 0, n);
                        rem -= n; done += n;
                        if (progress != null) progress(done, total, idx, Entries.Count, e.Path);
                    }
                }
            }
        }
    }
}

[ComImport, Guid("00021401-0000-0000-C000-000000000046")]
class ShellLink
{
}

[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
interface IShellLinkW
{
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszFile, int cch, IntPtr pfd, int fFlags);
    void GetIDList(out IntPtr ppidl);
    void SetIDList(IntPtr pidl);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszName, int cch);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string pszName);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszDir, int cch);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string pszDir);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszArgs, int cch);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string pszArgs);
    void GetHotkey(out short pwHotkey);
    void SetHotkey(short wHotkey);
    void GetShowCmd(out int piShowCmd);
    void SetShowCmd(int iShowCmd);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszIconPath, int cch, out int piIcon);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string pszPathRel, int dwReserved);
    void Resolve(IntPtr hwnd, int fFlags);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string pszFile);
}

[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("0000010b-0000-0000-C000-000000000046")]
interface IPersistFile
{
    void GetClassID(out Guid pClassID);
    [PreserveSig] int IsDirty();
    void Load([MarshalAs(UnmanagedType.LPWStr)] string pszFileName, uint dwMode);
    void Save([MarshalAs(UnmanagedType.LPWStr)] string pszFileName, [MarshalAs(UnmanagedType.Bool)] bool fRemember);
    void SaveCompleted([MarshalAs(UnmanagedType.LPWStr)] string pszFileName);
    void GetCurFile([MarshalAs(UnmanagedType.LPWStr)] out string ppszFileName);
}

static class Shortcuts
{
    public const string ShortcutName = "Губка боб The Movie Обновленное издание";
    public const string StartFolderName = "Губка боб The Movie Обновленное издание";

    public static string DesktopDir { get { return Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory); } }
    public static string StartDir { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), StartFolderName); } }

    public static void Create(string lnkPath, string target, string workDir, string desc, string iconPath)
    {
        string d = Path.GetDirectoryName(lnkPath);
        if (!string.IsNullOrEmpty(d)) Directory.CreateDirectory(d);
        var link = (IShellLinkW)new ShellLink();
        link.SetPath(target);
        link.SetWorkingDirectory(workDir);
        link.SetDescription(desc);
        if (!string.IsNullOrEmpty(iconPath)) link.SetIconLocation(iconPath, 0);
        ((IPersistFile)link).Save(lnkPath, true);
        Marshal.FinalReleaseComObject(link);
    }
}

class SetupForm : Form
{
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int val, int size);

    const string RegPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\SpongeBobMovieHD";

    readonly Arc archive;
    readonly string archivePath;
    string targetDir;
    int page;
    bool installing, netOk;
    bool optDesktop = true, optStart = true;

    Card card;
    TextBox tbEula;
    CheckItem chkAccept, chkDesktop, chkStart, chkRun;
    DarkBox boxPath;
    ThemedButton btnBrowse, btnDl, btnBack, btnNext, btnCancel;
    Prog prog;

    public SetupForm()
    {
        archivePath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "data.bin");
        archive = Arc.Load(archivePath);
        string root = Path.GetPathRoot(Environment.SystemDirectory);
        targetDir = Path.Combine(Path.Combine(root, "Games"), "Губка боб The Movie");

        Text = "Установка — Губка боб The Movie Обновленное издание";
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

        card = new Card();
        card.Location = new Point(56, 132);
        card.Size = new Size(688, 300);
        Controls.Add(card);

        // --- page 0: EULA ---
        tbEula = new TextBox();
        tbEula.Multiline = true;
        tbEula.ReadOnly = true;
        tbEula.WordWrap = true;
        tbEula.ScrollBars = ScrollBars.Vertical;
        tbEula.BorderStyle = BorderStyle.None;
        tbEula.BackColor = Color.FromArgb(8, 22, 46);
        tbEula.ForeColor = Color.FromArgb(226, 238, 250);
        tbEula.Font = new Font("Segoe UI", 9f);
        tbEula.TabStop = false;
        tbEula.Location = new Point(24, 48);
        tbEula.Size = new Size(640, 182);
        tbEula.Text = LoadEncryptedText("eula.dat").Replace("\r\n", "\n").Replace("\n", "\r\n");
        card.Controls.Add(tbEula);

        chkAccept = new CheckItem();
        chkAccept.Text = "Я принимаю условия Лицензионного соглашения";
        chkAccept.Font = new Font("Segoe UI", 10.5f, FontStyle.Bold);
        chkAccept.Location = new Point(24, 244);
        chkAccept.Size = new Size(640, 28);
        chkAccept.CheckedChanged += delegate { if (page == 0) btnNext.Enabled = chkAccept.Checked; };
        card.Controls.Add(chkAccept);

        // --- page 1: path ---
        boxPath = new DarkBox();
        boxPath.Location = new Point(24, 84);
        boxPath.Size = new Size(470, 38);
        boxPath.Box.Text = targetDir;
        card.Controls.Add(boxPath);

        btnBrowse = new ThemedButton();
        btnBrowse.Text = "Обзор...";
        btnBrowse.Secondary = true;
        btnBrowse.Font = new Font("Segoe UI", 10.5f, FontStyle.Bold);
        btnBrowse.Location = new Point(506, 84);
        btnBrowse.Size = new Size(120, 38);
        btnBrowse.Click += OnBrowse;
        card.Controls.Add(btnBrowse);

        // --- page 2: options ---
        chkDesktop = new CheckItem();
        chkDesktop.Text = "Создать ярлык на рабочем столе";
        chkDesktop.Location = new Point(24, 80);
        chkDesktop.Size = new Size(500, 28);
        chkDesktop.Checked = true;
        card.Controls.Add(chkDesktop);

        chkStart = new CheckItem();
        chkStart.Text = "Создать ярлык в меню «Пуск»";
        chkStart.Location = new Point(24, 112);
        chkStart.Size = new Size(500, 28);
        chkStart.Checked = true;
        card.Controls.Add(chkStart);

        btnDl = new ThemedButton();
        btnDl.Text = "Скачать .NET Framework 4.8";
        btnDl.Secondary = true;
        btnDl.Font = new Font("Segoe UI", 10f, FontStyle.Bold);
        btnDl.Location = new Point(24, 240);
        btnDl.Size = new Size(260, 36);
        btnDl.Click += delegate { try { Process.Start(new ProcessStartInfo("https://dotnet.microsoft.com/download/dotnet-framework/net48") { UseShellExecute = true }); } catch { } };
        card.Controls.Add(btnDl);

        // --- page 3: progress ---
        prog = new Prog();
        prog.Location = new Point(24, 92);
        prog.Size = new Size(640, 24);
        card.Controls.Add(prog);

        // --- page 4: finish ---
        chkRun = new CheckItem();
        chkRun.Text = "Запустить игру";
        chkRun.Location = new Point(24, 238);
        chkRun.Size = new Size(420, 28);
        chkRun.Checked = true;
        card.Controls.Add(chkRun);

        // --- navigation ---
        btnCancel = new ThemedButton();
        btnCancel.Text = "Отмена";
        btnCancel.Secondary = true;
        btnCancel.Font = new Font("Segoe UI", 10.5f, FontStyle.Bold);
        btnCancel.Location = new Point(56, 444);
        btnCancel.Size = new Size(136, 44);
        btnCancel.Click += delegate { Close(); };
        Controls.Add(btnCancel);

        btnBack = new ThemedButton();
        btnBack.Text = "Назад";
        btnBack.Secondary = true;
        btnBack.Font = new Font("Segoe UI", 10.5f, FontStyle.Bold);
        btnBack.Location = new Point(204, 444);
        btnBack.Size = new Size(136, 44);
        btnBack.Click += delegate { if (page > 0) { page--; ShowPage(); } };
        Controls.Add(btnBack);

        btnNext = new ThemedButton();
        btnNext.Text = "Далее";
        btnNext.Location = new Point(540, 444);
        btnNext.Size = new Size(204, 44);
        btnNext.Click += OnNext;
        Controls.Add(btnNext);

        AcceptButton = btnNext;
        CancelButton = btnCancel;

        UpdateLibs();
        ShowPage();
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        try { int v = 1; DwmSetWindowAttribute(Handle, 20, ref v, 4); } catch { }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (installing) { e.Cancel = true; return; }
        base.OnFormClosing(e);
    }

    static string DetectNet()
    {
        try
        {
            using (var k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full"))
            {
                if (k == null) return null;
                object rel = k.GetValue("Release");
                if (rel == null) return "4.x";
                int r = Convert.ToInt32(rel);
                if (r >= 533320) return "4.8.1";
                if (r >= 528040) return "4.8";
                if (r >= 461808) return "4.7.2";
                if (r >= 460798) return "4.7";
                if (r >= 394802) return "4.6.2";
                if (r >= 393295) return "4.6";
                if (r >= 379893) return "4.5.2";
                if (r >= 378675) return "4.5.1";
                if (r >= 378389) return "4.5";
                return "4.0";
            }
        }
        catch { return null; }
    }

    void UpdateLibs()
    {
        string net = DetectNet();
        netOk = net != null;
        if (netOk)
        {
            card.LibColorValue = Color.FromArgb(236, 196, 240, 200);
            card.LibText = ".NET Framework " + net + " — обнаружен.\r\nDirectX: обёртка dgVoodoo2 входит в комплект установки — дополнительные библиотеки не требуются.";
        }
        else
        {
            card.LibColorValue = Color.FromArgb(255, 240, 200, 120);
            card.LibText = ".NET Framework 4.8 — не обнаружен: для запуска лаунчера требуется .NET Framework 4.8 или новее.\r\nDirectX: обёртка dgVoodoo2 входит в комплект установки.";
        }
    }

    static byte[] ReadRes(string name)
    {
        var asm = Assembly.GetExecutingAssembly();
        using (var s = asm.GetManifestResourceStream(name))
        {
            if (s == null) return null;
            byte[] d = new byte[s.Length];
            int off = 0, n;
            while (off < d.Length && (n = s.Read(d, off, d.Length - off)) > 0) off += n;
            return d;
        }
    }

    static byte[] UnprotectRes(string name)
    {
        byte[] d = ReadRes(name);
        if (d == null) return null;
        ulong st = 0x9E3779B97F4A7C15UL;
        Xor.Apply(d, 0, d.Length, ref st);
        return d;
    }

    static string LoadEncryptedText(string name)
    {
        try
        {
            byte[] d = UnprotectRes(name);
            return d == null ? "" : Encoding.UTF8.GetString(d);
        }
        catch { return ""; }
    }

    static Image LoadFrame()
    {
        try
        {
            byte[] d = UnprotectRes("frame.dat");
            if (d == null || d.Length < 16) return null;
            using (var ms = new MemoryStream(d)) using (var tmp = Image.FromStream(ms)) return new Bitmap(tmp);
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

            using (var br = new LinearGradientBrush(new Rectangle(0, 0, w, h), Color.FromArgb(9, 42, 92), Color.FromArgb(16, 112, 152), 90f))
                g.FillRectangle(br, 0, 0, w, h);
            using (var br = new LinearGradientBrush(new Rectangle(0, h / 2, w, h - h / 2), Color.FromArgb(0, 40, 180, 200), Color.FromArgb(95, 120, 225, 230), 90f))
                g.FillRectangle(br, 0, h / 2, w, h - h / 2);
            using (var br = new LinearGradientBrush(new Rectangle(0, 0, w, h), Color.FromArgb(70, 4, 20, 52), Color.FromArgb(0, 4, 20, 52), 90f))
                g.FillRectangle(br, 0, 0, w, 200);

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

            var rnd = new Random(7421);
            for (int i = 0; i < 46; i++)
            {
                float rad = 3f + (float)rnd.NextDouble() * 13f;
                float x = 46 + (float)rnd.NextDouble() * (w - 92);
                float y = 48 + (float)rnd.NextDouble() * (h - 130);
                var rect = new RectangleF(x - rad, y - rad, rad * 2, rad * 2);
                using (var br = new SolidBrush(Color.FromArgb(26 + rnd.Next(26), 190, 235, 255)))
                    g.FillEllipse(br, rect);
                using (var pen = new Pen(Color.FromArgb(85, 225, 248, 255), 1.2f))
                    g.DrawEllipse(pen, rect);
                using (var br = new SolidBrush(Color.FromArgb(105, 255, 255, 255)))
                    g.FillEllipse(br, x - rad * 0.5f, y - rad * 0.55f, rad * 0.55f, rad * 0.42f);
            }

            var frame = LoadFrame();
            if (frame != null)
            {
                g.DrawImage(frame, 0, 0, w, h);
                frame.Dispose();
            }

            using (var f1 = new Font("Segoe UI", 20f, FontStyle.Bold))
            using (var shadow = new SolidBrush(Color.FromArgb(170, 0, 8, 24)))
            using (var gold = new SolidBrush(Color.FromArgb(255, 222, 86)))
            {
                g.DrawString("Установка игры", f1, shadow, 68, 66);
                g.DrawString("Установка игры", f1, gold, 66, 64);
            }
            using (var f2 = new Font("Segoe UI", 11f, FontStyle.Regular))
            using (var sub = new SolidBrush(Color.FromArgb(240, 232, 244, 255)))
            using (var subs = new SolidBrush(Color.FromArgb(170, 0, 12, 34)))
            {
                g.DrawString("Губка боб The Movie — Обновленное издание", f2, subs, 69, 106);
                g.DrawString("Губка боб The Movie — Обновленное издание", f2, sub, 68, 105);
            }

            using (var path = Gfx.Round(new Rectangle(50, 493, 704, 66), 14))
            {
                using (var br = new SolidBrush(Color.FromArgb(112, 5, 18, 42)))
                    g.FillPath(br, path);
                using (var pen = new Pen(Color.FromArgb(85, 220, 176, 96), 1.2f))
                    g.DrawPath(pen, path);
            }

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

    static string FormatSize(long b)
    {
        if (b >= 1073741824L) return (b / 1073741824.0).ToString("0.00") + " ГБ";
        return (b / 1048576.0).ToString("0.0") + " МБ";
    }

    void UpdateSpace()
    {
        string p = boxPath.Box.Text.Trim().Trim('"');
        string space = "", warn = "";
        try
        {
            string root = Path.GetPathRoot(Path.GetFullPath(p));
            if (!string.IsNullOrEmpty(root))
            {
                var di = new DriveInfo(root);
                if (di.IsReady)
                {
                    space = "Свободно на диске " + root + ": " + FormatSize(di.AvailableFreeSpace) + " · требуется " + FormatSize(archive.TotalSize);
                    if (di.AvailableFreeSpace < archive.TotalSize) warn = "Недостаточно свободного места на диске.";
                }
            }
            if (Directory.Exists(p) && Directory.GetFileSystemEntries(p).Length > 0)
                warn = "Папка уже существует: файлы издания в ней будут перезаписаны.";
        }
        catch
        {
            space = "Укажите корректный путь к папке.";
        }
        card.SpaceText = space;
        card.WarnText = warn;
        card.Invalidate();
    }

    void ShowPage()
    {
        tbEula.Visible = page == 0;
        chkAccept.Visible = page == 0;
        boxPath.Visible = page == 1;
        btnBrowse.Visible = page == 1;
        chkDesktop.Visible = page == 2;
        chkStart.Visible = page == 2;
        btnDl.Visible = page == 2 && !netOk;
        prog.Visible = page == 3;
        chkRun.Visible = page == 4;

        btnBack.Visible = page == 1 || page == 2;
        btnCancel.Visible = page <= 2;
        btnCancel.Text = "Отмена";
        btnNext.Visible = page != 3;
        btnNext.Text = page == 4 ? "Готово" : page == 2 ? "Установить" : "Далее";
        btnNext.Enabled = !(page == 0 && !chkAccept.Checked);
        if (page == 1) { card.WarnText = ""; UpdateSpace(); }
        card.Page = page;
        card.Invalidate();
    }

    void OnBrowse(object sender, EventArgs e)
    {
        using (var dlg = new FolderBrowserDialog())
        {
            dlg.Description = "Выберите папку, в которую будет установлена игра";
            dlg.ShowNewFolderButton = true;
            string cur = boxPath.Box.Text.Trim();
            if (Directory.Exists(cur)) dlg.SelectedPath = cur;
            if (dlg.ShowDialog(this) == DialogResult.OK)
            {
                boxPath.Box.Text = dlg.SelectedPath;
                UpdateSpace();
            }
        }
    }

    bool ValidatePath()
    {
        string p = boxPath.Box.Text.Trim().Trim('"');
        if (p.Length == 0 || !Path.IsPathRooted(p))
        {
            MessageBox.Show("Укажите полный путь к папке для установки.", "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }
        try { p = Path.GetFullPath(p); } catch { MessageBox.Show("Некорректный путь к папке.", "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Warning); return false; }
        if (p.IndexOfAny(Path.GetInvalidPathChars()) >= 0)
        {
            MessageBox.Show("Путь содержит недопустимые символы.", "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }
        string trimmed = p.TrimEnd('\\');
        if (trimmed.Length <= 2 || trimmed.EndsWith(":"))
        {
            MessageBox.Show("Нельзя установить игру в корень диска — выберите папку.", "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }
        try
        {
            string probeDir = Directory.Exists(p) ? p : Path.GetDirectoryName(trimmed);
            if (!Directory.Exists(probeDir)) Directory.CreateDirectory(probeDir);
            Directory.CreateDirectory(p);
            string tf = Path.Combine(p, ".sbhd_write_test");
            File.WriteAllText(tf, "ok");
            File.Delete(tf);
        }
        catch (Exception ex)
        {
            MessageBox.Show("Нет доступа для записи в папку:\n" + p + "\n\n" + ex.Message, "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return false;
        }
        targetDir = p;
        return true;
    }

    void OnNext(object sender, EventArgs e)
    {
        if (page == 0)
        {
            if (!chkAccept.Checked) return;
            page = 1;
            boxPath.Box.Text = targetDir;
            ShowPage();
        }
        else if (page == 1)
        {
            if (!ValidatePath()) return;
            page = 2;
            ShowPage();
        }
        else if (page == 2)
        {
            try
            {
                if (Process.GetProcessesByName("sb4").Length > 0 || Process.GetProcessesByName("spongebob_launcher").Length > 0)
                {
                    MessageBox.Show("Игра запущена. Закройте её перед установкой.", "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
            }
            catch { }
            StartInstall();
        }
        else if (page == 4)
        {
            if (chkRun.Checked)
            {
                try
                {
                    string exe = Path.Combine(targetDir, "spongebob_launcher.exe");
                    if (File.Exists(exe))
                    {
                        var psi = new ProcessStartInfo(exe);
                        psi.WorkingDirectory = targetDir;
                        psi.UseShellExecute = true;
                        Process.Start(psi);
                    }
                }
                catch { }
            }
            Close();
        }
    }

    void StartInstall()
    {
        optDesktop = chkDesktop.Checked;
        optStart = chkStart.Checked;
        installing = true;
        page = 3;
        prog.Value = 0;
        card.StageText = "Распаковка файлов...";
        card.FileText = "";
        card.CntText = "";
        card.PostText = "";
        ShowPage();
        var t = new Thread(InstallWorker);
        t.IsBackground = true;
        t.Start();
    }

    void InstallWorker()
    {
        try
        {
            int lastTick = 0;
            Directory.CreateDirectory(targetDir);
            archive.Extract(targetDir, delegate(long done, long total, int idx, int count, string name)
            {
                int now = Environment.TickCount;
                if (now - lastTick < 60 && done < total) return;
                lastTick = now;
                double v = total > 0 ? (double)done / total : 1.0;
                try
                {
                    BeginInvoke((Action)delegate
                    {
                        prog.Value = v;
                        card.FileText = name.Replace('/', '\\');
                        card.CntText = (idx + 1) + " из " + count + " файлов · " + FormatSize(done) + " из " + FormatSize(total);
                        card.Invalidate();
                    });
                }
                catch { }
            });

            // uninstall.lst
            var sb = new StringBuilder();
            foreach (ArcEntry ent in archive.Entries) sb.Append(ent.Path).Append("\n");
            File.WriteAllText(Path.Combine(targetDir, "uninstall.lst"), sb.ToString(), new UTF8Encoding(false));

            BeginInvoke((Action)delegate { card.StageText = "Создание ярлыков и записи реестра..."; card.PostText = "Регистрация в списке установленных программ..."; card.Invalidate(); });

            string launcher = Path.Combine(targetDir, "spongebob_launcher.exe");
            string uninst = Path.Combine(targetDir, "Uninstall.exe");
            if (optDesktop)
                Shortcuts.Create(Path.Combine(Shortcuts.DesktopDir, Shortcuts.ShortcutName + ".lnk"), launcher, targetDir, "Губка боб The Movie — Обновленное издание", launcher);
            if (optStart)
            {
                string sdir = Shortcuts.StartDir;
                Shortcuts.Create(Path.Combine(sdir, Shortcuts.ShortcutName + ".lnk"), launcher, targetDir, "Губка боб The Movie — Обновленное издание", launcher);
                Shortcuts.Create(Path.Combine(sdir, "Удалить игру.lnk"), uninst, targetDir, "Удаление игры", uninst);
            }
            using (var k = Registry.CurrentUser.CreateSubKey(RegPath))
            {
                k.SetValue("DisplayName", "Губка боб The Movie — Обновленное издание");
                k.SetValue("DisplayVersion", "1.0");
                k.SetValue("Publisher", "durdome");
                k.SetValue("InstallLocation", targetDir);
                k.SetValue("DisplayIcon", uninst + ",0");
                k.SetValue("UninstallString", "\"" + uninst + "\"");
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                long kb = archive.TotalSize / 1024;
                k.SetValue("EstimatedSize", (int)Math.Min(kb, int.MaxValue), RegistryValueKind.DWord);
            }

            BeginInvoke((Action)delegate
            {
                installing = false;
                card.FinPath = targetDir;
                page = 4;
                ShowPage();
                Activate();
            });
        }
        catch (Exception ex)
        {
            try
            {
                BeginInvoke((Action)delegate
                {
                    installing = false;
                    card.StageText = "Ошибка установки";
                    card.FileText = "";
                    card.CntText = "";
                    card.PostText = "Установка прервана. Проверьте свободное место на диске и права на запись в папку.";
                    card.Invalidate();
                    btnCancel.Visible = true;
                    btnCancel.Text = "Закрыть";
                    MessageBox.Show("Не удалось установить игру:\n" + ex.Message, "Губка боб The Movie — Обновленное издание", MessageBoxButtons.OK, MessageBoxIcon.Error);
                });
            }
            catch { }
        }
    }
}
