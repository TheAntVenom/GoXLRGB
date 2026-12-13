// Talks to the background service over its named pipe, on its own thread.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace GoXLRGB
{
    using Json = Dictionary<string, object>;

    class Link
    {
        public static readonly string Root = FindRoot();
        public const string Starting = "Starting…";
        // Installed, your effects and settings live outside the program's folder. goxlrgb/__init__.py has the same rule.
        static readonly string Data = Environment.GetEnvironmentVariable("GOXLRGB_DATA") ?? (File.Exists(Path.Combine(Root, "installed.txt"))
            ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "GoXLRGB") : Path.Combine(Root, "data"));
        static readonly string PipeName = (Environment.GetEnvironmentVariable("GOXLRGB_PIPE") ?? @"\\.\pipe\GoXLRGB").Replace(@"\\.\pipe\", "");

        public event Action<Json> Status, Look, Creator;
        public event Action<string> Problem;
        public volatile bool Visible = true;
        public volatile bool MayStart = true;  // whether to start the service if it isn't running
        public volatile bool Connected;
        object revision;  // changes whenever the list of effects or their colors might have

        // The Stream Deck plugin lives in Stream Deck's own folder, with a note saying where GoXLRGB is.
        static string FindRoot()
        {
            string here = AppDomain.CurrentDomain.BaseDirectory, note = Path.Combine(here, "goxlrgb-folder.txt");
            return File.Exists(note) ? File.ReadAllText(note).Trim() : here;
        }

        public void Forget() { lock (waiting) waiting.Clear(); }

        readonly JavaScriptSerializer serializer = new JavaScriptSerializer { MaxJsonLength = 1 << 24 };
        class Item { public Json Request; public Action<Json> Then; public string Command { get { return (string)Request["command"]; } } }
        readonly List<Item> waiting = new List<Item>();
        readonly AutoResetEvent wake = new AutoResetEvent(false);
        NamedPipeClientStream pipe;
        volatile bool closing;
        Thread thread;

        public void Start()
        {
            thread = new Thread(Run) { IsBackground = true };
            thread.Start();
        }

        public void Close()
        {
            closing = true;
            wake.Set();
            thread.Join(1500);
        }

        // Whether a change is still on its way, so the window doesn't jump back to an old value.
        public bool Busy { get { lock (waiting) return waiting.Count > 0; } }

        public void Change(params object[] pairs)
        {
            var change = new Json();
            for (int i = 0; i < pairs.Length; i += 2) change[(string)pairs[i]] = pairs[i + 1];
            lock (waiting)
            {
                // While a slider moves, only its latest position matters.
                var last = waiting.LastOrDefault();
                if (last != null && last.Command == "set" && ((Json)last.Request["change"]).Keys.SequenceEqual(change.Keys))
                    waiting.Remove(last);
                waiting.Add(new Item { Request = new Json { { "command", "set" }, { "change", change } } });
            }
            wake.Set();
        }

        public void Send(string command, string name, object value) { Ask(command, null, name, value); }

        // Then gets the answer, on this link's thread. If it's an error, the window is told instead.
        public void Ask(string command, Action<Json> then, params object[] pairs)
        {
            var request = new Json { { "command", command } };
            for (int i = 0; i < pairs.Length; i += 2) request[(string)pairs[i]] = pairs[i + 1];
            lock (waiting)
            {
                if (command == "preview" && waiting.Count > 0 && waiting.Last().Command == "preview") waiting.RemoveAt(waiting.Count - 1);
                waiting.Add(new Item { Request = request, Then = then });
            }
            wake.Set();
        }

        void Run()
        {
            bool started = false, swapping = false;
            var startedAt = DateTime.MinValue;
            while (!closing)
            {
                try
                {
                    Connect();
                    var look = Ask(new Json { { "command", "look" } });
                    if (look.ContainsKey("error") || !look.ContainsKey("code") || Convert.ToInt64(look["code"]) != Code())  // it's out of date, so swap it
                    {
                        Ask(new Json { { "command", "quit" } });
                        swapping = true;
                        throw new IOException();
                    }
                    started = swapping = false;
                    Connected = true;
                    ShowLook(look);
                    if (Creator != null) Raise(Creator, Ask(new Json { { "command", "creator" } }));
                    Talk();
                }
                catch (Exception error)
                {
                    if (closing) break;
                    Connected = false;
                    if (pipe != null) pipe.Dispose();
                    pipe = null;
                    bool missing = error is TimeoutException || error is FileNotFoundException || error is DirectoryNotFoundException;
                    if (!started && missing && (MayStart || swapping))
                    {
                        startedAt = DateTime.Now;
                        started = true;  // once per loss, so a broken service isn't started over and over
                        string failed = StartService();
                        Tell(failed ?? Starting);
                        wake.WaitOne(failed == null ? 700 : 3000);
                    }
                    else if (missing && DateTime.Now - startedAt < TimeSpan.FromSeconds(8)) wake.WaitOne(300);  // still starting
                    else
                    {
                        Tell(missing || error is IOException ? "The background service isn't answering" : "Problem: " + error.Message);
                        if (missing && !MayStart) { started = false; wake.WaitOne(3000); }  // a press wakes it
                        else wake.WaitOne(2000);
                    }
                }
            }
            if (pipe != null) pipe.Dispose();
        }

        void Talk()
        {
            while (!closing)
            {
                Item next = null;
                lock (waiting) if (waiting.Count > 0) next = waiting[0];
                if (next != null)
                {
                    var reply = Ask(next.Request);
                    lock (waiting) waiting.Remove(next);
                    if (reply.ContainsKey("error")) Tell((string)reply["error"]);
                    else
                    {
                        if (next.Command == "set" || next.Command == "save" || next.Command == "delete") ShowLook(Ask(new Json { { "command", "look" } }));
                        if (next.Then != null) next.Then(reply);
                    }
                    continue;
                }
                var status = Ask(new Json { { "command", "status" }, { "frame", Visible } });
                // Another window or a Stream Deck button changed something.
                if (!Equals(status["revision"], revision)) ShowLook(Ask(new Json { { "command", "look" } }));
                Raise(Status, status);
                wake.WaitOne(Visible ? 33 : 1000);
            }
        }

        void ShowLook(Json look)
        {
            revision = look["revision"];
            Raise(Look, look);
        }

        // When the service's code last changed. A running service says which one it started with.
        static long Code()
        {
            var changed = Directory.GetFiles(Path.Combine(Root, "goxlrgb"), "*.py").Max(f => File.GetLastWriteTimeUtc(f));
            return (long)(changed - new DateTime(1970, 1, 1)).TotalSeconds;
        }

        static void Raise(Action<Json> handler, Json value) { if (handler != null) handler(value); }
        void Tell(string text) { if (Problem != null && !closing) Problem(text); }

        // ------------------------------------------------ the pipe

        Json Ask(Json request)
        {
            Write(Encoding.UTF8.GetBytes(serializer.Serialize(request)));
            return (Json)serializer.DeserializeObject(Encoding.UTF8.GetString(Read()));
        }

        void Write(byte[] message) { pipe.Write(message, 0, message.Length); }

        byte[] Read()
        {
            var all = new MemoryStream();
            var part = new byte[1 << 14];
            do
            {
                int count = pipe.Read(part, 0, part.Length);
                if (count == 0) throw new EndOfStreamException("The background service closed");
                all.Write(part, 0, count);
            } while (!pipe.IsMessageComplete);
            return all.ToArray();
        }

        [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        static extern bool WaitNamedPipe(string name, int milliseconds);

        // Both sides prove they know data\key without sending it: the same steps as Python's multiprocessing.connection.
        void Connect()
        {
            byte[] key = File.ReadAllBytes(Path.Combine(Data, "key"));
            // Connect() would keep a processor busy looking for a pipe that isn't there.
            if (!WaitNamedPipe(@"\\.\pipe\" + PipeName, 300)) throw new TimeoutException();
            pipe = new NamedPipeClientStream(".", PipeName, PipeDirection.InOut);
            pipe.Connect(300);
            pipe.ReadMode = PipeTransmissionMode.Message;
            byte[] hello = Encoding.ASCII.GetBytes("#CHALLENGE#"), method = Encoding.ASCII.GetBytes("{sha256}");
            using (var mac = new HMACSHA256(key))
            {
                byte[] theirs = Read().Skip(hello.Length).ToArray();
                Write(method.Concat(mac.ComputeHash(theirs)).ToArray());
                if (Encoding.ASCII.GetString(Read()) != "#WELCOME#") throw new InvalidOperationException("the service refused this window");
                var random = new byte[40];
                using (var source = RandomNumberGenerator.Create()) source.GetBytes(random);
                byte[] ours = method.Concat(random).ToArray();
                Write(hello.Concat(ours).ToArray());
                if (!Read().SequenceEqual(method.Concat(mac.ComputeHash(ours)))) throw new InvalidOperationException("that isn't our service");
                Write(Encoding.ASCII.GetBytes("#WELCOME#"));
            }
        }

        // ------------------------------------------------ other programs

        public static Process Python(string arguments)
        {
            string own = Path.Combine(Root, @"python\pythonw.exe");  // installed, it has its own
            return Process.Start(new ProcessStartInfo(File.Exists(own) ? own : "pythonw.exe", "-m goxlrgb " + arguments)
            {
                WorkingDirectory = Root, UseShellExecute = false, CreateNoWindow = true
            });
        }

        static string StartService()
        {
            try { Python("service"); return null; }
            catch (System.ComponentModel.Win32Exception) { return "Python wasn't found, so the background service can't start"; }
        }
    }
}
