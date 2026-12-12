"""Render PNG branding with Pillow; source artwork: docs/assets/clearheat-icon.svg."""

from pathlib import Path

from PIL import Image, ImageDraw

BRAND = Path(__file__).resolve().parents[1] / "custom_components/clear_heat/brand"


def render(size: int, output: Path) -> None:
    scale = 4
    image = Image.new("RGBA", (256 * scale, 256 * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def box(points):
        return tuple(round(value * scale) for value in points)

    draw.rounded_rectangle(box((0, 0, 256, 256)), radius=52 * scale, fill="#20282c")
    for y in (83, 177):
        draw.line(box((57, y, 199, y)), fill="#b77826", width=12 * scale)
    for x in (54, 108):
        draw.rounded_rectangle(
            box((x, 64, x + 34, 194)), radius=17 * scale, fill="#ffb547"
        )
    points = [(176, 194), (176, 137), (202, 137), (202, 99), (176, 99), (176, 64)]
    draw.line(
        [(x * scale, y * scale) for x, y in points],
        fill="#ffb547",
        width=18 * scale,
        joint="curve",
    )
    for x, y in points:
        draw.ellipse(box((x - 9, y - 9, x + 9, y + 9)), fill="#ffb547")
    draw.ellipse(box((163, 51, 189, 77)), fill="#ffe1a3")
    draw.line(box((70, 208, 182, 208)), fill="#495255", width=5 * scale)
    image.resize((size, size), Image.Resampling.LANCZOS).save(output)


if __name__ == "__main__":
    render(256, BRAND / "icon.png")
    render(512, BRAND / "icon@2x.png")
