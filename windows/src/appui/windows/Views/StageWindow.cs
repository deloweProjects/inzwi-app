using System.Diagnostics;
using System.Windows;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using Inzwi.AppUI.Core;

namespace Inzwi.AppUI.Views;

/// <summary>Where the HUD is, as the morph sees it: a rounded box (black, white edge) with Inzwi's white
/// dot inside it. The full panel is a wide box with the dot at its orb; the corner dot is a circle.</summary>
public readonly record struct MorphShape(Rect Box, double Corner, Point Dot, double DotRadius);

/// <summary>A full-screen layer over the primary screen for the window's big moments:
///   Launch    the screen behind softens towards the edges (a blurred picture of it, faded in from the
///             sides, under a strong radial dim), a big white dot drops into the centre and a droplet
///             ripple warps the screen around it, then the dot opens into the panel.
///   Morph     the panel shrinks into the dot and glides to the corner, and back.
/// The mouse goes straight through it, it never takes focus, it's out of Alt+Tab and the taskbar, and
/// screen readers don't see it (it's decoration: the HUD is the window). Shown only while a moment plays.
///
/// Real blur of other apps needs a picture of them: DWM blur-behind blurs a whole window and can't be
/// faded towards the edges, so the launch takes one snapshot of the screen (kept in memory, dropped
/// when the launch ends) and blurs and ripples that. If Windows refuses the snapshot, the launch keeps
/// the dim and the ripple rings without the blur.</summary>
public sealed class StageWindow : Window
{
    readonly Grid _backdrop = new() { IsHitTestVisible = false };
    readonly Image _sharp = new() { Stretch = Stretch.Fill };
    readonly Image _blurred = new() { Stretch = Stretch.Fill };
    readonly (Grid Holder, Image Image, ScaleTransform Scale)[] _warps = new (Grid, Image, ScaleTransform)[3];
    readonly MorphLayer _layer = new();
    readonly Stopwatch _clock = new();

    Func<double, bool>? _tick;          // the moment playing: called every frame with seconds; false = finished
    Action? _finish;                    // jumps the playing moment to its end (a new one interrupts it)

    public StageWindow()
    {
        WindowStyle = WindowStyle.None;
        AllowsTransparency = true;
        Background = Brushes.Transparent;
        ResizeMode = ResizeMode.NoResize;
        Topmost = true;
        ShowInTaskbar = false;
        ShowActivated = false;
        Focusable = false;
        IsHitTestVisible = false;
        Title = "";

        _blurred.Effect = new BlurEffect { Radius = 26, RenderingBias = RenderingBias.Performance, KernelType = KernelType.Gaussian };
        _blurred.OpacityMask = new RadialGradientBrush
        {
            GradientStops = { new(Colors.Transparent, 0), new(Colors.Transparent, 0.42), new(Color.FromArgb(200, 0, 0, 0), 0.72), new(Colors.Black, 1) },
        };
        var dim = new System.Windows.Shapes.Rectangle
        {
            Fill = new RadialGradientBrush
            {
                GradientStops =
                {
                    new(Color.FromArgb(0x10, 0, 0, 0), 0), new(Color.FromArgb(0x30, 0, 0, 0), 0.4),
                    new(Color.FromArgb(0xA0, 0, 0, 0), 0.78), new(Color.FromArgb(0xE6, 0, 0, 0), 1),
                },
            },
        };
        _backdrop.Children.Add(_sharp);
        _backdrop.Children.Add(_blurred);
        for (int i = 0; i < _warps.Length; i++)
        {
            var scale = new ScaleTransform();
            var img = new Image { Stretch = Stretch.Fill, RenderTransform = scale };
            var holder = new Grid { Visibility = Visibility.Collapsed };
            holder.Children.Add(img);
            _backdrop.Children.Add(holder);
            _warps[i] = (holder, img, scale);
        }
        _backdrop.Children.Add(dim);

        var root = new Grid();
        root.Children.Add(_backdrop);
        root.Children.Add(_layer);
        Content = root;

        SourceInitialized += (_, _) => Native.MakeClickThrough(this);
    }

    /// <summary>Decoration only: screen readers skip it.</summary>
    protected override AutomationPeer OnCreateAutomationPeer() => new SilentPeer(this);

    sealed class SilentPeer(Window w) : WindowAutomationPeer(w)
    {
        protected override bool IsControlElementCore() => false;
        protected override bool IsContentElementCore() => false;
        protected override List<AutomationPeer>? GetChildrenCore() => null;
    }

