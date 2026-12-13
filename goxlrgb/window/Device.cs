// The live drawing of the GoXLR. It shows the exact colors the service last sent.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;

namespace GoXLRGB
{
    using Json = Dictionary<string, object>;

    class Device : FrameworkElement
    {
        const double W = 540, H = 350;
        static readonly Typeface Face = new Typeface("Segoe UI"), Bold = new Typeface(new FontFamily("Segoe UI"), FontStyles.Normal, FontWeights.SemiBold, FontStretches.Normal);
        static readonly Brush Body = Solid(0x16161A), Key = Solid(0x0B0B0D), Slot = Solid(0x050506), Knob = Solid(0x24242A), Label = Solid(0x85858F);
        static readonly Pen Edge = new Pen(Solid(0x34343C), 1.5), Line = new Pen(Solid(0x2B2B33), 1), Mark = new Pen(Brushes.White, 2);
        static readonly Brush Cap = new LinearGradientBrush(new GradientStopCollection {
            new GradientStop(Color.FromRgb(0xE4, 0xE4, 0xE8), 0), new GradientStop(Color.FromRgb(0x9C, 0x9C, 0xA4), .5), new GradientStop(Color.FromRgb(0xD0, 0xD0, 0xD6), 1) }, 90);
        static readonly Color Off = Color.FromRgb(0x2A, 0x2A, 0x31);

        static readonly Pen Dashes = new Pen(Brushes.White, 1.3) { DashStyle = new DashStyle(new[] { 4.0, 3.0 }, 0) };

        // Where each light is, for choosing them in the effects creator. Earlier ones are on top.
        static readonly List<KeyValuePair<string, Rect>> Areas = new List<KeyValuePair<string, Rect>>();

        public event Action<string, bool> Painted;
        public event Action PaintStarted;
        HashSet<string> selected = new HashSet<string>();
        bool editing, adding;
        Point last;

        Json frame, channels, volumes;
        DrawingContext dc;

        static Device()
        {
            Edge.Freeze(); Line.Freeze(); Mark.Freeze(); Cap.Freeze(); Dashes.Freeze();
            Action<string, double, double, double, double> add = (name, x, y, w, h) => Areas.Add(new KeyValuePair<string, Rect>(name, new Rect(x, y, w, h)));
            for (int f = 0; f < 4; f++)
            {
                double x = 24 + f * 49;
                add("Scribble" + (f + 1), x, 22, 38, 20);
                add("Fader" + (f + 1) + "Mute", x, 292, 38, 24);
                for (int light = 0; light < 15; light++) add("ABCD"[f].ToString() + light, x - 3, 253 - light * 14, 44, 14);
            }
            for (int i = 0; i < 6; i++) add("EffectSelect" + (i + 1), 234, 22 + i * 27, 36, 18);
            add("Reverb", 290, 34, 56, 56); add("Pitch", 368, 34, 56, 56); add("Echo", 290, 114, 56, 56); add("Gender", 368, 114, 56, 56);
            add("EffectMegaphone", 456, 34, 66, 25); add("EffectRobot", 456, 69, 66, 25); add("EffectHardTune", 456, 104, 66, 25); add("EffectFx", 456, 139, 66, 25);
            for (int i = 0; i < 3; i++) add("SamplerSelect" + "ABC"[i], 234, 212 + i * 40, 36, 26);
            add("SamplerClear", 338, 254, 48, 24);
            add("SamplerTopLeft", 284, 208, 74, 54); add("SamplerTopRight", 366, 208, 74, 54); add("SamplerBottomLeft", 284, 270, 74, 54); add("SamplerBottomRight", 366, 270, 74, 54);
            add("Bleep", 456, 208, 66, 36); add("Cough", 456, 256, 66, 68);
            add("Accent", 328, 12, 58, 16);
        }

        protected override System.Windows.Automation.Peers.AutomationPeer OnCreateAutomationPeer() { return new System.Windows.Automation.Peers.FrameworkElementAutomationPeer(this); }

        // ------------------------------------------------ choosing lights

        public bool Editing { set { editing = value; Cursor = null; InvalidateVisual(); } }
        public HashSet<string> Selected { set { selected = value; InvalidateVisual(); } }

        Point Place(MouseEventArgs e) { var p = e.GetPosition(this); return new Point(p.X * W / ActualWidth, p.Y * W / ActualWidth); }
        static string At(Point p) { return Areas.Where(a => a.Value.Contains(p)).Select(a => a.Key).FirstOrDefault(); }

