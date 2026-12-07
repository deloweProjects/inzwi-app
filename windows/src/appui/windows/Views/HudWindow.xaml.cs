using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using Inzwi.AppUI.Core;
using Inzwi.AppUI.Ipc;

namespace Inzwi.AppUI.Views;

/// <summary>The HUD. Shows the state Python sends; reports what the user does. Decides nothing.
/// Two views: the full panel, and the corner dot (minimised). The big moments between them (launch,
/// minimise, restore) play on the <see cref="StageWindow"/>, a click-through layer over the screen.</summary>
public partial class HudWindow : Window
{
    const double PanelWidth = 1120;
    const double MiniOuter = 120;      // the corner dot's window (the dot is 104, plus a margin for the focus ring)
    const double CornerGap = 24;       // from the corner of the work area

    readonly Bridge _bridge;
    readonly Appearance _appearance;
    readonly StageWindow _stage = new();
    SettingsWindow? _settings;
    string _mode = "full";
    bool _talking;
    bool _userMoved;
    bool _mini;
    bool _locked;
    Point? _miniSpot;                  // where the user dragged the corner dot (null: bottom-right corner)

    public bool IsMinimised => _mini;

    public HudWindow(Bridge bridge, Appearance appearance)
    {
        InitializeComponent();
        _bridge = bridge;
        _appearance = appearance;
        _bridge.Message += OnMessage;
        _appearance.Changed += ApplyAppearance;
        ApplyAppearance();
        LangEn.IsChecked = true;
        Render(new JsonObject());

        SourceInitialized += (_, _) =>
        {
            Native.MakeToolWindow(this);
            Native.RegisterToggleHotkey(this, ToggleView);
            _bridge.Send("ready", new() { ["hwnd"] = Native.Handle(this) });
        };
        // Re-dock after layout settles (SizeToContent changes height as the text changes).
        SizeChanged += (_, _) => Dispatcher.BeginInvoke(Dock, DispatcherPriority.Loaded);
        ContentRendered += (_, _) => Dock();
        MouseLeftButtonDown += Drag;
        CommandBox.TextChanged += (_, _) => CommandHint.Visibility = CommandBox.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
        Closed += (_, _) => _stage.Close();
    }

    // ------------------------------------------------------------------ messages from Python
    void OnMessage(JsonObject msg)
    {
        switch ((string?)msg["type"])
        {
            case "state": Render(msg); break;
            case "mode": _mode = (string?)msg["mode"] ?? "full"; RenderMode(); break;
            case "config":
                if ((string?)msg["disclaimer"] is { Length: > 0 } d) Footer.Text = d;
                break;
            case "settings": Settings().Fill(msg); break;
            case "models_saved": _settings?.ModelsSaved((string?)msg["message"] ?? ""); break;
            case "account": _settings?.FillAccount(msg); break;
            case "show": Show(); break;
            case "minimise": Minimise(); break;
            case "restore": Restore(); break;
            case "quit": Application.Current.Shutdown(); break;
        }
    }

    JsonObject _last = new();

    void Render(JsonObject s)
    {
        _last = s;
        string status = (string?)s["status"] ?? "Ready";
        var phase = Phases.FromStatus(status, _mode);
        Orb.Phase = MiniOrb.Phase = phase;
        StatusTitle.Text = Phases.Title(phase, status);
        StatusDetail.Text = Phases.Detail(phase, status);
        Orb.SetValue(AutomationProperties.NameProperty, $"Inzwi: {StatusTitle.Text}");
        Card.BorderThickness = new Thickness(Phases.BorderThickness(phase));

        bool deep = (string?)s["tier"] == "deep";
        TierText.Text = (string?)s["tier_label"] ?? "CAIMEx Fast";
        TierChip.Background = deep ? Brushes.White : Brushes.Black;
        TierText.Foreground = deep ? Brushes.Black : Brushes.White;

        var lang = (string?)s["language"] ?? "en";
        foreach (var rb in new[] { LangEn, LangSn, LangNd })
            if ((string)rb.Tag == lang && rb.IsChecked != true) rb.IsChecked = true;
        _settings?.SyncLanguage(lang);

        string you = (string?)s["transcript"] ?? "", reply = (string?)s["reply"] ?? "", error = (string?)s["error"] ?? "";
        YouText.Text = you.Length > 0 ? $"You: {you}" : "";
        YouText.Visibility = you.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        ReplyText.Text = reply;
        ReplyText.Visibility = reply.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        ErrorText.Text = error.Length > 0 ? $"Problem: {error}" : "";
        ErrorBox.Visibility = error.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        Conversation.Visibility = you.Length + reply.Length + error.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        ConversationScroll.ScrollToTop();

        bool locked = s["lock"] is JsonObject;
        if (s["lock"] is JsonObject lockInfo)
        {
            LockText.Text = (string?)lockInfo["text"] ?? "";
            LockPanel.Visibility = Visibility.Visible;
        }
        else LockPanel.Visibility = Visibility.Collapsed;
        // A new Safety Lock opens the panel (without taking focus): Confirm and Cancel must be in reach.
        if (locked && !_locked && _mini) Restore();
        _locked = locked;

        TalkText.Text = phase == Phase.Listening ? "Listening… let go to send" : "Hold to talk · Ctrl + Space";
        RenderMode();
    }

