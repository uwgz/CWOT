using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace CountWell.Desktop;

/// <summary>
/// The CountWell One window: WebView2 shows the React app from app\ at https://countwell.desktop/ (allowed by
/// DESKTOP_ORIGINS). It tells the app where CountWell One is, keeps its data per Windows user, opens other pages in
/// the browser, remembers its size and place, and has no title bar (the app draws its own; Windows 11 shadow,
/// corners and snapping stay).
/// </summary>
public sealed class MainForm : Form
{
    public const string WindowTitle = "CountWell One";
    private const string AppHost = "countwell.desktop";
    private const string RuntimeDownload = "https://go.microsoft.com/fwlink/p/?LinkId=2124703";

    private readonly WebView2 _web = new() { Dock = DockStyle.Fill };
    private readonly HostSettings _settings = HostSettings.Load();
    private Updater? _updater;
    private readonly string _dataFolder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CountWell One");

    public MainForm()
    {
        Text = WindowTitle;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        MinimumSize = new Size(960, 620);
        Size = new Size(1320, 860);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(243, 244, 246);
        _web.DefaultBackgroundColor = BackColor;
        WindowPlacement.Restore(this, _dataFolder);
        Controls.Add(_web);
        Shown += async (_, _) => await StartAsync();
        FormClosing += (_, _) => WindowPlacement.Save(this, _dataFolder);
        Resize += (_, _) => WindowStateChanged();
        DpiChanged += (_, _) => WindowStateChanged();
        WindowStateChanged();
    }

    // ---- No title bar ------------------------------------------------------------------------------------

    private const int WmNcCalcSize = 0x0083;
    private const int WmNcHitTest = 0x0084;
    private const int HtClient = 1, HtTop = 12, HtTopLeft = 13, HtTopRight = 14;
    private const int SmCyFrame = 33, SmCxPaddedBorder = 92;
    private bool? _maximizedSent;

