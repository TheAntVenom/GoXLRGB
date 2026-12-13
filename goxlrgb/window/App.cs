// The GoXLRGB window. It only shows and changes settings: effects play in the background service.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;

[assembly: AssemblyTitle("GoXLRGB")]
[assembly: AssemblyVersion("0.1.0.0")]

namespace GoXLRGB
{
    using Json = Dictionary<string, object>;

    partial class App
    {
        readonly Window window;
        readonly Link link = new Link();
        readonly Device device = new Device();
        readonly StackPanel effects;
        readonly WrapPanel swatches;
        readonly TextBlock state, rate, hint, stageTitle, speedText, brightnessText, updatesText, noColor;
        readonly Button play, playSnake, pick, fixIt, ownColors;
        readonly Slider speed, brightness, updates;
        readonly TextBox hex;
        readonly CheckBox startup;
        readonly System.Windows.Shapes.Ellipse dot;
        readonly Dictionary<string, RadioButton> mutes;
        readonly TextBox litHex;
        readonly Slider litStrength;
        string shownLit = "";
        bool LitOwn { get { return shownLit.Length == 6 && shownLit.All(Uri.IsHexDigit); } }  // a color code, not "darken", "brighten" or automatic
        bool filling, playing, gaming;
        string effect = "", shownHex = "", shownTitles = "", problem, fix = "", firmware = "", askedFirmware;
        DateTime problemUntil;
        Json look;

        static readonly string Testing = Environment.GetEnvironmentVariable("GOXLRGB_TEST");
        static readonly string StartupFolder = Environment.GetEnvironmentVariable("GOXLRGB_STARTUP") ?? Environment.GetFolderPath(Environment.SpecialFolder.Startup);
        static readonly string Utility = Path.Combine(Link.Root, @"custom-utility\goxlr-daemon.exe");

        T Find<T>(string name) where T : class { return (T)window.FindName(name); }

