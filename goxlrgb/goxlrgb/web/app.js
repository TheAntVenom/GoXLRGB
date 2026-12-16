// GoXLRGB's page. It only shows and changes settings: effects play in the background service.
"use strict";

let look = null, offers = null, now = null;  // what there is, what the creator offers, and what's happening
let key = null, session = null, playing = false, gaming = false, effect = "", shownLit = "", shownTitles = "";
let problem = "", problemUntil = 0, askedFirmware = "", fix = "", system = "Linux", canStart = false;
const GREY = "#6a6a77", GREEN = "#35d07f", AMBER = "#ffb020";
const BAD_CODE = "A color code has 6 letters or numbers, like #FF8800";

// ------------------------------------------------ small helpers

const $ = id => document.getElementById(id);
const make = (tag, values = {}, ...children) => { const made = Object.assign(document.createElement(tag), values); made.append(...children); return made; };
const press = (button, on) => button.setAttribute("aria-pressed", on);
const strip = colors => make("span", { className: "strip" }, ...colors.map(color => { const part = make("i"); part.style.background = "#" + color; return part; }));
const isCode = code => /^[0-9a-f]{6}$/i.test(code);
const typed = input => input.value.trim().replace(/^#/, "").toUpperCase();
const focused = element => document.activeElement === element;
const rgb = hex => [0, 2, 4].map(i => parseInt(hex.slice(i, i + 2), 16));
const hexOf = parts => parts.map(part => Math.max(0, Math.min(255, Math.floor(part))).toString(16).padStart(2, "0")).join("").toUpperCase();

// The slider covers 0.1 to 5, with more room for the slow end.
const toSpeed = position => { const v = 0.1 * 50 ** position; return v < 1 ? Math.round(v * 100) / 100 : Math.round(v * 10) / 10; };
const fromSpeed = speed => Math.log(speed / 0.1) / Math.log(50);

// ------------------------------------------------ talking to the service

const waiting = [];
let sending = false;

function post(path, data) {
  return fetch(path, { method: "POST", body: JSON.stringify(data), headers: { "Content-Type": "application/json", "X-GoXLRGB-Key": key || "" } });
}

// Answers come in the order things were asked. Errors are shown, and the answer is null.
function ask(command, details = {}) {
  return new Promise(done => {
    const last = waiting[waiting.length - 1];
    const same = last && !last.sent && last.command === command &&
      (command === "preview" || command === "set" && Object.keys(last.details.change).join() === Object.keys(details.change).join());
    if (same) { last.details = details; last.done.push(done); }  // while a slider moves, only its latest position matters
    else waiting.push({ command, details, done: [done] });
    send();
  });
}

async function send() {
  if (sending || !waiting.length || !session) return;
  sending = true;
  const item = waiting[0];
  item.sent = true;
  let reply = null;
  try {
    const response = await post("/ask", { ...item.details, command: item.command, session });
    reply = await response.json();
    if (reply.error) { if (response.ok) showProblem(reply.error); reply = null; }
  } catch { showProblem("The background service isn't answering"); }
  waiting.shift();
  sending = false;
  for (const done of item.done) done(reply);
  send();
}

const change = values => ask("set", { change: values });

async function listen() {
  while (true) {
    try {
      const response = await post("/live", {});
      if (response.status === 403) { $("locked").hidden = false; return; }
      let text = "";
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      for (let part = await reader.read(); !part.done; part = await reader.read()) {
        const lines = (text + part.value).split("\n");
        text = lines.pop();
        // If the page fell behind, only the latest status matters.
        const all = lines.map(line => JSON.parse(line)), newest = all.filter(line => line.status).pop();
        for (const line of all) if (!line.status || line === newest) hear(line);
      }
    } catch (error) { if (!(error instanceof TypeError)) console.error(error); }
    session = null;
    for (const item of waiting.splice(sending ? 1 : 0)) for (const done of item.done) done(null);
    showProblem("The background service isn't answering");
    device.show(null, null, null);
    await new Promise(done => setTimeout(done, 1500));
  }
}

function hear(line) {
  if (line.session) {
    session = line.session; system = line.system; canStart = line.can_start;
    problem = "";
    showStartup(line.startup);
    if (line.startup.on && line.startup.in_the_way) offerToRemoveOriginal();  // an update may put it back
    ask("visible", { on: !document.hidden });
    showOffers(line.creator);
  } else if (line.look) {
    // An update. Reload for the new page, unless that would lose something.
    if (look && look.code !== line.look.code && !design) { location.reload(); return; }
    showLook(line.look);
  } else showStatus(line.status);
}

// The browser's color picker. It changes the light while you choose.
let picked = null;
function pickColor(code, use) {
  picked = use;
  $("picker").value = "#" + (isCode(code) ? code.toLowerCase() : "ffffff");
  $("picker").click();
}
$("picker").addEventListener("input", () => picked?.($("picker").value.slice(1).toUpperCase()));

// The highlights follow the effect's color.
function accent([r, g, b]) {
  if (Math.max(r, g, b) - Math.min(r, g, b) < 110) [r, g, b] = [0xd8, 0xdc, 0xe6];  // a mix of colors has no highlight of its own
  const { style } = document.documentElement;
  style.setProperty("--accent", `rgb(${r} ${g} ${b})`);
  style.setProperty("--on-accent", 0.3 * r + 0.59 * g + 0.11 * b > 140 ? "#000" : "#fff");
  style.setProperty("--chosen", `rgb(${22 + r / 12} ${22 + g / 12} ${26 + b / 12})`);
}

// Which option was chosen, or -1. The first one stands out, unless it's a list. Without a list, the last one cancels.
// With text, even an empty one, there's a box to copy from or paste into.
let choosing = Promise.resolve();
function choose(title, message, options, { list = false, text = null } = {}) {
  const show = () => new Promise(done => {
    const dialog = $("dialog"), [heading, words, area, buttons] = dialog.children;
    let chosen = -1;
    heading.textContent = title; words.textContent = message;
    area.hidden = text === null; area.value = text || "";
    buttons.className = list ? "list" : "";
    buttons.replaceChildren(...options.map((option, i) => make("button", {
      textContent: option, className: i || list ? "" : "main",
      onclick() { chosen = !list && i === options.length - 1 ? -1 : i; dialog.close(); },
    })));
    if (list) buttons.append(make("button", { textContent: "Cancel", onclick() { dialog.close(); } }));
    dialog.onclose = () => done(chosen);
    dialog.showModal();
    (text === null ? buttons.firstChild : area).focus();
    area.select();
  });
  return choosing = choosing.then(show);
}

// ------------------------------------------------ showing what the service says

function showLook(value) {
  look = value;
  const titles = JSON.stringify(look.effects.map(e => [e.name, e.title]));
  if (titles !== shownTitles) {
    shownTitles = titles;
    $("effects").replaceChildren(...look.effects.map(e => {
      const card = make("button", { className: "card", onclick: () => change({ effect: e.name, playing: true }) }, make("span", { className: "name", textContent: e.title }), strip(e.sample));
      card.dataset.name = e.name;
      return card;
    }));
    $("swatches").replaceChildren(...look.swatches.map(s => {
      const swatch = make("button", { title: s.name, ariaLabel: s.name, onclick: () => change({ color: s.name }) });
      swatch.style.background = "#" + s.hex;
      swatch.dataset.hex = s.hex;
      return swatch;
    }));
  } else look.effects.forEach((e, i) => $("effects").children[i].lastChild.replaceWith(strip(e.sample)));
  showSwatches();
}

let held = false;  // don't fight whoever is dragging a slider
addEventListener("pointerdown", e => held = e.target.type === "range");
for (const end of ["pointerup", "pointercancel", "blur"]) addEventListener(end, () => held = false);

function showStatus(s) {
  if (!look) return;
  now = s;
  playing = s.playing;
  gaming = !!s.game;
  if (!document.hidden) device.show(s.frame, s.channels, s.volumes);
  if (s.previews) showPreviews(s.previews);
  if (!design) accent(gaming ? [0x35, 0xd0, 0x7f] : rgb(s.main));

  for (const card of $("effects").children) press(card, card.dataset.name === s.effect && !gaming);
  const chosen = look.effects.find(e => e.name === s.effect) || {};
  $("colorPart").hidden = !chosen.colorable;
  $("editEffect").hidden = !chosen.own;
  $("noColor").hidden = chosen.colorable || chosen.own;
  $("ownColors").hidden = !s.hex;
  for (const swatch of $("swatches").children) press(swatch, swatch.dataset.hex === s.hex);
  if (!focused($("hex"))) $("hex").value = s.hex && "#" + s.hex;
  if (!waiting.length && !held) {
    // Only when it's a different setting, so rounding doesn't nudge the slider.
    if (effect !== s.effect || Math.abs(toSpeed(+$("speed").value) - s.speed) > 0.001) $("speed").value = fromSpeed(s.speed);
    $("brightness").value = s.brightness;
    $("updates").value = s.updates;
    $("litStrength").value = s.lit_strength;
    document.querySelector(`[name=mutes][value=${s.mutes}]`).checked = true;
    showNumbers();
  }
  effect = s.effect;
  shownLit = s.lit_color;
  $("litPart").hidden = s.mutes !== "join";
  press($("litAuto"), !shownLit); press($("litOwn"), !!shownLit);
  $("litColorPart").hidden = !shownLit;
  $("litShown").style.background = shownLit && "#" + shownLit;
  if (!focused($("litHex"))) $("litHex").value = shownLit && "#" + shownLit;

  $("play").textContent = gaming ? "Quit game" : playing ? "Stop" : "Play";
  $("playSnake").textContent = gaming ? "Quit Snake" : "Play Snake yourself";
  $("stageTitle").textContent = gaming ? "Snake   ·   eaten: " + s.game.score : "Live on your GoXLR";
  $("hint").textContent = gaming ? s.game.paused ? "Paused. Press an arrow to carry on." : "Arrows steer, Space pauses, + and − change the speed, Esc quits. Mutes are hidden while you play."
    : playing ? "Stopping brings your profile's lighting back." : "Your profile's lighting is showing.";
  showState(s);
}

function showState(s) {
  let stuck = s.state.startsWith("waiting: ");
  let text = stuck ? s.state.slice(9) : s.state.startsWith("paused") ? "Paused while another program uses the lights"
    : s.state === "playing" ? design ? "Playing on your GoXLR as you edit" : "Playing on your GoXLR" : "Stopped";
  if (problem && Date.now() < problemUntil) { text = problem; stuck = true; } else problem = "";
  if ($("state").textContent !== text) $("state").textContent = text;
  $("dot").style.background = stuck ? AMBER : s.state === "playing" ? GREEN : GREY;
  const unknown = s.state.includes("Untested firmware");
  fix = s.state.includes("Utility isn't running") && canStart ? "start" : unknown ? "firmware" : s.untested ? "report" : "";
  $("fixIt").textContent = fix === "start" ? "Start it" : fix === "firmware" ? "More…" : "How is it working?";
  $("fixIt").hidden = !fix;
  if (unknown && askedFirmware !== s.firmware) { askedFirmware = s.firmware; askFirmware(); }
  $("rate").textContent = s.state.includes("isn't the custom one") ? "Quit it from its tray icon, then start the custom one."
    : s.untested ? "Untested firmware " + s.firmware : s.fps > 0 ? Math.round(s.fps) + " updates a second" : "";
}

function showProblem(text) {
  problem = text;
  problemUntil = Date.now() + 4000;
  $("state").textContent = text;
  $("dot").style.background = AMBER;
  $("rate").textContent = "";
}

function showNumbers() {
  $("speedText").textContent = toSpeed(+$("speed").value) + "×";
  $("brightnessText").textContent = $("brightness").value + "%";
  $("updatesText").textContent = $("updates").value;
  $("litStrengthText").textContent = $("litStrength").value + "%";
}

// ------------------------------------------------ doing what you ask

function slide(id, use) { $(id).addEventListener("input", () => { showNumbers(); use(+$(id).value); }); }
slide("speed", v => change({ speed: toSpeed(v) }));
slide("brightness", v => change({ brightness: v }));
slide("updates", v => change({ updates: v }));
slide("litStrength", v => change({ lit_strength: v }));
for (const radio of document.getElementsByName("mutes")) radio.addEventListener("change", () => change({ mutes: radio.value }));

// Enter or leaving the box uses the code.
function codeBox(input, use) {
  input.addEventListener("change", () => { const code = typed(input); if (isCode(code)) use(code); else if (code) showProblem(BAD_CODE); });
}
codeBox($("hex"), code => change({ color: "#" + code }));
codeBox($("litHex"), code => change({ lit_color: "#" + code }));
$("pick").onclick = () => pickColor(now.hex || now.main, code => change({ color: "#" + code }));
$("ownColors").onclick = () => change({ color: "default" });
$("litPick").onclick = () => pickColor(shownLit, code => change({ lit_color: "#" + code }));
$("litAuto").onclick = () => change({ lit_color: "default", lit_strength: 100 });
$("litOwn").onclick = () => { if (!shownLit) change({ lit_color: "#000000", lit_strength: 50 }); };
$("play").onclick = () => gaming ? ask("game", { on: false }) : change({ playing: !playing });
$("playSnake").onclick = () => { ask("game", { on: !gaming }); document.activeElement.blur(); };
$("fixIt").onclick = async () => {
  if (fix === "firmware") askFirmware();
  else if (fix === "report") report();
  else if (await ask("utility")) showProblem("Starting the GoXLR Utility…");
};

const GAME_KEYS = { ArrowUp: "up", w: "up", ArrowDown: "down", s: "down", ArrowLeft: "left", a: "left", ArrowRight: "right", d: "right",
  " ": "pause", "+": "faster", "=": "faster", "-": "slower", Escape: "quit" };
addEventListener("keydown", e => {
  const pressed = GAME_KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (!gaming || !pressed || e.ctrlKey || e.altKey || e.metaKey) return;
  e.preventDefault();  // so arrows and Space don't also move sliders and press buttons
  if (!e.repeat) ask("key", { key: pressed });
}, true);

async function askFirmware() {
  const { firmware } = now;
  const message = `Your GoXLR has firmware ${firmware}. So far, GoXLRGB has only been tested on 1.5.1.901.\n\n` +
    "It will probably work, as it uses the same lighting commands as the GoXLR Utility, but nobody has checked. If the lights look wrong, press Stop to go back to your profile's lighting. If that doesn't help, unplug the GoXLR and plug it back in.\n\n" +
    "Either way, please report how it went, so this version can be marked as tested or fixed.";
  if (await choose("Untested firmware", message, ["Try it", "Not now"]) === 0) change({ firmware });
}

async function report() {
  const details = `GoXLRGB ${look.version}, firmware ${now.firmware}, ${system}`;
  const message = `Does everything light up the way the picture shows? Whether it works or not, a report helps everyone with firmware ${now.firmware}.\n\n` +
    `This opens GoXLRGB's page on GitHub, where you need an account. It fills in these details, and nothing is sent until you press the button there:\n${details}`;
  if (await choose("How is it working?", message, ["Open the report page", "Close"]) === 0)
    open("https://github.com/TheAntVenom/GoXLRGB/issues/new?template=firmware.yml&details=" + encodeURIComponent(details), "_blank", "noopener");
}

function showStartup(starting) { $("startup").checked = starting.on; }

async function switchStartup(on, replace = false) {
  const starting = await ask("startup", { on, replace });
  if (!starting) { $("startup").checked = !on; return; }
  showStartup(starting);
  if (on && starting.in_the_way) offerToRemoveOriginal();
}
$("startup").addEventListener("change", () => switchStartup($("startup").checked));

async function offerToRemoveOriginal() {
  const message = "The original GoXLR Utility is set to start when you log in. Only one utility can run at a time, and your effects need the custom one.\n\n" +
    "Remove the original from startup, and start the custom one instead? The original stays installed.";
  if (await choose("Start when you log in", message, ["Remove from startup", "Not now"]) === 0) switchStartup(true, true);
}

// ------------------------------------------------ starting

document.addEventListener("visibilitychange", () => { if (session) ask("visible", { on: !document.hidden }); });

async function enter() {
  // The address has a code that works once. It's traded for the key, which this page remembers.
  const code = location.hash.slice(1);
  key = localStorage.getItem("key");
  if (code) {
    history.replaceState(null, "", "/");
    try {
      const response = await post("/open", { code });
      if (response.ok) localStorage.setItem("key", key = (await response.json()).key);
    } catch { /* listen() keeps trying */ }
  }
  listen();
}
addEventListener("hashchange", () => location.reload());
enter();
