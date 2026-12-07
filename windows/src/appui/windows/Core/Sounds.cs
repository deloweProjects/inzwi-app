using System.IO;
using System.Runtime.InteropServices;

namespace Inzwi.AppUI.Core;

/// <summary>The window's own sounds, synthesised here at start (no audio files):
///   Launch    a water droplet ("plip, plip") opening into a soft bright chord, ~1.2 s
///   Minimise  two soft notes going down, Restore two going up (~0.3 s), so a blind user hears where
///             the window went.
/// Played asynchronously through winmm (never blocks the UI). Off when App Settings says so.</summary>
static class Sounds
{
    const int Rate = 44100;

    // Kept alive for as long as the process: PlaySound(SND_MEMORY | SND_ASYNC) reads them while playing.
    static readonly Lazy<byte[]> LaunchWav = new(() => Wav(Launch()));
    static readonly Lazy<byte[]> MinimiseWav = new(() => Wav(TwoNotes(783.99, 523.25)));
    static readonly Lazy<byte[]> RestoreWav = new(() => Wav(TwoNotes(523.25, 783.99)));
    static GCHandle _playing;

    public static void PlayLaunch() => Play(LaunchWav.Value);
    public static void PlayMinimise() => Play(MinimiseWav.Value);
    public static void PlayRestore() => Play(RestoreWav.Value);

    const uint SND_ASYNC = 0x0001, SND_NODEFAULT = 0x0002, SND_MEMORY = 0x0004;
    [DllImport("winmm.dll", SetLastError = false)] static extern bool PlaySound(IntPtr sound, IntPtr module, uint flags);

    static void Play(byte[] wav)
    {
        try
        {
            if (!_playing.IsAllocated || _playing.Target != wav)
            {
                PlaySound(IntPtr.Zero, IntPtr.Zero, 0);            // stop whatever plays before unpinning it
                if (_playing.IsAllocated) _playing.Free();
                _playing = GCHandle.Alloc(wav, GCHandleType.Pinned);
            }
            PlaySound(_playing.AddrOfPinnedObject(), IntPtr.Zero, SND_MEMORY | SND_ASYNC | SND_NODEFAULT);
        }
        catch (Exception) { /* no audio device: silent */ }
    }

    // ------------------------------------------------------------------ synthesis
    /// <summary>Two droplets (a sine sweeping quickly upwards with a fast decay, as a drop hitting water
    /// sounds), then a C major chord swelling and fading, with two soft echoes.</summary>
    static float[] Launch()
    {
        var s = new float[(int)(Rate * 1.5)];
        Droplet(s, 0.00, 620, 1550, 0.75, 0.055);
        Droplet(s, 0.11, 900, 2100, 0.35, 0.045);
        foreach (var (f, amp) in new[] { (523.25, 0.13), (659.25, 0.11), (783.99, 0.10), (1046.5, 0.07) })
        {
            Tone(s, 0.13, f, amp, attack: 0.22, decay: 0.42);
            Tone(s, 0.13, f * 1.004, amp * 0.6, attack: 0.25, decay: 0.40);   // a slightly detuned twin: shimmer
        }
        Tone(s, 0.10, 261.63, 0.16, attack: 0.12, decay: 0.35);                 // warmth underneath
        Echo(s, 0.13, 0.28);
        Echo(s, 0.26, 0.12);
        return Normalise(s, 0.6);
    }

    static float[] TwoNotes(double first, double second)
    {
        var s = new float[(int)(Rate * 0.45)];
        Tone(s, 0.00, first, 0.5, attack: 0.008, decay: 0.07);
        Tone(s, 0.09, second, 0.5, attack: 0.008, decay: 0.09);
        Echo(s, 0.08, 0.2);
        return Normalise(s, 0.32);
    }

    static void Droplet(float[] s, double at, double f0, double f1, double amp, double decay)
    {
        int start = (int)(at * Rate);
        double phase = 0;
        for (int i = 0; start + i < s.Length; i++)
        {
            double t = (double)i / Rate;
            if (t > decay * 8) break;
            double sweep = Math.Min(1, t / 0.06);
            double f = f0 + (f1 - f0) * (1 - Math.Pow(1 - sweep, 2));
            phase += 2 * Math.PI * f / Rate;
            double env = Math.Min(1, t / 0.003) * Math.Exp(-t / decay);
            s[start + i] += (float)(amp * env * Math.Sin(phase));
        }
    }

    static void Tone(float[] s, double at, double f, double amp, double attack, double decay)
    {
        int start = (int)(at * Rate);
        for (int i = 0; start + i < s.Length; i++)
        {
            double t = (double)i / Rate;
            double env = t < attack ? Math.Sin(t / attack * Math.PI / 2) : Math.Exp(-(t - attack) / decay);
            if (t > attack && env < 0.001) break;
            s[start + i] += (float)(amp * env * Math.Sin(2 * Math.PI * f * t));
        }
    }

    static void Echo(float[] s, double delay, double gain)
    {
        int d = (int)(delay * Rate);
        for (int i = s.Length - 1; i >= d; i--) s[i] += (float)(s[i - d] * gain);
    }

    static float[] Normalise(float[] s, double peak)
    {
        float max = 1e-6f;
        foreach (var v in s) max = Math.Max(max, Math.Abs(v));
        float k = (float)(peak / max);
        int n = s.Length, fade = Rate / 50;                     // 20 ms fade-out: no click at the end
        for (int i = 0; i < n; i++) s[i] *= k * (i > n - fade ? (float)(n - i) / fade : 1f);
        return s;
    }

    /// <summary>16-bit mono PCM WAV.</summary>
    static byte[] Wav(float[] samples)
    {
        using var ms = new MemoryStream();
        using var w = new BinaryWriter(ms);
        int bytes = samples.Length * 2;
        w.Write("RIFF"u8); w.Write(36 + bytes); w.Write("WAVE"u8);
        w.Write("fmt "u8); w.Write(16); w.Write((short)1); w.Write((short)1);
        w.Write(Rate); w.Write(Rate * 2); w.Write((short)2); w.Write((short)16);
        w.Write("data"u8); w.Write(bytes);
        foreach (var v in samples) w.Write((short)Math.Clamp(v * 32767, -32768, 32767));
        w.Flush();
        return ms.ToArray();
    }
}
