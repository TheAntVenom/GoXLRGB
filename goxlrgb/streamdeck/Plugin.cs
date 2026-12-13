// The Stream Deck plugin. Like the window, it only talks to the background service, through the same Link.
// Stream Deck starts it, and it closes when Stream Deck does.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net.WebSockets;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

[assembly: AssemblyTitle("GoXLRGB for Stream Deck")]
[assembly: AssemblyVersion("0.1.0.0")]

namespace GoXLRGB
{
    using Json = Dictionary<string, object>;

    class Key
    {
        public string Id, Action, Picture, Title;
        public Json Settings;

        public string Text(string name, string otherwise)
        {
            object value;
            return Settings.TryGetValue(name, out value) && value is string && (string)value != "" ? (string)value : otherwise;
        }
    }

    class Plugin
    {
        const string Prefix = "com.goxlrgb.lights.";
        readonly ClientWebSocket socket = new ClientWebSocket();
        readonly JavaScriptSerializer serializer = new JavaScriptSerializer { MaxJsonLength = 1 << 24 };
        readonly Link link = new Link { Visible = false, MayStart = false };
        readonly Dictionary<string, Key> keys = new Dictionary<string, Key>();  // also the lock for everything here
        readonly object sending = new object();
        Json status;  // null while the service isn't answering
        List<Json> effects = new List<Json>();
        string settingsOpen, settingsAction;  // the button whose settings are being shown
        string pressed;
        DateTime pressedAt;
        double brightness = 100;

        static void Main(string[] arguments)
        {
            var given = new Dictionary<string, string>();
            for (int i = 0; i + 1 < arguments.Length; i += 2) given[arguments[i].TrimStart('-')] = arguments[i + 1];
            if (!given.ContainsKey("port")) { Console.Error.WriteLine("Stream Deck starts this by itself."); return; }
            new Plugin().Run(given["port"], given["registerEvent"], given["pluginUUID"]);
        }

        void Run(string port, string register, string id)
        {
            try
            {
                socket.ConnectAsync(new Uri("ws://127.0.0.1:" + int.Parse(port)), CancellationToken.None).Wait(10000);
                Tell(new Json { { "event", register }, { "uuid", id } });
                link.Look += look => { lock (keys) { effects = ((object[])look["effects"]).Cast<Json>().ToList(); ShowAll(); } SendEffects(); };
                link.Status += now => { lock (keys) { status = now; link.MayStart = false; brightness = Convert.ToDouble(now["brightness"]); ShowAll(); } };
                link.Problem += Problem;
                link.Start();
                while (true)
                {
                    string message = Read();
                    if (message == null) break;
                    try { Handle((Json)serializer.DeserializeObject(message)); }
                    catch (Exception error)  // one odd message shouldn't take every button down
                    {
                        if (error is WebSocketException || error is AggregateException) throw;
                        Tell(new Json { { "event", "logMessage" }, { "payload", new Json { { "message", error.ToString() } } } });
                    }
                }
            }
            catch (AggregateException) { }  // Stream Deck closed
            catch (WebSocketException) { }
            link.Close();
        }

        string Read()
        {
            var all = new MemoryStream();
            var part = new ArraySegment<byte>(new byte[1 << 14]);
            while (true)
            {
                var got = socket.ReceiveAsync(part, CancellationToken.None).Result;
                if (got.MessageType == WebSocketMessageType.Close) return null;
                all.Write(part.Array, 0, got.Count);
                if (got.EndOfMessage) return Encoding.UTF8.GetString(all.ToArray());
            }
        }

        void Tell(Json message)
        {
            var bytes = new ArraySegment<byte>(Encoding.UTF8.GetBytes(serializer.Serialize(message)));
            try { lock (sending) socket.SendAsync(bytes, WebSocketMessageType.Text, true, CancellationToken.None).Wait(); }
            catch (Exception error) { if (!(error is AggregateException || error is WebSocketException || error is InvalidOperationException)) throw; }  // closing
        }

        void Tell(string what, string key) { Tell(new Json { { "event", what }, { "context", key } }); }

        // ------------------------------------------------ what Stream Deck says

        static Json Part(Json from, string name)
        {
            object value;
            return from.TryGetValue(name, out value) ? value as Json ?? new Json() : new Json();
        }

        void Handle(Json message)
        {
            object context;
            message.TryGetValue("context", out context);
            string what = (string)message["event"], id = context as string;
            var payload = Part(message, "payload");
            lock (keys)
            {
                switch (what)
                {
                    case "willAppear":
                        keys[id] = new Key { Id = id, Action = ((string)message["action"]).Replace(Prefix, ""), Settings = Part(payload, "settings") };
                        Show(keys[id]);
                        break;
                    case "willDisappear":
                        keys.Remove(id);
                        break;
                    case "didReceiveSettings":
                        if (keys.ContainsKey(id)) { keys[id].Settings = Part(payload, "settings"); Show(keys[id]); }
                        break;
                    case "keyDown":
                        object several;
                        payload.TryGetValue("isInMultiAction", out several);
                        if (!keys.ContainsKey(id)) keys[id] = new Key { Id = id, Action = ((string)message["action"]).Replace(Prefix, "") };
                        keys[id].Settings = Part(payload, "settings");
                        Press(keys[id], several is bool && (bool)several);
                        break;
                    case "propertyInspectorDidAppear":
                        settingsOpen = id; settingsAction = (string)message["action"];
                        break;
                    case "propertyInspectorDidDisappear":
                        if (settingsOpen == id) settingsOpen = null;
                        break;
                }
            }
            if (what == "sendToPlugin") { lock (keys) { settingsOpen = id; settingsAction = (string)message["action"]; } SendEffects(); }
        }