        App()
        {
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Window.xaml"))
                window = (Window)XamlReader.Load(stream);
            // For the title bar and taskbar. Windows picks the best of the sizes inside it.
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("icon.ico"))
                window.Icon = BitmapFrame.Create(stream, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            effects = Find<StackPanel>("Effects"); swatches = Find<WrapPanel>("Swatches");
            state = Find<TextBlock>("State"); rate = Find<TextBlock>("Rate"); hint = Find<TextBlock>("Hint"); stageTitle = Find<TextBlock>("StageTitle");
            speedText = Find<TextBlock>("SpeedText"); brightnessText = Find<TextBlock>("BrightnessText"); noColor = Find<TextBlock>("NoColor");
            play = Find<Button>("Play"); playSnake = Find<Button>("PlaySnake"); pick = Find<Button>("Pick"); fixIt = Find<Button>("FixIt"); ownColors = Find<Button>("OwnColors");
            speed = Find<Slider>("Speed"); brightness = Find<Slider>("Brightness"); updates = Find<Slider>("Updates"); updatesText = Find<TextBlock>("UpdatesText"); hex = Find<TextBox>("Hex");
            startup = Find<CheckBox>("Startup"); dot = Find<System.Windows.Shapes.Ellipse>("Dot");
            mutes = new Dictionary<string, RadioButton> { { "join", Find<RadioButton>("MuteJoin") }, { "normal", Find<RadioButton>("MuteNormal") }, { "cover", Find<RadioButton>("MuteCover") } };
            litHex = Find<TextBox>("LitHex"); litStrength = Find<Slider>("LitStrength");
            AutomationProperties.SetName(litHex, "Button color code"); AutomationProperties.SetName(litStrength, "Button color strength");
            litHex.KeyDown += (s, e) => { if (e.Key == Key.Enter) UseLitHex(); };
            litHex.LostKeyboardFocus += delegate { UseLitHex(); };
            Find<Button>("LitPick").Click += delegate { string code; if (AskColor(LitOwn ? shownLit : "", out code)) link.Change("lit_color", "#" + code); };
            Find<Button>("LitAuto").Click += delegate { link.Change("lit_color", "default", "lit_strength", 100); };
            Find<Button>("LitAdjust").Click += delegate { if (shownLit == "") link.Change("lit_color", "darken", "lit_strength", 50); };
            Find<Button>("LitDark").Click += delegate { link.Change("lit_color", "darken"); };
            Find<Button>("LitBright").Click += delegate { link.Change("lit_color", "brighten"); };
            Find<Button>("LitColor").Click += delegate { if (!LitOwn) link.Change("lit_color", "#FFFFFF"); };
            litStrength.ValueChanged += delegate { Find<TextBlock>("LitStrengthText").Text = litStrength.Value.ToString("0") + "%"; if (!filling) link.Change("lit_strength", (int)litStrength.Value); };
            window.Height = Math.Min(window.Height, SystemParameters.WorkArea.Height);  // for small screens
            Find<Border>("Stage").Child = device;
            AutomationProperties.SetName(speed, "Speed"); AutomationProperties.SetName(brightness, "Brightness"); AutomationProperties.SetName(updates, "Updates a second"); AutomationProperties.SetName(hex, "Color code");

            PrepareCreator();
            AutomationProperties.SetAutomationId(device, "Drawing"); AutomationProperties.SetName(device, "Live drawing of the GoXLR");
            play.Click += delegate { if (gaming) link.Send("game", "on", false); else link.Change("playing", !playing); };
            playSnake.Click += delegate { link.Send("game", "on", !gaming); window.Focus(); };
            speed.ValueChanged += delegate { double v = ToSpeed(speed.Value); speedText.Text = v.ToString("0.##") + "×"; if (!filling) link.Change("speed", v); };
            brightness.ValueChanged += delegate { brightnessText.Text = brightness.Value.ToString("0") + "%"; if (!filling) link.Change("brightness", (int)brightness.Value); };
            updates.ValueChanged += delegate { updatesText.Text = updates.Value.ToString("0"); if (!filling) link.Change("updates", (int)updates.Value); };
            foreach (var pair in mutes) { string name = pair.Key; pair.Value.Checked += delegate { if (!filling) link.Change("mutes", name); }; }
            hex.KeyDown += (s, e) => { if (e.Key == Key.Enter) UseHex(); };
            hex.LostKeyboardFocus += delegate { UseHex(); };
            pick.Click += delegate { PickColor(); };
            ownColors.Click += delegate { link.Change("color", "default"); };
            fixIt.Click += delegate { if (fix == "start") StartUtility(); else if (fix == "firmware") AskFirmware(); else Report(); };
            startup.IsChecked = StartsWithWindows();
            // Not Click, which screen readers don't trigger.
            startup.Checked += delegate { if (!filling) SwitchStartup(true); };
            startup.Unchecked += delegate { if (!filling) SwitchStartup(false); };
            window.PreviewKeyDown += GameKey;
            window.StateChanged += delegate { link.Visible = window.WindowState != WindowState.Minimized; };
            window.SourceInitialized += delegate { DarkTitle(window); if (Testing != null) HwndSource.FromHwnd(new WindowInteropHelper(window).Handle).AddHook(TestMouse); };
            window.ContentRendered += delegate { if (Testing == null) ToFront(new WindowInteropHelper(window).Handle); CheckStartup(); };
            window.Closed += delegate { link.Close(); };

            link.Look += value => Later(() => ShowLook(value));
            link.Creator += value => Later(() => ShowCreator(value));
            link.Status += value => Later(() => ShowStatus(value));
            link.Problem += text => Later(() => ShowProblem(text));
            if (Testing != null) { window.ShowActivated = false; window.ShowInTaskbar = false; }
            link.Start();
        }

        void Later(Action action) { window.Dispatcher.BeginInvoke(action); }

        // The slider covers 0.1 to 5, with more room for the slow end.
        static double ToSpeed(double position) { double v = .1 * Math.Pow(50, position); return Math.Round(v, v < 1 ? 2 : 1); }
        static double FromSpeed(double value) { return Math.Log(value / .1) / Math.Log(50); }

        // ------------------------------------------------ showing what the service says

