// The effects creator. The service plays what's being edited, and this only describes it.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;

namespace GoXLRGB
{
    using Json = Dictionary<string, object>;

    class Layer
    {
        public int Key;  // stays the same when the layer moves, so the service knows which one it is
        public string Look = "solid", Mix = "cover";
        public HashSet<string> Lights = new HashSet<string>();
        public List<string> Colors = new List<string> { "FFFFFF" };
        public double Speed = 1;
        public int Size = 50, Strength = 100, Direction, Randomness;
        public bool Hidden, Reverse;

        public Layer() { }

        public Layer(Json j)
        {
            Look = (string)j["look"]; Mix = (string)j["mix"]; Hidden = (bool)j["hidden"];
            Lights = new HashSet<string>(((object[])j["lights"]).Cast<string>());
            Colors = ((object[])j["colors"]).Cast<string>().ToList();
            Speed = Convert.ToDouble(j["speed"]);
            Size = Convert.ToInt32(j["size"]); Strength = Convert.ToInt32(j["strength"]); Direction = Convert.ToInt32(j["direction"]);
            Randomness = Convert.ToInt32(j["randomness"]); Reverse = (bool)j["reverse"];
        }

        public Layer Copy()
        {
            var copy = (Layer)MemberwiseClone();
            copy.Lights = new HashSet<string>(Lights);
            copy.Colors = Colors.ToList();
            return copy;
        }

        public Json ToJson()
        {
            return new Json { { "look", Look }, { "lights", Lights.OrderBy(l => l, StringComparer.Ordinal).ToArray() }, { "colors", Colors.ToArray() }, { "speed", Speed },
                { "size", Size }, { "strength", Strength }, { "direction", Direction }, { "randomness", Randomness }, { "reverse", Reverse }, { "mix", Mix }, { "hidden", Hidden } };
        }
    }

    class Design
    {
        public string Name = "";
        public List<Layer> Layers = new List<Layer>();
        public int Chosen;

        public Design() { }
        public Design(Json j)
        {
            Name = (string)j["name"];
            Layers = ((object[])j["layers"]).Select(l => new Layer((Json)l)).ToList();
        }

        public Design Copy() { return new Design { Name = Name, Chosen = Chosen, Layers = Layers.Select(l => l.Copy()).ToList() }; }
        public Json ToJson() { return new Json { { "name", Name }, { "layers", Layers.Select(l => l.ToJson()).ToArray() } }; }
    }

    partial class App
    {
        Json creator;  // the groups, looks and other choices the service offers
        Design design;  // what's being edited, or null when the creator is closed
        string editing, saved;  // its id if it's been saved before, and how it looked then
        int nextKey, chosenColor;
        bool paused, fillingCreator;
        readonly Stack<Design> undo = new Stack<Design>(), redo = new Stack<Design>();
        string lastEdit, surpriseName;
        DateTime lastEditAt;
        Layer dragged;
        static string copied;  // tests use this instead of the clipboard

        Grid main, creatorPage;
        StackPanel layerList, creatorFoot;
        WrapPanel groupChips, mixChips, directionChips, creatorSwatches;
        Button lookButton;
        Popup lookPicker;
        StackPanel lookGroups, lookDots;
        TextBlock lookName, lookAbout;
        readonly Dictionary<string, Button> lookTiles = new Dictionary<string, Button>();
        string previewColors;  // the colors the look previews were last asked for
        bool closedByButton;  // pressing the button closed it, so that click mustn't open it again
        DateTime pickerClosed;
        const int PreviewLights = 12;
        TextBox nameBox, colorHex;
        Button save, saveNew, pause, undoButton, redoButton, addLayer, duplicateLayer, removeLayer, addColor, removeColor, pickColor, deleteEffect, copyText, newEffect, editEffect;
        Slider layerSpeed, layerSize, layerStrength, layerRandom;
        Button reverseChip;
        TextBlock lightsTitle, creatorHint, colorsHint, layerSpeedText, layerSizeText, layerStrengthText, layerSizeName;
        Canvas ramp;

        Layer Now { get { return design != null && design.Chosen < design.Layers.Count ? design.Layers[design.Chosen] : null; } }
        static IEnumerable<Json> Items(Json from, string name) { return ((object[])from[name]).Cast<Json>(); }
        static string[] Names(Json from, string name) { return ((object[])from[name]).Cast<string>().ToArray(); }
        static Brush Paint(string hex) { return new SolidColorBrush(Device.Parse(hex)); }
        static string Hex(Color c) { return string.Format("{0:X2}{1:X2}{2:X2}", c.R, c.G, c.B); }
        static string Text(Json json) { return new JavaScriptSerializer().Serialize(json); }

        // ------------------------------------------------ setting up

