using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows.Threading;

namespace Inzwi.AppUI.Ipc;

/// <summary>The line to Python (src/appui/bridge.py): one JSON object per line on stdin (from Python)
/// and stdout (to Python). Messages arrive on the UI thread. Every message has a "type".
///
/// From Python: config, state, mode, settings, models_saved, show, minimise, restore, quit.
/// To Python:   ready, text, ptt, language, confirm, cancel, open_settings, mic, quick,
///              models_save, view, restart, quit.  (Field names: see docs in src/appui/protocol.py.)</summary>
public sealed class Bridge
{
    readonly Dispatcher _ui;
    readonly Stream _out;
    readonly object _writeLock = new();

    public event Action<JsonObject>? Message;
    public event Action? Disconnected;

    /// <summary>False when started on its own (no Python): handy for a design preview.</summary>
    public bool Connected { get; private set; }

    /// <param name="connected">True when Python started us with --bridge (stdin/stdout are the line).</param>
    public Bridge(Dispatcher ui, bool connected)
    {
        _ui = ui;
        _out = Console.OpenStandardOutput();
        Connected = connected;
    }

    public void Start()
    {
        if (!Connected) return;
        var thread = new Thread(ReadLoop) { IsBackground = true, Name = "inzwi-bridge" };
        thread.Start();
    }

    void ReadLoop()
    {
        using var reader = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
        try
        {
            string? line;
            while ((line = reader.ReadLine()) != null)
            {
                if (string.IsNullOrWhiteSpace(line)) continue;
                JsonObject? msg = null;
                try { msg = JsonNode.Parse(line) as JsonObject; } catch (JsonException) { }
                if (msg != null) _ui.BeginInvoke(() => Message?.Invoke(msg));
            }
        }
        catch (IOException) { }
        _ui.BeginInvoke(() => Disconnected?.Invoke());
    }

    /// <summary>Send one message to Python, e.g. Send("text", new() { ["text"] = "open chrome" }).</summary>
    public void Send(string type, JsonObject? fields = null)
    {
        if (!Connected) return;
        var msg = fields ?? new JsonObject();
        msg["type"] = type;
        var bytes = Encoding.UTF8.GetBytes(msg.ToJsonString() + "\n");
        lock (_writeLock)
        {
            try { _out.Write(bytes); _out.Flush(); }
            catch (IOException) { }
        }
    }
}
