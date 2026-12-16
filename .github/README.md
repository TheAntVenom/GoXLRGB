<div align="center">

<img src="../goxlrgb/docs/icon.png" width="96" alt="">

# GoXLRGB

**Live light effects for the full-size GoXLR.**

A custom build of the [GoXLR Utility](https://github.com/GoXLR-on-Linux/goxlr-utility), with the GoXLRGB app and a Stream Deck plugin included.

[![Download](https://img.shields.io/badge/Download-for%20Windows-FF4500?style=for-the-badge)](https://github.com/TheAntVenom/GoXLRGB/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-2b2b33?style=for-the-badge)](#license)
[![Based on GoXLR Utility 1.2.4](https://img.shields.io/badge/Based%20on-GoXLR%20Utility%201.2.4-2b2b33?style=for-the-badge)](https://github.com/GoXLR-on-Linux/goxlr-utility/releases/tag/v1.2.4)

<img src="../goxlrgb/docs/fire.gif" alt="The Fire effect moving across a picture of the GoXLR">

</div>

> [!NOTE]
> GoXLRGB is an unofficial beta. It isn't made, supported or endorsed by TC Helicon or the GoXLR Utility's developers.
> It includes AI-written code. Please report problems [here](https://github.com/TheAntVenom/GoXLRGB/issues), not to them.

## What you get

One installer sets up three things that work together:

| | |
|---|---|
| **Custom GoXLR Utility** | Everything the original does, from mixing and routing to sampling and effects, plus the ability to show live lighting. |
| **GoXLRGB** | The app where you choose, adjust and create effects. |
| **Stream Deck plugin** | Optional buttons for your effects. |

Your GoXLR profiles are never changed. Stop an effect, or close GoXLRGB's service, and your profile's lighting comes back.

## The app

<img src="../goxlrgb/docs/app.png" alt="GoXLRGB's window, with a list of effects, a live picture of the GoXLR, and color, speed and brightness controls">

- **Five effects to start with:** Flicker, Fire, Rainbow wave, Snake and Color mash.
- **Adjust them as they play:** color, speed, brightness, and how often the lights update.
- **See what's muted or selected:** those buttons can stand out in a color and strength you choose for each effect, look the way they do in your profile, or blend in.
- **Play Snake** on the faders.
- **Start with Windows,** so your effect comes back by itself.

## Make your own effects

<img src="../goxlrgb/docs/creator.png" alt="The effects creator, with layers on the left, the GoXLR in the middle, and the chosen layer's settings on the right">

- **Stack layers** of 15 looks, from Solid, Wave and Fire to Strobe, Plasma, Ripple, Rain and Fireflies.
- **Choose exactly which lights** each layer uses, down to single fader lights.
- **See it live** on your GoXLR as you edit.
- **Make variations** with Save as new, which keeps the original.
- **Press Surprise me** for a random effect, name included.
- **Share effects as text** that anyone can paste into their own copy.

## Stream Deck

<img src="../goxlrgb/docs/streamdeck.png" alt="Stream Deck buttons for effects, on and off, next effect, color and brightness">

Play an effect, turn effects on or off, skip to the next one, change the color or brightness, or open the app. Your own effects work too. Needs Stream Deck 6.4 or newer.

## Install

**You'll need:**
- A **full-size GoXLR**. Effects don't work on the GoXLR Mini yet.
- **Windows 10 or 11**, 64-bit. There's also an [experimental Linux version](#linux-experimental).
- The **GoXLR's driver**. You already have it if you use the GoXLR Utility or the official GoXLR App. Otherwise, the GoXLR Utility's [README](../README.md#downloads) links to it.

**Then:**
1. Download `GoXLRGB-Setup.exe` from [Releases](https://github.com/TheAntVenom/GoXLRGB/releases).
2. Close the official GoXLR App if it's running, as only one program can control the GoXLR at a time. The installer closes the original GoXLR Utility for you.
3. Run the installer. Sound from your GoXLR cuts out for a few seconds while the utility restarts.

> [!IMPORTANT]
> The installer isn't signed, so Windows may say it's from an unknown publisher. If you downloaded it from this page and want to continue, choose **More info**, then **Run anyway**. Each release lists the file's SHA-256, so you can check that yours matches.

On Windows 10, the utility's window may also need Microsoft's free [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). Windows 11 already has it.

**To update,** run the newer installer. Your effects and settings stay.

**To remove it,** uninstall GoXLRGB in Windows Settings. It can put the original GoXLR Utility back for you, if you have it installed.

## Linux (experimental)

The effects, the creator and the custom utility also run on Linux. The app is a page in your browser that looks and works like the Windows one. There's no Stream Deck plugin.

> [!WARNING]
> So far this has only run in an Ubuntu 24.04 virtual machine. It lit a real full-size GoXLR correctly there, with more small hitches than on Windows. The virtual machine hitches by itself too, so nobody knows yet how smooth it is on a real Linux PC. The tray icon and starting when you log in haven't been tried on a normal desktop either.

It needs 64-bit **Ubuntu 24.04, Linux Mint 22, Debian 13 or newer**. Only Ubuntu has been tried.

1. Download the `.deb` from the pre-release on the [Releases](https://github.com/TheAntVenom/GoXLRGB/releases) page.
2. Install it from the folder you downloaded it to: `sudo apt install ./goxlrgb_0.9.1_amd64.deb`
3. Quit the original GoXLR Utility if it's running. It stays installed, but only one can run at a time.
4. Open **GoXLRGB** from your applications menu, and press **Start it**.

The same commands work as on Windows, for example `goxlrgb play fire --color blue`. `sudo apt remove goxlrgb` removes it and keeps your effects.

If you try it, please [say how it went](https://github.com/TheAntVenom/GoXLRGB/issues/new?template=linux.yml), and whether the effects look smooth.

## Firmware

| Firmware | Effects |
|---|---|
| 1.5.1.901 | Tested |
| Other versions from 1.3.40 | Should work, but untested. GoXLRGB asks before trying. |
| Older than 1.3.40 | Not supported, as the lights use a different format |

If you have an untested version, please [report how it went](https://github.com/TheAntVenom/GoXLRGB/issues/new?template=firmware.yml), even if everything works.

## Questions

<details>
<summary><b>Does this replace the GoXLR Utility?</b></summary>

While you use it, yes. Only one utility can run at a time, so GoXLRGB's custom build runs instead of the original. The original stays installed, and your profiles and settings work in both.
</details>

<details>
<summary><b>Can it affect my audio?</b></summary>

Lighting and audio controls share the same connection to the GoXLR. In a 10-minute test at 30 updates a second, there were no errors or audio problems. The default is 15, and you can go down to 5 for even less traffic.
</details>

<details>
<summary><b>Does it work on Linux or macOS?</b></summary>

There's an [experimental Linux version](#linux-experimental). There isn't one for macOS.
</details>

<details>
<summary><b>Can I control it from scripts?</b></summary>

Yes. In the folder GoXLRGB is installed in (`%LOCALAPPDATA%\Programs\GoXLRGB`):

```
.\rgb play fire --color blue
.\rgb play "My effect" --speed 0.5
.\rgb set --brightness 40
.\rgb stop
```

`.\rgb --help` lists everything. Programs can also send their own frames to the custom utility, as described in [LIVE_LIGHTING.md](../LIVE_LIGHTING.md).
</details>

## Building it yourself

The changes to the utility are described in [LIVE_LIGHTING.md](../LIVE_LIGHTING.md), and everything else is in [`goxlrgb/`](../goxlrgb), which has [its own build notes](../goxlrgb/README.md).

## Credits

GoXLRGB is a fork of the **[GoXLR Utility](https://github.com/GoXLR-on-Linux/goxlr-utility)** by Craig McLure, Nathan Adams and its [contributors](https://github.com/GoXLR-on-Linux/goxlr-utility/graphs/contributors). They did the hard part: working out how to control the GoXLR, and building a full replacement for the official app. This fork is based on version 1.2.4, and the [original README](../README.md) is still here. If you find their work useful, consider [supporting it](https://ko-fi.com/frostycoolslug).

The original project doesn't accept AI-written code, so please don't submit anything from this fork there.

## License

[MIT](../goxlrgb/LICENSE) for GoXLRGB, and [MIT](../LICENSE) for the GoXLR Utility. The installer also includes a few other components, [listed here](../goxlrgb/LICENSES-BUNDLED.md).

GoXLR and TC Helicon are trademarks of their owners, used here only to say what this works with.