        void PrepareCreator()
        {
            main = Find<Grid>("Main"); creatorPage = Find<Grid>("Creator"); layerList = Find<StackPanel>("Layers"); creatorFoot = Find<StackPanel>("CreatorFoot");
            groupChips = Find<WrapPanel>("Groups"); mixChips = Find<WrapPanel>("Mixes"); directionChips = Find<WrapPanel>("Directions"); creatorSwatches = Find<WrapPanel>("ColorSwatches");
            nameBox = Find<TextBox>("EffectName"); colorHex = Find<TextBox>("ColorHex"); ramp = Find<Canvas>("Ramp");
            save = Find<Button>("Save"); saveNew = Find<Button>("SaveNew"); pause = Find<Button>("Pause"); undoButton = Find<Button>("Undo"); redoButton = Find<Button>("Redo");
            addLayer = Find<Button>("AddLayer"); duplicateLayer = Find<Button>("DuplicateLayer"); removeLayer = Find<Button>("RemoveLayer");
            addColor = Find<Button>("AddColor"); removeColor = Find<Button>("RemoveColor"); pickColor = Find<Button>("PickLayerColor");
            deleteEffect = Find<Button>("DeleteEffect"); copyText = Find<Button>("CopyText"); newEffect = Find<Button>("NewEffect"); editEffect = Find<Button>("EditEffect");
            layerSpeed = Find<Slider>("LayerSpeed"); layerSize = Find<Slider>("LayerSize"); layerStrength = Find<Slider>("LayerStrength"); layerRandom = Find<Slider>("LayerRandom");
            lightsTitle = Find<TextBlock>("LightsTitle"); creatorHint = Find<TextBlock>("CreatorHint"); colorsHint = Find<TextBlock>("ColorsHint");
            layerSpeedText = Find<TextBlock>("LayerSpeedText"); layerSizeText = Find<TextBlock>("LayerSizeText"); layerStrengthText = Find<TextBlock>("LayerStrengthText"); layerSizeName = Find<TextBlock>("LayerSizeName");
            AutomationProperties.SetName(nameBox, "Effect name"); AutomationProperties.SetName(colorHex, "Layer color code");
            AutomationProperties.SetName(layerSpeed, "Layer speed"); AutomationProperties.SetName(layerSize, "Layer size"); AutomationProperties.SetName(layerStrength, "Layer strength");

            lookButton = Find<Button>("LookButton"); lookPicker = Find<Popup>("LookPicker"); lookGroups = Find<StackPanel>("LookGroups");
            lookDots = Find<StackPanel>("LookDots"); lookName = Find<TextBlock>("LookName"); lookAbout = Find<TextBlock>("LookAbout");
            Dots(lookDots, 5, 2);
            // Clicking the button while it's open closes it first, which mustn't open it again.
            lookButton.Click += delegate { if (Now != null && !(closedByButton && DateTime.Now - pickerClosed < TimeSpan.FromSeconds(1))) OpenPicker(); closedByButton = false; };
            lookPicker.Closed += delegate { pickerClosed = DateTime.Now; closedByButton = lookButton.IsMouseOver && Mouse.LeftButton == MouseButtonState.Pressed; };
            lookPicker.PreviewKeyDown += (s, e) => { if (e.Key == Key.Escape) { lookPicker.IsOpen = false; lookButton.Focus(); e.Handled = true; } };

            newEffect.Click += delegate { StartNew(); };
            editEffect.Click += delegate { string id = effect; link.Ask("design", reply => Later(() => OpenCreator(new Design((Json)reply["design"]), id)), "effect", id); };
            Find<Button>("Back").Click += delegate { LeaveCreator(CloseCreator); };
            save.Click += delegate { Save(null); };
            saveNew.Click += delegate { SaveAsNew(); };
            pause.Click += delegate { paused = !paused; ShowDesign(); SendPreview(); };
            undoButton.Click += delegate { Step(undo, redo); };
            redoButton.Click += delegate { Step(redo, undo); };
            copyText.Click += delegate { link.Ask("copy", reply => Later(() => CopyText((string)reply["text"])), "design", design.ToJson()); };
            deleteEffect.Click += delegate { Delete(); };

            nameBox.TextChanged += delegate { if (!fillingCreator) Edit("name", () => design.Name = nameBox.Text); };
            addLayer.Click += delegate { AddLayer(new Layer { Colors = new List<string> { "FF4500" } }); };
            Find<Button>("Surprise").Click += delegate { link.Ask("surprise", reply => Later(() => Surprise(new Design((Json)reply["design"])))); };
            duplicateLayer.Click += delegate { if (Now != null) AddLayer(Now.Copy()); };
            removeLayer.Click += delegate { if (Now != null) Edit(null, () => { design.Layers.RemoveAt(design.Chosen); design.Chosen = Math.Max(0, Math.Min(design.Chosen, design.Layers.Count - 1)); }); };

            layerSpeed.ValueChanged += delegate { if (!fillingCreator && Now != null) Edit("speed", () => Now.Speed = ToSpeed(layerSpeed.Value)); };
            layerSize.ValueChanged += delegate { if (!fillingCreator && Now != null) Edit("size", () => Now.Size = (int)layerSize.Value); };
            layerStrength.ValueChanged += delegate { if (!fillingCreator && Now != null) Edit("strength", () => Now.Strength = (int)layerStrength.Value); };
            layerRandom.ValueChanged += delegate { if (!fillingCreator && Now != null) Edit("randomness", () => Now.Randomness = (int)layerRandom.Value); };
            AutomationProperties.SetName(layerRandom, "Layer randomness");
            reverseChip = Chip("Reverse", null, () => Edit(null, () => Now.Reverse = !Now.Reverse));
            reverseChip.ToolTip = "Go the other way";
            Find<WrapPanel>("ReversePart").Children.Add(reverseChip);

            ramp.SizeChanged += delegate { if (design != null) ShowColors(); };
            ramp.MouseLeftButtonDown += (s, e) => AddColorAt(e.GetPosition(ramp).X / Math.Max(1, ramp.ActualWidth));
            addColor.Click += delegate { if (Now != null) AddColorAt(Now.Colors.Count == 1 ? 1 : (chosenColor + .5) / (Now.Colors.Count - 1)); };
            removeColor.Click += delegate { if (Now != null && Now.Colors.Count > 1) Edit(null, () => { Now.Colors.RemoveAt(chosenColor); chosenColor = Math.Min(chosenColor, Now.Colors.Count - 1); }); };
            pickColor.Click += delegate { string code; if (AskColor(Now.Colors[chosenColor], out code)) UseColor(code); };
            colorHex.KeyDown += (s, e) => { if (e.Key == Key.Enter) UseColorHex(); };
            colorHex.LostKeyboardFocus += delegate { UseColorHex(); };

            device.Painted += (light, on) => { if (Now != null) Edit("paint", () => { if (on) Now.Lights.Add(light); else Now.Lights.Remove(light); }); };
            device.PaintStarted += delegate { lastEdit = null; };

            // Layers move as they're dragged by their handle.
            layerList.MouseMove += (s, e) =>
            {
                if (dragged == null || layerList.Children.Count == 0) return;
                double each = layerList.ActualHeight / layerList.Children.Count;
                int to = Math.Max(0, Math.Min(design.Layers.Count - 1, (int)(e.GetPosition(layerList).Y / each)));
                if (design.Layers.IndexOf(dragged) != to) MoveLayer(dragged, to, "drag");
            };
            layerList.MouseLeftButtonUp += delegate { if (dragged != null) layerList.ReleaseMouseCapture(); };
            layerList.LostMouseCapture += delegate { dragged = null; };
            window.PreviewKeyDown += CreatorKey;
            window.Closing += (s, e) => { if (design != null && Unsaved) { e.Cancel = true; LeaveCreator(() => { saved = null; design = null; window.Close(); }); } };
        }