    /// <summary>A thin strip above the page, to grab the top edge and make the window taller (not when maximized).</summary>
    private int TopGrip => WindowState == FormWindowState.Maximized ? 0 : (int)Math.Round(4 * DeviceDpi / 96.0);

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        // Ask Windows to measure the frame again, now without the title bar (WndProc below)
        SetWindowPos(Handle, IntPtr.Zero, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020);
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == WmNcCalcSize && m.WParam != IntPtr.Zero)
        {
            // Windows works out the frame as usual (borders to resize, shadow) … then the title bar is given to the page
            var before = Marshal.PtrToStructure<NcCalcSizeParams>(m.LParam);
            base.WndProc(ref m);
            var after = Marshal.PtrToStructure<NcCalcSizeParams>(m.LParam);
            after.Rect0.Top = before.Rect0.Top + (IsZoomed(Handle) ? FrameThickness() : 0);
            Marshal.StructureToPtr(after, m.LParam, false);
            m.Result = IntPtr.Zero;
            return;
        }
        if (m.Msg == WmNcHitTest)
        {
            base.WndProc(ref m);
            if (m.Result == (IntPtr)HtClient && TopGrip > 0)
            {
                var lp = m.LParam.ToInt64();
                var point = PointToClient(new Point((short)(lp & 0xFFFF), (short)((lp >> 16) & 0xFFFF)));
                if (point.Y < TopGrip)
                {
                    var corner = TopGrip * 3;
                    m.Result = (IntPtr)(point.X < corner ? HtTopLeft : point.X >= ClientSize.Width - corner ? HtTopRight : HtTop);
                }
            }
            return;
        }
        base.WndProc(ref m);
    }

    private int FrameThickness()
    {
        var dpi = GetDpiForWindow(Handle);
        return GetSystemMetricsForDpi(SmCyFrame, dpi) + GetSystemMetricsForDpi(SmCxPaddedBorder, dpi);
    }

    private void WindowStateChanged()
    {
        Padding = new Padding(0, TopGrip, 0, 0);
        var maximized = WindowState == FormWindowState.Maximized;
        if (_web.CoreWebView2 is null || _maximizedSent == maximized) return;
        _maximizedSent = maximized;
        _web.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(new { type = "windowState", maximized }));
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Rect
    {
        public int Left, Top, Right, Bottom;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NcCalcSizeParams
    {
        public Rect Rect0, Rect1, Rect2;
        public IntPtr WindowPos;
    }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsZoomed(IntPtr window);

    [DllImport("user32.dll")]
    private static extern uint GetDpiForWindow(IntPtr window);

    [DllImport("user32.dll")]
    private static extern int GetSystemMetricsForDpi(int index, uint dpi);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int cx, int cy, uint flags);

    private static string Version
    {
        get
        {
            var v = Application.ProductVersion;
            var plus = v.IndexOf('+');
            return plus >= 0 ? v[..plus] : v;
        }
    }

    private async Task StartAsync()
    {
        try
        {
            Directory.CreateDirectory(_dataFolder);
            var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(_dataFolder, "WebView2"));
            await _web.EnsureCoreWebView2Async(environment);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            var answer = MessageBox.Show(this,
                "CountWell One needs the Microsoft Edge WebView2 Runtime, which is missing on this computer.\n\n" +
                "Download it now from Microsoft?", WindowTitle, MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
            if (answer == DialogResult.Yes) OpenExternal(RuntimeDownload);
            Close();
            return;
        }

        var core = _web.CoreWebView2;
        var appFolder = Path.Combine(AppContext.BaseDirectory, "app");
        var dev = !string.IsNullOrWhiteSpace(_settings.DevUrl);
        if (!dev && !File.Exists(Path.Combine(appFolder, "index.html")))
        {
            MessageBox.Show(this, "The app's files are missing (app\\index.html). Build it with desktop\\build.ps1.",
                WindowTitle, MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
            return;
        }
        core.SetVirtualHostNameToFolderMapping(AppHost, appFolder, CoreWebView2HostResourceAccessKind.DenyCors);

        var s = core.Settings;
        s.AreDevToolsEnabled = _settings.DevTools;
        s.AreBrowserAcceleratorKeysEnabled = _settings.DevTools;   // no F5 / Ctrl+R reloads, no Ctrl+P etc. in use
        s.IsStatusBarEnabled = false;
        s.IsPasswordAutosaveEnabled = false;
        s.IsGeneralAutofillEnabled = false;
        s.IsZoomControlEnabled = true;
        s.IsNonClientRegionSupportEnabled = true;                  // CSS "app-region: drag" moves the window

        var info = JsonSerializer.Serialize(new { apiBase = _settings.ApiBase, version = Version, host = "webview2" });
        await core.AddScriptToExecuteOnDocumentCreatedAsync($"window.COUNTWELL = Object.freeze({info});");

        core.NewWindowRequested += (_, e) =>
        {
            e.Handled = true;                                        // target=_blank, window.open: the person's browser
            OpenExternal(e.Uri);
        };
        core.NavigationStarting += (_, e) =>
        {
            if (IsApp(e.Uri)) return;
            e.Cancel = true;                                         // the app never leaves its own pages
            OpenExternal(e.Uri);
        };
        core.WebMessageReceived += OnMessage;
        core.ProcessFailed += (_, e) =>
        {
            if (e.ProcessFailedKind is CoreWebView2ProcessFailedKind.RenderProcessExited
                or CoreWebView2ProcessFailedKind.RenderProcessUnresponsive)
            {
                core.Reload();
            }
        };
        core.DocumentTitleChanged += (_, _) =>
        {
            var title = core.DocumentTitle;
            Text = string.IsNullOrWhiteSpace(title) || title == WindowTitle ? WindowTitle : $"{title} - {WindowTitle}";
        };

        core.NavigationCompleted += (_, _) =>
        {
            _maximizedSent = null;                                   // a new page: tell it again
            WindowStateChanged();
        };

        _web.Source = new Uri(dev ? _settings.DevUrl : $"https://{AppHost}/index.html");

        // Automatic updates: the app hears "updateReady" and shows "Restart to update" (Updater.cs)
        _updater = new Updater(_settings.UpdatesUrl);
        _updater.Ready += version => BeginInvoke(() => TellUpdateReady(version));
        _updater.Start();
        core.NavigationCompleted += (_, _) =>
        {
            if (_updater?.ReadyVersion is { } waiting) TellUpdateReady(waiting);   // a reload: tell it again
        };
    }

    private void TellUpdateReady(string version)
    {
        _web.CoreWebView2?.PostWebMessageAsJson(JsonSerializer.Serialize(new { type = "updateReady", version }));
    }

    private bool IsApp(string address)
    {
        if (!Uri.TryCreate(address, UriKind.Absolute, out var uri)) return false;
        if (uri.Host.Equals(AppHost, StringComparison.OrdinalIgnoreCase) && uri.Scheme == Uri.UriSchemeHttps) return true;
        if (uri.Scheme is "about" or "data") return true;
        return !string.IsNullOrWhiteSpace(_settings.DevUrl)
               && Uri.TryCreate(_settings.DevUrl, UriKind.Absolute, out var devUri)
               && uri.GetLeftPart(UriPartial.Authority).Equals(devUri.GetLeftPart(UriPartial.Authority), StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>Messages from the app:
    ///   {"type": "openExternal", "url": "https://…"}
    ///   {"type": "window", "action": "minimize" | "maximize" | "close"}
    ///   {"type": "chrome", "color": "#rrggbb"}
    ///   {"type": "applyUpdate"}
    ///   {"type": "signIn.get", "business": "…"}                           → {"type": "signIn", business, username, password}
    ///   {"type": "signIn.remember", "business", "username", "password"}
    ///   {"type": "signIn.forget", "business": "…"}
    /// </summary>
    private void OnMessage(object? sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (!IsApp(e.Source)) return;                                // only the app's own pages may ask
        try
        {
            using var message = JsonDocument.Parse(e.WebMessageAsJson);
            var root = message.RootElement;
            if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("type", out var type)) return;
            switch (type.GetString())
            {
                case "openExternal" when root.TryGetProperty("url", out var url):
                    OpenExternal(url.GetString());
                    break;
                case "window" when root.TryGetProperty("action", out var action):
                    switch (action.GetString())
                    {
                        case "minimize":
                            WindowState = FormWindowState.Minimized;
                            break;
                        case "maximize":
                            WindowState = WindowState == FormWindowState.Maximized ? FormWindowState.Normal : FormWindowState.Maximized;
                            break;
                        case "close":
                            Close();
                            break;
                    }
                    break;
                case "applyUpdate":
                    _updater?.ApplyAndRestart();
                    break;
                case "signIn.get" when root.TryGetProperty("business", out var askFor):
                {
                    var business = askFor.GetString() ?? "";
                    var saved = SavedSignIn.Get(business);
                    _web.CoreWebView2?.PostWebMessageAsJson(JsonSerializer.Serialize(new
                    {
                        type = "signIn", business, username = saved?.Username, password = saved?.Password,
                    }));
                    break;
                }
                case "signIn.remember" when root.TryGetProperty("business", out var forBusiness)
                                            && root.TryGetProperty("username", out var user):
                    SavedSignIn.Remember(forBusiness.GetString() ?? "", user.GetString() ?? "",
                        root.TryGetProperty("password", out var pass) ? pass.GetString() ?? "" : "");
                    break;
                case "signIn.forget" when root.TryGetProperty("business", out var forget):
                    SavedSignIn.Forget(forget.GetString() ?? "");
                    break;
                case "chrome" when root.TryGetProperty("color", out var color):
                    var text = color.GetString() ?? "";
                    if (System.Text.RegularExpressions.Regex.IsMatch(text, "^#[0-9a-fA-F]{6}$"))
                    {
                        BackColor = ColorTranslator.FromHtml(text);
                    }
                    break;
            }
        }
        catch (JsonException)
        {
            // not a message of ours
        }
    }

    /// <summary>Open a web page or an email address in the person's own programs (only http, https and mailto).</summary>
    private static void OpenExternal(string? address)
    {
        if (!Uri.TryCreate(address, UriKind.Absolute, out var uri)) return;
        if (uri.Scheme != Uri.UriSchemeHttps && uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeMailto) return;
        try
        {
            Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
        }
        catch (Exception)
        {
            // no browser set up: nothing to do
        }
    }
}
