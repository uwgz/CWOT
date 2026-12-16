using Velopack;

namespace CountWell.Desktop;

/// <summary>
/// Velopack updates: an installed app checks {UpdatesUrl}/releases.{channel}.json a minute after opening and every six
/// hours, downloads a newer version in the background, and tells the app ("updateReady") to offer "Restart to update".
/// Nothing happens when not installed.
/// </summary>
internal sealed class Updater
{
    private readonly UpdateManager? _manager;
    private UpdateInfo? _ready;
    private readonly System.Windows.Forms.Timer _timer = new() { Interval = 6 * 60 * 60 * 1000 };
    private bool _busy;

    public event Action<string>? Ready;     // the new version, downloaded and waiting for a restart

    public Updater(string updatesUrl)
    {
        try
        {
            var manager = new UpdateManager(updatesUrl);
            _manager = manager.IsInstalled ? manager : null;
        }
        catch (Exception)
        {
            _manager = null;                 // not installed with Velopack (a copied out folder): no updates
        }
    }

    public string? ReadyVersion => _ready?.TargetFullRelease.Version.ToString();

    public void Start()
    {
        if (_manager is null) return;
        var first = new System.Windows.Forms.Timer { Interval = 60 * 1000 };
        first.Tick += async (_, _) =>
        {
            first.Stop();
            first.Dispose();
            await CheckAsync();
        };
        first.Start();
        _timer.Tick += async (_, _) => await CheckAsync();
        _timer.Start();
    }

    private async Task CheckAsync()
    {
        if (_manager is null || _busy || _ready is not null) return;
        _busy = true;
        try
        {
            var found = await _manager.CheckForUpdatesAsync();
            if (found is null) return;
            await _manager.DownloadUpdatesAsync(found);
            _ready = found;
            Ready?.Invoke(found.TargetFullRelease.Version.ToString());
        }
        catch (Exception)
        {
            // no internet, the website or GitHub busy: next time
        }
        finally
        {
            _busy = false;
        }
    }

    /// <summary>Close, put the new version in place, open again.</summary>
    public void ApplyAndRestart()
    {
        if (_manager is null || _ready is null) return;
        _manager.ApplyUpdatesAndRestart(_ready.TargetFullRelease);
    }
}