        // What the service offers. It comes again if the service restarts, which also needs the preview again.
        void ShowCreator(Json value)
        {
            bool first = creator == null;
            creator = value;
            previewColors = null;  // a restarted service needs asking again
            if (design != null) SendPreview();
            if (!first) return;
            var groups = Items(creator, "groups").Select(g => new { Title = (string)g["title"], Lights = Names(g, "lights") }).ToList();
            groups.Insert(0, new { Title = "Everything", Lights = groups.SelectMany(g => g.Lights).ToArray() });
            foreach (var group in groups)
            {
                var lights = group.Lights;
                groupChips.Children.Add(Chip(group.Title, lights, () => Edit(null, () => { if (lights.All(Now.Lights.Contains)) Now.Lights.ExceptWith(lights); else Now.Lights.UnionWith(lights); })));
            }
            BuildPicker();
            foreach (var mix in Items(creator, "mixes")) { string name = (string)mix["name"]; mixChips.Children.Add(Chip((string)mix["title"], name, () => Edit(null, () => Now.Mix = name))); }
            var ways = new[] { "→", "↗", "↑", "↖", "←", "↙", "↓", "↘" };
            var spoken = new[] { "Right", "Up and right", "Up", "Up and left", "Left", "Down and left", "Down", "Down and right" };
            for (int i = 0; i < ways.Length; i++)
            {
                int angle = i * 45;
                var chip = Chip(ways[i], angle, () => Edit(null, () => Now.Direction = angle));
                chip.Padding = new Thickness(0); chip.Width = chip.Height = 25; chip.Margin = new Thickness(0, 0, 4, 0);
                chip.ToolTip = spoken[i];
                AutomationProperties.SetName(chip, spoken[i]);
                directionChips.Children.Add(chip);
            }
            foreach (Json item in Items(look, "swatches"))
            {
                string code = (string)item["hex"];
                var button = new Button { ToolTip = item["name"], Width = 26, Height = 26, Margin = new Thickness(0, 0, 6, 0), Padding = new Thickness(0), Background = Paint(code) };
                AutomationProperties.SetName(button, "Use " + item["name"]);
                button.Click += delegate { UseColor(code); };
                creatorSwatches.Children.Add(button);
            }
        }

