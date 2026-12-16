using System.Text.Json;

namespace CountWell.Desktop;

/// <summary>
/// appsettings.json: ApiBase (the website), DevUrl (`npm run dev` instead of the built files), DevTools (F12),
/// UpdatesUrl (empty = {ApiBase}/desktop/updates). COUNTWELL_API_BASE overrides ApiBase.
/// </summary>
internal sealed class HostSettings
{
    public string ApiBase { get; set; } = "https://countwell.vercel.app";
    public string DevUrl { get; set; } = "";
    public bool DevTools { get; set; }
    public string UpdatesUrl { get; set; } = "";

    public static HostSettings Load()
    {
        var settings = new HostSettings();
        var file = Path.Combine(AppContext.BaseDirectory, "appsettings.json");
        try
        {
            if (File.Exists(file))
            {
                settings = JsonSerializer.Deserialize<HostSettings>(File.ReadAllText(file),
                    new JsonSerializerOptions { PropertyNameCaseInsensitive = true, ReadCommentHandling = JsonCommentHandling.Skip })
                    ?? settings;
            }
        }
        catch (Exception)
        {
            // a broken file: the defaults
        }
        var fromEnvironment = Environment.GetEnvironmentVariable("COUNTWELL_API_BASE");
        if (!string.IsNullOrWhiteSpace(fromEnvironment))
        {
            settings.ApiBase = fromEnvironment;
        }
        settings.ApiBase = settings.ApiBase.TrimEnd('/');
        if (string.IsNullOrWhiteSpace(settings.UpdatesUrl)) settings.UpdatesUrl = settings.ApiBase + "/desktop/updates";
        return settings;
    }
}
