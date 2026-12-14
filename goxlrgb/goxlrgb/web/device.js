// The live drawing of the GoXLR. It shows the exact colors the service last sent. The same drawing as window/Device.cs.
"use strict";

const device = (() => {
  const W = 540, H = 350, OFF = "#2a2a31", LABEL = "#85858f";
  const canvas = document.getElementById("device"), c = canvas.getContext("2d");
  let frame = null, channels = null, volumes = null, selected = new Set(), editing = false, adding = false, last = null, due = false;

  // Where each light is, for choosing them in the effects creator. Earlier ones are on top.
  const areas = [];
  const area = (name, x, y, w, h) => areas.push({ name, x, y, w, h });
  for (let f = 0; f < 4; f++) {
    const x = 24 + f * 49;
    area("Scribble" + (f + 1), x, 22, 38, 20);
    area(`Fader${f + 1}Mute`, x, 292, 38, 24);
    for (let light = 0; light < 15; light++) area("ABCD"[f] + light, x - 3, 253 - light * 14, 44, 14);
  }
  for (let i = 0; i < 6; i++) area("EffectSelect" + (i + 1), 234, 22 + i * 27, 36, 18);
  area("Reverb", 290, 34, 56, 56); area("Pitch", 368, 34, 56, 56); area("Echo", 290, 114, 56, 56); area("Gender", 368, 114, 56, 56);
  area("EffectMegaphone", 456, 34, 66, 25); area("EffectRobot", 456, 69, 66, 25); area("EffectHardTune", 456, 104, 66, 25); area("EffectFx", 456, 139, 66, 25);
  for (let i = 0; i < 3; i++) area("SamplerSelect" + "ABC"[i], 234, 212 + i * 40, 36, 26);
  area("SamplerClear", 338, 254, 48, 24);
  area("SamplerTopLeft", 284, 208, 74, 54); area("SamplerTopRight", 366, 208, 74, 54); area("SamplerBottomLeft", 284, 270, 74, 54); area("SamplerBottomRight", 366, 270, 74, 54);
  area("Bleep", 456, 208, 66, 36); area("Cough", 456, 256, 66, 68);
  area("Accent", 328, 12, 58, 16);

  // ------------------------------------------------ drawing

  const light = (group, name) => frame ? "#" + frame[group][name] : OFF;

  function box(x, y, w, h, radius, fill, line, wide) {
    c.beginPath();
    c.roundRect(x, y, w, h, radius);
    if (fill) { c.fillStyle = fill; c.fill(); }
    if (line) { c.strokeStyle = line; c.lineWidth = wide; c.stroke(); }
  }

  function text(words, x, y, size, color, bold) {
    c.font = `${bold ? "600 " : ""}${size}px system-ui, "Noto Sans", "DejaVu Sans", sans-serif`;
    c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = color;
    c.fillText(words, x, y + size * 0.06);
  }

  function line(x, y, toX, toY, color, wide) {
    c.beginPath(); c.moveTo(x, y); c.lineTo(toX, toY);
    c.strokeStyle = color; c.lineWidth = wide; c.stroke();
  }

  function button(name, x, y, w, h, label, size) {
    const color = light("buttons", name);
    // A soft glow: the same outline, wider and fainter.
    if (frame) for (const wide of [9, 6]) box(x, y, w, h, 5, null, color + "26", wide);
    box(x, y, w, h, 4, "#0b0b0d", color, 2.2);
    if (label) text(label, x + w / 2, y + h / 2, size, frame ? color : LABEL);
  }

  function dial(name, x, y) {
    const [unlit, on, knob] = frame ? frame.encoders[name].map(color => "#" + color) : [OFF, OFF, OFF];
    for (let i = 0; i < 25; i++) {  // the real position isn't shown, so the ring is drawn half lit
      const angle = (-225 + i * 11.25) * Math.PI / 180, a = Math.cos(angle), b = Math.sin(angle);
      line(x + 22 * a, y + 22 * b, x + 27 * a, y + 27 * b, i <= 12 ? on : unlit, 3);
    }
    c.beginPath(); c.arc(x, y, 16, 0, 7);
    c.fillStyle = "#24242a"; c.fill(); c.strokeStyle = knob; c.lineWidth = 2.4; c.stroke();
    line(x, y - 14, x, y - 6, "#fff", 2);
    text(name, x, y + 38, 8.5, LABEL);
  }

  function outlines() {
    const dashed = (x, y, w, h, radius) => box(x, y, w, h, radius, null, "#fff", 1.3);
    c.setLineDash([5, 4]);
    for (const a of areas) if (!/^[A-D]\d+$/.test(a.name) && selected.has(a.name)) dashed(a.x - 4, a.y - 4, a.w + 8, a.h + 8, 6);
    for (let f = 0; f < 4; f++)  // neighboring fader lights share one outline
      for (let from = 0; from < 15; from++) {
        let to = from;
        while (to < 15 && selected.has("ABCD"[f] + to)) to++;
        if (to === from) continue;
        dashed(21 + f * 49, 253 - (to - 1) * 14, 44, (to - from) * 14, 5);
        from = to;
      }
    c.setLineDash([]);
  }

  function draw() {
    due = false;
    c.setTransform(canvas.width / W, 0, 0, canvas.width / W, 0, 0);
    c.clearRect(0, 0, W, H);
    c.beginPath();
    for (const [x, y] of [[26, 4], [514, 4], [536, 26], [536, 324], [514, 346], [26, 346], [4, 324], [4, 26]]) c.lineTo(x, y);
    c.closePath();
    c.fillStyle = "#16161a"; c.fill(); c.strokeStyle = "#34343c"; c.lineWidth = 1.5; c.stroke();
    for (const ends of [[222, 18, 222, 332], [222, 196, 450, 196], [450, 196, 464, 182], [464, 182, 524, 182]]) line(...ends, "#2b2b33", 1);

    for (let i = 0; i < 4; i++) {
      const fader = "ABCD"[i], channel = channels ? channels[fader] : "", x = 24 + i * 49;
      box(x, 22, 38, 20, 2, light("simple", "Scribble" + (i + 1)));
      text(channel === "Headphones" ? "Phones" : channel, x + 19, 32, 9, frame ? "#000" : LABEL, true);
      box(x + 17, 58, 4, 206, 2, "#050506");
      for (let l = 0; l < 15; l++) {
        c.fillStyle = frame ? "#" + frame.faders[fader][l] : OFF;
        c.fillRect(x + 2, 258 - l * 14, 9, 4);
        c.fillRect(x + 27, 258 - l * 14, 9, 4);
      }
      const level = volumes && channel in volumes ? volumes[channel] / 255 : 0.5, top = 230 - level * 172;
      const cap = c.createLinearGradient(0, top, 0, top + 34);
      cap.addColorStop(0, "#e4e4e8"); cap.addColorStop(0.5, "#9c9ca4"); cap.addColorStop(1, "#d0d0d6");
      box(x + 7, top, 24, 34, 4, cap);
      button(`Fader${i + 1}Mute`, x, 292, 38, 24, "MUTE", 8);
    }
    for (let i = 0; i < 6; i++) button("EffectSelect" + (i + 1), 234, 22 + i * 27, 36, 18, String(i + 1), 9);
    text("GOXLR", 357, 20, 11, light("simple", "Accent"), true);
    dial("Reverb", 318, 62); dial("Pitch", 396, 62); dial("Echo", 318, 142); dial("Gender", 396, 142);
    button("EffectMegaphone", 456, 34, 66, 25, "Megaphone", 9);
    button("EffectRobot", 456, 69, 66, 25, "Robot", 9);
    button("EffectHardTune", 456, 104, 66, 25, "Hardtune", 9);
    button("EffectFx", 456, 139, 66, 25, "FX", 9);
    for (let i = 0; i < 3; i++) button("SamplerSelect" + "ABC"[i], 234, 212 + i * 40, 36, 26, "ABC"[i], 10);
    button("SamplerTopLeft", 284, 208, 74, 54); button("SamplerTopRight", 366, 208, 74, 54);
    button("SamplerBottomLeft", 284, 270, 74, 54); button("SamplerBottomRight", 366, 270, 74, 54);
    button("SamplerClear", 338, 254, 48, 24, "Clear", 9);
    button("Bleep", 456, 208, 66, 36, "!@#$?*", 10);
    button("Cough", 456, 256, 66, 68, "COUGH", 9);
    if (editing) outlines();
  }

  function redraw() {
    if (!due) { due = true; requestAnimationFrame(draw); }
  }

  function fit() {
    const room = canvas.parentElement.getBoundingClientRect();
    if (!room.width) return;  // that page is hidden
    const wide = Math.max(200, Math.min(room.width, room.height * W / H));
    canvas.style.width = wide + "px";
    canvas.style.height = wide * H / W + "px";
    canvas.width = Math.round(wide * devicePixelRatio);
    canvas.height = Math.round(wide * H / W * devicePixelRatio);
    draw();
  }
  const watcher = new ResizeObserver(fit);
  for (const id of ["stage", "creatorStage"]) watcher.observe(document.getElementById(id));

  // ------------------------------------------------ choosing lights

  const self = {
    painted() {}, paintStarted() {},
    show(newFrame, newChannels, newVolumes) {
      if (!frame && !newFrame && !newChannels) return;
      frame = newFrame || null;
      channels = newChannels || channels;
      volumes = newVolumes || volumes;
      redraw();
    },
    set selected(lights) { selected = lights; redraw(); },
    edit(on) {
      editing = on;
      document.getElementById(on ? "creatorStage" : "stage").append(canvas);
      canvas.className = "";
      fit();
    },
  };

  const place = e => { const r = canvas.getBoundingClientRect(); return { x: (e.clientX - r.x) * W / r.width, y: (e.clientY - r.y) * W / r.width }; };
  const at = p => areas.find(a => p.x >= a.x && p.x <= a.x + a.w && p.y >= a.y && p.y <= a.y + a.h)?.name;
  const touch = p => { const name = at(p); if (name && selected.has(name) !== adding) self.painted(name, adding); };

  canvas.addEventListener("pointerdown", e => {
    const p = place(e), name = at(p);
    if (!editing || e.button || !name) return;
    canvas.setPointerCapture(e.pointerId);
    last = p;
    adding = !selected.has(name);  // a drag does the same to every light as to the first
    self.paintStarted();
    touch(p);
  });
  canvas.addEventListener("pointermove", e => {
    if (!editing) return;
    const now = place(e);
    canvas.className = at(now) ? "over" : "";
    if (!last) return;
    const steps = Math.floor(Math.hypot(now.x - last.x, now.y - last.y) / 5) + 1;  // quick drags skip pixels
    for (let i = 1; i <= steps; i++) touch({ x: last.x + (now.x - last.x) * i / steps, y: last.y + (now.y - last.y) * i / steps });
    last = now;
  });
  for (const end of ["pointerup", "pointercancel"]) canvas.addEventListener(end, () => last = null);
  return self;
})();