        void ShowLook(Json value)
        {
            look = value;
            var list = (object[])value["effects"];
            string titles = string.Join("|", list.Cast<Json>().Select(e => e["name"] + "=" + e["title"]));
            if (titles != shownTitles)
            {
                shownTitles = titles;
                swatches.Children.Clear();
                effects.Children.Clear();
                foreach (Json item in list)
                {
                    string name = (string)item["name"], title = (string)item["title"];
                    var strip = new UniformGrid { Rows = 1, Height = 6, Margin = new Thickness(0, 9, 0, 0) };
                    var panel = new StackPanel();
                    panel.Children.Add(new TextBlock { Text = title, TextTrimming = TextTrimming.CharacterEllipsis });
                    panel.Children.Add(strip);
                    var button = new Button { Content = panel, Tag = name, Padding = new Thickness(12, 9, 12, 11), Margin = new Thickness(0, 0, 0, 8), HorizontalContentAlignment = HorizontalAlignment.Stretch };
                    AutomationProperties.SetName(button, title);
                    button.Click += delegate { link.Change("effect", name, "playing", true); };
                    effects.Children.Add(button);
                }
                foreach (Json item in (object[])value["swatches"])
                {
                    string name = (string)item["name"];
                    var button = new Button { Tag = item["hex"], ToolTip = name, Width = 30, Height = 30, Margin = new Thickness(3), Padding = new Thickness(0), BorderThickness = new Thickness(2), Background = new SolidColorBrush(Device.Parse(item["hex"])) };
                    AutomationProperties.SetName(button, name);
                    button.Click += delegate { link.Change("color", name); };
                    swatches.Children.Add(button);
                }
            }
            for (int i = 0; i < list.Length; i++)
            {
                var strip = (UniformGrid)((StackPanel)((Button)effects.Children[i]).Content).Children[1];
                strip.Children.Clear();
                foreach (object color in (object[])((Json)list[i])["sample"]) strip.Children.Add(new Border { Background = new SolidColorBrush(Device.Parse(color)) });
            }
        }