    void Cover()
    {
        Left = 0; Top = 0;
        Width = SystemParameters.PrimaryScreenWidth;
        Height = SystemParameters.PrimaryScreenHeight;
    }

    // ------------------------------------------------------------------ the moments
    /// <summary>The launch, ~2 s. <paramref name="target"/> is asked where the panel is when the dot starts
    /// opening (it has been laid out by then); <paramref name="arrived"/> runs when the dot has become the
    /// panel (show the real one), <paramref name="done"/> when the layer is gone.</summary>
    public void PlayLaunch(Func<MorphShape> target, Action arrived, Action? done = null)
    {
        Finish();
        Cover();
        var snapshot = Native.CapturePrimaryScreen();
        foreach (var img in new[] { _sharp, _blurred }.Concat(_warps.Select(w => w.Image))) img.Source = snapshot;
        _sharp.Visibility = _blurred.Visibility = snapshot != null ? Visibility.Visible : Visibility.Collapsed;
        _backdrop.Visibility = Visibility.Visible;
        _backdrop.Opacity = 0;

        double w = Width, h = Height;
        var centre = new Point(w / 2, h / 2);
        double big = Math.Min(w, h) * 0.13;                       // the big dot's radius
        double rippleMax = Math.Min(w, h) * 0.58;
        var bigDot = new MorphShape(new Rect(centre.X - big, centre.Y - big, 2 * big, 2 * big), big, centre, big);
        MorphShape? to = null;
        bool hasArrived = false;

        const double FadeIn = 0.3, MorphAt = 1.25, MorphLen = 0.5, ArriveAt = MorphAt + MorphLen, End = 2.0;

        void Arrive() { if (!hasArrived) { hasArrived = true; arrived(); } }
        void Clean()
        {
            foreach (var img in new[] { _sharp, _blurred }.Concat(_warps.Select(x => x.Image))) img.Source = null;   // drop the snapshot
            foreach (var x in _warps) x.Holder.Visibility = Visibility.Collapsed;
        }

        _finish = () => { Arrive(); Clean(); done?.Invoke(); };
        Start(t =>
        {
            // The backdrop: in quickly, out as the panel appears.
            _backdrop.Opacity = t < FadeIn ? EaseOut(t / FadeIn) : t < MorphAt + 0.2 ? 1 : 1 - Math.Clamp((t - MorphAt - 0.2) / 0.5, 0, 1);

            // The droplet: three ripples, each warping the screen in a ring around the dot.
            var rings = new List<(double R, double Strength)>();
            for (int i = 0; i < _warps.Length; i++)
            {
                double k = (t - (0.1 + 0.17 * i)) / 1.15;
                var (holder, _, scale) = _warps[i];
                if (k <= 0 || k >= 1) { holder.Visibility = Visibility.Collapsed; continue; }
                double r = big + (rippleMax - big) * EaseOut(k), band = 34 * (1 - 0.5 * k), strength = Math.Pow(1 - k, 1.5) / (i + 1);
                rings.Add((r, strength));
                if (snapshot == null) continue;
                holder.Visibility = Visibility.Visible;
                holder.Clip = new CombinedGeometry(GeometryCombineMode.Exclude,
                    new EllipseGeometry(centre, r + band, r + band), new EllipseGeometry(centre, Math.Max(0, r - band), Math.Max(0, r - band)));
                double s = 1 + 0.07 * strength;                          // magnify the ring: it bends like water
                scale.CenterX = centre.X; scale.CenterY = centre.Y; scale.ScaleX = scale.ScaleY = s;
            }

            // The dot drops in with a little bounce, waits, then opens into the panel.
            MorphShape shape;
            double drop = t < 0.55 ? BackOut(t / 0.55) : 1;
            if (t < MorphAt)
            {
                double rr = big * drop;
                shape = bigDot with { Box = new Rect(centre.X - rr, centre.Y - rr, 2 * rr, 2 * rr), Corner = rr, DotRadius = rr };
            }
            else
            {
                to ??= target();
                shape = Lerp(bigDot, to.Value, EaseInOut(Math.Clamp((t - MorphAt) / MorphLen, 0, 1)));
            }
            _layer.Set(shape, rings, t < ArriveAt ? 1 : 1 - Math.Clamp((t - ArriveAt) / 0.2, 0, 1));

            if (t >= ArriveAt) Arrive();
            if (t < End) return true;
            Clean();
            done?.Invoke();
            return false;
        });
    }

