// The effects creator. The service plays what's being edited, and this only describes it. The same as window/Creator.cs.
"use strict";

let design = null;  // what's being edited, {name, layers, chosen}, or null when the creator is closed
let editing = null, saved = null;  // its id if it's been saved before, and how it looked then
let nextKey = 0, chosenColor = 0, paused = false, lastEdit = null, lastEditAt = 0, surpriseName = null, dragged = null;
let undone = [], done = [];  // steps to redo and to undo
let previewColors = null;  // the colors the look previews were last asked for
const PREVIEW_LIGHTS = 12;
const dots = () => make("span", { className: "dots" }, ...Array.from({ length: PREVIEW_LIGHTS }, () => make("i")));

const layerNow = () => design?.layers[design.chosen];
const copyLayer = layer => ({ ...layer, lights: new Set(layer.lights), colors: [...layer.colors] });
const copyDesign = d => ({ ...d, layers: d.layers.map(copyLayer) });
const unpack = json => ({ name: json.name, chosen: 0, layers: json.layers.map(layer => ({ ...layer, lights: new Set(layer.lights), key: nextKey++ })) });
const pack = d => ({ name: d.name, layers: d.layers.map(({ key, ...layer }) => ({ ...layer, lights: [...layer.lights].sort() })) });
const asText = d => JSON.stringify([d.name, ...pack(d).layers.map(layer => Object.entries(layer).sort())]);
const unsaved = () => saved === null ? done.length > 0 : saved !== asText(design);

// ------------------------------------------------ setting up

// It comes again if the service restarts, which also needs the preview again.
function showOffers(value) {
  const first = !offers;
  offers = { ...value, all: [{ title: "Everything", lights: value.groups.flatMap(g => g.lights) }, ...value.groups] };
  previewColors = null;  // a restarted service needs asking again
  if (design) { sendPreview(); sendPreviewColors(); }
  if (!first) return;
  const chip = (words, data, use) => Object.assign(make("button", { textContent: words, onclick: () => { if (layerNow()) edit(null, () => use(layerNow())); } }), { data });
  $("groups").replaceChildren(...offers.all.map(g => chip(g.title, g.lights, layer => {
    const had = g.lights.every(l => layer.lights.has(l));
    for (const l of g.lights) if (had) layer.lights.delete(l); else layer.lights.add(l);
  })));
  buildPicker();
  $("mixes").replaceChildren(...offers.mixes.map(m => chip(m.title, m.name, layer => layer.mix = m.name)));
  const spoken = ["Right", "Up and right", "Up", "Up and left", "Left", "Down and left", "Down", "Down and right"];
  $("directions").replaceChildren(...[..."→↗↑↖←↙↓↘"].map((way, i) =>
    Object.assign(chip(way, i * 45, layer => layer.direction = i * 45), { title: spoken[i], ariaLabel: spoken[i] })));
}

// ------------------------------------------------ the look picker

function buildPicker() {
  $("lookDots").replaceWith(Object.assign(dots(), { id: "lookDots" }));
  $("lookGroups").replaceChildren(...offers.look_groups.flatMap(group => [make("h3", { textContent: group }),
    make("div", { className: "tiles" }, ...offers.looks.filter(l => l.group === group).map(l => {
      const tile = make("button", { title: "", ariaLabel: l.title, ariaDescription: l.about }, make("span", { textContent: l.title }), dots());
      tile.dataset.look = l.name;
      tile.onmouseenter = tile.onfocus = () => { $("lookAbout").textContent = l.about; };
      tile.onclick = () => {
        $("lookPicker").hidePopover();
        $("lookButton").focus();
        const layer = layerNow();
        if (layer && layer.look !== l.name) edit(null, () => { layer.look = l.name; if ("direction" in l.defaults) layer.direction = l.defaults.direction; });
      };
      return tile;
    }))]));
  $("lookButton").onclick = () => {
    const layer = layerNow(), picker = $("lookPicker");
    if (!layer) return;
    for (const tile of picker.querySelectorAll(".tiles button")) press(tile, tile.dataset.look === layer.look);
    $("lookAbout").textContent = offers.looks.find(l => l.name === layer.look).about;
    const at = $("lookButton").getBoundingClientRect();
    picker.style.width = Math.max(at.width, 240) + "px";
    picker.style.left = Math.min(at.left, innerWidth - Math.max(at.width, 240) - 8) + "px";
    picker.style.top = at.bottom + 4 + "px";
    picker.showPopover();
    picker.querySelector(`[data-look="${layer.look}"]`).focus();
  };
}