        void ShowStatus(Json s)
        {
            if (look == null) return;
            string now = (string)s["state"], name = (string)s["effect"], code = (string)s["hex"];
            playing = (bool)s["playing"];
            var game = s["game"] as Json;
            gaming = game != null;
            object frame, channels, volumes;
            s.TryGetValue("frame", out frame); s.TryGetValue("channels", out channels); s.TryGetValue("volumes", out volumes);
            if (link.Visible) device.Show(frame as Json, channels as Json, volumes as Json);

            if (design == null) Accent(gaming ? Color.FromRgb(0x35, 0xD0, 0x7F) : Device.Parse(s["main"]));
            filling = true;
            foreach (Button button in effects.Children)
            {
                bool on = (string)button.Tag == name && !gaming;
                button.SetResourceReference(Control.BorderBrushProperty, on ? "Accent" : "Plain");
                button.SetResourceReference(Control.BackgroundProperty, on ? "Chosen" : "Panel");
                AutomationProperties.SetItemStatus(button, on ? "selected" : "");
            }
            bool colorable = ((object[])look["effects"]).Cast<Json>().Where(e => (string)e["name"] == name).Any(e => (bool)e["colorable"]);
            Find<StackPanel>("ColorPart").Visibility = colorable ? Visibility.Visible : Visibility.Collapsed;
            bool own = ((object[])look["effects"]).Cast<Json>().Any(e => (string)e["name"] == name && (bool)e["own"]);
            editEffect.Visibility = own ? Visibility.Visible : Visibility.Collapsed;
            noColor.Visibility = colorable || own ? Visibility.Collapsed : Visibility.Visible;
            ownColors.Visibility = code != "" ? Visibility.Visible : Visibility.Collapsed;
            foreach (Button swatch in swatches.Children) swatch.BorderBrush = (string)swatch.Tag == code ? Brushes.White : Brushes.Transparent;
            if (!hex.IsKeyboardFocused) hex.Text = code == "" ? "" : "#" + code;
            if (!link.Busy && Mouse.Captured == null)  // don't fight whoever is dragging a slider
            {
                // Only when it's a different setting, so rounding doesn't nudge the slider.
                double wanted = Convert.ToDouble(s["speed"]);
                if (effect != name || Math.Abs(ToSpeed(speed.Value) - wanted) > .001) speed.Value = FromSpeed(wanted);
                brightness.Value = Convert.ToDouble(s["brightness"]);
                updates.Value = Convert.ToDouble(s["updates"]);
                mutes[(string)s["mutes"]].IsChecked = true;
                litStrength.Value = Convert.ToDouble(s["lit_strength"]);
            }
            shownLit = (string)s["lit_color"];
            Find<StackPanel>("LitPart").Visibility = (string)s["mutes"] == "join" ? Visibility.Visible : Visibility.Collapsed;
            Choose(Find<Button>("LitAuto"), shownLit == ""); Choose(Find<Button>("LitAdjust"), shownLit != "");
            Choose(Find<Button>("LitDark"), shownLit == "darken"); Choose(Find<Button>("LitBright"), shownLit == "brighten"); Choose(Find<Button>("LitColor"), LitOwn);
            Find<UniformGrid>("LitHow").Visibility = shownLit != "" ? Visibility.Visible : Visibility.Collapsed;
            Find<DockPanel>("LitColorPart").Visibility = LitOwn ? Visibility.Visible : Visibility.Collapsed;
            if (LitOwn) Find<Border>("LitShown").Background = new SolidColorBrush(Device.Parse(shownLit));
            if (!litHex.IsKeyboardFocused) litHex.Text = LitOwn ? "#" + shownLit : "";
            effect = name;
            shownHex = code;
            filling = false;

            play.Content = gaming ? "Quit game" : playing ? "Stop" : "Play";
            playSnake.Content = gaming ? "Quit Snake" : "Play Snake yourself";
            stageTitle.Text = gaming ? "Snake   ·   eaten: " + game["score"] : "Live on your GoXLR";
            hint.Text = gaming ? ((bool)game["paused"] ? "Paused. Press an arrow to carry on." : "Arrows steer, Space pauses, + and − change the speed, Esc quits. Mutes are hidden while you play.")
                : playing ? "Stopping brings your profile's lighting back." : "Your profile's lighting is showing.";

            bool waiting = now.StartsWith("waiting: ");
            string text = waiting ? now.Substring(9) : now.StartsWith("paused") ? "Paused while another program uses the lights" : now == "playing" ? design != null ? "Playing on your GoXLR as you edit" : "Playing on your GoXLR" : "Stopped";
            if (problem != null && DateTime.Now < problemUntil) { text = problem; waiting = true; } else problem = null;
            state.Text = text;
            dot.Fill = new SolidColorBrush(waiting ? Color.FromRgb(0xFF, 0xB0, 0x20) : now == "playing" ? Color.FromRgb(0x35, 0xD0, 0x7F) : Color.FromRgb(0x6A, 0x6A, 0x77));
            bool gone = now.Contains("Utility isn't running");
            bool unknown = now.Contains("Untested firmware"), trying = (bool)s["untested"];
            firmware = (string)s["firmware"];
            fix = gone && File.Exists(Utility) ? "start" : unknown ? "firmware" : trying ? "report" : "";
            fixIt.Content = fix == "start" ? "Start it" : fix == "firmware" ? "More…" : "How is it working?";
            fixIt.Visibility = fix != "" ? Visibility.Visible : Visibility.Collapsed;
            if (unknown && askedFirmware != firmware) { askedFirmware = firmware; Later(AskFirmware); }
            double fps = Convert.ToDouble(s["fps"]);
            rate.Text = now.Contains("isn't the custom one") ? "Quit it from its tray icon, then start the custom one." : trying ? "Untested firmware " + firmware : fps > 0 ? fps.ToString("0") + " updates a second" : "";
        }

        // Where people say how it went on other firmware.
        const string ReportPage = "https://github.com/TheAntVenom/GoXLRGB/issues/new?template=firmware.yml";

