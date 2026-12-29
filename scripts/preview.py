#!/usr/bin/env python3
"""Render assets/terminal.svg from the engine's real terminal output."""
import html
import io
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
os.environ['COLUMNS'] = '46'
import idlp  # noqa: E402

COLUMNS, INDENT = 46, 2  # the interface keeps two columns free on both sides
CELL, LINE, SIZE, PAD = 10.2, 25, 17, 40
CAP, DESCENT = SIZE * .73, SIZE * .22  # so the margins are measured from the letters, not the line boxes


def main():
    ui = idlp.UI(io.StringIO(), color=True)
    ui.live_ok = True
    ui.header('Video · 1080p · youtube.com')
    ui.step('Ready', 'yt-dlp 2026.12.12')
    ui.step('Found', 'Big Buck Bunny')
    ui.step('Downloaded video', '74.2 MB')
    ui.live('Downloading audio', 0.64, '12.4 MB/s · 6.6 of 10.3 MB · 0:01 left', force=True)
    rows = []
    for y, line in enumerate(ui.out.getvalue().strip('\n').split('\n')):
        x, spans = 0, ''
        for style, plain in re.findall(r'\x1b\[([\d;]*)m|([^\x1b]+)', line):
            if style:
                color = re.search(r'38;2;(\d+);(\d+);(\d+)', style)
                fill = '#{:02X}{:02X}{:02X}'.format(*map(int, color.groups())) if color else idlp.THEME['foreground']
                weight = '700' if style.startswith('1;') else '400'
            elif plain.strip():
                lead = len(plain) - len(plain.lstrip())
                spans += (f'<text x="{PAD + (x + lead - INDENT) * CELL:.1f}" y="{PAD + CAP + y * LINE:.1f}" fill="{fill}" '
                          f'font-weight="{weight}" textLength="{len(plain.strip()) * CELL:.1f}">'
                          f'{html.escape(plain.strip())}</text>')
            x += len(plain)
        rows.append(spans)
    width = round((COLUMNS - 2 * INDENT) * CELL + PAD * 2)
    height = round(CAP + (len(rows) - 1) * LINE + DESCENT + PAD * 2)
    (ROOT / 'assets' / 'terminal.svg').write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="iDLP downloading a video in a-Shell mini">\n'
        f'<rect width="{width}" height="{height}" rx="18" fill="{idlp.THEME["background"]}"/>\n'
        f'<g font-family="SF Mono, Menlo, Consolas, monospace" font-size="{SIZE}">\n' + '\n'.join(filter(None, rows)) +
        '\n</g>\n</svg>\n', 'utf-8')


if __name__ == '__main__':
    main()
