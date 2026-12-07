using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Inzwi.AppUI.Core;
using Inzwi.AppUI.Ipc;

namespace Inzwi.AppUI.Views;

/// <summary>App Settings. Draws what Python sends ("settings") and sends back what the helper changes.</summary>
public partial class SettingsWindow : Window
{
    const string SystemDefaultMic = "System default";

    readonly Bridge _bridge;
    readonly Appearance _appearance;
    readonly Dictionary<string, (ComboBox Provider, TextBox Model, JsonObject Task)> _rows = new();
    bool _filling;

    public SettingsWindow(Bridge bridge, Appearance appearance)
    {
        InitializeComponent();
        _bridge = bridge;
        _appearance = appearance;
        _filling = true;
        foreach (var (value, label) in Appearance.Scales)
            ScaleCombo.Items.Add(new ComboBoxItem { Content = label, Tag = value });
        ScaleCombo.SelectedIndex = Array.FindIndex(Appearance.Scales, s => Math.Abs(s.Value - appearance.Scale) < 0.01) is var i and >= 0 ? i : 0;
        MotionCheck.IsChecked = appearance.Motion;
        SoundCheck.IsChecked = appearance.Sound;
        _filling = false;
        Pages.SelectedIndex = 0;
    }

    // ------------------------------------------------------------------ pages
    void Pages_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        var tag = (Pages.SelectedItem as ListBoxItem)?.Tag as string ?? "General";
        foreach (var (page, name) in new (FrameworkElement, string)[]
                 { (GeneralPage, "General"), (CreditPage, "Credit"), (ModelsPage, "Models"), (AppearancePage, "Appearance"), (QuickPage, "Quick"), (SystemPage, "System") })
            page.Visibility = name == tag ? Visibility.Visible : Visibility.Collapsed;
        PageScroll.ScrollToTop();
    }

    public void ShowPage(string tag)
    {
        foreach (ListBoxItem item in Pages.Items)
            if ((string)item.Tag == tag) Pages.SelectedItem = item;
    }

    // ------------------------------------------------------------------ data from Python
    public void Fill(JsonObject msg)
    {
        _filling = true;
        try
        {
            if (msg["mics"] is JsonArray mics)
            {
                MicCombo.Items.Clear();
                MicCombo.Items.Add(SystemDefaultMic);
                foreach (var m in mics) MicCombo.Items.Add((string?)m ?? "");
                var chosen = (string?)msg["mic"];
                MicCombo.SelectedItem = chosen != null && MicCombo.Items.Contains(chosen) ? chosen : SystemDefaultMic;
                MicStatus.Text = $"{mics.Count} microphones found.";
            }
            if (msg["models"] is JsonObject models) FillModels(models);
        }
        finally { _filling = false; }
    }

    public void SyncLanguage(string lang)
    {
        _filling = true;
        foreach (ComboBoxItem item in LanguageCombo.Items)
            if ((string)item.Tag == lang) LanguageCombo.SelectedItem = item;
        _filling = false;
    }

    void FillModels(JsonObject m)
    {
        Select(ModeCombo, (string?)m["mode"] ?? "auto");
        TaskGrid.RowDefinitions.Clear();
        TaskGrid.Children.Clear();
        _rows.Clear();
        int row = 0;
        foreach (var node in m["tasks"] as JsonArray ?? new JsonArray())
        {
            if (node is not JsonObject task) continue;
            string key = (string?)task["key"] ?? "", label = (string?)task["label"] ?? key;
            TaskGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            var name = new TextBlock { Text = label, TextWrapping = TextWrapping.Wrap, FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 16, 12) };
            var provider = new ComboBox { Style = (Style)FindResource("BigCombo"), Margin = new Thickness(0, 0, 12, 12) };
            System.Windows.Automation.AutomationProperties.SetName(provider, $"{label} provider");
            var labels = task["provider_labels"] as JsonObject;
            foreach (var p in task["providers"] as JsonArray ?? new JsonArray())
            {
                var value = (string?)p ?? "";
                provider.Items.Add(new ComboBoxItem { Content = (string?)labels?[value] ?? value, Tag = value });
            }
            Select(provider, (string?)task["provider"] ?? "caimex");
            var model = new TextBox { Style = (Style)FindResource("BigTextBox"), Text = (string?)task["model"] ?? "", Margin = new Thickness(0, 0, 0, 12) };
            System.Windows.Automation.AutomationProperties.SetName(model, $"{label} model");
            provider.SelectionChanged += (_, _) => ProviderChosen(key);

            Grid.SetRow(name, row); Grid.SetRow(provider, row); Grid.SetRow(model, row);
            Grid.SetColumn(provider, 1); Grid.SetColumn(model, 2);
            TaskGrid.Children.Add(name); TaskGrid.Children.Add(provider); TaskGrid.Children.Add(model);
            _rows[key] = (provider, model, task);
            row++;
        }
        FillChoices(VoiceCombo, m["voice"] as JsonObject);
        FillChoices(ChatCombo, m["chat"] as JsonObject);
        ChatModel.Text = (string?)m["chat"]?["model"] ?? "";
        var problems = string.Join(" ", (m["problems"] as JsonArray ?? new JsonArray()).Select(p => (string?)p));
        ModelsSummary.Text = $"{(string?)m["summary"]} {problems}".Trim();
    }

    static void FillChoices(ComboBox combo, JsonObject? data)
    {
        combo.Items.Clear();
        foreach (var c in data?["choices"] as JsonArray ?? new JsonArray())
            combo.Items.Add(new ComboBoxItem { Content = (string?)c?[1] ?? "", Tag = (string?)c?[0] ?? "" });
        Select(combo, (string?)data?["value"] ?? "");
    }

    static void Select(ComboBox combo, string tag)
    {
        foreach (ComboBoxItem item in combo.Items)
            if ((string)item.Tag == tag) { combo.SelectedItem = item; return; }
        if (combo.Items.Count > 0) combo.SelectedIndex = 0;
    }

    static string TagOf(ComboBox combo) => (combo.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? "";

    void ProviderChosen(string key)
    {
        if (_filling) return;
        var (provider, model, task) = _rows[key];
        var chosen = TagOf(provider);
        // CAIMEx: its automatic model. Another provider: blank = that provider's default model.
        model.Text = chosen == "caimex" ? (string?)task["auto_model"] ?? "" : chosen == (string?)task["provider"] ? (string?)task["model"] ?? "" : "";
        if (chosen != "caimex") Select(ModeCombo, "custom");
    }

    // ------------------------------------------------------------------ AI credit
    public void FillAccount(JsonObject m)
    {
        bool available = (bool?)m["available"] ?? false, has = (bool?)m["has_account"] ?? false, busy = (bool?)m["busy"] ?? false;
        string phone = (string?)m["phone"] ?? "", source = (string?)m["source"] ?? "";
        CreditBalance.Text = has ? $"{(string?)m["balance"]} (account {LocalNumber(phone)}, {(string?)m["wallet"]})"
            : source == "own" ? "Using your own AI key." : available ? "No AI credit set up yet." : "Inzwi accounts aren't available in this version.";
        CreditMessage.Text = (string?)m["message"] ?? "";
        AccountNew.Visibility = available && !has ? Visibility.Visible : Visibility.Collapsed;
        TopUpPanel.Visibility = has ? Visibility.Visible : Visibility.Collapsed;
        TopUpTitle.Text = $"Top up with {(string?)m["wallet"]}";
        AmountButtons.Children.Clear();
        foreach (var a in m["amounts"] as JsonArray ?? new JsonArray())
        {
            var usd = (double?)a ?? 0;
            var b = new Button { Style = (Style)FindResource("PillButton"), Content = $"${usd:0.##}", MinWidth = 160,
                                 Margin = new Thickness(0, 0, 14, 14), IsEnabled = !busy, Tag = usd };
            System.Windows.Automation.AutomationProperties.SetName(b, $"Top up {usd:0.##} dollars");
            b.Click += (_, _) => Account("topup", usd.ToString(System.Globalization.CultureInfo.InvariantCulture), $"Sending the request for ${usd:0.##}…");
            AmountButtons.Children.Add(b);
        }
        CreateAccount.IsEnabled = SaveKey.IsEnabled = !busy;
    }

    static string LocalNumber(string msisdn) => msisdn.StartsWith("263") ? "0" + msisdn[3..] : msisdn;

    void Account(string action, string value, string status)
    {
        CreditMessage.Text = status;
        _bridge.Send("account", new() { ["action"] = action, ["value"] = value });
    }

    void CreateAccount_Click(object sender, RoutedEventArgs e) => Account("create", PhoneBox.Text.Trim(), "Making the account…");

    void SaveKey_Click(object sender, RoutedEventArgs e)
    {
        var key = KeyBox.Password.Trim();
        KeyBox.Clear();
        Account("key", key, "Checking the key…");
    }

    void RunSetup_Click(object sender, RoutedEventArgs e) => Account("setup", "", "Inzwi is asking the setup questions out loud.");

    // ------------------------------------------------------------------ the helper's changes
    void Mic_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_filling || MicCombo.SelectedItem is not string name) return;
        _bridge.Send("mic", new() { ["name"] = name == SystemDefaultMic ? null : name });
        MicStatus.Text = $"Microphone: {name}";
    }

    void MicRefresh_Click(object sender, RoutedEventArgs e) => _bridge.Send("open_settings");

    void Language_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_filling) _bridge.Send("language", new() { ["value"] = TagOf(LanguageCombo) });
    }

    void SaveModels_Click(object sender, RoutedEventArgs e)
    {
        var tasks = new JsonObject();
        foreach (var (key, (provider, model, _)) in _rows)
            tasks[key] = new JsonObject { ["provider"] = TagOf(provider), ["model"] = model.Text.Trim() };
        var change = new JsonObject
        {
            ["mode"] = TagOf(ModeCombo),
            ["tasks"] = tasks,
            ["voice"] = TagOf(VoiceCombo),
            ["chat"] = new JsonObject { ["engine"] = TagOf(ChatCombo), ["model"] = ChatModel.Text.Trim() },
        };
        Status.Text = "Saving…";
        _bridge.Send("models_save", new() { ["change"] = change });
    }

    public void ModelsSaved(string message)
    {
        Status.Text = message.StartsWith("Saved") ? "Models saved." : "Some changes were not made.";
        ModelsSummary.Text = message;
    }

    void Scale_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_filling && ScaleCombo.SelectedItem is ComboBoxItem { Tag: double scale }) _appearance.Update(scale: scale);
    }

    void Motion_Click(object sender, RoutedEventArgs e) => _appearance.Update(motion: MotionCheck.IsChecked == true);

    void Sound_Click(object sender, RoutedEventArgs e) => _appearance.Update(sound: SoundCheck.IsChecked == true);

    void Quick_Click(object sender, RoutedEventArgs e) =>
        _bridge.Send("quick", new() { ["key"] = (string)((FrameworkElement)sender).Tag });

    void Restart_Click(object sender, RoutedEventArgs e) => _bridge.Send("restart");
    void Quit_Click(object sender, RoutedEventArgs e) => _bridge.Send("quit");
    void Close_Click(object sender, RoutedEventArgs e) => Close();
}
