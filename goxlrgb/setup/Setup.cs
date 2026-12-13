// Installs GoXLRGB, and removes it again. With a payload inside it's the installer, and without one the uninstaller.
// It only ever writes to the user's own folders, so it doesn't need an administrator.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Management;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

[assembly: AssemblyTitle("GoXLRGB Setup")]
[assembly: AssemblyProduct("GoXLRGB")]

namespace GoXLRGB
{
    // Something the user should read. Anything else that goes wrong is a bug.
    class Trouble : Exception { public Trouble(string text) : base(text) { } }

    // Where everything goes. Tests put it all inside one folder.
    static class Places
    {
        public static readonly string Test = Environment.GetEnvironmentVariable("GOXLRGB_SETUP_TEST");
        static string Under(Environment.SpecialFolder real, string path) { return Path.Combine(Test != null ? Path.Combine(Test, real.ToString()) : Environment.GetFolderPath(real), path); }

        public static string Program = Under(Environment.SpecialFolder.LocalApplicationData, @"Programs\GoXLRGB");
        public static readonly string Data = Under(Environment.SpecialFolder.LocalApplicationData, "GoXLRGB");
        public static readonly string Startup = Under(Environment.SpecialFolder.Startup, "");
        public static readonly string StartMenu = Under(Environment.SpecialFolder.Programs, "GoXLRGB.lnk");
        public static readonly string DeckPlugin = Under(Environment.SpecialFolder.ApplicationData, @"Elgato\StreamDeck\Plugins\com.goxlrgb.lights.sdPlugin");
        public static readonly string Port = Environment.GetEnvironmentVariable("GOXLRGB_PORT") ?? "14564";
        public static string Utility { get { return Path.Combine(Program, @"custom-utility\goxlr-daemon.exe"); } }
        public static string Files { get { return Path.Combine(Program, "installed-files.txt"); } }

        // The original utility, or null. Its uninstaller is in the same folder.
        public static string Original()
        {
            if (Test != null) { string pretend = Path.Combine(Test, @"original\goxlr-daemon.exe"); return File.Exists(pretend) ? pretend : null; }
            foreach (var view in new[] { RegistryView.Registry64, RegistryView.Registry32 })
                using (var machine = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, view))
                using (var key = machine.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\GoXLR Utility"))
                {
                    var uninstall = key == null ? null : key.GetValue("UninstallString") as string;
                    if (uninstall == null) continue;
                    string daemon = Path.Combine(Path.GetDirectoryName(uninstall.Trim('"')), "goxlr-daemon.exe");
                    if (File.Exists(daemon)) return daemon;
                }
            return null;
        }

        public static bool HasDriver()
        {
            if (Test != null) return !File.Exists(Path.Combine(Test, "no-driver"));
            using (var key = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\goxlr_audio")) return key != null;
        }

        public static bool HasStreamDeck() { return Directory.Exists(Path.GetDirectoryName(DeckPlugin)); }
    }

    // ------------------------------------------------ other programs

    static class Others
    {
        // Running programs with this name, and where each one is.
        static Dictionary<Process, string> Find(string name)
        {
            var found = new Dictionary<Process, string>();
            foreach (var process in Process.GetProcessesByName(name))
            {
                string path = null;
                try { path = process.MainModule.FileName; } catch (Win32Exception) { } catch (InvalidOperationException) { continue; }
                // A test must never touch anything that isn't its own.
                if (Places.Test == null || (path != null && path.StartsWith(Places.Test, StringComparison.OrdinalIgnoreCase))) found[process] = path;
            }
            return found;
        }

        static bool Gone(IEnumerable<Process> all, int seconds)
        {
            var end = DateTime.Now.AddSeconds(seconds);
            while (DateTime.Now < end) { if (all.All(p => p.HasExited)) return true; Thread.Sleep(100); }
            return false;
        }

        delegate bool Each(IntPtr window, IntPtr none);
        [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr none);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder text, int length);
        [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window, int message, IntPtr a, IntPtr b);