        void Touch(Point p)
        {
            string light = At(p);
            if (light != null && selected.Contains(light) != adding && Painted != null) Painted(light, adding);
        }

        protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e) { if (editing && Press(Place(e))) CaptureMouse(); }

        public bool Press(Point p)
        {
            last = p;
            string light = At(p);
            if (light == null) return false;
            adding = !selected.Contains(light);  // a drag does the same to every light as to the first
            if (PaintStarted != null) PaintStarted();
            Touch(p);
            return true;
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            if (!editing) return;
            var now = Place(e);
            Cursor = At(now) != null ? Cursors.Hand : null;
            if (IsMouseCaptured) Drag(now);
        }

        public void Drag(Point now)
        {
            var way = now - last;  // quick drags skip pixels, so check along the way
            int steps = (int)(way.Length / 5) + 1;
            for (int i = 1; i <= steps; i++) Touch(last + way * i / steps);
            last = now;
        }

        protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e) { ReleaseMouseCapture(); }

        void Outlines()
        {
            foreach (var area in Areas)
            {
                int light;
                bool fader = area.Key.Length <= 3 && int.TryParse(area.Key.Substring(1), out light);
                if (!fader && selected.Contains(area.Key)) { var r = area.Value; r.Inflate(4, 4); dc.DrawRoundedRectangle(null, Dashes, r, 6, 6); }
            }
            for (int f = 0; f < 4; f++)  // neighboring fader lights share one outline
                for (int from = 0; from < 15; from++)
                {
                    int to = from;
                    while (to < 15 && selected.Contains("ABCD"[f].ToString() + to)) to++;
                    if (to == from) continue;
                    dc.DrawRoundedRectangle(null, Dashes, new Rect(21 + f * 49, 253 - (to - 1) * 14, 44, (to - from) * 14), 5, 5);
                    from = to;
                }
        }

        // ------------------------------------------------ drawing

        public void Show(Json newFrame, Json newChannels, Json newVolumes)
        {
            if (frame == null && newFrame == null && newChannels == null) return;
            frame = newFrame;
            channels = newChannels ?? channels;
            volumes = newVolumes ?? volumes;
            InvalidateVisual();
        }

        protected override Size MeasureOverride(Size room)
        {
            double scale = Math.Min(room.Width / W, double.IsInfinity(room.Height) ? double.MaxValue : room.Height / H);
            return new Size(W * scale, H * scale);
        }

        static Brush Solid(int rgb) { return Solid(Color.FromRgb((byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb)); }
        static Brush Solid(Color color) { var b = new SolidColorBrush(color); b.Freeze(); return b; }

        public static Color Parse(object hex)
        {
            int rgb = int.Parse((string)hex, NumberStyles.HexNumber);
            return Color.FromRgb((byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb);
        }

        Color Light(string group, string name)
        {
            return frame == null ? Off : Parse(((Json)frame[group])[name]);
        }

        static Color Fade(Color c, byte alpha) { return Color.FromArgb(alpha, c.R, c.G, c.B); }

        void Text(string text, double x, double y, double size, Brush brush, Typeface face)
        {
            var t = new FormattedText(text, CultureInfo.CurrentUICulture, FlowDirection.LeftToRight, face, size, brush, VisualTreeHelper.GetDpi(this).PixelsPerDip);
            dc.DrawText(t, new Point(x - t.Width / 2, y - t.Height / 2));
        }

        // A soft glow: the same outline, wider and fainter. Much cheaper than a real blur.
        void Outline(Rect r, double radius, Color color)
        {
            if (frame != null)
                foreach (double wide in new[] { 9.0, 6.0 })
                    dc.DrawRoundedRectangle(null, new Pen(Solid(Fade(color, 38)), wide), r, radius + 1, radius + 1);
            dc.DrawRoundedRectangle(Key, new Pen(Solid(color), 2.2), r, radius, radius);
        }

        void Button(string name, double x, double y, double w, double h, string label, double size)
        {
            Color color = Light("buttons", name);
            Outline(new Rect(x, y, w, h), 4, color);
            if (label != "") Text(label, x + w / 2, y + h / 2, size, frame == null ? Label : Solid(color), Face);
        }

        void Dial(string name, double x, double y)
        {
            Color unlit = Off, lit = Off, knob = Off;
            if (frame != null)
            {
                var parts = (object[])((Json)frame["encoders"])[name];
                unlit = Parse(parts[0]); lit = Parse(parts[1]); knob = Parse(parts[2]);
            }
            for (int i = 0; i < 25; i++)  // the real position isn't shown, so the ring is drawn half lit
            {
                double angle = (-225 + i * 11.25) * Math.PI / 180, c = Math.Cos(angle), s = Math.Sin(angle);
                dc.DrawLine(new Pen(Solid(i <= 12 ? lit : unlit), 3), new Point(x + 22 * c, y + 22 * s), new Point(x + 27 * c, y + 27 * s));
            }
            dc.DrawEllipse(Knob, new Pen(Solid(knob), 2.4), new Point(x, y), 16, 16);
            dc.DrawLine(Mark, new Point(x, y - 14), new Point(x, y - 6));
            Text(name, x, y + 38, 8.5, Label, Face);
        }

        protected override void OnRender(DrawingContext context)
        {
            dc = context;
            double scale = ActualWidth / W;
            dc.PushTransform(new ScaleTransform(scale, scale));
            var shape = new StreamGeometry();
            using (var g = shape.Open())
            {
                g.BeginFigure(new Point(26, 4), true, true);
                g.PolyLineTo(new[] { new Point(514, 4), new Point(536, 26), new Point(536, 324), new Point(514, 346), new Point(26, 346), new Point(4, 324), new Point(4, 26) }, true, false);
            }
            dc.DrawGeometry(Body, Edge, shape);
            dc.DrawLine(Line, new Point(222, 18), new Point(222, 332));
            dc.DrawLine(Line, new Point(222, 196), new Point(450, 196));
            dc.DrawLine(Line, new Point(450, 196), new Point(464, 182));
            dc.DrawLine(Line, new Point(464, 182), new Point(524, 182));

            for (int i = 0; i < 4; i++)
            {
                string fader = "ABCD"[i].ToString(), channel = channels == null ? "" : (string)channels[fader];
                double x = 24 + i * 49;
                dc.DrawRoundedRectangle(Solid(Light("simple", "Scribble" + (i + 1))), null, new Rect(x, 22, 38, 20), 2, 2);
                Text(channel == "Headphones" ? "Phones" : channel, x + 19, 32, 9, frame == null ? Label : Brushes.Black, Bold);
                dc.DrawRoundedRectangle(Slot, null, new Rect(x + 17, 58, 4, 206), 2, 2);
                var strip = frame == null ? null : (object[])((Json)frame["faders"])[fader];
                for (int light = 0; light < 15; light++)
                {
                    var brush = Solid(strip == null ? Off : Parse(strip[light]));
                    dc.DrawRectangle(brush, null, new Rect(x + 2, 258 - light * 14, 9, 4));
                    dc.DrawRectangle(brush, null, new Rect(x + 27, 258 - light * 14, 9, 4));
                }
                object volume;
                double level = volumes != null && volumes.TryGetValue(channel, out volume) ? Convert.ToDouble(volume) / 255 : .5;
                dc.DrawRoundedRectangle(Cap, null, new Rect(x + 7, 230 - level * 172, 24, 34), 4, 4);
                Button("Fader" + (i + 1) + "Mute", x, 292, 38, 24, "MUTE", 8);
            }
            for (int i = 1; i <= 6; i++) Button("EffectSelect" + i, 234, 22 + (i - 1) * 27, 36, 18, i.ToString(), 9);
            Text("GOXLR", 357, 20, 11, Solid(Light("simple", "Accent")), Bold);
            Dial("Reverb", 318, 62); Dial("Pitch", 396, 62); Dial("Echo", 318, 142); Dial("Gender", 396, 142);
            Button("EffectMegaphone", 456, 34, 66, 25, "Megaphone", 9);
            Button("EffectRobot", 456, 69, 66, 25, "Robot", 9);
            Button("EffectHardTune", 456, 104, 66, 25, "Hardtune", 9);
            Button("EffectFx", 456, 139, 66, 25, "FX", 9);
            for (int i = 0; i < 3; i++) Button("SamplerSelect" + "ABC"[i], 234, 212 + i * 40, 36, 26, "ABC"[i].ToString(), 10);
            Button("SamplerTopLeft", 284, 208, 74, 54, "", 9);
            Button("SamplerTopRight", 366, 208, 74, 54, "", 9);
            Button("SamplerBottomLeft", 284, 270, 74, 54, "", 9);
            Button("SamplerBottomRight", 366, 270, 74, 54, "", 9);
            Button("SamplerClear", 338, 254, 48, 24, "Clear", 9);
            Button("Bleep", 456, 208, 66, 36, "!@#$?*", 10);
            Button("Cough", 456, 256, 66, 68, "COUGH", 9);
            if (editing) Outlines();
            dc.Pop();
        }
    }
}