// The service sends every look in this layer's colors, as strips of lights.
function showPreviews(strips) {
  const layer = layerNow();
  if (!design || !layer || !strips) return;
  const paint = (strip, colors) => { if (colors) [...strip.children].forEach((dot, i) => { dot.style.background = "#" + colors[i]; }); };
  paint($("lookDots"), strips[layer.look]);
  if ($("lookPicker").matches(":popover-open"))
    for (const tile of $("lookPicker").querySelectorAll(".tiles button")) paint(tile.querySelector(".dots"), strips[tile.dataset.look]);
}

function sendPreviewColors() {
  const layer = design && layerNow(), colors = layer ? layer.colors.join(" ") : null;
  if (colors === previewColors) return;
  previewColors = colors;
  ask("previews", { colors: layer ? [...layer.colors] : null });
}

function showSwatches() {
  if ($("colorSwatches").children.length) return;
  $("colorSwatches").append(...look.swatches.map(s => {
    const swatch = make("button", { title: s.name, ariaLabel: "Use " + s.name, onclick: () => useColor(s.hex) });
    swatch.style.background = "#" + s.hex;
    return swatch;
  }));
}

// ------------------------------------------------ opening and leaving

async function startNew() {
  if (!offers) return;
  const choice = await choose("New effect", "What would you like to start from?", [...offers.starters.map(s => s.title), "Paste a copied effect"], { list: true });
  if (choice < 0) return;
  if (choice < offers.starters.length) { openCreator(offers.starters[choice].design, null); return; }
  if (await choose("Paste a copied effect", "Paste the effect's text here.", ["Open it", "Cancel"], { text: "" }) !== 0) return;
  const reply = await ask("paste", { text: $("dialog").querySelector("textarea").value });
  if (reply) openCreator(reply.design, null);
}

function openCreator(json, id) {
  design = unpack(json);
  editing = id;
  saved = id === null ? null : asText(design);
  done = []; undone = [];
  lastEdit = null; paused = false; chosenColor = 0;
  $("main").hidden = $("startupPart").hidden = true;
  $("creator").hidden = $("creatorFoot").hidden = false;
  showDesign();
  device.edit(true);
  sendPreview();
  if (id === null && !design.name) $("effectName").focus();
}

function closeCreator() {
  design = null;
  if ($("lookPicker").matches(":popover-open")) $("lookPicker").hidePopover();
  sendPreviewColors();
  ask("preview", { design: null });
  $("creator").hidden = $("creatorFoot").hidden = true;
  $("main").hidden = $("startupPart").hidden = false;
  device.edit(false);
}

async function leaveCreator() {
  if (unsaved()) {
    const choice = await choose("Unsaved changes", `Save your changes to ${design.name.trim() || "this effect"} first?`, ["Save", "Don't save", "Keep editing"]);
    if (choice < 0 || choice === 0 && !await saveDesign()) return;
  }
  closeCreator();
}
addEventListener("beforeunload", e => { if (design && unsaved()) e.preventDefault(); });

function named() {
  if (design.name.trim()) return true;
  showProblem("Give your effect a name first");
  $("effectName").focus();
  return false;
}

async function saveDesign() {
  if (!named()) return false;
  const sent = asText(design), details = { design: pack(design) };
  if (editing !== null) details.effect = editing;
  const reply = await ask("save", details);
  if (!reply || !design) return false;
  editing = reply.effect;
  saved = sent;
  showDesign();
  return true;
}

// Leaves the effect that was opened as it was last saved, and carries on with the new one.
async function saveAsNew() {
  if (editing === null) { saveDesign(); return; }
  if (!named()) return;
  const sent = copyDesign(design), old = sent.name;
  const reply = await ask("save", { design: pack(design), as_new: true, like: editing });
  if (!reply || !design) return;
  editing = reply.effect;
  sent.name = reply.design.name;
  saved = asText(sent);
  // Undoing a change shouldn't bring back the original's name.
  for (const step of [...done, ...undone]) step.name = sent.name;
  if (design.name === old) design.name = sent.name;
  lastEdit = null;
  showDesign();
  showProblem(`Saved as ${sent.name}. You're editing the new one now`);
  $("effectName").focus();
  $("effectName").select();
}

async function deleteDesign() {
  if (await choose("Delete effect", `Delete ${design.name.trim()}? This can't be undone.`, ["Delete", "Keep it"]) !== 0) return;
  if (await ask("delete", { effect: editing })) closeCreator();
}