    /// <summary>The panel becoming the corner dot or back, ~0.45 s, nothing else on screen.</summary>
    public void PlayMorph(MorphShape from, MorphShape to, Action arrived)
    {
        Finish();
        Cover();
        _backdrop.Visibility = Visibility.Collapsed;
        const double Len = 0.45;
        bool hasArrived = false;
        void Arrive() { if (!hasArrived) { hasArrived = true; arrived(); } }
        _finish = Arrive;
        Start(t =>
        {
            _layer.Set(Lerp(from, to, EaseInOut(Math.Clamp(t / Len, 0, 1))), null, t < Len ? 1 : 1 - Math.Clamp((t - Len) / 0.15, 0, 1));
            if (t >= Len) Arrive();
            return t < Len + 0.15;
        });
    }

    /// <summary>Ends whatever is playing at once (its "arrived" still runs).</summary>
    public void Finish()
    {
        if (_tick == null) return;
        Stop();
        var f = _finish;
        _finish = null;
        f?.Invoke();
    }

    void Start(Func<double, bool> tick)
    {
        _tick = tick;
        _clock.Restart();
        tick(0);
        Show();
        CompositionTarget.Rendering += OnFrame;
    }

    void Stop()
    {
        CompositionTarget.Rendering -= OnFrame;
        _tick = null;
        _layer.Set(null, null, 0);
        Hide();
    }

    void OnFrame(object? sender, EventArgs e)
    {
        if (_tick is { } tick && !tick(_clock.Elapsed.TotalSeconds)) { _finish = null; Stop(); }
    }

    // ------------------------------------------------------------------ easing
    static double EaseOut(double k) => 1 - Math.Pow(1 - k, 3);
    static double EaseInOut(double k) => k < 0.5 ? 4 * k * k * k : 1 - Math.Pow(-2 * k + 2, 3) / 2;
    static double BackOut(double k) { const double c1 = 1.9, c3 = c1 + 1; return 1 + c3 * Math.Pow(k - 1, 3) + c1 * Math.Pow(k - 1, 2); }

    static MorphShape Lerp(MorphShape a, MorphShape b, double k) => new(
        new Rect(L(a.Box.X, b.Box.X, k), L(a.Box.Y, b.Box.Y, k), L(a.Box.Width, b.Box.Width, k), L(a.Box.Height, b.Box.Height, k)),
        L(a.Corner, b.Corner, k), new Point(L(a.Dot.X, b.Dot.X, k), L(a.Dot.Y, b.Dot.Y, k)), L(a.DotRadius, b.DotRadius, k));

    static double L(double a, double b, double k) => a + (b - a) * k;

    /// <summary>Draws the morphing box and dot, and the ripples' bright edges.</summary>
    sealed class MorphLayer : FrameworkElement
    {
        MorphShape? _shape;
        List<(double R, double Strength)>? _rings;
        double _alpha;
        static readonly Pen Edge = Frozen(new Pen(Brushes.White, 3));

        public MorphLayer() { IsHitTestVisible = false; }

        public void Set(MorphShape? shape, List<(double, double)>? rings, double alpha)
        {
            _shape = shape; _rings = rings; _alpha = alpha;
            InvalidateVisual();
        }

        protected override void OnRender(DrawingContext dc)
        {
            if (_rings != null)
            {
                var c = new Point(ActualWidth / 2, ActualHeight / 2);
                foreach (var (r, s) in _rings)
                {
                    // A bright crest and a dark trough: reads as a ripple on any background.
                    dc.DrawEllipse(null, new Pen(new SolidColorBrush(Color.FromArgb((byte)(150 * s), 255, 255, 255)), 3), c, r, r);
                    dc.DrawEllipse(null, new Pen(new SolidColorBrush(Color.FromArgb((byte)(110 * s), 0, 0, 0)), 4), c, r + 6, r + 6);
                }
            }
            if (_shape is not { } m || _alpha <= 0) return;
            dc.PushOpacity(_alpha);
            double corner = Math.Min(m.Corner, Math.Min(m.Box.Width, m.Box.Height) / 2);
            dc.DrawRoundedRectangle(Brushes.Black, Edge, m.Box, corner, corner);
            var glow = new RadialGradientBrush(Color.FromArgb(90, 255, 255, 255), Color.FromArgb(0, 255, 255, 255));
            dc.DrawEllipse(glow, null, m.Dot, m.DotRadius * 1.6, m.DotRadius * 1.6);
            dc.DrawEllipse(Brushes.White, null, m.Dot, m.DotRadius, m.DotRadius);
            dc.Pop();
        }

        static Pen Frozen(Pen p) { p.Freeze(); return p; }
    }
}
