# GoXLRGB: GoXLR Utility with live lighting

A modified version of the [GoXLR Utility](https://github.com/GoXLR-on-Linux/goxlr-utility), based on
v1.2.4, with one addition: another program can draw on every light, many times a second.

The live lighting code was written with AI. The original project doesn't accept AI-written code, so
**don't submit it there**.

## Updating

This keeps the original project's history, so a new release can be merged in:

```
git remote add upstream https://github.com/GoXLR-on-Linux/goxlr-utility.git
git fetch upstream --tags
git merge <new version tag>
```

Then run the tests below, and try it on the device before relying on it.

## The command

Send this to the normal API (`POST /api/command` or the websocket):

```json
{"SetLiveLighting": ["<serial>", {
  "faders": {"A": ["FF0000", "... 15 colours, bottom to top"]},
  "buttons": {"Fader1Mute": "FF0000"},
  "encoders": {"Pitch": ["unlit ring", "lit ring", "knob"]},
  "simple": {"Accent": "FF0000", "Scribble1": "FF0000"},
  "cover_lit_buttons": false
}]}
```

- Everything is optional. Lights left out keep the profile's colours.
- Send `null` instead of a frame to stop. It also stops if no frame arrives for 2 seconds.
- The profile is never changed.
- `cover_lit_buttons` also draws over muted and selected buttons, which hides what's muted.
- It's refused while a GoXLR is starting up: until it has answered quickly for a second, or for 20 seconds
  at most. The error says "starting up", so try again soon.
- It's refused for 10 seconds after Windows says it's going to sleep, and during shutdown and firmware
  updates.
- On Windows, the utility asks to hear about a shutdown before most programs, so it can put the profile's lighting
  back in time. The GoXLR has its own power, so it would otherwise keep showing the last frame.
- A frame takes about 24 ms, so 30 a second is a sensible limit.
- It needs a full size GoXLR with firmware 1.3.40 or newer, as older ones have another colour format. It was only
  tested on 1.5.1.901, so please warn people who have another version.

Most of the code is in `daemon/src/live_lighting.rs`, and `set_live_lighting` in `daemon/src/device.rs`.

## The GoXLRGB button

`daemon/web-content/goxlrgb.js` adds a button after Help on the System tab, and `index.html` loads it. The other web files
are untouched, so when updating them, keep `goxlrgb.js` and its line in `index.html`. The button sends
`{"Daemon": "OpenLighting"}`, which opens `GoXLRGB.exe` from the utility's folder or the one above it.

For Linux, see [GoXLRGB's build notes](goxlrgb/README.md#building-for-linux).

## Building on Windows

Needs Rust and the Visual Studio C++ build tools.

```
mkdir target\release\build\examples
cargo test --release --locked --workspace --all-features
cargo build --release --locked --all-features -p goxlr-daemon
```

The first line works around `tolk-sys` (speech) failing with "The system cannot find the path
specified" on newer versions of Cargo. If `CARGO_TARGET_DIR` is set, make the folder there instead.

The tests use a simulated GoXLR and never contact a real one. Only run one copy of the utility at a
time.

The GitHub build only runs when started by hand, because the original one builds for three systems on
every push.
