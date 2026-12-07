using System.Windows;
using System.Windows.Media;
using Inzwi.AppUI.Core;

namespace Inzwi.AppUI.Controls;

/// <summary>Inzwi's face: one white dot on black that shows what she is doing through motion and shape,
/// never colour. Readable at a glance, from across a room, and in the small corner dot.
///   Ready      a white dot, breathing slowly
///   Listening  a bigger dot, rings rippling outwards
///   Thinking   a smaller dot with a satellite circling it (Working: two satellites)
///   Speaking   the dot pulses like a voice, an echo ring follows it
///   Are you sure / Problem   a thick hollow ring with "?" / "!" (steady, never flashing)
///   Offline    a dimmer grey dot inside a dashed ring
/// Every motion is slow (under 1 Hz) and smooth. With Motion off it holds still.
/// <see cref="Backed"/> draws a black disc with a white edge behind it, so the corner dot shows on any
/// background, white pages included.</summary>
public sealed class AgentOrb : FrameworkElement
{
    Phase _phase = Phase.Ready;
    bool _motion = true;
    bool _backed;
    bool _hooked;
    readonly DateTime _start = DateTime.UtcNow;

    public Phase Phase
    {
        get => _phase;
        set { if (_phase == value) return; _phase = value; InvalidateVisual(); }
    }

    public bool Motion
    {
        get => _motion;
        set { _motion = value; Hook(); InvalidateVisual(); }
    }

    public bool Backed
    {
        get => _backed;
        set { _backed = value; InvalidateVisual(); }
    }

    public AgentOrb()
    {
        IsHitTestVisible = false;
        Loaded += (_, _) => Hook();
        Unloaded += (_, _) => Unhook();
    }

    void Hook()
    {
        if (_motion && IsLoaded && !_hooked) { CompositionTarget.Rendering += OnFrame; _hooked = true; }
        else if (!_motion) Unhook();
    }

    void Unhook()
    {
        if (_hooked) { CompositionTarget.Rendering -= OnFrame; _hooked = false; }
    }

    void OnFrame(object? sender, EventArgs e) { if (IsVisible) InvalidateVisual(); }

    double T => _motion ? (DateTime.UtcNow - _start).TotalSeconds : 0.6;

    static readonly Brush WhiteBrush = Frozen(new SolidColorBrush(Colors.White));
    static readonly Brush BlackBrush = Frozen(new SolidColorBrush(Colors.Black));

    protected override void OnRender(DrawingContext dc)
    {
        double size = Math.Min(ActualWidth, ActualHeight);
        if (size <= 0) return;
        var c = new Point(ActualWidth / 2, ActualHeight / 2);
        double r = size / 2, t = T;
        var tone = Phases.Accent(_phase);
        var toneBrush = new SolidColorBrush(tone);

        if (_backed)
        {
            dc.DrawEllipse(BlackBrush, new Pen(WhiteBrush, Math.Max(2, r * 0.06)), c, r - r * 0.03, r - r * 0.03);
            r *= 0.86;   // everything else sits inside the disc
        }

        // A soft glow behind the dot: white fading to nothing.
        var halo = new RadialGradientBrush(WithAlpha(tone, 70), WithAlpha(tone, 0));
        double breathe = _phase == Phase.Ready ? 0.05 * Math.Sin(t * 1.4) : 0;   // ~0.22 Hz
        dc.DrawEllipse(halo, null, c, r * (0.92 + breathe), r * (0.92 + breathe));

        double core = r * 0.46;
        switch (_phase)
        {
            case Phase.Listening:
                core = r * 0.54;
                for (int i = 0; i < 3; i++)
                {
                    double k = ((t * 0.6) + i / 3.0) % 1.0;                      // 0..1, outwards
                    double rr = core + (r - core) * k;
                    dc.DrawEllipse(null, new Pen(new SolidColorBrush(WithAlpha(tone, (byte)(255 * (1 - k)))), r * 0.05), c, rr, rr);
                }
                break;

            case Phase.Thinking:
            case Phase.Working:
                core = r * 0.38;
                double track = r * 0.78;
                dc.DrawEllipse(null, new Pen(new SolidColorBrush(WithAlpha(tone, 90)), r * 0.025), c, track, track);
                int satellites = _phase == Phase.Working ? 2 : 1;
                for (int i = 0; i < satellites; i++)
                {
                    double a = t * 2.4 + i * Math.PI;                             // one turn every ~2.6 s
                    var p = new Point(c.X + Math.Cos(a) * track, c.Y + Math.Sin(a) * track);
                    dc.DrawEllipse(toneBrush, null, p, r * 0.12, r * 0.12);
                }
                break;

            case Phase.Speaking:
            {
                double level = 0.5 + 0.5 * Math.Abs(Math.Sin(t * 3.1) * Math.Sin(t * 1.7 + 0.6));
                core = r * (0.42 + 0.12 * level);
                double echo = core + (r - core) * (0.35 + 0.55 * level);
                dc.DrawEllipse(null, new Pen(new SolidColorBrush(WithAlpha(tone, (byte)(110 + 120 * level))), r * 0.05), c, echo, echo);
                break;
            }

            case Phase.Lock:
            case Phase.Error:
            {
                double ring = r * 0.62;
                dc.DrawEllipse(BlackBrush, new Pen(toneBrush, r * 0.14), c, ring, ring);
                DrawMark(dc, c, _phase == Phase.Lock ? "?" : "!", ring * 1.25);
                return;                                                           // hollow: no dot
            }

            case Phase.Offline:
                dc.DrawEllipse(null, new Pen(toneBrush, r * 0.04) { DashStyle = new DashStyle(new double[] { 2, 2 }, 0) }, c, r * 0.8, r * 0.8);
                break;

            default:
                dc.DrawEllipse(null, new Pen(new SolidColorBrush(WithAlpha(tone, 110)), r * 0.025), c, r * 0.8, r * 0.8);
                break;
        }

        double coreR = core * (1 + breathe);
        dc.DrawEllipse(toneBrush, null, c, coreR, coreR);
    }

    void DrawMark(DrawingContext dc, Point c, string mark, double em)
    {
        var text = new FormattedText(mark, System.Globalization.CultureInfo.InvariantCulture, FlowDirection.LeftToRight,
            new Typeface(new FontFamily("Segoe UI"), FontStyles.Normal, FontWeights.Black, FontStretches.Normal),
            em, WhiteBrush, VisualTreeHelper.GetDpi(this).PixelsPerDip);
        dc.DrawText(text, new Point(c.X - text.Width / 2, c.Y - text.Height / 2));
    }

    static Color WithAlpha(Color c, byte a) => Color.FromArgb(a, c.R, c.G, c.B);
    static Brush Frozen(Brush b) { b.Freeze(); return b; }
}