        public static void CloseWindow()
        {
            var windows = Find("GoXLRGB").Keys.ToList();
            // Like clicking its X, so it can still ask about unsaved changes.
            EnumWindows((handle, none) =>
            {
                uint owner;
                GetWindowThreadProcessId(handle, out owner);
                var title = new StringBuilder(64);
                GetWindowText(handle, title, 64);
                if (windows.Any(w => w.Id == owner) && title.ToString() == "GoXLRGB") PostMessage(handle, 0x10, IntPtr.Zero, IntPtr.Zero);
                return true;
            }, IntPtr.Zero);
            if (!Gone(windows, 8)) throw new Trouble("GoXLRGB is still open. Save or close what you're doing there, then try again.");
        }

        // Closing it abruptly is safe: the lights go back to the profile by themselves, and every change is already saved.
        public static void StopService()
        {
            using (var search = new ManagementObjectSearcher("SELECT ProcessId, CommandLine, ExecutablePath FROM Win32_Process WHERE Name = 'pythonw.exe' OR Name = 'python.exe'"))
                foreach (ManagementObject found in search.Get())
                {
                    string command = found["CommandLine"] as string ?? "", path = found["ExecutablePath"] as string ?? "";
                    if (!command.TrimEnd().EndsWith("-m goxlrgb service")) continue;
                    if (Places.Test != null && !path.StartsWith(Places.Test, StringComparison.OrdinalIgnoreCase)) continue;
                    try { using (var process = Process.GetProcessById(Convert.ToInt32(found["ProcessId"]))) { process.Kill(); process.WaitForExit(5000); } }
                    catch (ArgumentException) { }  // it just closed
                }
        }

        // Asks the utility to quit, so it can put everything away. Returns whether one was running.
        public static bool StopUtility(bool onlyOurs)
        {
            var running = Find("goxlr-daemon").Where(p => !onlyOurs || Inside(p.Value)).Select(p => p.Key).ToList();
            if (running.Count == 0) return false;
            try
            {
                using (var client = new WebClient())
                {
                    client.Headers["Content-Type"] = "application/json";
                    client.UploadString("http://127.0.0.1:" + Places.Port + "/api/command", "{\"Daemon\":\"StopDaemon\"}");
                }
            }
            catch (WebException) { }  // it may close before it answers
            if (!Gone(running, 15)) throw new Trouble("The GoXLR Utility is still running. Quit it from its tray icon, then try again.");
            foreach (var window in Find("goxlr-utility-ui").Where(p => Inside(p.Value))) window.Key.CloseMainWindow();
            return true;
        }

        public static bool Inside(string path) { return path != null && path.StartsWith(Places.Program + "\\", StringComparison.OrdinalIgnoreCase); }

        public static void Start(string program, string arguments = "")
        {
            Process.Start(new ProcessStartInfo(program, arguments) { WorkingDirectory = Path.GetDirectoryName(program), UseShellExecute = false });
        }

        // ------------------------------------------------ shortcuts

        static object Shortcut(string link, out object shell)
        {
            shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            return shell.GetType().InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { link });
        }

        public static void MakeLink(string link, string target)
        {
            object shell, made = Shortcut(link, out shell);
            Directory.CreateDirectory(Path.GetDirectoryName(link));
            Action<string, object> set = (name, value) => made.GetType().InvokeMember(name, BindingFlags.SetProperty, null, made, new[] { value });
            set("TargetPath", target);
            set("WorkingDirectory", Path.GetDirectoryName(target));
            made.GetType().InvokeMember("Save", BindingFlags.InvokeMethod, null, made, null);
        }

