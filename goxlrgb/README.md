# GoXLRGB's app, service, Stream Deck plugin and installer

For what GoXLRGB is and how to install it, see the [main page](../.github/README.md).

| Folder | What's inside |
|---|---|
| `goxlrgb/` | The background service that makes the effects, and the `rgb` command. Python, with no extra packages |
| `goxlrgb/web/` | The app and the effects creator for Linux: a web page that the service shows |
| `window/` | The app and the effects creator for Windows. C# and WPF |
| `streamdeck/` | The Stream Deck plugin. C# |
| `setup/` | The installer and uninstaller for Windows. C# |
| `linux/` | The Linux package |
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

## Building for Linux

Needs Ubuntu 24.04, or something similar and at least as new. In the folder above this one:

```
sudo apt install build-essential pkg-config libdbus-1-dev libspeechd-dev libpulse0 libclang-dev rustup
rustup default stable
cargo build --release
python3 goxlrgb/linux/pack.py
```

That makes `goxlrgb_<version>_amd64.deb` in this folder. Its app is a page at `http://127.0.0.1:14565`, which only this PC can open. Requests to it need a key, so other websites and other users can't control the lights.

## Testing

On Windows, build the app first. Some tests open it, invisibly. Tests that only work on Windows need leaving out on Linux: `python3 -m unittest discover tests -p "test_[gl]*.py"`.

```
python -m unittest discover tests
```