        void AskFirmware()
        {
            string message = "Your GoXLR has firmware " + firmware + ". So far, GoXLRGB has only been tested on 1.5.1.901.\n\n" +
                "It will probably work, as it uses the same lighting commands as the GoXLR Utility, but nobody has checked. If the lights look wrong, press Stop to go back to your profile's lighting. If that doesn't help, unplug the GoXLR and plug it back in.\n\n" +
                "Either way, please report how it went, so this version can be marked as tested or fixed.";
            if (Ask("Untested firmware", message, false, "Try it", "Not now") == 0) link.Change("firmware", firmware);
        }

        void Report()
        {
            string details = "GoXLRGB " + look["version"] + ", firmware " + firmware + ", Windows build " + Microsoft.Win32.Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuildNumber", "unknown");
            string message = "Does everything light up the way the picture shows? Whether it works or not, a report helps everyone with firmware " + firmware + ".\n\nThis opens GoXLRGB's page on GitHub, where you need an account. It fills in these details, and nothing is sent until you press the button there:\n" + details;
            if (Ask("How is it working?", message, false, "Open the report page", "Close") != 0) return;
            if (Testing != null) { ShowProblem("Report opened"); return; }
            Process.Start(ReportPage + "&details=" + Uri.EscapeDataString(details));
        }

        void ShowProblem(string text)
        {
            problem = text;
            problemUntil = DateTime.Now.AddSeconds(4);
            state.Text = text;
            dot.Fill = new SolidColorBrush(Color.FromRgb(0xFF, 0xB0, 0x20));
            rate.Text = "";
        }

        // The window's highlights follow the effect's color.
        void Accent(Color color)
        {
            int high = Math.Max(color.R, Math.Max(color.G, color.B)), low = Math.Min(color.R, Math.Min(color.G, color.B));
            if (high - low < 110) color = Color.FromRgb(0xD8, 0xDC, 0xE6);  // a mix of colors has no highlight of its own
            var old = window.Resources["Accent"] as SolidColorBrush;
            if (window.Resources.Contains("Chosen") && old != null && old.Color == color) return;
            bool bright = .3 * color.R + .59 * color.G + .11 * color.B > 140;
            window.Resources["Accent"] = new SolidColorBrush(color);
            window.Resources["OnAccent"] = bright ? Brushes.Black : Brushes.White;
            window.Resources["Chosen"] = new SolidColorBrush(Color.FromRgb((byte)(22 + color.R / 12), (byte)(22 + color.G / 12), (byte)(26 + color.B / 12)));
            window.Resources["Panel"] = new SolidColorBrush(Color.FromRgb(0x16, 0x16, 0x1A));
            window.Resources["Plain"] = new SolidColorBrush(Color.FromRgb(0x26, 0x26, 0x2D));
        }

        // ------------------------------------------------ doing what you ask

        void UseLitHex()
        {
            string code = litHex.Text.Trim().TrimStart('#');
            if (code == "" || !LitOwn || code.Equals(shownLit, StringComparison.OrdinalIgnoreCase)) return;
            if (code.Length == 6 && code.All(Uri.IsHexDigit)) link.Change("lit_color", "#" + code);
            else ShowProblem("A color code has 6 letters or numbers, like #FF8800");
        }

        void UseHex()
        {
            string code = hex.Text.Trim().TrimStart('#');
            if (code.Length == 6 && code.All(Uri.IsHexDigit)) { if (!code.Equals(shownHex, StringComparison.OrdinalIgnoreCase)) link.Change("color", "#" + code.ToUpperInvariant()); }
            else if (code != "") ShowProblem("A color code has 6 letters or numbers, like #FF8800");
        }

        void PickColor()
        {
            string code;
            if (AskColor(hex.Text.TrimStart('#'), out code)) link.Change("color", "#" + code);
        }