        // The button's settings list your effects, including your own.
        void SendEffects()
        {
            Json message;
            lock (keys)
            {
                if (settingsOpen == null) return;
                message = new Json { { "event", "sendToPropertyInspector" }, { "context", settingsOpen }, { "action", settingsAction },
                    { "payload", new Json { { "effects", effects.Select(e => new Json { { "name", e["name"] }, { "title", e["title"] } }).ToArray() } } } };
            }
            Tell(message);
        }

        // ------------------------------------------------ pressing buttons

        bool Playing { get { return status != null && (bool)status["playing"]; } }
        Json Effect(string name) { return effects.FirstOrDefault(e => (string)e["name"] == name); }

        void Press(Key key, bool several)
        {
            pressed = key.Id;
            pressedAt = DateTime.Now;
            link.MayStart = true;  // the service can start because of a press, but not just because Stream Deck did
            string now = status == null ? null : (string)status["effect"];
            switch (key.Action)
            {
                case "effect":
                    string effect = key.Text("effect", null);
                    if (effect == null || (effects.Count > 0 && Effect(effect) == null)) { Tell("showAlert", key.Id); return; }
                    if (!several && Playing && now == effect && key.Text("again", "stop") == "stop") Set(key, "playing", false);
                    else Set(key, "effect", effect, "playing", true);
                    break;
                case "power":
                    string way = key.Text("way", "toggle");
                    Set(key, "playing", way == "on" || way == "toggle" && !Playing);
                    break;
                case "next":
                    if (effects.Count == 0) { Tell("showAlert", key.Id); return; }
                    int step = key.Text("way", "next") == "previous" ? effects.Count - 1 : 1;
                    int at = effects.FindIndex(e => (string)e["name"] == now);
                    string next = (string)effects[(Math.Max(at, 0) + step) % effects.Count]["name"];
                    if (status != null) status["effect"] = next;  // so quick presses keep moving on
                    Set(key, "effect", next, "playing", true);
                    break;
                case "color":
                    Set(key, "color", key.Text("color", "#FF0000"));
                    break;
                case "brightness":
                    string how = key.Text("way", "up");
                    double amount;
                    if (!double.TryParse(key.Text("amount", how == "set" ? "50" : "10"), NumberStyles.Float, CultureInfo.InvariantCulture, out amount)) amount = 10;
                    brightness = Math.Max(5, Math.Min(100, how == "set" ? amount : brightness + (how == "down" ? -amount : amount)));
                    Set(key, "brightness", brightness);
                    break;
                case "open":
                    try { Process.Start(new ProcessStartInfo(Path.Combine(Link.Root, "GoXLRGB.exe")) { WorkingDirectory = Link.Root, UseShellExecute = false }); }
                    catch (System.ComponentModel.Win32Exception) { Tell("showAlert", key.Id); }
                    break;
            }
        }

        void Set(Key key, params object[] pairs)
        {
            var change = new Json();
            for (int i = 0; i < pairs.Length; i += 2) change[(string)pairs[i]] = pairs[i + 1];
            link.Ask("set", null, "change", change);
        }

        // A refused change, or no service to ask. The button that was just pressed shows it.
        void Problem(string text)
        {
            string alert = null;
            lock (keys)
            {
                if (text == Link.Starting) return;
                if (!link.Connected)
                {
                    link.Forget();  // an old press shouldn't suddenly work minutes later
                    if (status != null) { status = null; ShowAll(); }
                }
                if (pressed != null && DateTime.Now - pressedAt < TimeSpan.FromSeconds(15)) alert = pressed;
                pressed = null;
                link.MayStart = false;
            }
            if (alert != null) Tell("showAlert", alert);
        }

        // ------------------------------------------------ what the buttons show

        void ShowAll() { foreach (var key in keys.Values) Show(key); }

