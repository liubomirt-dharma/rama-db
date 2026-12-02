"""Isolate the two leaf fans and backlight from the existing 584×390 artwork."""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SKY = (1, 48, 68)


def polygon(size, points):
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).polygon(points, fill=255)
    return mask


def build():
    original = Image.open(ASSETS / "rama-archer.webp").convert("RGB")
    assert original.size == (584, 390)
    fans = {
        "upper": [(0, 24), (118, 24), (118, 138), (89, 142), (64, 156),
                  (65, 171), (77, 185), (90, 197), (65, 191), (30, 191), (0, 192)],
        "lower": [(296, 389), (302, 350), (315, 313), (341, 300), (426, 299),
                  (437, 350), (432, 389)],
    }
    plate = Image.new("L", original.size)
    for name, points in fans.items():
        area = polygon(original.size, points)
        sprite = Image.new("RGBA", original.size)
        for x in range(area.getbbox()[0], area.getbbox()[2]):
            for y in range(area.getbbox()[1], area.getbbox()[3]):
                if not area.getpixel((x, y)):
                    continue
                rgb = original.getpixel((x, y))
                # Separate the turquoise ink from its near-uniform blue background.
                alpha = min(1, max(0, (rgb[1] - SKY[1] - 2) / 24))
                if alpha:
                    ink = tuple(max(0, min(255, round(bg + (c-bg)/alpha))) for c, bg in zip(rgb, SKY))
                    sprite.putpixel((x, y), (*ink, round(255*alpha)))
        sprite.save(ASSETS / f"rama-leaves-{name}.webp", quality=85, method=6)
        silhouette = sprite.getchannel("A").point(lambda a: 255 if a else 0)
        plate = ImageChops.lighter(plate, silhouette.filter(ImageFilter.MaxFilter(5)))
    sky = Image.new("RGBA", original.size, SKY)
    sky.putalpha(plate.filter(ImageFilter.GaussianBlur(.7)))
    sky.save(ASSETS / "rama-leaves-backdrop.webp", lossless=True, method=6)

    # Follow the golden tips above the crown. Keep the face and crown band outside the glow.
    tips = polygon(original.size, [(180, 111), (180, 39), (308, 38), (319, 98),
                                   (305, 91), (284, 72), (262, 64), (243, 64),
                                   (222, 73), (204, 90), (193, 108)])
    light = Image.new("L", original.size)
    for x in range(180, 320):
        for y in range(38, 112):
            r, g, b = original.getpixel((x, y))
            if tips.getpixel((x, y)):
                light.putpixel((x, y), max(0, min(255, 2*(r-b))))
    glow = Image.new("RGBA", original.size, (255, 225, 139))
    aura = ImageChops.add(light.filter(ImageFilter.GaussianBlur(2)),
                                 light.filter(ImageFilter.GaussianBlur(7)), scale=1.15)
    # Fade the light out before the crown band and forehead.
    for y in range(80, original.height):
        opacity = max(0, (92-y)/12)
        line = aura.crop((0,y,original.width,y+1)).point(lambda a: round(a*opacity))
        aura.paste(line, (0,y))
    glow.putalpha(aura)
    glow.save(ASSETS / "rama-rays.webp", lossless=True, method=6)


if __name__ == "__main__":
    build()