async function copyDesignText() {
  const reply = await ask("copy", { design: pack(design) });
  if (!reply) return;
  try { await navigator.clipboard.writeText(reply.text); } catch {
    await choose("Copy as text", "Your browser didn't allow copying. Copy this yourself instead.", ["Done"], { text: reply.text });
    return;
  }
  showProblem("Copied. Anyone with GoXLRGB can paste it with New effect");
}

const sendPreview = () => ask("preview", { design: pack(design), keys: design.layers.map(l => l.key), paused });

// ------------------------------------------------ editing

// Every change comes through here. The same kind of change again soon after, like a moving slider, is one step to undo.
function edit(kind, use) {
  const same = kind && kind === lastEdit && (kind === "drag" || kind === "paint" || Date.now() - lastEditAt < 1000);
  if (!same) { done.push(copyDesign(design)); undone = []; }
  lastEdit = kind;
  lastEditAt = Date.now();
  use();
  showDesign();
  sendPreview();
}

function step(from, to) {
  if (!from.length) return;
  to.push(design);
  design = from.pop();
  lastEdit = null;
  showDesign();
  sendPreview();
}

function addLayer(layer) {
  if (design.layers.length >= offers.most_layers) { showProblem(`An effect can have up to ${offers.most_layers} layers`); return; }
  layer.key = nextKey++;
  chosenColor = 0;
  edit(null, () => design.layers.splice(Math.min(design.chosen, design.layers.length), 0, layer));
}

// Replaces every layer, as one step to undo. Your own name for it stays.
async function surprise() {
  const reply = await ask("surprise");
  if (!reply || !design) return;
  const made = unpack(reply.design);
  chosenColor = 0;
  edit(null, () => {
    design.layers = made.layers;
    design.chosen = 0;
    if (!design.name.trim() || design.name === surpriseName) design.name = surpriseName = made.name;
  });
}

function moveLayer(layer, to, kind) {
  if (to < 0 || to >= design.layers.length) return;
  edit(kind, () => {
    design.layers.splice(design.layers.indexOf(layer), 1);
    design.layers.splice(to, 0, layer);
    design.chosen = to;
  });
}

function useColor(code) {
  if (layerNow() && layerNow().colors[chosenColor] !== code) edit("color", () => layerNow().colors[chosenColor] = code);
}

function addColorAt(place) {
  const { colors } = layerNow();
  if (colors.length >= offers.most_colors) { showProblem(`A layer can have up to ${offers.most_colors} colors`); return; }
  const spot = Math.max(0, Math.min(1, place)) * (colors.length - 1), after = Math.min(Math.floor(spot), Math.max(0, colors.length - 2));
  let added = "FFFFFF";
  if (colors.length > 1) {
    const a = rgb(colors[after]), b = rgb(colors[after + 1]);
    added = hexOf(a.map((part, i) => part + (b[i] - part) * (spot - after)));
  }
  edit(null, () => { colors.splice(after + 1, 0, added); chosenColor = after + 1; });
}

// ------------------------------------------------ showing it

const sizeWord = size => size < 13 ? "Tiny" : size < 38 ? "Small" : size < 63 ? "Medium" : size < 88 ? "Large" : "Huge";

function where({ lights }) {
  if (!lights.size) return "No lights yet";
  if (lights.size === offers.all[0].lights.length) return "Everything";
  const full = offers.all.slice(1).filter(g => g.lights.every(l => lights.has(l)));
  const exact = full.reduce((sum, g) => sum + g.lights.length, 0) === lights.size;
  return exact && full.length <= 2 ? full.map(g => g.title).join(", ") : lights.size + (lights.size === 1 ? " light" : " lights");
}

