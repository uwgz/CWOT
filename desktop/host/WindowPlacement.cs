using System.Text.Json;

namespace CountWell.Desktop;

/// <summary>The window opens where it was closed, at the same size (kept in %LOCALAPPDATA%\CountWell One).</summary>
internal static class WindowPlacement
{
    private sealed record Saved(int X, int Y, int Width, int Height, bool Maximized);

    private static string FileIn(string folder) => Path.Combine(folder, "window.json");

    public static void Restore(Form form, string folder)
    {
        try
        {
            var file = FileIn(folder);
            if (!File.Exists(file)) return;
            var saved = JsonSerializer.Deserialize<Saved>(File.ReadAllText(file));
            if (saved is null) return;
            var bounds = new Rectangle(saved.X, saved.Y, saved.Width, saved.Height);
            // only if it is still on a screen (a second monitor may be gone)
            if (!Screen.AllScreens.Any(s => s.WorkingArea.IntersectsWith(bounds))) return;
            form.StartPosition = FormStartPosition.Manual;
            form.Bounds = bounds;
            if (saved.Maximized) form.WindowState = FormWindowState.Maximized;
        }
        catch (Exception)
        {
            // first start, or a broken file: the default size
        }
    }

    public static void Save(Form form, string folder)
    {
        try
        {
            Directory.CreateDirectory(folder);
            var bounds = form.WindowState == FormWindowState.Normal ? form.Bounds : form.RestoreBounds;
            var saved = new Saved(bounds.X, bounds.Y, bounds.Width, bounds.Height, form.WindowState == FormWindowState.Maximized);
            File.WriteAllText(FileIn(folder), JsonSerializer.Serialize(saved));
        }
        catch (Exception)
        {
            // not saved: next time it opens at the default size
        }
    }
}
