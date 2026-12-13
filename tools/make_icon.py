"""Генерация assets/clicky.ico — синий напарник с глазками, как в трее."""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "clicky.ico"


def draw_buddy(size: int) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = size * 0.06
    draw.ellipse([margin, margin, size - margin, size - margin], fill=(46, 100, 214, 255))
    draw.ellipse([size * 0.18, size * 0.10, size * 0.82, size * 0.52], fill=(120, 175, 255, 110))
    eye_radius = max(1.0, size * 0.055)
    eye_y = size * 0.42
    for eye_x in (size * 0.37, size * 0.63):
        draw.ellipse([eye_x - eye_radius, eye_y - eye_radius,
                      eye_x + eye_radius, eye_y + eye_radius], fill=(255, 255, 255, 240))
    smile_width = max(1, size // 40)
    draw.arc([size * 0.35, size * 0.50, size * 0.65, size * 0.66],
             start=20, end=160, fill=(255, 255, 255, 230), width=smile_width)
    return image


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    base = draw_buddy(256)
    base.save(OUT, format="ICO", sizes=[(s, s) for s in sizes])
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
