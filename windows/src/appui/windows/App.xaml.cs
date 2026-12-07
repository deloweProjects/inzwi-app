using System.Windows;
using Inzwi.AppUI.Core;
using Inzwi.AppUI.Ipc;
using Inzwi.AppUI.Views;

namespace Inzwi.AppUI;

/// <summary>Starts the HUD and the line to Python. Run on its own (no Python) it shows a preview.
/// Arguments: --bridge (Python is on stdin/stdout), --settings (open App Settings too),
/// --quiet-start (a restart after a crash: no launch sound or animation).</summary>
public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        var bridge = new Bridge(Dispatcher, e.Args.Contains("--bridge"));
        var appearance = Appearance.Load();
        var hud = new HudWindow(bridge, appearance);
        bridge.Disconnected += Shutdown;          // Python went away: so do we
        hud.Opacity = 0;                          // the launch reveals it (at once with motion off)
        hud.Show();
        hud.Launch(quiet: e.Args.Contains("--quiet-start"));
        bridge.Start();
        if (!bridge.Connected) hud.Preview();   // started on its own: a design preview
        if (e.Args.Contains("--settings")) hud.OpenSettings();
    }
}
