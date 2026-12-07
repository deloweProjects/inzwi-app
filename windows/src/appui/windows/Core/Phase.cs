using System.Windows.Media;

namespace Inzwi.AppUI.Core;

/// <summary>What Inzwi is doing, as one word the whole HUD follows (orb, border, push-to-talk).</summary>
public enum Phase { Ready, Listening, Thinking, Working, Speaking, Lock, Error, Offline }

/// <summary>Turns the status text Python sends ("Working · step 2/6") into a phase and the words to show.
/// Black and white only: a phase shows through the orb's motion and shape, and its brightness.</summary>
public static class Phases
{
    public static readonly Color White = Colors.White;
    public static readonly Color Dim = Color.FromRgb(0xA6, 0xA6, 0xA6);   // offline: a dimmer dot (8:1 on black)

    public static Phase FromStatus(string? status, string mode = "full")
    {
        var s = (status ?? "").Trim().ToLowerInvariant();
        if (s.StartsWith("safety")) return Phase.Lock;
        if (s.StartsWith("listen")) return Phase.Listening;
        if (s.StartsWith("think") || s.StartsWith("translat")) return Phase.Thinking;
        if (s.StartsWith("work")) return Phase.Working;
        if (s.StartsWith("speak")) return Phase.Speaking;
        if (s.StartsWith("error")) return Phase.Error;
        return mode is "basic" or "minimal" ? Phase.Offline : Phase.Ready;
    }

    /// <summary>The orb's brightness: white, or a dimmer grey when offline. Never a hue.</summary>
    public static Color Accent(Phase p) => p == Phase.Offline ? Dim : White;

    /// <summary>The card's border: thicker when Inzwi needs an answer or has a problem.</summary>
    public static double BorderThickness(Phase p) => p is Phase.Lock or Phase.Error ? 6 : 3;

    /// <summary>The big title: "Listening", "Working".</summary>
    public static string Title(Phase p, string? status) => p switch
    {
        Phase.Ready => "Ready",
        Phase.Offline => "Ready (offline)",
        Phase.Lock => "Are you sure?",
        _ => FirstPart(status),
    };

    /// <summary>The line under the title: what to do now, or the step ("step 2 of 6").</summary>
    public static string Detail(Phase p, string? status) => p switch
    {
        Phase.Ready or Phase.Offline => "Hold Ctrl + Space and speak",
        Phase.Listening => "Speak now. Let go when you're done",
        Phase.Thinking => "Working it out",
        Phase.Working => Step(status) is { } step ? step : "Doing it now",
        Phase.Speaking => "Press Ctrl + Space to interrupt",
        Phase.Lock => "Say confirm or cancel",
        Phase.Error => "Try again, or say help",
        _ => "",
    };

    static string FirstPart(string? status)
    {
        var s = (status ?? "").Split('·')[0].Trim();
        return s.Length == 0 ? "Ready" : char.ToUpper(s[0]) + s[1..];
    }

    static string? Step(string? status)
    {
        var parts = (status ?? "").Split('·');
        if (parts.Length < 2) return null;
        var step = parts[1].Trim();               // "step 2/6"
        var slash = step.Split('/');
        return slash.Length == 2 ? $"{char.ToUpper(slash[0][0])}{slash[0][1..]} of {slash[1]}" : step;
    }
}
