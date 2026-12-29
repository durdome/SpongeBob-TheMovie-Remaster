// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 durdome <https://github.com/durdome>
// Uninstall.exe — удаление «Губка боб The Movie — Обновленное издание».
// Читает uninstall.lst (список установленных файлов), удаляет файлы, ярлыки и запись реестра.
// Сохранения в папке Saved и настройки, созданные после установки, не трогает.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;

static class Program
{
    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new UninstallForm());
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
        Font = new Font("Segoe UI", 11.5f, FontStyle.Bold);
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
    }
}

class UninstallForm : Form
{
    const string ShortcutName = "Губка боб The Movie Обновленное издание";
    const string StartFolderName = "Губка боб The Movie Обновленное издание";
    const string RegPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\SpongeBobMovieHD";

    ThemedButton btnYes, btnNo;
    bool removed;
    string msg1 = "Будут удалены файлы игры, ярлыки и запись в списке установленных программ.";
    string msg2 = "Сохранения в папке Saved останутся на месте.";
    string msg3 = "";

    public UninstallForm()
    {
        Text = "Удаление — " + ShortcutName;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        MinimizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(520, 280);
        Font = new Font("Segoe UI", 10f);
        BackColor = Color.FromArgb(10, 48, 96);
        DoubleBuffered = true;
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

        btnYes = new ThemedButton();
        btnYes.Text = "Удалить";
        btnYes.Location = new Point(120, 204);
        btnYes.Size = new Size(180, 46);
        btnYes.Click += delegate { DoUninstall(); };
        Controls.Add(btnYes);

        btnNo = new ThemedButton();
        btnNo.Text = "Отмена";
        btnNo.Secondary = true;
        btnNo.Location = new Point(316, 204);
        btnNo.Size = new Size(150, 46);
        btnNo.Click += delegate { Close(); };
        Controls.Add(btnNo);

        AcceptButton = btnYes;
        CancelButton = btnNo;
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        int w = ClientSize.Width, h = ClientSize.Height;
        using (var br = new LinearGradientBrush(new Rectangle(0, 0, w, h), Color.FromArgb(9, 42, 92), Color.FromArgb(16, 112, 152), 90f))
            g.FillRectangle(br, 0, 0, w, h);
        using (var br = new LinearGradientBrush(new Rectangle(0, h / 2, w, h - h / 2), Color.FromArgb(0, 40, 180, 200), Color.FromArgb(80, 120, 225, 230), 90f))
            g.FillRectangle(br, 0, h / 2, w, h - h / 2);
        var rnd = new Random(5150);
        for (int i = 0; i < 14; i++)
        {
            float rad = 4f + (float)rnd.NextDouble() * 11f;
            float x = 30 + (float)rnd.NextDouble() * (w - 60);
            float y = 30 + (float)rnd.NextDouble() * (h - 60);
            using (var br = new SolidBrush(Color.FromArgb(26 + rnd.Next(24), 190, 235, 255)))
                g.FillEllipse(br, x - rad, y - rad, rad * 2, rad * 2);
            using (var pen = new Pen(Color.FromArgb(80, 225, 248, 255), 1.1f))
                g.DrawEllipse(pen, x - rad, y - rad, rad * 2, rad * 2);
        }
        using (var path = Gfx.Round(new Rectangle(14, 14, w - 29, h - 29), 18))
        {
            using (var br = new SolidBrush(Color.FromArgb(150, 6, 22, 48)))
                g.FillPath(br, path);
            using (var pen = new Pen(Color.FromArgb(220, 214, 164, 60), 1.8f))
                g.DrawPath(pen, path);
        }
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        using (var f1 = new Font("Segoe UI", 16f, FontStyle.Bold))
        using (var sh = new SolidBrush(Color.FromArgb(170, 0, 8, 24)))
        using (var gold = new SolidBrush(Color.FromArgb(255, 222, 86)))
        {
            g.DrawString(removed ? "Игра удалена" : "Удалить игру?", f1, sh, 41, 39);
            g.DrawString(removed ? "Игра удалена" : "Удалить игру?", f1, gold, 40, 38);
        }
        using (var f2 = new Font("Segoe UI", 10f))
        using (var br = new SolidBrush(Color.FromArgb(240, 236, 246, 255)))
        using (var sf = new StringFormat { Alignment = StringAlignment.Near, LineAlignment = StringAlignment.Near })
        {
            string m;
            if (removed) m = "Файлы игры, ярлыки и запись в списке установленных программ удалены.\nСохранения в папке Saved сохранены.";
            else m = msg1 + "\n" + msg2 + (msg3.Length > 0 ? "\n" + msg3 : "");
            g.DrawString(m, f2, br, new RectangleF(40, 86, w - 80, 108), sf);
        }
    }

    void DoUninstall()
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        int failed = 0;
        try
        {
            string lst = Path.Combine(dir, "uninstall.lst");
            if (File.Exists(lst))
            {
                foreach (string raw in File.ReadAllLines(lst))
                {
                    string rel = raw.Trim();
                    if (rel.Length == 0) continue;
                    if (rel.StartsWith("Saved/", StringComparison.OrdinalIgnoreCase)) continue;
                    string full = Path.Combine(dir, rel.Replace('/', '\\'));
                    if (!full.StartsWith(dir + "\\", StringComparison.OrdinalIgnoreCase)) continue;
                    try
                    {
                        if (File.Exists(full)) { File.SetAttributes(full, FileAttributes.Normal); File.Delete(full); }
                    }
                    catch { failed++; }
                }
                try { File.SetAttributes(lst, FileAttributes.Normal); File.Delete(lst); } catch { }
            }
            // пустые папки (кроме Saved)
            try
            {
                var dirs = new List<string>(Directory.GetDirectories(dir, "*", SearchOption.AllDirectories));
                dirs.Sort(delegate(string a, string b) { return b.Length.CompareTo(a.Length); });
                foreach (string d in dirs)
                {
                    string leaf = Path.GetFileName(d);
                    if (leaf.Equals("Saved", StringComparison.OrdinalIgnoreCase)) continue;
                    try { if (Directory.GetFileSystemEntries(d).Length == 0) Directory.Delete(d); } catch { }
                }
            }
            catch { }
            // ярлыки
            try { File.Delete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), ShortcutName + ".lnk")); } catch { }
            try
            {
                string prog = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), StartFolderName);
                if (Directory.Exists(prog)) Directory.Delete(prog, true);
            }
            catch { }
            // запись в списке установленных программ
            try { Registry.CurrentUser.DeleteSubKeyTree(RegPath, false); } catch { }
        }
        catch { failed++; }
        removed = true;
        btnYes.Visible = false;
        btnNo.Text = "Закрыть";
        btnNo.Location = new Point(170, 204);
        btnNo.Size = new Size(180, 46);
        Invalidate();
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        base.OnFormClosed(e);
        if (!removed) return;
        // отложенное самоудаление Uninstall.exe и папки (если в ней не осталось файлов)
        try
        {
            string self = Application.ExecutablePath;
            string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            var psi = new ProcessStartInfo("cmd.exe", "/c ping -n 3 127.0.0.1 >nul & del /f /q \"" + self + "\" & rmdir \"" + dir + "\" 2>nul");
            psi.CreateNoWindow = true;
            psi.UseShellExecute = false;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            Process.Start(psi);
        }
        catch { }
    }
}
