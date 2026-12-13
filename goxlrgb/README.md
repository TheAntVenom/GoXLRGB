# GoXLRGB's app, service, Stream Deck plugin and installer

For what GoXLRGB is and how to install it, see the [main page](../.github/README.md).

| Folder | What's inside |
|---|---|
| `goxlrgb/` | The background service that makes the effects, and the `rgb` command. Python, with no extra packages |
| `window/` | The app and the effects creator. C# and WPF |
| `streamdeck/` | The Stream Deck plugin. C# |
| `setup/` | The installer and uninstaller. C# |
| `tests/` | Tests for all of it, against a fake utility. They never contact a real GoXLR |
| `docs/` | The README's pictures |

The service sends frames to the custom utility, which draws them. Only the service does that, so two effects can't fight over the lights. If it stops for any reason, the utility goes back to the profile's lighting after 2 seconds.

## Building

Needs Windows, [Python 3.12](https://www.python.org) and Pillow (`pip install pillow`). The C# parts use the compiler that comes with Windows.

```
powershell -ExecutionPolicy Bypass -File window\build.ps1
```

To run or pack it, there also has to be a `custom-utility` folder here:

1. Install the [GoXLR Utility 1.2.4](https://github.com/GoXLR-on-Linux/goxlr-utility/releases/tag/v1.2.4), and copy the `.exe` and `.dll` files from its folder (leaving out its uninstaller), plus `LICENSE` and `LICENSE-3RD-PARTY`.
2. Build the custom `goxlr-daemon.exe` as described in [LIVE_LIGHTING.md](../LIVE_LIGHTING.md), and replace the original with it.

Then pack `GoXLRGB-Setup.exe`. This also needs Visual Studio's C++ build tools.

```
python setup\pack.py
```

## Testing

Build the app first. Some tests open it, invisibly.

```
python -m unittest discover tests
```