        // Deletes a shortcut, but only if it opens something of ours.
        public static void RemoveLink(string link)
        {
            if (!File.Exists(link)) return;
            object shell, made = Shortcut(link, out shell);
            if (Inside((string)made.GetType().InvokeMember("TargetPath", BindingFlags.GetProperty, null, made, null))) File.Delete(link);
        }
    }

    // ------------------------------------------------ installing and removing

    class Work
    {
        const string Entry = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\GoXLRGB";
        public Action<string> Say = delegate { };
        public string After;  // something the user still has to do

        public static Stream Payload() { return Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"); }
        public static string Version { get { return Assembly.GetExecutingAssembly().GetName().Version.ToString(3); } }

        public void Install(bool startup, bool deck)
        {
            if (!Places.HasDriver()) throw new Trouble("The GoXLR's driver isn't installed. Install it first, then run this again.");
            Say("Closing GoXLRGB and the GoXLR Utility…");
            Others.CloseWindow();
            Others.StopService();
            Others.StopUtility(false);

            Say("Copying files…");
            var before = InstalledFiles();
            var files = new List<string>();
            using (var zip = new ZipArchive(Payload(), ZipArchiveMode.Read))
                foreach (var item in zip.Entries)
                {
                    if (item.Name == "") continue;
                    string path = Safe(item.FullName);
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    MoveAside(path);
                    item.ExtractToFile(path, true);
                    files.Add(item.FullName.Replace('/', '\\'));
                }
            File.WriteAllLines(Places.Files, files);
            foreach (string old in before.Except(files, StringComparer.OrdinalIgnoreCase)) Delete(Safe(old));  // from the last version
            PointPlugin();

            Say("Setting up…");
            Others.MakeLink(Places.StartMenu, Path.Combine(Places.Program, "GoXLRGB.exe"));
            Register();
            if (startup) Python("startup on --replace");

            Say("Starting the GoXLR Utility…");
            if (Places.Test == null) Others.Start(Places.Utility);
            if (deck && Places.Test == null)
            {
                Process.Start(Path.Combine(Places.Program, "GoXLRGB.streamDeckPlugin"));  // Stream Deck asks about it itself
                After = "Stream Deck is asking whether to install its buttons.";
            }
        }

        public void Remove(bool original, bool keepData)
        {
            Say("Closing GoXLRGB…");
            Others.CloseWindow();
            Others.StopService();
            bool was = Others.StopUtility(true);
            Say("Removing files…");
            foreach (string link in new[] { Path.Combine(Places.Startup, "GoXLRGB.lnk"), Path.Combine(Places.Startup, "GoXLR Utility.lnk"), Places.StartMenu }) Others.RemoveLink(link);
            // Only what was installed, so nothing else in the folder can be lost.
            var folders = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string file in InstalledFiles())
            {
                string path = Safe(file);
                Delete(path);
                Delete(path + ".old");
                for (string folder = Path.GetDirectoryName(path); folder.Length > Places.Program.Length; folder = Path.GetDirectoryName(folder)) folders.Add(folder);
            }
            string cache = Path.Combine(Places.Program, @"goxlrgb\__pycache__");
            if (Directory.Exists(cache)) Directory.Delete(cache, true);
            Delete(Places.Files);
            foreach (string folder in folders.OrderByDescending(f => f.Length).Concat(new[] { Places.Program }))
                if (Directory.Exists(folder) && !Directory.EnumerateFileSystemEntries(folder).Any()) Directory.Delete(folder);
            if (!keepData && Directory.Exists(Places.Data)) Directory.Delete(Places.Data, true);
            Unregister();

            string daemon = Places.Original();
            if (original && daemon != null)
            {
                Say("Going back to the original GoXLR Utility…");
                Others.MakeLink(Path.Combine(Places.Startup, "GoXLR Utility.lnk"), daemon);
                if (was && Places.Test == null) Others.Start(daemon);
            }
            if (Directory.Exists(Places.DeckPlugin)) After = "To remove the Stream Deck buttons too, uninstall GoXLRGB in Stream Deck's preferences, under Plugins.";
        }

        // ------------------------------------------------ the details

        static string Safe(string inside)
        {
            string path = Path.GetFullPath(Path.Combine(Places.Program, inside));
            if (!path.StartsWith(Places.Program + "\\", StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("A file is outside the program's folder: " + inside);
            return path;
        }

        static List<string> InstalledFiles() { return File.Exists(Places.Files) ? File.ReadAllLines(Places.Files).Where(l => l.Trim() != "").ToList() : new List<string>(); }

        // A file that's in use can't be replaced, but it can be renamed. The leftover goes next time.
        static void MoveAside(string path)
        {
            Delete(path + ".old");
            if (!File.Exists(path)) return;
            try { File.Delete(path); }
            catch (UnauthorizedAccessException) { File.Move(path, path + ".old"); }
            catch (IOException) { File.Move(path, path + ".old"); }
        }

        static void Delete(string path)
        {
            for (int i = 0; File.Exists(path); i++)
                try { File.Delete(path); }
                catch (Exception error)
                {
                    if (!(error is IOException || error is UnauthorizedAccessException)) throw;
                    if (i == 10) return;  // still in use: it's only a leftover
                    Thread.Sleep(200);
                }
        }

        // Stream Deck copies its plugin elsewhere, so it needs a note saying where GoXLRGB is.
        static void PointPlugin()
        {
            using (var zip = ZipFile.Open(Path.Combine(Places.Program, "GoXLRGB.streamDeckPlugin"), ZipArchiveMode.Update))
            {
                var note = zip.Entries.First(e => e.Name == "goxlrgb-folder.txt");
                string name = note.FullName;
                note.Delete();
                using (var writer = new StreamWriter(zip.CreateEntry(name).Open(), new UTF8Encoding(false))) writer.Write(Places.Program);
            }
        }

        static void Python(string arguments)
        {
            var start = new ProcessStartInfo(Path.Combine(Places.Program, @"python\pythonw.exe"), "-m goxlrgb " + arguments) { WorkingDirectory = Places.Program, UseShellExecute = false };
            start.EnvironmentVariables["GOXLRGB_STARTUP"] = Places.Startup;
            using (var process = Process.Start(start))
            {
                if (!process.WaitForExit(30000)) throw new Trouble("Setting up startup took too long. You can turn it on in GoXLRGB instead.");
                if (process.ExitCode != 0) throw new Trouble("GoXLRGB couldn't be set to start with Windows. You can turn it on in GoXLRGB instead.");
            }
        }

        // What Windows lists under installed apps.
        static void Register()
        {
            string uninstall = Path.Combine(Places.Program, "Uninstall.exe");
            var values = new Dictionary<string, object> { { "DisplayName", "GoXLRGB" }, { "DisplayVersion", Version }, { "Publisher", "GoXLRGB" },
                { "DisplayIcon", Path.Combine(Places.Program, "GoXLRGB.exe") }, { "InstallLocation", Places.Program }, { "UninstallString", "\"" + uninstall + "\"" },
                { "NoModify", 1 }, { "NoRepair", 1 }, { "EstimatedSize", (int)(InstalledFiles().Sum(f => new FileInfo(Safe(f)).Length) / 1024) } };
            if (Places.Test != null) { File.WriteAllLines(Path.Combine(Places.Test, "registry.txt"), values.Select(v => v.Key + "=" + v.Value)); return; }
            using (var key = Registry.CurrentUser.CreateSubKey(Entry)) foreach (var value in values) key.SetValue(value.Key, value.Value);
        }

        static void Unregister()
        {
            if (Places.Test != null) File.Delete(Path.Combine(Places.Test, "registry.txt"));
            else Registry.CurrentUser.DeleteSubKey(Entry, false);
        }
    }

    // ------------------------------------------------ the window

    class Screen
    {
        readonly Window window;
        readonly StackPanel body = new StackPanel { Margin = new Thickness(28, 24, 28, 8) };
        readonly StackPanel buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(28, 12, 28, 24) };
        readonly bool removing;
        bool busy;
        [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr window, int index, int value);
        [DllImport("user32.dll")] static extern bool SetLayeredWindowAttributes(IntPtr window, int color, byte alpha, int flags);
        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);

        Screen(bool removing)
        {
            this.removing = removing;
            window = new Window();  // before the app's, as the first one counts as the main window
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Window.xaml"))
            {
                var look = (Window)XamlReader.Load(stream);  // the app's own colors and controls
                window.Title = removing ? "Remove GoXLRGB" : "GoXLRGB Setup";
                window.Width = 500; window.SizeToContent = SizeToContent.Height; window.ResizeMode = ResizeMode.CanMinimize;
                window.WindowStartupLocation = WindowStartupLocation.CenterScreen; window.UseLayoutRounding = true;
                window.Resources = look.Resources; window.Background = look.Background; window.Foreground = look.Foreground;
                window.FontFamily = look.FontFamily; window.FontSize = 14;
            }
            window.Resources["Accent"] = new SolidColorBrush(Color.FromRgb(0xFF, 0x45, 0));
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("icon.ico")) window.Icon = BitmapFrame.Create(stream, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            var all = new StackPanel();
            all.Children.Add(body); all.Children.Add(buttons);
            window.Content = all;
            window.SourceInitialized += delegate
            {
                int on = 1;
                var handle = new WindowInteropHelper(window).Handle;
                DwmSetWindowAttribute(handle, 20, ref on, 4);
                if (Places.Test == null) return;
                SetWindowLong(handle, -20, 0x80000 | 0x20 | 0x80 | 0x8000000);  // tests run invisibly, like the app's
                SetLayeredWindowAttributes(handle, 0, 0, 2);
            };
            if (Places.Test != null) { window.ShowActivated = false; window.ShowInTaskbar = false; }
            window.Closing += (s, e) => e.Cancel = busy;
            if (removing) AskRemove(); else AskInstall();
        }

        void Clear(string title) { body.Children.Clear(); buttons.Children.Clear(); body.Children.Add(new TextBlock { Text = title, FontSize = 21, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 0, 12) }); }
        void Words(string text, bool quiet = false) { body.Children.Add(new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, LineHeight = 21, Margin = new Thickness(0, 0, 0, 12), Foreground = quiet ? new SolidColorBrush(Color.FromRgb(0x9A, 0x9A, 0xA6)) : window.Foreground }); }

        CheckBox Tick(string text, string more)
        {
            var words = new StackPanel();
            words.Children.Add(new TextBlock { Text = text, Foreground = window.Foreground });
            words.Children.Add(new TextBlock { Text = more, TextWrapping = TextWrapping.Wrap, Width = 400, HorizontalAlignment = HorizontalAlignment.Left, FontSize = 12.5, Foreground = new SolidColorBrush(Color.FromRgb(0x8E, 0x8E, 0x99)) });
            var box = new CheckBox { Content = words, IsChecked = true, Margin = new Thickness(0, 2, 0, 12) };
            System.Windows.Automation.AutomationProperties.SetName(box, text);
            body.Children.Add(box);
            return box;
        }

        void Button(string text, bool main, Action click)
        {
            var button = new Button { Content = text, Margin = new Thickness(10, 0, 0, 0), Padding = new Thickness(18, 8, 18, 8), IsDefault = main, IsCancel = !main };
            if (main)
            {
                button.FontWeight = FontWeights.SemiBold;
                button.SetResourceReference(Control.BackgroundProperty, "Accent"); button.SetResourceReference(Control.BorderBrushProperty, "Accent"); button.SetResourceReference(Control.ForegroundProperty, "OnAccent");
            }
            button.Click += delegate { click(); };
            buttons.Children.Add(button);
        }

        void AskInstall()
        {
            bool update = File.Exists(Places.Files);
            Clear(update ? "Update GoXLRGB" : "Install GoXLRGB");
            if (!Places.HasDriver())
            {
                Words("The GoXLR's driver isn't installed on this PC, and GoXLRGB needs it. It's the same driver the GoXLR Utility and the official GoXLR App use.");
                Words("Install the driver, then run this again.");
                Button("Close", true, window.Close);
                return;
            }
            Words("Live light effects for the full-size GoXLR. This installs the GoXLRGB app and a custom build of the GoXLR Utility, which does everything the original does.");
            var startup = Tick("Start with Windows", "Brings your effect back when you sign in. The custom utility starts instead of the original one, as only one can run.");
            var deck = Places.HasStreamDeck() ? Tick("Stream Deck buttons", "Adds buttons for effects, color and brightness.") : null;
            Words("Your GoXLR's sound will cut out for a few seconds while its utility restarts. Your profiles and settings stay as they are.", true);
            Words("Unofficial: GoXLRGB isn't made or supported by TC Helicon or the GoXLR Utility's developers. It includes AI-written code.", true);
            Button("Cancel", false, window.Close);
            Button(update ? "Update" : "Install", true, delegate
            {
                bool start = startup.IsChecked == true, buttons = deck != null && deck.IsChecked == true;
                Run(update ? "Updating…" : "Installing…", work => work.Install(start, buttons), AskInstall, after =>
                {
                    Clear("All set");
                    Words("GoXLRGB is ready. You'll find it in the Start menu, and in the GoXLR Utility under System.");
                    if (after != null) Words(after);
                    Button("Close", false, window.Close);
                    Button("Open GoXLRGB", true, delegate { Others.Start(Path.Combine(Places.Program, "GoXLRGB.exe")); window.Close(); });
                });
            });
        }

        void AskRemove()
        {
            Clear("Remove GoXLRGB");
            Words("This removes the app, its background service and the custom GoXLR Utility.");
            var original = Places.Original() != null ? Tick("Go back to the original GoXLR Utility", "Starts it now, and with Windows.") : null;
            var keep = Tick("Keep my effects and settings", "They'll be there if you install GoXLRGB again.");
            if (original == null) Words("The original GoXLR Utility isn't installed. Without it, or the official GoXLR App, your GoXLR keeps its last settings but can't be adjusted from this PC.", true);
            Button("Cancel", false, window.Close);
            Button("Remove", true, delegate
            {
                bool back = original != null && original.IsChecked == true, data = keep.IsChecked == true;
                Run("Removing…", work => work.Remove(back, data), AskRemove, after =>
                {
                    Clear("GoXLRGB is gone");
                    Words(after ?? "Thanks for trying it.");
                    Button("Close", true, window.Close);
                });
            });
        }

        void Run(string title, Action<Work> job, Action again, Action<string> done)
        {
            Clear(title);
            var now = new TextBlock { Text = "…", Margin = new Thickness(0, 0, 0, 14) };
            body.Children.Add(now);
            body.Children.Add(new ProgressBar { IsIndeterminate = true, Height = 5, BorderThickness = new Thickness(0), Background = new SolidColorBrush(Color.FromRgb(0x32, 0x32, 0x3B)), Foreground = (Brush)window.Resources["Accent"], Margin = new Thickness(0, 0, 0, 14) });
            busy = true;
            var work = new Work();
            work.Say = text => window.Dispatcher.BeginInvoke(new Action(() => now.Text = text));
            new Thread(() =>
            {
                string trouble = null;
                try { job(work); }
                catch (Trouble error) { trouble = error.Message; }
                catch (Exception error) { trouble = "Something went wrong: " + error.Message; }
                window.Dispatcher.BeginInvoke(new Action(() =>
                {
                    busy = false;
                    if (trouble == null) { done(work.After); return; }
                    Clear("That didn't finish");
                    Words(trouble);
                    Button("Close", false, window.Close);
                    Button("Try again", true, again);
                }));
            }) { IsBackground = true }.Start();
        }

        // ------------------------------------------------ starting

        [STAThread]
        static int Main(string[] arguments)
        {
            string folder = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            bool removing = Work.Payload() == null;
            if (removing)
            {
                int at = Array.IndexOf(arguments, "/from");
                if (at < 0)
                {
                    if (!File.Exists(Path.Combine(folder, "installed-files.txt"))) { MessageBox.Show("This only works from the folder GoXLRGB is installed in.", "GoXLRGB"); return 1; }
                    // A running program can't delete itself, so a copy does the work.
                    string copy = Path.Combine(Places.Test ?? Path.GetTempPath(), "GoXLRGB-uninstall.exe");
                    File.Copy(Assembly.GetExecutingAssembly().Location, copy, true);
                    Process.Start(new ProcessStartInfo(copy, string.Join(" ", arguments) + " /from \"" + folder + "\"") { UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(copy) });
                    return 0;
                }
                Places.Program = Path.GetFullPath(arguments[at + 1]).TrimEnd('\\');
                if (!File.Exists(Places.Files)) return 1;
            }
            if (arguments.Contains("/quiet"))  // for tests and scripts
            {
                try
                {
                    var work = new Work();
                    if (removing) work.Remove(!arguments.Contains("/no-original"), !arguments.Contains("/delete-data"));
                    else work.Install(arguments.Contains("/startup"), arguments.Contains("/deck"));
                    return 0;
                }
                catch (Exception error)
                {
                    if (Places.Test != null) File.WriteAllText(Path.Combine(Places.Test, "error.txt"), error.ToString());
                    return 2;
                }
            }
            new Application { ShutdownMode = ShutdownMode.OnMainWindowClose }.Run(new Screen(removing).window);
            return 0;
        }
    }
}