    void RenderMode()
    {
        (string text, string name) = _mode switch
        {
            "basic" => ("Offline · basic", "Offline, basic commands"),
            "minimal" => ("Offline · minimal", "Offline, minimal mode with the Windows voice"),
            _ => ("", "Online"),
        };
        ModeText.Text = text;
        ModeChip.Visibility = text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        ModeChip.SetValue(AutomationProperties.NameProperty, name);
        if (_mode != "full" && Orb.Phase == Phase.Ready) Orb.Phase = MiniOrb.Phase = Phase.Offline;
        MiniButton.SetValue(AutomationProperties.NameProperty, $"Inzwi, {StatusTitle.Text}. Open Inzwi");
    }

    void ApplyAppearance()
    {
        Zoom.ScaleX = Zoom.ScaleY = _appearance.Scale;
        Orb.Motion = MiniOrb.Motion = _appearance.Animate;
        if (!_mini) Width = PanelWidth * _appearance.Scale;
        if (!_userMoved || _mini) Dock();
    }

    // ------------------------------------------------------------------ launch, minimise, restore
    /// <summary>At start: the launch sound, then the big dot in the centre opening into the panel. With
    /// motion off the panel just appears. <paramref name="quiet"/>: a restart after a crash, no show.</summary>
    public void Launch(bool quiet)
    {
        if (quiet) { Opacity = 1; return; }
        if (_appearance.Sound) Sounds.PlayLaunch();
        if (!_appearance.Animate) { Opacity = 1; return; }
        Opacity = 0;
        Dispatcher.BeginInvoke(() => _stage.PlayLaunch(PanelShape, FadeIn), DispatcherPriority.Loaded);
    }

    /// <summary>The panel shrinks into the dot and glides to the corner. The dot stays on top, never takes
    /// focus, and still shows what Inzwi is doing.</summary>
    public void Minimise()
    {
        if (_mini) return;
        _stage.Finish();
        if (_appearance.Sound) Sounds.PlayMinimise();
        var from = PanelShape();
        bool animate = _appearance.Animate && IsVisible && Opacity > 0;
        if (animate) Opacity = 0;
        SetView(mini: true);
        if (animate) _stage.PlayMorph(from, MiniShape(), FadeIn);
        _bridge.Send("view", new() { ["view"] = "mini" });
    }

    /// <summary>The corner dot grows back into the panel (the reverse glide). Doesn't take focus.</summary>
    public void Restore()
    {
        if (!_mini) return;
        _stage.Finish();
        if (_appearance.Sound) Sounds.PlayRestore();
        var from = MiniShape();
        bool animate = _appearance.Animate && IsVisible;
        if (animate) Opacity = 0;
        SetView(mini: false);
        if (animate)
            Dispatcher.BeginInvoke(() => { Dock(); _stage.PlayMorph(from, PanelShape(), FadeIn); }, DispatcherPriority.Loaded);
        _bridge.Send("view", new() { ["view"] = "full" });
    }

    void ToggleView() { if (_mini) Restore(); else Minimise(); }

    void SetView(bool mini)
    {
        _mini = mini;
        if (mini && IsKeyboardFocusWithin) Keyboard.ClearFocus();
        Card.Visibility = mini ? Visibility.Collapsed : Visibility.Visible;
        MiniButton.Visibility = mini ? Visibility.Visible : Visibility.Collapsed;
        if (mini)
        {
            SizeToContent = SizeToContent.Manual;
            Width = Height = MiniOuter;
        }
        else
        {
            Width = PanelWidth * _appearance.Scale;
            SizeToContent = SizeToContent.Height;
        }
        Native.SetNoActivate(this, mini);   // the dot never takes focus, even when clicked
        UpdateLayout();
        Dock();
    }

