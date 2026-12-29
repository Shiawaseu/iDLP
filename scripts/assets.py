#!/usr/bin/env python3
"""Draw the brand assets. Needs rsvg-convert for the PNGs (brew install librsvg)."""
import subprocess
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
BLACK, EDGE, GREY = '#000', '#333', '#A1A1A1'
FONT = '-apple-system, SF Pro Display, Inter, Helvetica Neue, Arial, sans-serif'
STROKE = 'fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"'
ARROW = 'M48 24v34M33 45l15 15 15-15M28 73h40'
GLYPHS = {
    'video': '<path d="M38 30.5v35a2 2 0 0 0 3 1.7l29-17.5a2 2 0 0 0 0-3.4L41 28.8a2 2 0 0 0-3 1.7z" fill="#fff"/>',
    'audio': f'<path d="M26 42v12M37 32v32M48 24v48M59 34v28M70 42v12" {STROKE}/>',
    'playlist': f'<path d="M26 32h44M26 48h24M26 64h24" {STROKE}/><path d="M59 47v20l15-10z" fill="#fff" stroke="#fff" stroke-width="3" stroke-linejoin="round"/>',
    'gallery': f'<rect x="24" y="28" width="48" height="40" rx="7" {STROKE}/><path d="M26 62l14-15 11 11 7-7 13 12" {STROKE}/><circle cx="58" cy="40" r="4" fill="#fff"/>',
    'options': f'<path d="M24 36h26M66 36h6M24 60h6M46 60h26" {STROKE}/><circle cx="58" cy="36" r="7.5" {STROKE}/><circle cx="38" cy="60" r="7.5" {STROKE}/>',
    'settings': f'<circle cx="48" cy="48" r="9" {STROKE}/><circle cx="48" cy="48" r="20" {STROKE}/>'
                + ''.join(f'<path d="M48 28v-6" transform="rotate({a} 48 48)" {STROKE}/>' for a in range(0, 360, 45)),
    'tools': f'<path d="M68 34a13 13 0 0 1-17 16L36 65a5.7 5.7 0 0 1-8-8l15-15a13 13 0 0 1 16-17l-8 8 1 8 8 1z" {STROKE}/>',
}


def icon(glyph, radius):
    """White on black, with a hairline so the edge shows on dark backgrounds too."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">\n'
            f'  <rect width="96" height="96" rx="{radius}" fill="{BLACK}"/>\n'
            f'  <rect x=".75" y=".75" width="94.5" height="94.5" rx="{radius - .75}" fill="none" stroke="{EDGE}" '
            f'stroke-width="1.5"/>\n  {glyph}\n</svg>\n')


def banner(height):
    middle, x = height / 2, 88
    grid = ''.join(f'<path d="M{i} 0V{height}"/>' for i in range(40, 1280, 80))
    grid += ''.join(f'<path d="M0 {i}H1280"/>' for i in range(int(middle) % 80, height, 80))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 {height}">
  <defs>
    <radialGradient id="fade" cx=".8" cy=".5" r=".62"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></radialGradient>
    <mask id="m"><rect width="1280" height="{height}" fill="url(#fade)"/></mask>
  </defs>
  <rect width="1280" height="{height}" fill="{BLACK}"/>
  <g mask="url(#m)" stroke="{EDGE}" stroke-width="1.5" fill="none">{grid}</g>
  <rect x="880" y="{middle - 120}" width="240" height="240" rx="54" fill="{BLACK}" stroke="#555" stroke-width="2"/>
  <path d="{ARROW}" transform="translate(880 {middle - 120}) scale(2.5)" fill="none" stroke="#fff" stroke-width="5.5" stroke-linecap="square"/>
  <g font-family="{FONT}">
    <text x="{x - 6}" y="{middle + 14}" fill="#fff" font-size="150" font-weight="700" letter-spacing="-6">iDLP</text>
    <text x="{x}" y="{middle + 72}" fill="#EDEDED" font-size="31">Share a link. Keep the video.</text>
    <text x="{x}" y="{middle + 114}" fill="{GREY}" font-size="23">yt-dlp and gallery-dl for iPhone, iPad and Mac</text>
  </g>
</svg>
'''


def png(svg, target, width):
    subprocess.run(['rsvg-convert', '-w', str(width), str(svg), '-o', str(target)], check=True)


def main():
    menu = ASSETS / 'menu'
    menu.mkdir(parents=True, exist_ok=True)
    (ASSETS / 'icon.svg').write_text(icon(f'<path d="{ARROW}" {STROKE.replace(chr(34) + "5", chr(34) + "7")}/>', 22))
    png(ASSETS / 'icon.svg', ASSETS / 'icon.png', 512)
    for name, glyph in GLYPHS.items():
        source = menu / f'{name}.svg'
        source.write_text(icon(glyph, 48))  # contact photos are masked to a circle
        png(source, menu / f'{name}.png', 96)
        source.unlink()
    # PNGs, because an SVG would use whatever fonts the reader has.
    for name, height in (('banner', 440), ('social', 640)):  # social: GitHub, Settings, Social preview
        source = ASSETS / f'{name}.svg'
        source.write_text(banner(height))
        png(source, ASSETS / f'{name}.png', 2560 if name == 'banner' else 1280)
        source.unlink()


if __name__ == '__main__':
    main()
