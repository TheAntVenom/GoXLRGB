"""Draws icon.ico: three lit faders on a dark plate. Needs Pillow. Usage: python window/icon.py"""
import colorsys
import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
# Each fader: across, how far up its cap is, and its hues from bottom to top.
FADERS = ((0.25, 0.38, (0.0, 0.1)), (0.5, 0.7, (0.36, 0.52)), (0.75, 0.52, (0.62, 0.82)))


def draw(size):
    big = size * 8
    plate = Image.new("RGBA", (big, big))
    ImageDraw.Draw(plate).rounded_rectangle((0, 0, big - 1, big - 1), big * 0.21, (20, 20, 26, 255))
    lights = Image.new("RGBA", (big, big))
    pen = ImageDraw.Draw(lights)
    top, bottom = 0.14, 0.86
    count = 4 if size < 24 else 5 if size < 48 else 7  # fewer, bigger lights when it's tiny
    wide = 0.095 if size < 48 else 0.085
    step = (bottom - top) / count
    for x, up, hues in FADERS:
        for i in range(count):
            hue = hues[0] + (hues[1] - hues[0]) * i / (count - 1)
            lit = (i + 0.5) / count <= up
            color = colorsys.hsv_to_rgb(hue, 0.9, 1) if lit else (0.2, 0.2, 0.24)
            y = bottom - i * step
            pen.rounded_rectangle([v * big for v in (x - wide, y - step * 0.74, x + wide, y)], big * 0.018,
                                  tuple(round(255 * c) for c in color) + (255,))
    glow = lights.filter(ImageFilter.GaussianBlur(big * 0.035))
    glow.putalpha(glow.getchannel("A").point(lambda a: a * 0.55))
    image = Image.alpha_composite(Image.alpha_composite(plate, glow), lights)
    pen = ImageDraw.Draw(image)
    for x, up, _ in FADERS:
        y = bottom - (bottom - top) * up
        high = 0.075 if size < 24 else 0.06
        pen.rounded_rectangle([v * big for v in (x - wide - 0.02, y - high, x + wide + 0.02, y + high)], big * 0.025,
                              (240, 240, 245, 255))
    return image.resize((size, size), Image.LANCZOS)


def main():
    pictures = []
    for size in SIZES:
        data = io.BytesIO()
        draw(size).save(data, "PNG")
        pictures.append(data.getvalue())
    offset, header, body = 6 + 16 * len(SIZES), struct.pack("<3H", 0, 1, len(SIZES)), b""
    for size, data in zip(SIZES, pictures):
        header += struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    Path(__file__).with_name("icon.ico").write_bytes(header + body)


if __name__ == "__main__":
    main()
