using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace CountWell.Desktop;

/// <summary>
/// The remembered username and password per business (%LocalAppData%\CountWell One\signin.dat), encrypted with DPAPI
/// for this Windows user. Never in the app's own storage.
/// </summary>
internal static class SavedSignIn
{
    internal sealed record Entry(string Username, string Password);

    private static readonly byte[] Entropy = Encoding.UTF8.GetBytes("CountWell One · remembered sign-in");

    private static string FilePath => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CountWell One", "signin.dat");

    private static string Key(string business) => business.Trim().ToLowerInvariant();

    private static Dictionary<string, Entry> Load()
    {
        try
        {
            if (!File.Exists(FilePath)) return new();
            var plain = ProtectedData.Unprotect(File.ReadAllBytes(FilePath), Entropy, DataProtectionScope.CurrentUser);
            return JsonSerializer.Deserialize<Dictionary<string, Entry>>(plain) ?? new();
        }
        catch (Exception)
        {
            return new();                     // unreadable (another user, damaged): as if nothing were remembered
        }
    }

    private static void Save(Dictionary<string, Entry> all)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(FilePath)!);
            if (all.Count == 0)
            {
                File.Delete(FilePath);
                return;
            }
            var sealedBytes = ProtectedData.Protect(JsonSerializer.SerializeToUtf8Bytes(all), Entropy, DataProtectionScope.CurrentUser);
            File.WriteAllBytes(FilePath, sealedBytes);
        }
        catch (Exception)
        {
            // could not be saved (disk full, file locked): the person just types it next time
        }
    }

    public static Entry? Get(string business) =>
        string.IsNullOrWhiteSpace(business) ? null : Load().GetValueOrDefault(Key(business));

    public static void Remember(string business, string username, string password)
    {
        if (string.IsNullOrWhiteSpace(business) || string.IsNullOrWhiteSpace(username)) return;
        var all = Load();
        all[Key(business)] = new Entry(username.Trim(), password ?? "");
        Save(all);
    }

    public static void Forget(string business)
    {
        var all = Load();
        if (all.Remove(Key(business))) Save(all);
    }
}