    void FadeIn()
    {
        if (!_appearance.Animate) { BeginAnimation(OpacityProperty, null); Opacity = 1; return; }
        BeginAnimation(OpacityProperty, new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(160)) { FillBehavior = FillBehavior.Stop });
        Opacity = 1;
    }

    /// <summary>The panel as the morph sees it: the card's box on screen, the dot at the orb.</summary>
    MorphShape PanelShape()
    {
        if (Card.Visibility != Visibility.Visible || Card.ActualWidth <= 0) UpdateLayout();
        var box = Card.TransformToAncestor(this).TransformBounds(new Rect(Card.RenderSize));
        var orb = Orb.TransformToAncestor(this).TransformBounds(new Rect(Orb.RenderSize));
        box.Offset(Left, Top);
        orb.Offset(Left, Top);
        var centre = new Point(orb.X + orb.Width / 2, orb.Y + orb.Height / 2);
        return new MorphShape(box, 28 * _appearance.Scale, centre, orb.Width / 2 * 0.46);
    }

    MorphShape MiniShape()
    {
        var spot = MiniSpot();
        double d = MiniButton.Width, m = (MiniOuter - d) / 2;
        var box = new Rect(spot.X + m, spot.Y + m, d, d);
        var centre = new Point(box.X + d / 2, box.Y + d / 2);
        return new MorphShape(box, d / 2, centre, d / 2 * 0.86 * 0.46);
    }

    // ------------------------------------------------------------------ position
    double? _bottom;   // where the user dragged the HUD's bottom edge to (null: docked)

    Point MiniSpot()
    {
        var area = SystemParameters.WorkArea;
        var p = _miniSpot ?? new Point(area.Right - MiniOuter - CornerGap, area.Bottom - MiniOuter - CornerGap);
        return new Point(Math.Clamp(p.X, area.Left, area.Right - MiniOuter), Math.Clamp(p.Y, area.Top, area.Bottom - MiniOuter));
    }

    /// <summary>Full: bottom centre of the screen, or where the user dragged it; the bottom edge stays put
    /// as the text grows (the HUD grows upwards) and the whole HUD always stays on screen.
    /// Minimised: the bottom-right corner, or where the user dragged the dot.</summary>
    void Dock()
    {
        var area = SystemParameters.WorkArea;
        if (_mini)
        {
            var spot = MiniSpot();
            Left = spot.X; Top = spot.Y;
            return;
        }
        MaxHeight = area.Height - 8;
        if (Width > area.Width - 8) Width = area.Width - 8;
        double w = ActualWidth > 0 ? ActualWidth : Width, h = ActualHeight;
        if (!_userMoved) Left = area.Left + Math.Max(0, (area.Width - w) / 2);
        double bottom = _bottom ?? area.Bottom - 4;
        Top = Math.Clamp(bottom - h, area.Top, Math.Max(area.Top, area.Bottom - h));
        Left = Math.Clamp(Left, area.Left, Math.Max(area.Left, area.Right - w));
    }

    void Drag(object sender, MouseButtonEventArgs e)
    {
        if (_mini) return;
        if (e.OriginalSource is DependencyObject d && FindParent<ButtonBase>(d) is null && FindParent<TextBox>(d) is null)
        {
            var before = new Point(Left, Top);
            DragMove();
            if (Math.Abs(Left - before.X) + Math.Abs(Top - before.Y) > 4)   // a real drag, not a click
            {
                _userMoved = true;
                _bottom = Top + ActualHeight;
            }
        }
    }

    Point? _miniPress;   // where a press on the corner dot started (screen pixels)

    /// <summary>The corner dot: a click opens the panel; moving the mouse while pressed drags it.
    /// The drag starts only once the mouse really moves: starting Windows' move loop on the press
    /// itself swallowed quick clicks on this never-activated window.</summary>
    void Mini_MouseDown(object sender, MouseButtonEventArgs e)
    {
        e.Handled = true;
        _miniPress = PointToScreen(e.GetPosition(this));
        MiniButton.CaptureMouse();
    }

    void Mini_MouseMove(object sender, MouseEventArgs e)
    {
        if (_miniPress is not { } start || e.LeftButton != MouseButtonState.Pressed) return;
        if ((PointToScreen(e.GetPosition(this)) - start).Length < 8) return;
        _miniPress = null;
        MiniButton.ReleaseMouseCapture();
        try { DragMove(); } catch (InvalidOperationException) { }
        _miniSpot = new Point(Left, Top);
    }

    void Mini_MouseUp(object sender, MouseButtonEventArgs e)
    {
        if (_miniPress is null) return;
        _miniPress = null;
        MiniButton.ReleaseMouseCapture();
        e.Handled = true;
        Restore();
    }

    void Mini_Click(object sender, RoutedEventArgs e) => Restore();   // keyboard and screen readers (Invoke)

    static T? FindParent<T>(DependencyObject? d) where T : DependencyObject
    {
        while (d != null && d is not T) d = d is Visual or System.Windows.Media.Media3D.Visual3D ? VisualTreeHelper.GetParent(d) : LogicalTreeHelper.GetParent(d);
        return d as T;
    }

    // ------------------------------------------------------------------ the user's actions
    protected override void OnPreviewKeyDown(KeyEventArgs e)
    {
        var mods = Keyboard.Modifiers;
        if (e.Key == Key.Space && mods.HasFlag(ModifierKeys.Control))
        {
            if (!e.IsRepeat) TalkStart();
            e.Handled = true;
        }
        else if (e.Key == Key.OemComma && mods.HasFlag(ModifierKeys.Control))
        {
            OpenSettings();
            e.Handled = true;
        }
        base.OnPreviewKeyDown(e);
    }

    protected override void OnPreviewKeyUp(KeyEventArgs e)
    {
        if (e.Key == Key.Space && _talking) { TalkEnd(); e.Handled = true; }
        base.OnPreviewKeyUp(e);
    }

    void TalkStart()
    {
        if (_talking) return;
        _talking = true;
        _bridge.Send("ptt", new() { ["down"] = true });
    }

    void TalkEnd()
    {
        if (!_talking) return;
        _talking = false;
        _bridge.Send("ptt", new() { ["down"] = false });
    }

    void Talk_Down(object sender, MouseButtonEventArgs e) { TalkButton.CaptureMouse(); TalkStart(); e.Handled = true; }
    void Talk_Up(object sender, MouseButtonEventArgs e) { TalkButton.ReleaseMouseCapture(); TalkEnd(); e.Handled = true; }
    void Talk_Lost(object sender, MouseEventArgs e) => TalkEnd();

    void CommandBox_KeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter) { Submit(); e.Handled = true; }
    }

    void Send_Click(object sender, RoutedEventArgs e) => Submit();

    void Submit()
    {
        var text = CommandBox.Text.Trim();
        if (text.Length == 0) return;
        CommandBox.Clear();
        _bridge.Send("text", new() { ["text"] = text });
    }

    void Language_Click(object sender, RoutedEventArgs e) =>
        _bridge.Send("language", new() { ["value"] = (string)((FrameworkElement)sender).Tag });

    void Confirm_Click(object sender, RoutedEventArgs e) => _bridge.Send("confirm");
    void Cancel_Click(object sender, RoutedEventArgs e) => _bridge.Send("cancel");
    void Settings_Click(object sender, RoutedEventArgs e) => OpenSettings();
    void Minimise_Click(object sender, RoutedEventArgs e) => Minimise();

    // ------------------------------------------------------------------ App Settings
    SettingsWindow Settings()
    {
        if (_settings == null)
        {
            _settings = new SettingsWindow(_bridge, _appearance);
            _settings.Closed += (_, _) => _settings = null;
        }
        return _settings;
    }

    public void OpenSettings()
    {
        var w = Settings();
        w.SyncLanguage((string?)_last["language"] ?? "en");
        w.Show();
        w.Activate();
        _bridge.Send("open_settings");   // Python answers with "settings": microphones and models
        _bridge.Send("account", new() { ["action"] = "open" });   // ...and "account": the AI credit page
    }

    // ------------------------------------------------------------------ design preview (no Python)
    /// <summary>Cycles every state every 3 s; after one round it minimises to the corner (the dot keeps
    /// cycling), then opens again two states later.</summary>
    public void Preview()
    {
        var steps = new (string status, string you, string reply, bool locked)[]
        {
            ("Ready", "", "Inzwi is ready. Hold Control-Space to talk.", false),
            ("Listening", "", "", false),
            ("Thinking", "what's on my screen", "", false),
            ("Working · step 2/6", "open Gmail and read my newest email", "Opening Gmail.", false),
            ("Speaking", "open Gmail and read my newest email", "Your newest email is from Tendai: lunch is moved to one o'clock. Say reply to answer it.", false),
            ("Safety Lock", "send it", "This will send the email to Tendai.", true),
        };
        int i = 0;
        void Next()
        {
            int n = i++;
            var (status, you, reply, locked) = steps[n % steps.Length];
            var s = new JsonObject { ["status"] = status, ["transcript"] = you, ["reply"] = reply, ["language"] = "en",
                                     ["tier"] = status.StartsWith("Work") ? "deep" : "fast",
                                     ["tier_label"] = status.StartsWith("Work") ? "CAIMEx Deep" : "CAIMEx Fast" };
            if (locked) s["lock"] = new JsonObject { ["text"] = "This will send the email to Tendai." };
            Render(s);
            int phaseOfRound = n % (steps.Length + 3);
            if (n > 0 && phaseOfRound == steps.Length) Minimise();          // after the Safety Lock: to the corner
            else if (n > 0 && phaseOfRound == steps.Length + 2) Restore();  // two states later: back
        }
        Next();
        var timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        timer.Tick += (_, _) => Next();
        timer.Start();
    }
}