function showDesign() {
  const layer = layerNow(), kind = layer && offers.looks.find(l => l.name === layer.look);
  if ($("effectName").value !== design.name) $("effectName").value = design.name;
  showLayers();
  $("layerPart").hidden = !layer;
  device.selected = layer ? layer.lights : new Set();
  for (const chip of $("groups").children) { chip.disabled = !layer; press(chip, !!layer && chip.data.every(l => layer.lights.has(l))); }
  $("lightsTitle").textContent = layer ? `Which lights should ${kind.title} use?` : "Add a layer to get started";
  $("creatorHint").textContent = !layer ? "" : layer.lights.size ? "Click a light to add or remove it, or drag across several." : "Choose a group above, or click lights on the GoXLR.";
  if (layer) {
    $("lookName").textContent = kind.title;
    for (const [id, value] of [["mixes", layer.mix], ["directions", layer.direction]])
      for (const chip of $(id).children) press(chip, chip.data === value);
    $("colorsHint").textContent = kind.colors;
    $("speedPart").hidden = !kind.uses.includes("speed");
    $("sizePart").hidden = !kind.uses.includes("size");
    // One solid color has no direction to show.
    $("directionPart").hidden = !kind.uses.includes("direction") || (layer.colors.length < 2 && layer.look === "solid");
    $("randomPart").hidden = !kind.uses.includes("randomness");
    $("reversePart").hidden = !kind.uses.includes("reverse");
    press($("reverse"), layer.reverse);
    $("layerRandom").value = layer.randomness; $("layerRandomText").textContent = layer.randomness + "%";
    if (Math.abs(toSpeed(+$("layerSpeed").value) - layer.speed) > 0.001) $("layerSpeed").value = fromSpeed(layer.speed);
    $("layerSize").value = layer.size; $("layerStrength").value = layer.strength;
    $("layerSpeedText").textContent = Math.round(layer.speed * 100) / 100 + "×";
    $("layerStrengthText").textContent = layer.strength + "%";
    $("layerSizeName").textContent = kind.size;
    $("layerSpeedName").textContent = layer.look === "strobe" ? "Frequency" : "Speed";
    $("layerSizeText").textContent = kind.units === "percent" ? layer.size + "%" : kind.units === "ms" ? Math.round(20 * 30 ** (layer.size / 100)) + " ms" : sizeWord(layer.size);
    showColors(layer);
    const vivid = color => Math.max(...rgb(color)) - Math.min(...rgb(color));
    const main = rgb(layer.colors.reduce((best, color) => vivid(color) > vivid(best) ? color : best)), top = Math.max(...main) / 255;
    accent(top ? main.map(part => Math.floor(part / top)) : [255, 255, 255]);
  }
  $("pause").textContent = paused ? "Play" : "Pause";
  $("undo").disabled = !done.length; $("redo").disabled = !undone.length;
  $("deleteEffect").hidden = $("saveNew").hidden = editing === null;
  $("save").textContent = saved !== null && !unsaved() ? "Saved" : "Save";
  sendPreviewColors();
}

function eyeIcon(hidden) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", "0 0 20 20");
  path.setAttribute("d", "M1.5 10s3-5.5 8.5-5.5 8.5 5.5 8.5 5.5-3 5.5-8.5 5.5S1.5 10 1.5 10z" + (hidden ? "M3 17 17 3" : "M12.5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z"));
  svg.append(path);
  return svg;
}

function showLayers() {
  const list = $("layers"), had = list.contains(document.activeElement) ? document.activeElement.className : null;
  list.replaceChildren(...design.layers.map((layer, i) => {
    const { title } = offers.looks.find(l => l.name === layer.look), place = where(layer), on = i === design.chosen;
    const grip = make("span", { className: "grip", textContent: "⋮⋮", title: "Drag to move, or press Ctrl with ↑ or ↓",
      onpointerdown(e) { e.preventDefault(); lastEdit = null; dragged = layer; } });
    const pick = make("button", { className: "pickLayer", ariaLabel: `Layer ${i + 1}: ${title}, ${place}`,
      onclick() { design.chosen = i; chosenColor = 0; lastEdit = null; showDesign(); } },
      make("span", { className: "name" }, title, make("span", { className: "where", textContent: place })), strip(layer.colors));
    press(pick, on);
    const words = layer.hidden ? "Show" : "Hide";
    const eye = make("button", { className: "eye", title: `${words} this layer`, ariaLabel: `${words} layer ${i + 1}`,
      onclick: () => edit(null, () => layer.hidden = !layer.hidden) }, eyeIcon(layer.hidden));
    return make("div", { className: `card layer${on ? " on" : ""}${layer.hidden ? " hiddenLayer" : ""}` }, grip, pick, eye);
  }));
  if (had) list.children[design.chosen]?.querySelector("." + had)?.focus();
  $("addLayer").disabled = design.layers.length >= offers.most_layers;
}

// Layers move as they're dragged by their handle.
addEventListener("pointermove", e => {
  if (!dragged || !design?.layers.includes(dragged)) return;
  const list = $("layers").getBoundingClientRect(), count = design.layers.length;
  const to = Math.max(0, Math.min(count - 1, Math.floor((e.clientY - list.y) / (list.height / count))));
  if (design.layers.indexOf(dragged) !== to) moveLayer(dragged, to, "drag");
});
for (const end of ["pointerup", "pointercancel"]) addEventListener(end, () => dragged = null);

