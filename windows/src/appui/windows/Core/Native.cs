using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media.Imaging;

namespace Inzwi.AppUI.Core;

/// <summary>The few Windows calls WPF doesn't wrap.</summary>
static class Native
{
    const int GWL_EXSTYLE = -20;
    const int WS_EX_TRANSPARENT = 0x00000020;
    const int WS_EX_TOOLWINDOW = 0x00000080;
    const int WS_EX_LAYERED = 0x00080000;
    const int WS_EX_NOACTIVATE = 0x08000000;
    const int WS_EX_APPWINDOW = 0x00040000;

    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr hwnd, int index);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr hwnd, int index, int value);

    static IntPtr Hwnd(Window w) => new WindowInteropHelper(w).EnsureHandle();

    static void SetExStyle(Window window, int add, int remove = 0)
    {
        var hwnd = Hwnd(window);
        int style = GetWindowLong(hwnd, GWL_EXSTYLE);
        SetWindowLong(hwnd, GWL_EXSTYLE, (style | add) & ~remove);
    }

    /// <summary>Keep the HUD out of Alt+Tab and the taskbar: it floats over the app the user is in.</summary>
    public static void MakeToolWindow(Window window) => SetExStyle(window, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW);

    /// <summary>A layer the mouse goes straight through and that can never become the active window
    /// (the launch and glide animations): the user's app keeps focus, NVDA keeps its place.</summary>
    public static void MakeClickThrough(Window window) =>
        SetExStyle(window, WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, WS_EX_APPWINDOW);

    /// <summary>On: clicking the window doesn't take focus from the app the user is in (the corner dot).
    /// Off: a click activates it, so the command box can be typed in (the full panel).</summary>
    public static void SetNoActivate(Window window, bool on) =>
        SetExStyle(window, on ? WS_EX_NOACTIVATE : 0, on ? 0 : WS_EX_NOACTIVATE);

    public static long Handle(Window window) => Hwnd(window).ToInt64();

    // ------------------------------------------------------------------ screen snapshot
    [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr hwnd, IntPtr dc);
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int index);
    [DllImport("gdi32.dll")] static extern IntPtr CreateCompatibleDC(IntPtr dc);
    [DllImport("gdi32.dll")] static extern IntPtr CreateCompatibleBitmap(IntPtr dc, int w, int h);
    [DllImport("gdi32.dll")] static extern IntPtr SelectObject(IntPtr dc, IntPtr obj);
    [DllImport("gdi32.dll")] static extern bool BitBlt(IntPtr dst, int x, int y, int w, int h, IntPtr src, int sx, int sy, int rop);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr obj);
    [DllImport("gdi32.dll")] static extern bool DeleteDC(IntPtr dc);

    /// <summary>A picture of the primary screen, kept in memory only, so the launch can blur the edges
    /// of what's behind it and ripple it. Null if Windows refuses (secure desktop, remote session...).</summary>
    public static BitmapSource? CapturePrimaryScreen()
    {
        IntPtr screen = IntPtr.Zero, mem = IntPtr.Zero, bmp = IntPtr.Zero;
        try
        {
            int w = GetSystemMetrics(0), h = GetSystemMetrics(1);   // SM_CXSCREEN, SM_CYSCREEN (physical: we're per-monitor DPI aware)
            screen = GetDC(IntPtr.Zero);
            mem = CreateCompatibleDC(screen);
            bmp = CreateCompatibleBitmap(screen, w, h);
            var old = SelectObject(mem, bmp);
            if (!BitBlt(mem, 0, 0, w, h, screen, 0, 0, 0x00CC0020 | 0x40000000)) return null;   // SRCCOPY | CAPTUREBLT
            SelectObject(mem, old);
            var source = Imaging.CreateBitmapSourceFromHBitmap(bmp, IntPtr.Zero, Int32Rect.Empty, BitmapSizeOptions.FromEmptyOptions());
            source.Freeze();
            return source;
        }
        catch (Exception) { return null; }
        finally
        {
            if (bmp != IntPtr.Zero) DeleteObject(bmp);
            if (mem != IntPtr.Zero) DeleteDC(mem);
            if (screen != IntPtr.Zero) ReleaseDC(IntPtr.Zero, screen);
        }
    }

    // ------------------------------------------------------------------ global hotkey
    const int WM_HOTKEY = 0x0312;
    const uint MOD_ALT = 0x1, MOD_CONTROL = 0x2, MOD_NOREPEAT = 0x4000;
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr hwnd, int id, uint mods, uint vk);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd, int id);

    /// <summary>Ctrl+Alt+I anywhere in Windows calls <paramref name="pressed"/> (no focus needed).
    /// False if another app already owns that key.</summary>
    public static bool RegisterToggleHotkey(Window window, Action pressed)
    {
        var hwnd = Hwnd(window);
        const int id = 0x1A2B;
        if (!RegisterHotKey(hwnd, id, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x49 /* I */)) return false;
        HwndSource.FromHwnd(hwnd)?.AddHook((IntPtr h, int msg, IntPtr wParam, IntPtr lParam, ref bool handled) =>
        {
            if (msg == WM_HOTKEY && wParam.ToInt32() == id) { pressed(); handled = true; }
            return IntPtr.Zero;
        });
        window.Closed += (_, _) => UnregisterHotKey(hwnd, id);
        return true;
    }
}
