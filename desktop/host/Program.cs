using System.Runtime.InteropServices;
using Velopack;

namespace CountWell.Desktop;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        // Velopack runs the app briefly while installing, updating and uninstalling: handled here, then exit
        VelopackApp.Build().Run();

        // One window: starting CountWell One again brings the open one to the front.
        using var single = new Mutex(true, @"Local\CountWellOneDesktop", out var first);
        if (!first)
        {
            BringOpenWindowToFront();
            return;
        }
        ApplicationConfiguration.Initialize();
        Application.Run(new MainForm());
    }

    private static void BringOpenWindowToFront()
    {
        var window = FindWindow(null, MainForm.WindowTitle);
        if (window == IntPtr.Zero) return;
        if (IsIconic(window)) ShowWindow(window, SwRestore);
        SetForegroundWindow(window);
    }

    private const int SwRestore = 9;

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr FindWindow(string? className, string windowName);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetForegroundWindow(IntPtr window);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool ShowWindow(IntPtr window, int command);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsIconic(IntPtr window);
}