        // ------------------------------------------------ the look picker

        static void Dots(Panel strip, double size, double gap)
        {
            for (int i = 0; i < PreviewLights; i++)
                strip.Children.Add(new System.Windows.Shapes.Ellipse { Width = size, Height = size, Margin = new Thickness(0, 0, i < PreviewLights - 1 ? gap : 0, 0), Fill = new SolidColorBrush(Colors.Black) });
        }

        void BuildPicker()
        {
            var looks = Items(creator, "looks").ToList();
            foreach (string group in Names(creator, "look_groups"))
            {
                lookGroups.Children.Add(new TextBlock { Text = group, Foreground = Paint("8A8A98"), FontSize = 11.5, Margin = new Thickness(1, lookGroups.Children.Count == 0 ? 0 : 8, 0, 5) });
                var tiles = new UniformGrid { Columns = 3 };
                foreach (var kind in looks.Where(l => (string)l["group"] == group))
                {
                    string name = (string)kind["name"], about = (string)kind["about"];
                    var strip = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 5, 0, 0) };
                    Dots(strip, 4, 1.5);
                    var words = new StackPanel();
                    words.Children.Add(new TextBlock { Text = (string)kind["title"], FontSize = 12 });
                    words.Children.Add(strip);
                    var tile = new Button { Content = words, Tag = name, Padding = new Thickness(7, 5, 7, 6), Margin = new Thickness(0, 0, 5, 5), HorizontalContentAlignment = HorizontalAlignment.Left };
                    AutomationProperties.SetName(tile, (string)kind["title"]);
                    AutomationProperties.SetHelpText(tile, about);
                    tile.MouseEnter += delegate { lookAbout.Text = about; };
                    tile.GotKeyboardFocus += delegate { lookAbout.Text = about; };
                    tile.Click += delegate { lookPicker.IsOpen = false; lookButton.Focus(); if (Now != null && Now.Look != name) Edit(null, () => UseLook(Now, kind)); };
                    lookTiles[name] = tile;
                    tiles.Children.Add(tile);
                }
                lookGroups.Children.Add(tiles);
            }
        }

        static void UseLook(Layer layer, Json kind)
        {
            layer.Look = (string)kind["name"];
            var defaults = (Json)kind["defaults"];
            if (defaults.ContainsKey("direction")) layer.Direction = Convert.ToInt32(defaults["direction"]);
        }

        void OpenPicker()
        {
            foreach (var tile in lookTiles)
            {
                bool on = tile.Key == Now.Look;
                tile.Value.SetResourceReference(Control.BorderBrushProperty, on ? "Accent" : "ButtonEdge");
                tile.Value.Background = Paint(on ? "1F2A36" : "24242C");
                AutomationProperties.SetItemStatus(tile.Value, on ? "selected" : "");
            }
            lookAbout.Text = (string)Items(creator, "looks").First(l => (string)l["name"] == Now.Look)["about"];
            lookPicker.Width = Math.Max(lookButton.ActualWidth, 240);
            lookPicker.IsOpen = true;
            lookTiles[Now.Look].Focus();
        }

        // The service sends every look in this layer's colors, as strips of lights.
        void ShowPreviews(Json strips)
        {
            if (design == null || Now == null || strips == null) return;
            object strip;
            if (strips.TryGetValue(Now.Look, out strip)) Paint(lookDots, strip);
            if (lookPicker.IsOpen)
                foreach (var tile in lookTiles)
                    if (strips.TryGetValue(tile.Key, out strip)) Paint((Panel)((StackPanel)tile.Value.Content).Children[1], strip);
        }

        static void Paint(Panel dots, object strip)
        {
            var colors = (object[])strip;
            for (int i = 0; i < dots.Children.Count && i < colors.Length; i++)
                ((SolidColorBrush)((System.Windows.Shapes.Ellipse)dots.Children[i]).Fill).Color = Device.Parse((string)colors[i]);
        }

        void SendPreviewColors()
        {
            var layer = design == null ? null : Now;
            string colors = layer == null ? null : string.Join(" ", layer.Colors);
            if (colors == previewColors) return;
            previewColors = colors;
            link.Ask("previews", null, "colors", layer == null ? null : layer.Colors.ToArray());
        }

        Button Chip(string text, object tag, Action click)
        {
            var chip = new Button { Content = text, Tag = tag, Style = (Style)window.FindResource("Chip") };
            chip.Click += delegate { if (Now != null) click(); };
            return chip;
        }

        static void Choose(Button chip, bool on)
        {
            chip.SetResourceReference(Control.BackgroundProperty, on ? "Accent" : "Button");
            chip.SetResourceReference(Control.BorderBrushProperty, on ? "Accent" : "ButtonEdge");
            chip.SetResourceReference(Control.ForegroundProperty, on ? "OnAccent" : "Soft");
            AutomationProperties.SetItemStatus(chip, on ? "selected" : "");
        }

        // ------------------------------------------------ opening and leaving

        void StartNew()
        {
            if (creator == null) return;
            var starters = Items(creator, "starters").ToList();
            var options = starters.Select(s => (string)s["title"]).ToList();
            options.Add("Paste a copied effect");
            int choice = Ask("New effect", "What would you like to start from?", true, options.ToArray());
            if (choice < 0) return;
            if (choice < starters.Count) { OpenCreator(new Design((Json)starters[choice]["design"]), null); return; }
            string text = Testing != null ? copied : Clipboard.ContainsText() ? Clipboard.GetText() : "";
            link.Ask("paste", reply => Later(() => OpenCreator(new Design((Json)reply["design"]), null)), "text", text ?? "");
        }

        void OpenCreator(Design opened, string id)
        {
            design = opened;
            editing = id;
            saved = id == null ? null : Text(design.ToJson());
            foreach (var layer in design.Layers) layer.Key = nextKey++;
            undo.Clear(); redo.Clear();
            lastEdit = null; paused = false; chosenColor = 0;
            Find<Border>("Stage").Child = null;
            Find<Border>("CreatorStage").Child = device;
            device.Editing = true;
            main.Visibility = startup.Visibility = Visibility.Collapsed;
            creatorPage.Visibility = creatorFoot.Visibility = Visibility.Visible;
            ShowDesign();
            SendPreview();
            if (id == null && design.Name == "") nameBox.Focus();
        }

        void CloseCreator()
        {
            design = null;
            lookPicker.IsOpen = false;
            SendPreviewColors();
            link.Ask("preview", null, "design", null);
            device.Editing = false;
            Find<Border>("CreatorStage").Child = null;
            Find<Border>("Stage").Child = device;
            creatorPage.Visibility = creatorFoot.Visibility = Visibility.Collapsed;
            main.Visibility = startup.Visibility = Visibility.Visible;
        }

        // A new effect that hasn't been touched isn't worth asking about.
        bool Unsaved { get { return saved == null ? undo.Count > 0 : saved != Text(design.ToJson()); } }

        void LeaveCreator(Action leave)
        {
            if (!Unsaved) { leave(); return; }
            string name = design.Name.Trim() == "" ? "this effect" : design.Name.Trim();
            int choice = Ask("Unsaved changes", "Save your changes to " + name + " first?", false, "Save", "Don't save", "Keep editing");
            if (choice == 0) Save(leave);
            if (choice == 1) leave();
        }

        void Save(Action then)
        {
            if (design.Name.Trim() == "") { ShowProblem("Give your effect a name first"); nameBox.Focus(); return; }
            string sent = Text(design.ToJson());
            var request = design.ToJson();
            Action<Json> done = reply => Later(() =>
            {
                if (design == null) return;
                editing = (string)reply["effect"];
                saved = sent;
                ShowDesign();
                if (then != null) then();
            });
            if (editing == null) link.Ask("save", done, "design", request); else link.Ask("save", done, "design", request, "effect", editing);
        }

        // Leaves the effect that was opened as it was last saved, and carries on with the new one.
        void SaveAsNew()
        {
            if (editing == null) { Save(null); return; }
            if (design.Name.Trim() == "") { ShowProblem("Give your effect a name first"); nameBox.Focus(); return; }
            var sent = design.Copy();
            link.Ask("save", reply => Later(() =>
            {
                if (design == null) return;
                string old = sent.Name;
                editing = (string)reply["effect"];
                sent.Name = (string)((Json)reply["design"])["name"];
                saved = Text(sent.ToJson());
                // Undoing a change shouldn't bring back the original's name.
                foreach (var step in undo.Concat(redo)) step.Name = sent.Name;
                if (design.Name == old) design.Name = sent.Name;
                lastEdit = null;
                ShowDesign();
                ShowProblem("Saved as " + sent.Name + ". You're editing the new one now");
                nameBox.Focus();
                nameBox.SelectAll();
            }), "design", design.ToJson(), "as_new", true, "like", editing);
        }

        void Delete()
        {
            if (Ask("Delete effect", "Delete " + design.Name.Trim() + "? This can't be undone.", false, "Delete", "Keep it") != 0) return;
            link.Ask("delete", reply => Later(CloseCreator), "effect", editing);
        }

        void CopyText(string text)
        {
            if (Testing != null) copied = text;
            else try { Clipboard.SetText(text); } catch (System.Runtime.InteropServices.COMException) { ShowProblem("Another program is using the clipboard. Try again"); return; }
            ShowProblem("Copied. Anyone with GoXLRGB can paste it with New effect");
        }

        void SendPreview()
        {
            link.Ask("preview", null, "design", design.ToJson(), "keys", design.Layers.Select(l => l.Key).ToArray(), "paused", paused);
        }

        // ------------------------------------------------ editing

        // Every change comes through here. The same kind of change again soon after, like a moving slider, is one step to undo.
        void Edit(string kind, Action change)
        {
            bool same = kind != null && kind == lastEdit && (kind == "drag" || kind == "paint" || DateTime.Now - lastEditAt < TimeSpan.FromSeconds(1));
            if (!same) { undo.Push(design.Copy()); redo.Clear(); }
            lastEdit = kind;
            lastEditAt = DateTime.Now;
            change();
            ShowDesign();
            SendPreview();
        }

        void Step(Stack<Design> from, Stack<Design> to)
        {
            if (from.Count == 0) return;
            to.Push(design);
            design = from.Pop();
            lastEdit = null;
            ShowDesign();
            SendPreview();
        }

        void AddLayer(Layer layer)
        {
            if (design.Layers.Count >= Convert.ToInt32(creator["most_layers"])) { ShowProblem("An effect can have up to " + creator["most_layers"] + " layers"); return; }
            layer.Key = nextKey++;
            chosenColor = 0;
            Edit(null, () => design.Layers.Insert(Math.Min(design.Chosen, design.Layers.Count), layer));
        }

        // Replaces every layer, as one step to undo. Your own name for it stays.
        void Surprise(Design made)
        {
            if (design == null) return;
            foreach (var layer in made.Layers) layer.Key = nextKey++;
            chosenColor = 0;
            Edit(null, () =>
            {
                design.Layers = made.Layers;
                design.Chosen = 0;
                if (design.Name.Trim() == "" || design.Name == surpriseName) design.Name = surpriseName = made.Name;
            });
        }

        void MoveLayer(Layer layer, int to, string kind)
        {
            if (to < 0 || to >= design.Layers.Count) return;
            Edit(kind, () => { design.Layers.Remove(layer); design.Layers.Insert(to, layer); design.Chosen = to; });
        }

        void UseColor(string code)
        {
            if (Now != null && Now.Colors[chosenColor] != code) Edit("color", () => Now.Colors[chosenColor] = code);
        }

        void UseColorHex()
        {
            if (Now == null) return;
            string code = colorHex.Text.Trim().TrimStart('#').ToUpperInvariant();
            if (code.Length == 6 && code.All(Uri.IsHexDigit)) UseColor(code);
            else { ShowProblem("A color code has 6 letters or numbers, like #FF8800"); colorHex.Text = "#" + Now.Colors[chosenColor]; }
        }

        void AddColorAt(double at)
        {
            if (Now == null) return;
            var colors = Now.Colors;
            if (colors.Count >= Convert.ToInt32(creator["most_colors"])) { ShowProblem("A layer can have up to " + creator["most_colors"] + " colors"); return; }
            double spot = Math.Max(0, Math.Min(1, at)) * (colors.Count - 1);
            int after = Math.Min((int)spot, Math.Max(0, colors.Count - 2));
            string added = "FFFFFF";
            if (colors.Count > 1)
            {
                Color a = Device.Parse(colors[after]), b = Device.Parse(colors[after + 1]);
                double part = spot - after;
                added = Hex(Color.FromRgb((byte)(a.R + (b.R - a.R) * part), (byte)(a.G + (b.G - a.G) * part), (byte)(a.B + (b.B - a.B) * part)));
            }
            Edit(null, () => { colors.Insert(after + 1, added); chosenColor = after + 1; });
        }

        void CreatorKey(object sender, KeyEventArgs e)
        {
            if (design != null && e.Key == Key.S && Keyboard.Modifiers == (ModifierKeys.Control | ModifierKeys.Shift)) { SaveAsNew(); e.Handled = true; return; }
            if (design == null || Keyboard.Modifiers != ModifierKeys.Control) return;
            bool typing = Keyboard.FocusedElement is TextBox;
            if (e.Key == Key.S) Save(null);
            else if (e.Key == Key.Z && !typing) Step(undo, redo);
            else if (e.Key == Key.Y && !typing) Step(redo, undo);
            else if (e.Key == Key.Up && Now != null) MoveLayer(Now, design.Chosen - 1, null);
            else if (e.Key == Key.Down && Now != null) MoveLayer(Now, design.Chosen + 1, null);
            else return;
            e.Handled = true;
        }

        // ------------------------------------------------ showing it

        static string SizeWord(int size) { return size < 13 ? "Tiny" : size < 38 ? "Small" : size < 63 ? "Medium" : size < 88 ? "Large" : "Huge"; }

        string Where(Layer layer)
        {
            var groups = groupChips.Children.Cast<Button>().ToList();
            if (layer.Lights.Count == 0) return "No lights yet";
            if (layer.Lights.Count == ((string[])groups[0].Tag).Length) return "Everything";
            var full = groups.Skip(1).Where(g => ((string[])g.Tag).All(layer.Lights.Contains)).ToList();
            bool exact = full.Sum(g => ((string[])g.Tag).Length) == layer.Lights.Count;
            return exact && full.Count <= 2 ? string.Join(", ", full.Select(g => (string)g.Content)) : layer.Lights.Count + (layer.Lights.Count == 1 ? " light" : " lights");
        }

        void ShowDesign()
        {
            fillingCreator = true;
            var layer = Now;
            if (nameBox.Text != design.Name) nameBox.Text = design.Name;
            ShowLayers();
            var looks = Items(creator, "looks").ToDictionary(l => (string)l["name"]);
            Find<StackPanel>("LayerPart").Visibility = layer == null ? Visibility.Collapsed : Visibility.Visible;
            groupChips.IsEnabled = layer != null;
            device.Selected = layer == null ? new HashSet<string>() : layer.Lights;
            foreach (Button chip in groupChips.Children) Choose(chip, layer != null && ((string[])chip.Tag).All(layer.Lights.Contains));
            lightsTitle.Text = layer == null ? "Add a layer to get started" : "Which lights should " + looks[layer.Look]["title"] + " use?";
            creatorHint.Text = layer == null ? "" : layer.Lights.Count == 0 ? "Choose a group above, or click lights on the GoXLR." : "Click a light to add or remove it, or drag across several.";
            if (layer != null)
            {
                var uses = Names(looks[layer.Look], "uses");
                lookName.Text = (string)looks[layer.Look]["title"];
                foreach (Button chip in mixChips.Children) Choose(chip, (string)chip.Tag == layer.Mix);
                foreach (Button chip in directionChips.Children) Choose(chip, (int)chip.Tag == layer.Direction);
                colorsHint.Text = (string)looks[layer.Look]["colors"];
                Find<StackPanel>("SpeedPart").Visibility = uses.Contains("speed") ? Visibility.Visible : Visibility.Collapsed;
                Find<StackPanel>("SizePart").Visibility = uses.Contains("size") ? Visibility.Visible : Visibility.Collapsed;
                // One solid color has no direction to show.
                Find<StackPanel>("DirectionPart").Visibility = uses.Contains("direction") && (layer.Colors.Count > 1 || layer.Look != "solid") ? Visibility.Visible : Visibility.Collapsed;
                Find<StackPanel>("RandomPart").Visibility = uses.Contains("randomness") ? Visibility.Visible : Visibility.Collapsed;
                Find<WrapPanel>("ReversePart").Visibility = uses.Contains("reverse") ? Visibility.Visible : Visibility.Collapsed;
                Choose(reverseChip, layer.Reverse);
                layerRandom.Value = layer.Randomness; Find<TextBlock>("LayerRandomText").Text = layer.Randomness + "%";
                if (Math.Abs(ToSpeed(layerSpeed.Value) - layer.Speed) > .001) layerSpeed.Value = FromSpeed(layer.Speed);
                layerSize.Value = layer.Size; layerStrength.Value = layer.Strength;
                layerSpeedText.Text = layer.Speed.ToString("0.##") + "×"; layerStrengthText.Text = layer.Strength + "%";
                layerSizeName.Text = (string)looks[layer.Look]["size"];
                Find<TextBlock>("LayerSpeedName").Text = layer.Look == "strobe" ? "Frequency" : "Speed";
                string units = (string)looks[layer.Look]["units"];
                layerSizeText.Text = units == "percent" ? layer.Size + "%" : units == "ms" ? Math.Round(20 * Math.Pow(30, layer.Size / 100.0)) + " ms" : SizeWord(layer.Size);
                ShowColors();
                Color main = Device.Parse(layer.Colors.OrderByDescending(Vividness).First());
                double top = Math.Max((int)main.R, Math.Max(main.G, main.B)) / 255.0;
                if (top == 0) { top = 1; main = Colors.White; }
                Accent(Color.FromRgb((byte)(main.R / top), (byte)(main.G / top), (byte)(main.B / top)));
            }
            pause.Content = paused ? "Play" : "Pause";
            undoButton.IsEnabled = undo.Count > 0; redoButton.IsEnabled = redo.Count > 0;
            deleteEffect.Visibility = saveNew.Visibility = editing == null ? Visibility.Collapsed : Visibility.Visible;
            save.Content = saved != null && !Unsaved ? "Saved" : "Save";
            fillingCreator = false;
            SendPreviewColors();
        }

        static int Vividness(string hex) { var c = Device.Parse(hex); return Math.Max(c.R, Math.Max(c.G, c.B)) - Math.Min(c.R, Math.Min(c.G, c.B)); }

        void ShowLayers()
        {
            bool focused = layerList.IsKeyboardFocusWithin;
            layerList.Children.Clear();
            for (int i = 0; i < design.Layers.Count; i++)
            {
                int index = i;
                var layer = design.Layers[i];
                string title = (string)Items(creator, "looks").First(l => (string)l["name"] == layer.Look)["title"], where = Where(layer);

                var grip = new Border { Background = Brushes.Transparent, Width = 22, Margin = new Thickness(-8, 0, 2, 0), Cursor = Cursors.SizeNS, ToolTip = "Drag to move, or press Ctrl with ↑ or ↓",
                    Child = new TextBlock { Text = "⋮⋮", Foreground = Paint("6A6A77"), HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center } };
                grip.PreviewMouseLeftButtonDown += (s, e) => { e.Handled = true; lastEdit = null; dragged = layer; layerList.CaptureMouse(); };
                var eye = new Button { Content = new TextBlock { Text = layer.Hidden ? "" : "", FontFamily = new FontFamily("Segoe Fluent Icons, Segoe MDL2 Assets"), FontSize = 14 }, Background = Brushes.Transparent, BorderBrush = Brushes.Transparent,
                    Padding = new Thickness(5), Margin = new Thickness(6, 0, -7, 0), ToolTip = layer.Hidden ? "Show this layer" : "Hide this layer" };
                AutomationProperties.SetName(eye, (layer.Hidden ? "Show layer " : "Hide layer ") + (i + 1));
                eye.Click += (s, e) => { e.Handled = true; Edit(null, () => layer.Hidden = !layer.Hidden); };

                var words = new TextBlock { TextTrimming = TextTrimming.CharacterEllipsis };
                words.Inlines.Add(title);
                words.Inlines.Add(new System.Windows.Documents.Run("   " + where) { Foreground = Paint("8E8E99"), FontSize = 12 });
                var strip = new UniformGrid { Rows = 1, Height = 6, Margin = new Thickness(0, 7, 0, 0) };
                foreach (string color in layer.Colors) strip.Children.Add(new Border { Background = Paint(color) });
                var middle = new StackPanel { Opacity = layer.Hidden ? .4 : 1 };
                middle.Children.Add(words); middle.Children.Add(strip);
                var all = new DockPanel();
                DockPanel.SetDock(grip, Dock.Left); DockPanel.SetDock(eye, Dock.Right);
                all.Children.Add(grip); all.Children.Add(eye); all.Children.Add(middle);

                var card = new Button { Content = all, Padding = new Thickness(10, 8, 10, 9), Margin = new Thickness(0, 0, 0, 7), HorizontalContentAlignment = HorizontalAlignment.Stretch };
                bool on = index == design.Chosen;
                card.SetResourceReference(Control.BorderBrushProperty, on ? "Accent" : "Plain");
                card.SetResourceReference(Control.BackgroundProperty, on ? "Chosen" : "Panel");
                AutomationProperties.SetName(card, "Layer " + (i + 1) + ": " + title + ", " + where);
                AutomationProperties.SetItemStatus(card, on ? "selected" : "");
                card.Click += delegate { design.Chosen = index; chosenColor = 0; lastEdit = null; ShowDesign(); };
                layerList.Children.Add(card);
                if (on && focused) Later(() => card.Focus());
            }
            addLayer.IsEnabled = design.Layers.Count < Convert.ToInt32(creator["most_layers"]);
        }

        void ShowColors()
        {
            var layer = Now;
            if (layer == null) return;
            chosenColor = Math.Min(chosenColor, layer.Colors.Count - 1);
            int count = layer.Colors.Count;
            Func<int, double> at = i => count == 1 ? .5 : (double)i / (count - 1);
            var stops = new GradientStopCollection(layer.Colors.Select((c, i) => new GradientStop(Device.Parse(c), at(i))));
            ramp.Children.Clear();
            double wide = ramp.ActualWidth;
            var bar = new Border { Width = wide, Height = 20, CornerRadius = new CornerRadius(5), Background = new LinearGradientBrush(stops, 0), Cursor = Cursors.Hand, ToolTip = "Click to add a color here" };
            Canvas.SetTop(bar, 5);
            ramp.Children.Add(bar);
            for (int i = 0; i < count; i++)
            {
                int index = i;
                bool on = i == chosenColor;
                var handle = new Button { Width = on ? 17 : 13, Height = 30, Padding = new Thickness(0), Background = Paint(layer.Colors[i]), BorderBrush = on ? Brushes.White : Paint("8E8E99"), ToolTip = "#" + layer.Colors[i] };
                AutomationProperties.SetName(handle, "Color " + (i + 1));
                AutomationProperties.SetItemStatus(handle, on ? "selected" : "");
                handle.Click += delegate { chosenColor = index; lastEdit = null; ShowDesign(); };
                Canvas.SetLeft(handle, Math.Max(0, Math.Min(wide - handle.Width, at(i) * wide - handle.Width / 2)));
                ramp.Children.Add(handle);
            }
            if (!colorHex.IsKeyboardFocused) colorHex.Text = "#" + layer.Colors[chosenColor];
            addColor.IsEnabled = count < Convert.ToInt32(creator["most_colors"]);
            removeColor.IsEnabled = count > 1;
        }
    }
}