        static bool AskColor(string code, out string chosen)
        {
            chosen = null;
            using (var dialog = new System.Windows.Forms.ColorDialog { FullOpen = true })
            {
                if (code.Length == 6 && code.All(Uri.IsHexDigit)) { var c = Device.Parse(code); dialog.Color = System.Drawing.Color.FromArgb(c.R, c.G, c.B); }
                if (dialog.ShowDialog() != System.Windows.Forms.DialogResult.OK) return false;
                chosen = string.Format("{0:X2}{1:X2}{2:X2}", dialog.Color.R, dialog.Color.G, dialog.Color.B);
                return true;
            }
        }

        static readonly Dictionary<Key, string> GameKeys = new Dictionary<Key, string> {
            { Key.Up, "up" }, { Key.W, "up" }, { Key.Down, "down" }, { Key.S, "down" }, { Key.Left, "left" }, { Key.A, "left" }, { Key.Right, "right" }, { Key.D, "right" },
            { Key.Space, "pause" }, { Key.OemPlus, "faster" }, { Key.Add, "faster" }, { Key.OemMinus, "slower" }, { Key.Subtract, "slower" }, { Key.Escape, "quit" } };

        void GameKey(object sender, KeyEventArgs e)
        {
            string key;
            if (!gaming || !GameKeys.TryGetValue(e.Key, out key)) return;
            e.Handled = true;  // so arrows and Space don't also move sliders and press buttons
            if (!e.IsRepeat) link.Send("key", "key", key);
        }

        void StartUtility()
        {
            try { Process.Start(new ProcessStartInfo(Utility) { WorkingDirectory = Path.GetDirectoryName(Utility), UseShellExecute = false }); ShowProblem("Starting the GoXLR Utility…"); }
            catch (Exception error) { ShowProblem("It didn't start: " + error.Message); }
        }

        static bool StartsWithWindows() { return File.Exists(Path.Combine(StartupFolder, "GoXLRGB.lnk")); }

        // Runs "rgb startup ..." and carries on with its exit code, or with what went wrong.
        void Startup(string arguments, Action<int, string> then)
        {
            startup.IsEnabled = false;
            ThreadPool.QueueUserWorkItem(delegate
            {
                string failed = null;
                int code = -1;
                try
                {
                    using (var process = Link.Python("startup " + arguments))
                        if (process.WaitForExit(20000)) code = process.ExitCode; else failed = "it took too long";
                }
                catch (Exception error) { failed = error.Message; }
                Later(() =>
                {
                    filling = true;
                    startup.IsChecked = StartsWithWindows();
                    filling = false;
                    startup.IsEnabled = true;
                    then(code, failed);
                });
            });
        }

        const int OriginalInTheWay = 3;

        void SwitchStartup(bool on, bool replace = false)
        {
            Startup(on ? replace ? "on --replace" : "on" : "off", (code, failed) =>
            {
                if (code == OriginalInTheWay) OfferToRemoveOriginal();
                else if (StartsWithWindows() != on || code != 0) ShowProblem("Start with Windows couldn't be changed" + (failed == null ? "" : ": " + failed));
            });
        }

        // The original may put itself back in startup, for example when it's updated.
        void CheckStartup()
        {
            if (StartsWithWindows()) Startup("status", (code, failed) => { if (code == OriginalInTheWay) OfferToRemoveOriginal(); });
        }

        void OfferToRemoveOriginal()
        {
            var message = "The original GoXLR Utility is set to start with Windows. Only one utility can run at a time, and your effects need the custom one.\n\n" +
                "Remove the original from startup, and start the custom one instead? The original stays installed.";
            if (Ask("Start with Windows", message, false, "Remove from startup", "Not now") == 0) SwitchStartup(true, true);
        }