function showColors({ colors }) {
  const count = colors.length, at = i => count === 1 ? 0.5 : i / (count - 1);
  chosenColor = Math.min(chosenColor, count - 1);
  const bar = make("div", { className: "bar", title: "Click to add a color here",
    onclick(e) { const r = bar.getBoundingClientRect(); addColorAt((e.clientX - r.x) / r.width); } });
  bar.style.background = count === 1 ? "#" + colors[0] : `linear-gradient(90deg, ${colors.map(color => "#" + color)})`;
  const handles = colors.map((color, i) => {
    const handle = make("button", { title: "#" + color, ariaLabel: `Color ${i + 1}`, onclick() { chosenColor = i; lastEdit = null; showDesign(); } });
    handle.style.background = "#" + color;
    handle.style.left = `calc(8px + (100% - 16px) * ${at(i)})`;
    press(handle, i === chosenColor);
    return handle;
  });
  $("ramp").replaceChildren(bar, ...handles);
  if (!focused($("colorHex"))) $("colorHex").value = "#" + colors[chosenColor];
  $("addColor").disabled = count >= offers.most_colors;
  $("removeColor").disabled = count < 2;
}

// ------------------------------------------------ buttons and keys

// Once the rest of the page has loaded, as these use its helpers.
addEventListener("DOMContentLoaded", () => {
  $("newEffect").onclick = startNew;
  $("editEffect").onclick = async () => { const id = effect, reply = await ask("design", { effect: id }); if (reply) openCreator(reply.design, id); };
  $("back").onclick = leaveCreator;
  $("save").onclick = saveDesign;
  $("saveNew").onclick = saveAsNew;
  $("pause").onclick = () => { paused = !paused; showDesign(); sendPreview(); };
  $("undo").onclick = () => step(done, undone);
  $("redo").onclick = () => step(undone, done);
  $("copyText").onclick = copyDesignText;
  $("deleteEffect").onclick = deleteDesign;
  $("surprise").onclick = surprise;
  $("effectName").oninput = () => edit("name", () => design.name = $("effectName").value);
  $("addLayer").onclick = () => addLayer({ look: "solid", mix: "cover", lights: new Set(), colors: ["FF4500"], speed: 1, size: 50, strength: 100, direction: 0, randomness: 0, reverse: false, hidden: false });
  $("duplicateLayer").onclick = () => addLayer(copyLayer(layerNow()));
  $("removeLayer").onclick = () => edit(null, () => { design.layers.splice(design.chosen, 1); design.chosen = Math.max(0, Math.min(design.chosen, design.layers.length - 1)); });
  $("layerSpeed").oninput = () => edit("speed", () => layerNow().speed = toSpeed(+$("layerSpeed").value));
  $("layerSize").oninput = () => edit("size", () => layerNow().size = +$("layerSize").value);
  $("layerStrength").oninput = () => edit("strength", () => layerNow().strength = +$("layerStrength").value);
  $("layerRandom").oninput = () => edit("randomness", () => layerNow().randomness = +$("layerRandom").value);
  $("reverse").onclick = () => { const layer = layerNow(); if (layer) edit(null, () => layer.reverse = !layer.reverse); };
  $("addColor").onclick = () => { const count = layerNow().colors.length; addColorAt(count === 1 ? 1 : (chosenColor + 0.5) / (count - 1)); };
  $("removeColor").onclick = () => edit(null, () => { layerNow().colors.splice(chosenColor, 1); chosenColor = Math.min(chosenColor, layerNow().colors.length - 1); });
  $("pickColor").onclick = () => pickColor(layerNow().colors[chosenColor], useColor);
  codeBox($("colorHex"), useColor);
  device.painted = (light, on) => { if (layerNow()) edit("paint", () => on ? layerNow().lights.add(light) : layerNow().lights.delete(light)); };
  device.paintStarted = () => lastEdit = null;
});

addEventListener("keydown", e => {
  if (!design || !e.ctrlKey || e.altKey || $("dialog").open) return;
  const typing = /^(text|textarea)$/.test(document.activeElement.type), layer = layerNow(), pressed = e.key.toLowerCase();
  if (pressed === "s") { if (e.shiftKey) saveAsNew(); else saveDesign(); }
  else if (pressed === "z" && !typing) { if (e.shiftKey) step(undone, done); else step(done, undone); }
  else if (pressed === "y" && !typing) step(undone, done);
  else if (e.key === "ArrowUp" && layer) moveLayer(layer, design.chosen - 1, null);
  else if (e.key === "ArrowDown" && layer) moveLayer(layer, design.chosen + 1, null);
  else return;
  e.preventDefault();
});
