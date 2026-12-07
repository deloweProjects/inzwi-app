using System.IO;
using System.Text.Json;
using System.Windows;

namespace Inzwi.AppUI.Core;

/// <summary>How the window looks, set by a helper in App Settings and kept per Windows user:
/// %APPDATA%\Inzwi\appearance.json (INZWI_APPEARANCE_PATH overrides it, for tests).</summary>
public sealed class Appearance
{
    /// <summary>1.0, 1.25 or 1.5: everything in the HUD grows, the orb included.</summary>
    public double Scale { get; set; } = 1.0;

    /// <summary>Animate Inzwi (the orb, the launch, the glide to the corner). Off by default when
    /// Windows has animations turned off.</summary>
    public bool Motion { get; set; } = SystemParameters.ClientAreaAnimation;

    /// <summary>Play the window's sounds: the launch sound, and a soft tone on minimise and restore.</summary>
    public bool Sound { get; set; } = true;

    /// <summary>What the window really does: animate only when ticked here AND Windows animation effects
    /// are on. Anything else is instant.</summary>
    [System.Text.Json.Serialization.JsonIgnore]
    public bool Animate => Motion && SystemParameters.ClientAreaAnimation;

    public static readonly (double Value, string Label)[] Scales =
        { (1.0, "Large (normal)"), (1.25, "Extra large"), (1.5, "Huge") };

    public event Action? Changed;

    static string FilePath =>
        Environment.GetEnvironmentVariable("INZWI_APPEARANCE_PATH") is { Length: > 0 } p
            ? p
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Inzwi", "appearance.json");

    public static Appearance Load()
    {
        try
        {
            if (File.Exists(FilePath))
                return JsonSerializer.Deserialize<Appearance>(File.ReadAllText(FilePath)) ?? new Appearance();
        }
        catch (Exception) { /* unreadable: defaults */ }
        return new Appearance();
    }

    public void Update(double? scale = null, bool? motion = null, bool? sound = null)
    {
        if (scale is { } s) Scale = Math.Clamp(s, 1.0, 1.5);
        if (motion is { } m) Motion = m;
        if (sound is { } snd) Sound = snd;
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(FilePath)!);
            File.WriteAllText(FilePath, JsonSerializer.Serialize(this, new JsonSerializerOptions { WriteIndented = true }));
        }
        catch (Exception) { /* not saved: still applies now */ }
        Changed?.Invoke();
    }
}