        // Which option was chosen, or -1. The first one stands out, unless it's a list. Without a list, the last one cancels.
        int Ask(string title, string message, bool list, params string[] options)
        {
            var dialog = new Window
            {
                Title = title, Owner = window, Width = 440, SizeToContent = SizeToContent.Height, ResizeMode = ResizeMode.NoResize,
                WindowStartupLocation = WindowStartupLocation.CenterOwner, ShowInTaskbar = false, ShowActivated = Testing == null,
                Background = window.Background, Foreground = window.Foreground, FontFamily = window.FontFamily, FontSize = window.FontSize,
                Resources = window.Resources, UseLayoutRounding = true, Icon = window.Icon
            };
            int chosen = -1;
            var buttons = new StackPanel { Margin = new Thickness(0, list ? 14 : 20, 0, 0) };
            if (!list) { buttons.Orientation = Orientation.Horizontal; buttons.HorizontalAlignment = HorizontalAlignment.Right; }
            for (int i = 0; i < options.Length; i++)
            {
                int index = i;
                var button = new Button { Content = options[i], Margin = list ? new Thickness(0, 0, 0, 7) : new Thickness(10, 0, 0, 0) };
                button.Click += delegate { chosen = index; dialog.Close(); };
                if (list) { button.HorizontalContentAlignment = HorizontalAlignment.Left; buttons.Children.Add(button); continue; }
                buttons.Children.Insert(0, button);
                button.IsCancel = i == options.Length - 1;
                if (i > 0) continue;
                button.IsDefault = true;
                button.FontWeight = FontWeights.SemiBold;
                button.SetResourceReference(Control.BackgroundProperty, "Accent");
                button.SetResourceReference(Control.BorderBrushProperty, "Accent");
                button.SetResourceReference(Control.ForegroundProperty, "OnAccent");
            }
            if (list) buttons.Children.Add(new Button { Content = "Cancel", IsCancel = true, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 8, 0, 0) });
            var all = new StackPanel { Margin = new Thickness(22, 20, 22, 20) };
            all.Children.Add(new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap, LineHeight = 20 });
            all.Children.Add(buttons);
            dialog.Content = all;
            dialog.SourceInitialized += delegate { DarkTitle(dialog); };
            dialog.ShowDialog();
            return chosen;
        }

        // ------------------------------------------------ Windows

        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
        [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window, int how);
        [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);

        [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int w, int h, int flags);

        // Windows may refuse to focus a window that another program opened, like the GoXLR Utility. Being "always on
        // top" for a moment still puts it in front.
        static void ToFront(IntPtr handle)
        {
            foreach (int after in new[] { -1, -2 }) SetWindowPos(handle, (IntPtr)after, 0, 0, 0, 0, 0x13);
            SetForegroundWindow(handle);
        }

        [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr window, int index, int value);
        [DllImport("user32.dll")] static extern bool SetLayeredWindowAttributes(IntPtr window, int color, byte alpha, int flags);

        static void DarkTitle(Window window)
        {
            int on = 1;
            var handle = new WindowInteropHelper(window).Handle;
            DwmSetWindowAttribute(handle, 20, ref on, 4);
            if (Testing == null) return;
            // Tests run invisibly: see-through, clicks pass through, and never in front. It still has to be on
            // screen, as Windows doesn't draw windows that aren't.
            SetWindowLong(handle, -20, 0x80000 | 0x20 | 0x80 | 0x8000000);
            SetLayeredWindowAttributes(handle, 0, 0, 2);
        }

        // WPF ignores a pretend mouse on an invisible window, so tests press and drag on the drawing with these.
        IntPtr TestMouse(IntPtr handle, int message, IntPtr across, IntPtr up, ref bool handled)
        {
            if (message == 0x8001) device.Press(new Point((int)across, (int)up));
            if (message == 0x8002) device.Drag(new Point((int)across, (int)up));
            return IntPtr.Zero;
        }

        [STAThread]
        static void Main()
        {
            bool first;
            using (new Mutex(true, "GoXLRGB window" + (Testing != null ? " test" : ""), out first))
            {
                if (!first)
                {
                    foreach (var other in Process.GetProcessesByName(Process.GetCurrentProcess().ProcessName).Where(p => p.MainWindowHandle != IntPtr.Zero))
                    {
                        if (IsIconic(other.MainWindowHandle)) ShowWindow(other.MainWindowHandle, 9);
                        ToFront(other.MainWindowHandle);
                    }
                    return;
                }
                // Only the main window decides, so nothing left over can keep the program running.
                new Application { ShutdownMode = ShutdownMode.OnMainWindowClose }.Run(new App().window);
            }
        }
    }
}
