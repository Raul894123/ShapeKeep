"""python compose_page.py shots_folder report.json docs_folder: the pictures for the README from render_page.py's shots."""
import json, os, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont
shots, report_path, out = sys.argv[1:4]
report = json.load(open(report_path, encoding="utf8"))["report"]
FONT, BOLD = "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"
def font(size, bold=False): return ImageFont.truetype(BOLD if bold else FONT, size)
def ru(n): return f"{n:,}".replace(",", "\u202f")
def pct(x): return f"{x * 100:.3f}".rstrip("0").rstrip(".").replace(".", ",") + "%"

def background(w, h):
    top, bottom = (22, 24, 33), (38, 42, 58)
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h; d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return img

def card(canvas, shot, box, title, lines, accent):
    x, y, w, h = box
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    d.rounded_rectangle([x, y, x + w, y + h], 26, fill=(255, 255, 255, 14), outline=(255, 255, 255, 30), width=2)
    canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), layer).convert("RGB"))
    im = Image.open(os.path.join(shots, shot)).convert("RGBA")
    im = im.crop(im.getchannel("A").getbbox())
    area_w, area_h = w - 80, h - 210
    scale = min(area_w / im.width, area_h / im.height); im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
    pad = 50
    alpha = Image.new("L", (im.width + 2 * pad, im.height + 2 * pad), 0); alpha.paste(im.getchannel("A").point(lambda a: int(a * 0.5)), (pad, pad))
    shadow = Image.new("RGBA", alpha.size, (0, 0, 0, 255)); shadow.putalpha(alpha.filter(ImageFilter.GaussianBlur(20)))
    px, py = x + (w - im.width) // 2, y + 40 + (area_h - im.height) // 2
    canvas.paste(shadow, (px - pad + 8, py - pad + 22), shadow); canvas.paste(im, (px, py), im)
    d = ImageDraw.Draw(canvas)
    up = 30 * max(0, len(lines) - 2)  # room for a third line
    d.rounded_rectangle([x + 28, y + h - 128 - up, x + 34, y + h - 70 - up], 3, fill=accent)
    d.text((x + 50, y + h - 134 - up), title, font=font(34, True), fill=(240, 242, 248))
    for i, line in enumerate(lines):
        d.text((x + 50, y + h - 86 - up + i * 30), line, font=font(24), fill=(170, 176, 192))

shape, inp = report["shape"], report["input"]
hero = background(1920, 760)
cards = [("original.png", "Было", [f"{ru(inp['tris'])} треугольников", "плотная сетка, как у нейросетей"], (235, 87, 87)),
         ("lod0_wire.png", "Стало", [f"{ru(shape['topology']['faces'])} квадов ({shape['topology']['quad_pct']:.1f}%)".replace(".", ","), f"форма отклонилась на {pct(shape['worst_p95'])}"], (64, 140, 255)),
         ("result.png", "С текстурами", ["цвет, нормали и AO", "перенесены автоматически"], (72, 200, 130))]
for i, (shot, title, lines, accent) in enumerate(cards):
    card(hero, shot, (40 + i * 620, 40, 600, 680), title, lines, accent)
hero.save(os.path.join(out, "hero.png"), optimize=True)

lods = background(1920, 640)
topo = shape["topology"]
levels = [("lod0_wire.png", "LOD0", [f"{ru(topo['tris'])} треугольников", f"({ru(topo['faces'])} квадов)", f"отклонение {pct(shape['worst_p95'])}"])] + [
    (f"lod{l['level']}_wire.png", f"LOD{l['level']}", [f"{ru(l['tris'])} треугольников", "", f"отклонение {pct(l['worst_p95'])}"]) for l in report["lods"]]
for i, (shot, title, lines) in enumerate(levels):
    card(lods, shot, (30 + i * 470, 30, 450, 580), title, [l for l in lines if l], (64, 140, 255))
lods.save(os.path.join(out, "lods.png"), optimize=True)
print("PAGE", os.listdir(out))

# Banner: the result cut in two, wireframe on the left half, textured on the right, with the name beside it.
banner = background(1920, 520)
d = ImageDraw.Draw(banner)
import numpy as np
yy, xx = np.mgrid[0:520, 0:1920]
glow = np.exp(-(((xx - 1420) / 620.0) ** 2 + ((yy - 260) / 420.0) ** 2))[..., None] * 0.55
base = np.asarray(banner, dtype=np.float64)
banner = Image.fromarray((base * (1 - glow) + np.array([40, 82, 160]) * glow).astype(np.uint8))
wire = Image.open(os.path.join(shots, "lod0_wire.png")).convert("RGBA"); color = Image.open(os.path.join(shots, "result.png")).convert("RGBA")
box = wire.getchannel("A").getbbox(); wire, color = wire.crop(box), color.crop(box)
scale = 470 / wire.height; size = (int(wire.width * scale), 470)
wire, color = wire.resize(size, Image.LANCZOS), color.resize(size, Image.LANCZOS)
mask = Image.new("L", size, 0); ImageDraw.Draw(mask).polygon([(size[0] * 0.56, 0), (size[0], 0), (size[0], size[1]), (size[0] * 0.44, size[1])], fill=255)
split = wire.copy(); split.paste(color, (0, 0), Image.composite(color.getchannel("A"), Image.new("L", size, 0), mask))
x0 = 1420 - size[0] // 2
banner.paste(split, (x0, 25), split)
d = ImageDraw.Draw(banner)
d.line([(x0 + size[0] * 0.56, 25), (x0 + size[0] * 0.44, 25 + size[1])], fill=(255, 255, 255), width=3)
d.text((110, 130), "ShapeKeep", font=font(118, True), fill=(245, 247, 252))
d.text((116, 285), "Бесплатная ретопология для Blender", font=font(42), fill=(200, 208, 225))
d.text((116, 345), "Тяжёлая модель из нейросети → лёгкая, с квадами,", font=font(30), fill=(150, 158, 178))
d.text((116, 385), "текстурами, LOD и ригом. Форма проверяется.", font=font(30), fill=(150, 158, 178))
banner.save(os.path.join(out, "banner.png"), optimize=True)
print("PAGE banner")