        void Show(Key key)
        {
            string title = null, picture = null, now = status == null ? "" : (string)status["effect"];
            bool on = status != null && (string)status["state"] == "playing", stuck = Playing && !on;
            switch (key.Action)
            {
                case "effect":
                    var effect = Effect(key.Text("effect", ""));
                    title = effect != null ? (string)effect["title"] : key.Text("title", "");
                    picture = Bars(effect, Playing && effect != null && now == (string)effect["name"], "");
                    break;
                case "next":
                    var current = Effect(now);
                    title = current == null ? "" : (string)current["title"];
                    string arrows = key.Text("way", "next") == "previous" ? "M68 30 L44 52 L68 74 M100 30 L76 52 L100 74" : "M44 30 L68 52 L44 74 M76 30 L100 52 L76 74";
                    picture = Bars(current, false, "<path d='" + arrows + "' fill='none' stroke='#0E0E12' stroke-width='20'/><path d='" + arrows + "' fill='none' stroke='#FFFFFF' stroke-width='9'/>");
                    break;
                case "power":
                    string way = key.Text("way", "toggle"), color = way == "off" ? "#ECECF1" : on ? "#35D07F" : stuck ? "#FFB020" : "#6A6A77";
                    picture = Frame(way == "off" ? "<rect x='46' y='46' width='52' height='52' rx='6' fill='" + color + "'/>"
                        : way == "on" ? "<path d='M54 40 L104 72 L54 104 Z' fill='" + color + "' stroke='" + color + "' stroke-width='6' stroke-linejoin='round'/>"
                        : "<path d='M48 48 A34 34 0 1 0 96 48 M72 32 V70' fill='none' stroke='" + color + "' stroke-width='10' stroke-linecap='round'/>");
                    break;
                case "color":
                    string code = Hex(key.Text("color", "#FF0000"));
                    bool used = status != null && "#" + status["hex"] == code;
                    picture = Frame("<circle cx='72' cy='72' r='38' fill='" + code + "'/>" + (used ? "<circle cx='72' cy='72' r='50' fill='none' stroke='#FFFFFF' stroke-width='6'/>" : ""));
                    break;
                case "brightness":
                    string how = key.Text("way", "up"), rays = "";
                    for (int i = 0; i < 8; i++) rays += "<path d='M72 18 V28' transform='rotate(" + i * 45 + " 72 54)'/>";
                    string sign = how == "set" ? "" : "<path d='M62 54 H82" + (how == "up" ? " M72 44 V64" : "") + "' stroke='#0E0E12' stroke-width='6'/>";
                    title = how == "set" ? Math.Round(Amount(key, 50)) + "%" : status == null ? "" : Math.Round(brightness) + "%";
                    picture = Frame("<g stroke='#ECECF1' stroke-width='7' stroke-linecap='round'>" + rays + "</g><circle cx='72' cy='54' r='19' fill='#ECECF1'/>" + sign);
                    break;
            }
            if (picture != null && picture != key.Picture)
            {
                key.Picture = picture;
                Tell(new Json { { "event", "setImage" }, { "context", key.Id }, { "payload", new Json { { "target", 0 }, { "image", "data:image/svg+xml;charset=utf8," + Uri.EscapeDataString(picture) } } } });
            }
            if (title != null && (title = Wrap(title)) != key.Title)
            {
                key.Title = title;
                Tell(new Json { { "event", "setTitle" }, { "context", key.Id }, { "payload", new Json { { "target", 0 }, { "title", title } } } });
            }
        }

        static double Amount(Key key, double otherwise)
        {
            double amount;
            return double.TryParse(key.Text("amount", ""), NumberStyles.Float, CultureInfo.InvariantCulture, out amount) ? amount : otherwise;
        }

        // Settings come from outside, so only a real color code may go into a picture.
        static string Hex(string code)
        {
            code = code.TrimStart('#').ToUpperInvariant();
            return code.Length == 6 && code.All(Uri.IsHexDigit) ? "#" + code : "#FF0000";
        }

        // Stream Deck doesn't wrap titles by itself.
        static string Wrap(string title)
        {
            if (title.Length <= 9) return title;
            int middle = title.Length / 2, best = -1;
            for (int i = 0; i < title.Length; i++) if (title[i] == ' ' && (best < 0 || Math.Abs(i - middle) < Math.Abs(best - middle))) best = i;
            return best < 0 ? title : title.Substring(0, best) + "\n" + title.Substring(best + 1);
        }

        static string Frame(string inside)
        {
            return "<svg xmlns='http://www.w3.org/2000/svg' width='144' height='144' viewBox='0 0 144 144'><rect width='144' height='144' fill='#0E0E12'/>" + inside + "</svg>";
        }

        // An effect's colors as little faders. The one that's playing is bright, with a line around it.
        static string Bars(Json effect, bool playing, string over)
        {
            int[] heights = { 46, 62, 78, 56, 70, 84, 60, 48 };
            var colors = effect == null ? Enumerable.Repeat("3A3A44", 8).ToArray() : ((object[])effect["sample"]).Cast<string>().ToArray();
            var bars = new StringBuilder("<g opacity='" + (playing ? "1" : ".6") + "'>");
            for (int i = 0; i < 8; i++)
                bars.Append("<rect x='" + (15 + i * 14.6).ToString(CultureInfo.InvariantCulture) + "' y='" + (98 - heights[i]) + "' width='11' height='" + heights[i] + "' rx='3' fill='#" + colors[i % colors.Length] + "'/>");
            bars.Append("</g>" + over);
            if (playing) bars.Append("<rect x='4' y='4' width='136' height='136' rx='16' fill='none' stroke='#FFFFFF' stroke-width='6'/>");
            return Frame(bars.ToString());
        }
    }
}
