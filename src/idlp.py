#!/usr/bin/env python3
"""iDLP engine: the part of iDLP that runs in a-Shell (iOS) or Terminal (macOS).

The shortcut writes a job file, this script runs it and writes a result file.
Everything the two sides exchange is one line of base64-encoded JSON, so no URL,
title or error message can ever break shell quoting.

    idlp.py run      do the job in job.b64
    idlp.py finish   retry after a self-repair if needed, then return to Shortcuts
    idlp.py update   update the download tools now
    idlp.py doctor   print a health report

Only the standard library is needed to start. yt-dlp, gallery-dl and friends are
installed as plain wheels in ./packages, without pip or a virtual environment.
"""
import base64
import concurrent.futures
import contextlib
import hashlib
import http.client
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

VERSION = '@@VERSION@@'
BUILD = '@@BUILD@@'  # changes with every edit, so a phone never keeps an old engine
REPO = '@@REPO@@'

IS_IOS = (sys.platform == 'ios' or os.environ.get('APPNAME', '').startswith('a-Shell')
          or os.uname().machine.startswith(('iPhone', 'iPad', 'iPod')))
IS_MAC = sys.platform == 'darwin' and not IS_IOS
HOME = Path(os.environ.get('IDLP_HOME') or Path(__file__).resolve().parent)

# ─────────────────────────────── settings ────────────────────────────────
# The single source of truth. The shortcut's Settings menus are generated from
# this table by scripts/build.py. Titles must not contain dots (Shortcuts reads
# "a.b" as a path) or " · " (the menu separator).
# (key, group, title, prompt, default, choices); choices None means free text.
ON_OFF = [('on', 'On'), ('off', 'Off')]
SETTINGS = [
    ('default_action', 'General', 'When I share a link', 'What should iDLP do with a link?', 'ask',
     [('ask', 'Show the menu'), ('video', 'Download video'), ('audio', 'Download audio'),
      ('gallery', 'Download gallery')]),
    ('after', 'General', 'After downloading', 'What happens to a finished download on iPhone and iPad?', 'ask',
     [('ask', 'Ask every time'), ('photos', 'Save to Photos'), ('files', 'Save to Files'),
      ('share', 'Open share sheet'), ('preview', 'Show preview')]),
    ('bundle', 'General', 'Multiple files', 'How should several files be delivered?', 'auto',
     [('auto', 'Zip when more than 20'), ('separate', 'Always separate'), ('zip', 'Always zip')]),
    ('filename', 'General', 'File name', 'How should files be named?', 'title',
     [('title', 'Title'), ('title_id', 'Title and ID'), ('uploader_title', 'Uploader and title'),
      ('date_title', 'Date and title')]),

    ('quality', 'Video', 'Quality', 'Highest resolution to download. The closest available is used.', '1080',
     [('best', 'Best available'), ('2160', '4K'), ('1440', '1440p'), ('1080', '1080p'), ('720', '720p'),
      ('480', '480p'), ('360', '360p')]),
    ('fps', 'Video', 'Frame rate', 'Preferred frame rate', 'any',
     [('any', 'Highest available'), ('60', 'Up to 60'), ('30', 'Up to 30')]),
    ('codec', 'Video', 'Compatibility', 'H264 plays everywhere and saves to Photos. It usually stops at 1080p.',
     'compatible', [('compatible', 'Plays everywhere'), ('any', 'Best quality')]),
    ('container', 'Video', 'File type', 'Container for merged video', 'mp4',
     [('mp4', 'MP4'), ('mkv', 'MKV'), ('auto', 'Automatic')]),

    ('audio_format', 'Audio', 'Format', 'Audio format', 'm4a',
     [('m4a', 'M4A'), ('mp3', 'MP3'), ('opus', 'Opus'), ('flac', 'FLAC'), ('wav', 'WAV'),
      ('best', 'Original')]),
    ('audio_quality', 'Audio', 'Bitrate', 'Bitrate when audio has to be converted', 'best',
     [('best', 'Best'), ('320K', '320 kbps'), ('256K', '256 kbps'), ('192K', '192 kbps'), ('128K', '128 kbps')]),

    ('subtitles', 'Subtitles', 'Subtitles', 'Add subtitles to videos?', 'off',
     [('off', 'Off'), ('embed', 'Inside the video'), ('file', 'Separate SRT file')]),
    ('sub_langs', 'Subtitles', 'Languages', 'Language codes separated by commas, for example en,ar,ja', 'en', None),
    ('auto_subs', 'Subtitles', 'Automatic captions', 'Use generated captions when there are no real ones?',
     'on', ON_OFF),

    ('embed_metadata', 'Extras', 'Title and artist tags', 'Write metadata into the file?', 'on', ON_OFF),
    ('embed_thumbnail', 'Extras', 'Cover art', 'Embed the thumbnail as cover art?', 'on', ON_OFF),
    ('embed_chapters', 'Extras', 'Chapters', 'Write chapter markers?', 'on', ON_OFF),
    ('sponsorblock', 'Extras', 'SponsorBlock', 'What to do with sponsored segments on YouTube?', 'off',
     [('off', 'Off'), ('mark', 'Mark as chapters'), ('remove', 'Cut them out')]),

    ('playlist_items', 'Playlists', 'Items', 'Which items? For example 1-10 or 1,3,5-8. Leave empty for all.',
     '', None),
    ('archive', 'Playlists', 'Skip already downloaded', 'Remember downloads and skip them next time?',
     'off', ON_OFF),
    ('gallery_items', 'Playlists', 'Gallery items',
     'Which gallery items? For example 1-20. Leave empty for all.', '1-100', None),

    ('cookies', 'Accounts', 'Sign-in cookies',
     'Cookies unlock private or age-restricted posts. Sign in from Tools first.', 'auto',
     [('auto', 'Use when available'), ('file', 'Only my cookies file'), ('off', 'Never')]),
    ('mac_browser', 'Accounts', 'Mac browser', 'Which browser are you signed in with on your Mac?', 'none',
     [('none', 'None'), ('safari', 'Safari'), ('chrome', 'Chrome'), ('firefox', 'Firefox'), ('brave', 'Brave'),
      ('edge', 'Edge')]),

    ('fragments', 'Network', 'Parallel downloads', 'Pieces to download at once. Lower it if downloads fail.',
     '4', [('1', '1'), ('2', '2'), ('4', '4'), ('8', '8')]),
    ('rate_limit', 'Network', 'Speed limit', 'For example 2M or 500K. Leave empty for no limit.', '', None),
    ('proxy', 'Network', 'Proxy', 'For example socks5://127.0.0.1:1080. Leave empty for none.', '', None),
    ('ipv4', 'Network', 'Force IPv4', 'Can help when a site blocks your IPv6 address.', 'off', ON_OFF),

    ('update_every', 'Updates', 'Check for updates', 'How often should yt-dlp and gallery-dl be updated?', 'daily',
     [('always', 'Every download'), ('daily', 'Daily'), ('weekly', 'Weekly'), ('never', 'Only when I ask')]),
    ('channel', 'Updates', 'yt-dlp channel', 'Nightly gets site fixes days earlier.', 'stable',
     [('stable', 'Stable'), ('nightly', 'Nightly')]),
    ('self_repair', 'Updates', 'Repair failed downloads', 'Update yt-dlp and try again when a download fails?',
     'on', ON_OFF),

    ('mac_folder', 'Mac', 'Download folder', 'Where should downloads go on your Mac?', '~/Downloads/iDLP', None),
    ('mac_after', 'Mac', 'When finished', 'What should your Mac do with a finished download?', 'reveal',
     [('reveal', 'Show in Finder'), ('open', 'Open it'), ('nothing', 'Nothing')]),
    ('mac_terminal', 'Mac', 'Progress window', 'Show progress in Terminal?', 'on', ON_OFF),

    ('ytdlp_args', 'Advanced', 'Extra yt-dlp options', 'Added to every yt-dlp run. See the yt-dlp README.', '', None),
    ('gallery_args', 'Advanced', 'Extra gallery-dl options', 'Added to every gallery-dl run.', '', None),
    ('theme', 'Advanced', 'Black terminal', 'Use the black and white look while iDLP runs?', 'on', ON_OFF),
]
DEFAULTS = {s[0]: s[4] for s in SETTINGS}


def merge_settings(*layers):
    """Defaults overlaid with each layer. Unknown keys and invalid choices are ignored."""
    out = dict(DEFAULTS)
    choices = {s[0]: {c[0] for c in s[5]} if s[5] else None for s in SETTINGS}
    for layer in layers:
        for key, value in as_dict(layer).items():
            if key not in out or value is None:
                continue
            value = str(value).strip()
            if choices[key] is None and value.lower() == 'none':
                value = ''  # how the shortcut stores a field that was cleared on purpose
            if choices[key] is None or value in choices[key]:
                out[key] = value
    return out


def as_dict(value):
    """Shortcuts turns nested dictionaries into JSON text, so accept both."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


# ───────────────────────────── file exchange ─────────────────────────────
class Paths:
    def __init__(self, home=HOME, run_id=''):
        self.home = Path(home)
        suffix = f'-{run_id}' if run_id else ''
        self.job = self.home / f'job{suffix}.b64'
        self.result = self.home / f'result{suffix}.b64'
        self.tried = self.home / 'tried.b64'
        self.state = self.home / 'state.b64'
        self.settings = self.home / 'settings.b64'
        self.packages = self.home / 'packages'
        self.work = self.home / 'work'
        self.output = self.home / 'output'
        self.archive = self.home / 'archive.txt'
        self.cookies = self.home / 'cookies.txt'
        self.log = self.home / 'idlp.log'


def read_b64(path, default=None):
    try:
        return json.loads(base64.b64decode(Path(path).read_bytes()))
    except (OSError, ValueError):
        return default


def write_b64(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(base64.b64encode(json.dumps(data).encode()))
    os.replace(tmp, path)


# ─────────────────────────────── terminal ────────────────────────────────
# Black, white and three greys. Meaning comes from the marks and from brightness, never from colour.
THEME = {
    'name': 'iDLP',
    'background': '#000000', 'foreground': '#EDEDED', 'cursorColor': '#FFFFFF', 'selectionBackground': '#333333',
    'black': '#000000', 'red': '#EDEDED', 'green': '#EDEDED', 'yellow': '#C4C4C4',
    'blue': '#C4C4C4', 'purple': '#A1A1A1', 'cyan': '#A1A1A1', 'white': '#EDEDED',
    'brightBlack': '#707070', 'brightRed': '#FFFFFF', 'brightGreen': '#FFFFFF', 'brightYellow': '#EDEDED',
    'brightBlue': '#EDEDED', 'brightPurple': '#C4C4C4', 'brightCyan': '#C4C4C4', 'brightWhite': '#FFFFFF',
}
WHITE, INK, DIM, MARK, FAINT = ((level,) * 3 for level in (0xFF, 0xED, 0xA1, 0x70, 0x33))


def cells(text):
    """Display width: East Asian wide characters and emoji take two columns."""
    return sum(0 if unicodedata.combining(c) or c in '\u200d\ufe0f' else
               2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)


def fit(text, width):
    text = ' '.join(str(text).split())
    if cells(text) <= width:
        return text
    out = ''
    for char in text:
        if cells(out + char) > width - 1:
            break
        out += char
    return out.rstrip() + '…'


def human(size):
    size = float(size or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1000 or unit == 'GB':
            return f'{size:.0f} {unit}' if unit in ('B', 'KB') else f'{size:.1f} {unit}'
        size /= 1000


def amount(have, total):
    """'6.6 of 10.3 MB', naming the unit once if it is the same."""
    have, total = human(have), human(total)
    return f'{have.split()[0] if have.split()[1] == total.split()[1] else have} of {total}'


def clock(seconds):
    seconds = int(seconds or 0)
    hours, rest = divmod(seconds, 3600)
    return f'{hours}:{rest // 60:02d}:{rest % 60:02d}' if hours else f'{rest // 60}:{rest % 60:02d}'


class UI:
    """A calm, single-column interface: one line per finished step, one live line at the bottom."""

    def __init__(self, stream=None, color=None):
        self.out = stream or sys.stdout
        tty = IS_IOS or bool(getattr(self.out, 'isatty', lambda: False)())
        self.live_ok = tty
        self.color = tty if color is None else color
        self.live_lines = 0
        self.last_draw = 0.0

    @property
    def width(self):
        try:
            columns = int(os.environ.get('COLUMNS') or 0) or shutil.get_terminal_size((48, 24)).columns
        except ValueError:
            columns = 48
        return max(24, min(columns, 72))

    def paint(self, text, rgb, bold=False):
        if not self.color:
            return text
        return f'\x1b[{"1;" if bold else ""}38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{text}\x1b[0m'

    def write(self, text):
        with contextlib.suppress(OSError, ValueError, UnicodeError):
            self.out.write(text)
            self.out.flush()

    def clear_live(self):
        if self.live_lines:
            self.write('\r\x1b[2K' + '\x1b[1A\x1b[2K' * (self.live_lines - 1))
            self.live_lines = 0

    def line(self, text=''):
        self.clear_live()
        self.write(text + '\n')

    def open(self, theme=True):
        if self.color:
            if theme:
                self.apply_theme()
            if IS_IOS:
                quiet_run('hideKeyboard')
            self.write('\x1b[2J\x1b[3J\x1b[H\x1b[?25l')

    def header(self, subtitle):
        self.line()
        self.line('  ' + self.paint('↓ iDLP', WHITE, True) + self.paint(f'  {fit(subtitle, self.width - 12)}', DIM))
        self.line('  ' + self.paint('─' * (self.width - 4), FAINT))
        self.line()

    def step(self, label, detail='', mark='●', rgb=MARK):
        room = self.width - 5 - cells(label)
        detail = f'  {fit(detail, room - 2)}' if detail and room > 6 else ''
        self.line(f'  {self.paint(mark, rgb)} {self.paint(label, INK, True)}{self.paint(detail, DIM)}')

    def note(self, text):
        for row in wrap(text, self.width - 6):
            self.line('    ' + self.paint(row, DIM))

    def live(self, label, fraction=None, detail='', force=False):
        """Redraw the bottom status in place, at most ten times a second."""
        now = time.monotonic()
        if not self.live_ok or (not force and now - self.last_draw < 0.1):
            return
        self.last_draw = now
        rows = [f'  {self.paint("◌", WHITE)} {self.paint(fit(label, self.width - 12), INK, True)}']
        if fraction is not None:
            fraction = min(max(fraction, 0.0), 1.0)
            rows[0] += self.paint(f'  {fraction:.0%}', WHITE)
            size = self.width - 6
            full = round(size * fraction)
            bar = self.paint('━' * full, WHITE) if full else ''
            rows.append('    ' + bar + (self.paint('━' * (size - full), FAINT) if full < size else ''))
        if detail:
            rows.append('    ' + self.paint(fit(detail, self.width - 6), DIM))
        self.clear_live()
        self.write('\n'.join(rows))
        self.live_lines = len(rows)

    # The theme is applied to this window only and undone at the end.
    def apply_theme(self):
        if IS_IOS:
            with contextlib.suppress(OSError):
                folder = Path(os.environ['HOME']) / 'Documents' / 'Themes'
                folder.mkdir(parents=True, exist_ok=True)
                (folder / 'idlp.json').write_text(json.dumps(THEME, indent=2))
            if self.knows_themes():
                quiet_run('config', '--theme', 'idlp')
            else:
                quiet_run('config', '-b', THEME['background'], '-f', THEME['foreground'], '-c', THEME['cursorColor'])
        else:
            self.write(f'\x1b]11;{THEME["background"]}\x07\x1b]10;{THEME["foreground"]}\x07')

    @staticmethod
    def knows_themes():
        return 'idlp' in quiet_run('config', '--theme').split()

    def close(self, theme=True):
        """Runs in `finish`, a different process than the one that applied the theme."""
        self.clear_live()
        if self.color:
            self.write('\x1b[?25h\x1b[0m')
            if theme and IS_IOS:
                quiet_run('config', *(('--theme', 'default') if self.knows_themes() else ('-d',)))
            elif theme:
                self.write('\x1b]111\x07\x1b]110\x07')


def wrap(text, width):
    rows, row = [], ''
    for word in str(text).split():
        while cells(word) > width:
            if row:
                rows.append(row)
                row = ''
            rows.append(word[:width])
            word = word[width:]
        if row and cells(row) + 1 + cells(word) > width:
            rows.append(row)
            row = word
        else:
            row = f'{row} {word}'.strip()
    return rows + [row] if row else rows


def quiet_run(*argv):
    """Run a helper command, never fail, return its output."""
    try:
        done = subprocess.run(list(argv), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return (done.stdout or b'').decode('utf-8', 'replace')
    except Exception:
        return ''


# ─────────────────────────────── packages ────────────────────────────────
# name -> newest major version to accept (None: no limit)
CORE = {'yt-dlp': None, 'yt-dlp-apple-webkit-jsi': None, 'gallery-dl': None}
SUPPORT = {'requests': 3, 'urllib3': 3, 'certifi': None, 'idna': 4, 'charset-normalizer': 4,
           'mutagen': 2, 'websockets': None}
INTERVALS = {'always': 0, 'daily': 86400, 'weekly': 7 * 86400}


def version_key(version):
    """Good enough for these packages: 2026.12.12.234501.dev0 sorts after 2026.12.12."""
    return tuple(int(n) for n in re.findall(r'\d+', re.split(r'[+-]', version)[0]))


def is_prerelease(version):
    return bool(re.search(r'(a|b|rc|dev)\d*', version))


def python_ok(spec, python=None):
    """Check a requires-python string such as '>=3.10,<4'."""
    python = tuple((python or sys.version_info)[:3])
    for part in (spec or '').split(','):
        match = re.match(r'\s*(>=|<=|==|!=|~=|>|<)\s*([\d.]+)(\.\*)?', part)
        if not match:
            continue
        op, want = match[1], tuple(int(n) for n in match[2].strip('.').split('.'))
        have = python[:len(want)] if op in ('==', '!=', '~=') or match[3] else python
        padded = want if match[3] or op in ('==', '!=', '~=') else (want + (0, 0, 0))[:3]
        good = {'>=': have >= padded, '<=': have <= padded, '>': have > padded, '<': have < padded,
                '==': have == want, '!=': have != want, '~=': have >= want}[op]
        if not good:
            return False
    return True


def wheel_ok(name):
    if name.endswith('-none-any.whl'):
        return True
    if not IS_MAC or not name.endswith('.whl'):
        return False
    machine = os.uname().machine
    return 'macosx' in name and '-none-' in name and (machine in name or 'universal2' in name)


def pick_release(meta, pre=False, exact=None, below=None):
    """Newest usable (version, file) in a PyPI response, skipping yanked files and other Pythons."""
    for version in sorted(meta['releases'], key=version_key, reverse=True):
        if exact and version != exact:
            continue
        if not exact and (is_prerelease(version) and not pre):
            continue
        if below and version_key(version)[:1] >= (below,):
            continue
        for file in meta['releases'][version]:
            if not file.get('yanked') and wheel_ok(file['filename']) and python_ok(file.get('requires_python')):
                return version, file
    return None


def fetch(url, timeout=30):
    request = urllib.request.Request(url, headers={'User-Agent': 'iDLP', 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read()
        if response.headers.get('Content-Encoding') == 'gzip':
            import gzip
            data = gzip.decompress(data)
    return data


class Packages:
    """A tiny wheel installer.

    Each version lives in its own folder and state.b64 points at the active one, so an
    interrupted update can never leave a half-installed yt-dlp behind, and a broken
    release can be rolled back.
    """

    def __init__(self, paths, ui):
        self.paths, self.ui, self.staged = paths, ui, {}
        self.state = read_b64(paths.state, {}) or {}
        self.state.setdefault('packages', {})
        self.state.setdefault('previous', {})
        if version_key(self.state.get('update') or '0') <= version_key(VERSION):
            self.state['update'] = ''

    def save(self):
        self.state.update(engine=BUILD, app=os.environ.get('APPNAME', ''))
        write_b64(self.paths.state, self.state)

    def folder(self, name, version):
        return self.paths.packages / f'{name}-{version}'

    def has(self, name):
        version = self.state['packages'].get(name)
        return bool(version) and self.folder(name, version).is_dir()

    def wanted(self):
        names = {**CORE, **SUPPORT}
        if IS_MAC and not find_tool('ffmpeg'):
            names['imageio-ffmpeg'] = None
        return names

    def due(self, every):
        if every == 'never':
            return False
        return time.time() - self.state.get('checked_at', 0) >= INTERVALS[every]

    def ensure(self, channel='stable', every='daily', force=False):
        """Install what is missing and update what is old. Returns the names that changed."""
        wanted = self.wanted()
        missing = [n for n in [*wanted, 'yt-dlp-ejs'] if not self.has(n)]
        check = force or self.due(every)
        if not missing and not check:
            return []
        first_time = 'yt-dlp' in missing
        self.ui.live('Setting up' if first_time else 'Checking for updates', force=True)
        names = list(wanted) if force or first_time else [n for n in wanted if n in missing or (check and n in CORE)]
        try:
            changed = self.install(names, wanted, channel)
        except (OSError, http.client.HTTPException, ValueError, zipfile.BadZipFile) as error:
            # Offline, a captive portal or PyPI down: fine as long as a working copy exists.
            self.staged.clear()
            if missing or force:
                raise EngineError('Could not reach the update server', 'Check your connection, then try again.',
                                  str(error)) from error
            self.ui.step('Update check skipped', 'no connection', '○', DIM)
            return []
        if check:
            self.state['checked_at'] = int(time.time())
            self.check_shortcut()
        self.save()
        self.prune()
        return changed

    def install(self, names, limits, channel):
        def lookup(name):
            meta = json.loads(fetch(f'https://pypi.org/pypi/{name}/json'))
            return name, pick_release(meta, pre=name == 'yt-dlp' and channel == 'nightly', below=limits.get(name))

        plan = []
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for name, found in pool.map(lookup, names):
                if not found:
                    raise EngineError(f'No usable version of {name}',
                                      'Update a-Shell, its Python may be too old.' if IS_IOS else 'Update Python.')
                if self.state['packages'].get(name) != found[0] or not self.has(name):
                    plan.append((name, *found))
        for index, (name, version, file) in enumerate(plan):
            self.ui.live(f'Installing {name}', index / len(plan), version, force=True)
            self.unpack(name, version, file)
        changed = [name for name, _, _ in plan]
        # yt-dlp only accepts the challenge solver release it was built for.
        if 'yt-dlp' in changed or not self.has('yt-dlp-ejs'):
            solver = self.required_solver()
            if solver and (self.state['packages'].get('yt-dlp-ejs') != solver or not self.has('yt-dlp-ejs')):
                found = pick_release(json.loads(fetch('https://pypi.org/pypi/yt-dlp-ejs/json')), exact=solver)
                if not found:
                    raise EngineError(f'yt-dlp-ejs {solver} is unavailable', 'Try again later.')
                self.unpack('yt-dlp-ejs', *found)
                changed.append('yt-dlp-ejs')
        for name in changed:
            version = self.staged.pop(name)
            old = self.state['packages'].get(name)
            if old and old != version:
                self.state['previous'][name] = old
            self.state['packages'][name] = version
        return changed

    def unpack(self, name, version, file):
        target = self.folder(name, version)
        if not target.is_dir():
            data = fetch(file['url'], timeout=120)
            if hashlib.sha256(data).hexdigest() != file['digests']['sha256']:
                raise OSError(f'{name} {version} arrived damaged')
            self.paths.packages.mkdir(parents=True, exist_ok=True)
            archive = self.paths.packages / f'.{name}.whl'
            staging = self.paths.packages / f'.{name}'
            shutil.rmtree(staging, ignore_errors=True)
            archive.write_bytes(data)
            with zipfile.ZipFile(archive) as wheel:
                wheel.extractall(staging)
            archive.unlink()
            for tool in staging.glob('imageio_ffmpeg/binaries/ffmpeg*'):
                tool.chmod(0o755)
                tool.rename(tool.with_name('ffmpeg'))
            os.replace(staging, target)
        self.staged[name] = version

    def required_solver(self):
        version = self.staged.get('yt-dlp') or self.state['packages'].get('yt-dlp')
        if not version:
            return None
        for meta in self.folder('yt-dlp', version).glob('*.dist-info/METADATA'):
            match = re.search(r'^Requires-Dist: yt-dlp-ejs==([\w.]+)', meta.read_text('utf-8', 'replace'), re.M)
            if match:
                return match[1]
        return None

    def rollback(self, name='yt-dlp'):
        """Return to the previous yt-dlp together with the solver it needs."""
        previous = self.state['previous'].get(name)
        if not previous or not self.folder(name, previous).is_dir():
            return False
        self.state['packages'][name] = previous
        solver = self.required_solver()
        if solver and self.folder('yt-dlp-ejs', solver).is_dir():
            self.state['packages']['yt-dlp-ejs'] = solver
        self.save()
        return True

    def prune(self):
        keep = {self.folder(n, v).name for group in ('packages', 'previous') for n, v in self.state[group].items()}
        with contextlib.suppress(OSError):
            for entry in self.paths.packages.iterdir():
                if entry.name not in keep:
                    shutil.rmtree(entry, ignore_errors=True) if entry.is_dir() else entry.unlink()

    def activate(self):
        sys.path[:] = [p for p in sys.path if not str(p).startswith(str(self.paths.packages))]
        for name in ('yt_dlp', 'yt_dlp_ejs', 'yt_dlp_plugins', 'gallery_dl'):
            for module in [m for m in sys.modules if m == name or m.startswith(name + '.')]:
                del sys.modules[module]
        folders = [str(self.folder(n, v)) for n, v in self.state['packages'].items() if self.has(n)]
        sys.path[:0] = folders
        for folder in folders:
            binaries = Path(folder, 'imageio_ffmpeg', 'binaries')
            if binaries.is_dir():
                os.environ['PATH'] = f'{binaries}{os.pathsep}{os.environ.get("PATH", "")}'

    def load(self):
        """Import yt-dlp, falling back to the previous release if the new one is broken."""
        self.activate()
        try:
            import yt_dlp
        except Exception:
            if not self.rollback():
                raise
            self.ui.step('Rolled back yt-dlp', 'the new release does not start', '○', WHITE)
            self.activate()
            import yt_dlp
        return yt_dlp

    def check_shortcut(self):
        """Look for a newer iDLP. Purely informative, so every failure is ignored."""
        if '/' not in REPO:
            return
        with contextlib.suppress(Exception):
            release = json.loads(fetch(f'https://api.github.com/repos/{REPO}/releases/latest', timeout=10))
            tag = release['tag_name'].lstrip('v')
            newer = version_key(tag) > version_key(VERSION)
            self.state['update'] = tag if newer else ''
            self.state['update_url'] = release['html_url'] if newer else ''


def find_tool(name):
    return shutil.which(name, path=os.pathsep.join(
        [os.environ.get('PATH', ''), '/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin']))


# ──────────────────────────────── errors ─────────────────────────────────
class EngineError(Exception):
    def __init__(self, title, hint='', detail=''):
        super().__init__(title)
        self.title, self.hint, self.detail = title, hint, detail


# (pattern, title, advice, could a yt-dlp update fix it?)
ERRORS = [
    (r'No space left|Errno 28', 'Your device is full', 'Free up some space and try again.', False),
    (r"not a bot|confirm you.re not", 'The site wants you to sign in',
     'Open iDLP, choose Tools, then Sign in to a website. Turning off your VPN can also help.', False),
    (r'confirm your age|age.restricted|inappropriate', 'This is age-restricted',
     'Sign in to the website from Tools, then try again.', False),
    (r'DRM', 'This is copy-protected', 'iDLP cannot download DRM-protected media.', False),
    (r'private (video|account|post)|video is private|is private', 'This is private',
     'If your account can see it, sign in to the website from Tools.', False),
    (r'(log ?in|sign ?in|authentication|cookies)[^.]{0,40}(required|needed|to (view|access|confirm))'
     r'|login_required|requires? (login|authentication)|empty media response|AuthRequired', 'You need to sign in',
     'Open iDLP, choose Tools, then Sign in to a website.', False),
    (r'not available (in|from) your (country|location)|geo.?restrict', 'Not available in your country',
     'Use a VPN, or set a proxy in Settings, Network.', False),
    (r'HTTP Error 429|Too Many Requests|rate.?limit', 'The site is limiting you',
     'Wait a while before trying again.', False),
    (r'Unable to connect|getaddrinfo|nodename nor servname|timed out|Network is unreachable'
     r'|Connection (refused|reset|aborted)|Name or service|Failed to resolve', 'Connection problem',
     'Check your internet connection and try again. Finished parts are kept.', False),
    (r'(video|post|media|content|page|account) (is |has been |isn.t |is no longer |was )?'
     r'(unavailable|removed|deleted|available)|HTTP Error 404|HTTP Error 410|NotFoundError', 'This link is unavailable',
     'It may have been deleted. Check that it opens in your browser.', True),
    (r'premieres? in|live event will begin|is not currently live', 'This has not started yet',
     'Try again once it is live or published.', False),
    (r'Unsupported URL|No suitable extractor|NoExtractorError', 'This website is not supported',
     'For photos, choose Gallery. Otherwise share the exact page of the video.', True),
    (r'HTTP Error 403|Forbidden', 'The site refused the download',
     'Try again in a few minutes, or sign in from Tools.', True),
    (r'Requested format is not available', 'No matching quality', 'Set Quality to Best available and try again.', True),
    (r'ff(mpeg|probe)[^.]{0,60}(not found|not installed)', 'ffmpeg is missing',
     'Update a-Shell.' if IS_IOS else 'Run brew install ffmpeg in Terminal.', False),
    (r'There are no subtitles|no subtitles', 'No subtitles found', 'Try other languages in Settings, Subtitles.', False),
]


def explain(message):
    """Turn a tool's error text into (title, advice, repairable)."""
    clean = re.sub(r'\x1b\[[\d;]*m', '', str(message))
    for pattern, title, hint, repairable in ERRORS:
        if re.search(pattern, clean, re.I):
            return title, hint, repairable
    return 'The download failed', 'Try again, or choose Tools and update yt-dlp.', True


# ─────────────────────────────── download ────────────────────────────────
KINDS = {
    'video': {'mp4', 'mov', 'm4v', 'mkv', 'webm', 'avi', 'ts', 'flv', '3gp'},
    'audio': {'m4a', 'mp3', 'opus', 'ogg', 'flac', 'wav', 'aac', 'mka', 'weba'},
    'image': {'jpg', 'jpeg', 'png', 'gif', 'webp', 'heic', 'avif'},
}
PHOTOS_OK = {'mp4', 'mov', 'm4v', 'jpg', 'jpeg', 'png', 'gif', 'heic', 'webp'}
MODES = {'video': 'Video', 'audio': 'Audio', 'gallery': 'Gallery', 'subtitles': 'Subtitles',
         'thumbnail': 'Cover image', 'update': 'Update', 'doctor': 'Health check', 'clean': 'Clean up'}
COSMETIC = ('EmbedThumbnail', 'FFmpegEmbedSubtitle', 'FFmpegMetadata', 'FFmpegThumbnailsConvertor',
            'FFmpegSubtitlesConvertor', 'SponsorBlock', 'ModifyChapters')
NAMES = {
    'title': '%(title).120B',
    'title_id': '%(title).110B [%(id)s]',
    'uploader_title': '%(uploader,channel,creator&{} - |).50B%(title).110B',
    'date_title': '%(upload_date>%Y-%m-%d&{} |)s%(title).110B',
}


def find_urls(text):
    urls = []
    for url in re.findall(r'https?://[^\s<>"]+', str(text or '')):
        url = url.rstrip('.,;')
        while url.endswith(')') and url.count(')') > url.count('('):
            url = url[:-1].rstrip('.,;')
        urls.append(url)
    return list(dict.fromkeys(urls))


def job_id(job, conf):
    """Same request, same id: that is what lets an interrupted download continue."""
    irrelevant = ('after', 'update_every', 'channel', 'theme', 'fragments', 'rate_limit', 'default_action')
    basis = [job.get('mode'), job.get('playlist'), job.get('section'), find_urls(job.get('url')),
             {k: v for k, v in conf.items() if k not in irrelevant and not k.startswith('mac_')}]
    return hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()[:12]


def is_on(value):
    return str(value).lower() in ('on', 'yes', 'true', '1')


def ytdlp_args(job, conf, output, work, archive=None, cookies=None):
    """Translate settings into ordinary yt-dlp command-line options."""
    mode, urls = job.get('mode', 'video'), find_urls(job.get('url'))
    playlist = is_on(job.get('playlist'))
    name = NAMES[conf['filename']]
    if len(urls) > 1 and conf['filename'] != 'title_id':
        name += ' [%(id)s]'  # different links can share a title
    args = ['--ignore-config', '--ignore-errors', '--no-mtime', '--color', 'never',
            '--retries', '10', '--fragment-retries', '10', '--extractor-retries', '3', '--socket-timeout', '30',
            '--concurrent-fragments', conf['fragments'],
            '--paths', f'home:{output}', '--paths', f'temp:{work}',
            '--output', f'%(playlist_index&{{:02d}} - |)s{name}.%(ext)s']
    args += ['--yes-playlist'] if playlist else ['--no-playlist']
    if playlist and conf['playlist_items']:
        args += ['--playlist-items', conf['playlist_items'].replace(' ', '')]
    if playlist and is_on(conf['archive']) and archive:
        args += ['--download-archive', str(archive)]
    if cookies:
        args += ['--cookies', str(cookies)]
    if conf['rate_limit']:
        args += ['--limit-rate', conf['rate_limit']]
    if conf['proxy']:
        args += ['--proxy', conf['proxy']]
    if is_on(conf['ipv4']):
        args += ['--force-ipv4']

    langs = conf['sub_langs'].replace(' ', '') or 'en'
    subs = ['--sub-langs', langs, '--write-subs'] + (['--write-auto-subs'] if is_on(conf['auto_subs']) else [])

    if mode == 'subtitles':
        args += ['--skip-download', *subs, '--convert-subs', 'srt']
    elif mode == 'thumbnail':
        args += ['--skip-download', '--write-thumbnail', '--convert-thumbnails', 'jpg']
    elif mode == 'audio':
        fmt = conf['audio_format']
        first = {'m4a': 'ba[ext=m4a]/', 'opus': 'ba[acodec^=opus]/', 'mp3': 'ba[ext=mp3]/'}.get(fmt, '')
        args += ['--format', f'{first}ba/b', '--extract-audio', '--audio-format', fmt]
        args += ['--audio-quality', '0' if conf['audio_quality'] == 'best' else conf['audio_quality']]
    else:
        order = ['lang']
        if conf['codec'] == 'compatible':
            order.append('vcodec:h264')
        # "res:1080" means closest to 1080p, so a missing quality can never fail.
        order.append('res' if conf['quality'] == 'best' else f'res:{conf["quality"]}')
        order.append('fps' if conf['fps'] == 'any' else f'fps:{conf["fps"]}')
        if conf['codec'] == 'compatible':
            order.append('acodec:aac')
        args += ['--format', 'bv*+ba/b', '--format-sort', ','.join(order)]
        if conf['container'] != 'auto':
            args += ['--merge-output-format', conf['container'], '--remux-video', conf['container']]
        if job.get('section'):
            args += ['--download-sections', '*' + str(job['section']).replace(' ', '').lstrip('*'),
                     '--downloader-args', 'ffmpeg:-loglevel error -nostats']
        if conf['subtitles'] != 'off':
            args += subs + (['--embed-subs', '--compat-options', 'no-keep-subs'] if conf['subtitles'] == 'embed'
                            else ['--convert-subs', 'srt'])

    if mode in ('video', 'audio'):
        if is_on(conf['embed_metadata']):
            args += ['--embed-metadata']
        if is_on(conf['embed_chapters']):
            args += ['--embed-chapters']
        if is_on(conf['embed_thumbnail']) and not (mode == 'audio' and conf['audio_format'] == 'wav'):
            args += ['--embed-thumbnail', '--convert-thumbnails', 'jpg']
        if conf['sponsorblock'] == 'mark':
            args += ['--sponsorblock-mark', 'all']
        elif conf['sponsorblock'] == 'remove':
            args += ['--sponsorblock-remove', 'default']
    return args + shlex.split(conf['ytdlp_args']) + ['--', *urls]


def gallery_args(job, conf, output, cookies=None, archive=None):
    args = ['--config-ignore', '--no-colors', '--directory', str(output), '--retries', '5',
            '--option', 'output.mode=pipe', '--option', 'extractor.ytdl.enabled=true']
    if conf['gallery_items']:
        args += ['--range', conf['gallery_items'].replace(' ', '')]
    if is_on(conf['archive']) and archive:
        args += ['--download-archive', str(archive)]
    if cookies:
        args += ['--cookies', str(cookies)]
    if conf['rate_limit']:
        args += ['--limit-rate', conf['rate_limit']]
    if conf['proxy']:
        args += ['--proxy', conf['proxy']]
    if is_on(conf['ipv4']):
        args += ['--force-ipv4']
    return args + shlex.split(conf['gallery_args']) + find_urls(job.get('url'))


def tame_webkit(log):
    """Stop the challenge solver from opening the YouTube app.

    yt-dlp's solver script assigns a dummy watch URL to globalThis.location. In a real
    WKWebView that is a navigation, and iOS hands it to the YouTube app, which pushes
    a-Shell into the background and breaks the way back to Shortcuts. The assignment only
    exists for JavaScript runtimes without a page, so it is renamed before it runs.
    https://github.com/grqz/yt-dlp-apple-webkit-jsi/issues/5
    """
    try:
        from yt_dlp_plugins.webkit_jsi.lib.easy import WKJSE_Webview
    except Exception as error:
        log(f'webkit solver not loaded: {error!r}')
        return
    original = WKJSE_Webview.execute_js

    def execute_js(self, script):
        return original(self, safe_script(script))

    WKJSE_Webview.execute_js = execute_js


def safe_script(script):
    return re.sub(r'globalThis\.location(\s*=(?!=))', r'globalThis.__idlp_location\1', script)


class Recorder:
    """yt-dlp logger: keeps a log file and remembers errors."""

    def __init__(self, path, ui):
        self.path, self.ui, self.errors, self.warnings = path, ui, [], []
        with contextlib.suppress(OSError):
            path.write_text(f'iDLP {VERSION}, Python {sys.version.split()[0]}, {sys.platform}\n')

    def log(self, text):
        with contextlib.suppress(OSError, UnicodeError):
            with self.path.open('a', encoding='utf-8') as file:
                file.write(f'{text}\n')

    def debug(self, text):
        self.log(text)
        match = re.match(r'\[(\w+)[^\]]*\] .*?(Downloading|Extracting|Solving)', text)
        if match and match[1] not in ('download', 'debug'):
            self.ui.live('Reading the page', None, match[1])

    info = debug

    def warning(self, text):
        self.log(f'WARNING: {text}')
        self.warnings.append(text)

    def error(self, text):
        self.log(f'ERROR: {text}')
        if not str(text).startswith('Traceback'):
            self.errors.append(re.sub(r'^ERROR:\s*', '', re.sub(r'\x1b\[[\d;]*m', '', str(text))))


class YtDlpView:
    """Turns yt-dlp hooks into steps and a progress bar."""
    WORK = {'Merger': 'Merging video and audio', 'FFmpegExtractAudio': 'Converting audio', 'ExtractAudio': 'Converting audio',
            'VideoRemuxer': 'Packaging video', 'FFmpegVideoRemuxer': 'Packaging video', 'EmbedThumbnail': 'Adding cover art',
            'Metadata': 'Writing tags', 'EmbedSubtitle': 'Adding subtitles', 'SponsorBlock': 'Checking SponsorBlock',
            'ModifyChapters': 'Cutting segments', 'MoveFiles': 'Finishing'}

    def __init__(self, ui):
        self.ui, self.current, self.done = ui, None, set()

    def progress(self, data):
        info = data.get('info_dict') or {}
        if not info.get('id'):  # subtitles and thumbnails
            return
        if info['id'] != self.current:
            self.current = info['id']
            index, total = info.get('playlist_index'), info.get('n_entries')
            self.ui.step(f'{index} of {total}' if index and total else 'Found', info.get('title') or '')
        has_video, has_audio = info.get('vcodec') != 'none', info.get('acodec') != 'none'
        label = 'Downloading' if has_video == has_audio else 'Downloading video' if has_video else 'Downloading audio'
        if data.get('status') == 'finished':
            key = data.get('filename')
            if key not in self.done:
                self.done.add(key)
                size = data.get('total_bytes') or data.get('downloaded_bytes')
                self.ui.step(label.replace('Downloading', 'Downloaded'), human(size) if size else '')
            return
        have, total = data.get('downloaded_bytes') or 0, data.get('total_bytes') or data.get('total_bytes_estimate')
        parts = [f'{human(data["speed"])}/s' if data.get('speed') else '',
                 amount(have, total) if total else human(have),
                 f'{clock(data["eta"])} left' if data.get('eta') else '']
        self.ui.live(label, have / total if total else None, ' · '.join(p for p in parts if p))

    def process(self, data):
        if data.get('status') == 'started':
            self.ui.live(self.WORK.get(data.get('postprocessor'), 'Processing'), force=True)


def soften(ydl, view, recorder):
    """Cover art, tags or subtitles must never cost the user the actual download."""
    for group in ydl._pps.values():
        for processor in group:
            if type(processor).__name__.removesuffix('PP') not in COSMETIC:
                continue

            def run(info, _run=processor.run, _name=type(processor).__name__):
                try:
                    return _run(info)
                except Exception as error:
                    recorder.warning(f'{_name} skipped: {error}')
                    view.ui.step('Skipped an extra', _name.removesuffix('PP'), '○', DIM)
                    return [], info
            processor.run = run


def run_ytdlp(yt_dlp, args, ui, recorder):
    try:
        options = yt_dlp.parse_options(args).ydl_opts
    except SystemExit as error:
        raise EngineError('Invalid yt-dlp options', 'Check Settings, Advanced.', str(error)) from error
    view = YtDlpView(ui)
    options.update(logger=recorder, noprogress=True, progress_hooks=[view.progress],
                   postprocessor_hooks=[view.process])
    urls = args[args.index('--') + 1:]
    with yt_dlp.YoutubeDL(options) as ydl:
        soften(ydl, view, recorder)
        with contextlib.redirect_stdout(LineSink(recorder.log)), contextlib.redirect_stderr(LineSink(recorder.log)):
            ydl.download(urls)


class LineSink:
    """Stands in for stdout while gallery-dl runs in this process."""
    encoding, errors = 'utf-8', 'replace'

    def __init__(self, handle):
        self.handle, self.rest = handle, ''

    def write(self, text):
        *lines, self.rest = (self.rest + text).split('\n')
        for line in lines:
            if line.strip():
                self.handle(line.strip())
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False

    def reconfigure(self, **_):
        pass


def run_gallery(args, ui, recorder):
    seen = [0]

    def on_file(line):
        recorder.log(line)
        if not line.startswith('# '):
            seen[0] += 1
            ui.live(f'{seen[0]} saved', None, os.path.basename(line), force=True)

    def on_log(line):
        recorder.log(line)
        if '[error]' in line:
            recorder.errors.append(line.split('[error]', 1)[1].strip())
        elif 'Unsupported URL' in line:
            recorder.errors.append(line)

    saved = sys.stdout, sys.stderr, sys.argv
    sys.stdout, sys.stderr, sys.argv = LineSink(on_file), LineSink(on_log), ['gallery-dl', *args]
    ui.live('Reading the page', None, 'gallery-dl', force=True)
    try:
        import gallery_dl
        gallery_dl.main()
    except SystemExit as error:
        if 'KeyboardInterrupt' in str(error.code):  # gallery-dl disguises Ctrl-C
            raise KeyboardInterrupt from None
        if error.code not in (0, None) and not recorder.errors:
            recorder.errors.append(f'gallery-dl stopped: {error.code}')
    finally:
        sys.stdout, sys.stderr, sys.argv = saved
    if seen[0]:
        ui.step('Downloaded', f'{seen[0]} file{"s" * (seen[0] != 1)}')


def get_cookies(yt_dlp, conf, paths, run_dir, recorder):
    """Return a cookies.txt to use, or None. Missing cookies are normal and never an error."""
    if conf['cookies'] == 'off':
        return None
    target = run_dir / '.cookies.txt'
    if paths.cookies.is_file():
        shutil.copyfile(paths.cookies, target)  # the tools rewrite it, so work on a copy
        target.chmod(0o600)
        return target
    if conf['cookies'] == 'file':
        return None
    if IS_IOS:
        if not (Path(os.environ['HOME']) / 'Library/Cookies/Cookies.binarycookies').is_file():
            return None
        browser = 'safari'  # a-Shell's own web view, not the Safari app
    else:
        browser = conf['mac_browser']
        if browser == 'none':
            return None
    try:
        jar = yt_dlp.cookies.extract_cookies_from_browser(browser)
        if not len(jar):
            return None
        jar.save(str(target), ignore_discard=True, ignore_expires=True)
        target.chmod(0o600)
        return target
    except Exception as error:
        recorder.warning(f'cookies unavailable: {error}')
        return None


def safe_name(name):
    """A file name that survives Shortcuts, Files and Photos."""
    name = unicodedata.normalize('NFC', name)
    name = re.sub(r'[\x00-\x1f\x7f]', '', re.sub(r'[%#?\\/:*"<>|]', '_', name)).strip().lstrip('.')
    stem, dot, ext = name.rpartition('.')
    if not dot:
        stem, ext = name, ''
    while len(stem.encode()) > 200:
        stem = stem[:-1]
    return f'{stem.strip() or "download"}.{ext}' if ext else stem.strip() or 'download'


def collect(folder, bundle, title):
    """Tidy up names, zip when asked, and describe the files for the shortcut."""
    files = []
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        relative = path.relative_to(folder)
        if any(part.startswith('.') for part in relative.parts) or path.suffix in ('.part', '.ytdl', '.tmp'):
            continue
        target = path.with_name(safe_name(path.name))
        if target != path:
            clean, count = target, 1
            while target.exists() and not target.samefile(path):
                count += 1
                target = clean.with_name(f'{clean.stem} {count}{clean.suffix}')
            path.rename(target)
        files.append(target)
    if len(files) > 1 and (bundle == 'zip' or (bundle == 'auto' and len(files) > 20)):
        archive = folder / safe_name(f'{title or "iDLP"}.zip')
        partial = folder / '.bundle'
        with zipfile.ZipFile(partial, 'w', zipfile.ZIP_STORED) as bundle_file:
            for path in files:
                bundle_file.write(path, path.relative_to(folder))
                path.unlink()  # keep peak disk use near one copy
        partial.rename(archive)
        files = [archive]
    described = []
    for path in files:
        ext = path.suffix[1:].lower()
        described.append({
            'name': path.name, 'path': str(path), 'size': human(path.stat().st_size),
            'kind': next((kind for kind, exts in KINDS.items() if ext in exts), 'file'),
            'photos': 'yes' if ext in PHOTOS_OK else 'no'})
    return described


# ──────────────────────────────── engine ─────────────────────────────────
class Engine:
    def __init__(self, paths, ui):
        self.paths, self.ui = paths, ui
        self.packages = Packages(paths, ui)
        self.recorder = None

    def run(self, retry=False):
        job = read_b64(self.paths.job)
        if not isinstance(job, dict):
            self.ui.header('Nothing to do')
            self.ui.note('Share a link to iDLP or run the shortcut to start a download.')
            return None
        job['section'] = str(job.get('section') or '').strip()
        with contextlib.suppress(OSError):
            self.paths.result.unlink()
        with contextlib.suppress(OSError):
            self.paths.tried.unlink()
        conf = merge_settings(read_b64(self.paths.settings, {}), job.get('settings'), job.get('overrides'))
        mode = job.get('mode') if job.get('mode') in MODES else 'video'
        self.recorder = Recorder(self.paths.log, self.ui)
        self.ui.open(theme=is_on(conf['theme']))
        self.ui.header(subtitle(mode, job, conf))
        started = time.time()
        try:
            if mode == 'clean':
                result = self.clean()
            elif mode == 'doctor':
                result = self.doctor(conf)
            elif mode == 'update':
                result = self.update(conf)
            else:
                result = self.download(job, conf, mode, retry)
        except KeyboardInterrupt:
            result = {'status': 'cancelled', 'title': 'Cancelled', 'message': 'Run iDLP again to continue.'}
        except EngineError as error:
            result = failure(error.title, error.hint, error.detail)
        except Exception as error:
            self.recorder.log(f'{type(error).__name__}: {error}')
            title, hint, _ = explain(error)
            result = failure(title, hint, f'{type(error).__name__}: {error}')
        result.update(mode=mode, seconds=int(time.time() - started),
                      app=os.environ.get('APPNAME', ''), after=conf['after'])
        write_b64(self.paths.result, result)
        with contextlib.suppress(Exception):
            self.packages.save()
        self.report(result)
        return result

    def download(self, job, conf, mode, retry):
        if not find_urls(job.get('url')):
            raise EngineError('No link found', 'Copy or share a link that starts with https.')
        changed = self.packages.ensure(conf['channel'], conf['update_every'])
        yt_dlp = self.packages.load()
        tame_webkit(self.recorder.log)
        self.ui.step('Ready', f'yt-dlp {self.packages.state["packages"]["yt-dlp"]}'
                     if mode != 'gallery' else f'gallery-dl {self.packages.state["packages"]["gallery-dl"]}')

        run_id = job_id(job, conf)
        output, work = self.paths.output / run_id, self.paths.work / run_id
        self.sweep(run_id)
        # The work folder exists from the start of a download until its files were handed over.
        resumed = work.is_dir()
        if not resumed:
            shutil.rmtree(output, ignore_errors=True)
        output.mkdir(parents=True, exist_ok=True)
        work.mkdir(parents=True, exist_ok=True)
        if not retry and (any(work.iterdir()) or any(output.iterdir())):
            self.ui.step('Continuing', 'picking up where it stopped')

        cookies = get_cookies(yt_dlp, conf, self.paths, work, self.recorder)
        if cookies:
            self.ui.step('Signed in', 'using your cookies')
        self.ui.live('Downloading the clip' if job.get('section') else 'Reading the page', force=True)
        try:
            if mode == 'gallery':
                run_gallery(gallery_args(job, conf, output, cookies, self.paths.home / 'archive-gallery.sqlite3'),
                            self.ui, self.recorder)
            else:
                run_ytdlp(yt_dlp, ytdlp_args(job, conf, output, work, self.paths.archive, cookies),
                          self.ui, self.recorder)
        finally:
            with contextlib.suppress(OSError):
                (work / '.cookies.txt').unlink()

        self.ui.live('Finishing', force=True)
        files = collect(output, conf['bundle'], MODES[mode])
        errors = self.recorder.errors
        if not files:
            if not errors and is_on(conf['archive']) and (is_on(job.get('playlist')) or mode == 'gallery'):
                return {'status': 'info', 'title': 'Nothing new', 'message': 'Everything here was downloaded before.'}
            message = errors[-1] if errors else ('There are no subtitles' if mode == 'subtitles' else
                                                 'The page has no media iDLP can download')
            title, hint, repairable = explain(message)
            if repairable and not retry and not changed and is_on(conf['self_repair']) and self.repair(conf):
                return {'status': 'retry', 'title': 'Updated yt-dlp', 'message': 'Trying again'}
            return failure(title, hint, message)
        total = sum(os.path.getsize(file['path']) for file in files)
        if IS_MAC or not IS_IOS:
            files = self.deliver(files, output, conf)
        else:
            for file in files:
                file['path'] = str(Path(file['path']).relative_to(self.paths.home))
        shutil.rmtree(work, ignore_errors=True)
        message = human(total) if len(files) > 1 else files[0]['size']
        if errors:
            message += f', {len(errors)} could not be downloaded'
        return {'status': 'success', 'title': files[0]['name'] if len(files) == 1 else f'{len(files)} files ready',
                'message': message, 'files': files, 'count': len(files)}

    def repair(self, conf):
        """A site probably changed. Only worth a second try if there is a newer yt-dlp."""
        if time.time() - self.packages.state.get('repaired_at', 0) < 1800:
            return False
        self.ui.step('That did not work', 'checking for a newer yt-dlp', '○', WHITE)
        self.packages.state['repaired_at'] = int(time.time())
        try:
            return any(name in CORE for name in self.packages.ensure(conf['channel'], force=True))
        except EngineError:
            return False

    def deliver(self, files, output, conf):
        """macOS: move into the download folder without overwriting anything."""
        folder = Path(conf['mac_folder'] or '~/Downloads/iDLP').expanduser()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            for file in files:
                source, target, count = Path(file['path']), folder / file['name'], 1
                while target.exists():
                    count += 1
                    target = folder / f'{source.stem} {count}{source.suffix}'
                shutil.move(source, target)
                file.update(path=str(target), name=target.name)
        except OSError as error:
            raise EngineError('Could not save to your download folder',
                              f'Your files are in {output}. Check Settings, Mac, Download folder.', str(error)) from error
        shutil.rmtree(output, ignore_errors=True)
        if IS_MAC and conf['mac_after'] == 'reveal':
            quiet_run('open', '-R', files[0]['path'])
        elif IS_MAC and conf['mac_after'] == 'open':
            quiet_run('open', files[0]['path'])
        return files

    def sweep(self, keep):
        """Remove leftovers. On a phone only the current download may occupy space."""
        for root in (self.paths.output, self.paths.work):
            with contextlib.suppress(OSError):
                for entry in root.iterdir():
                    fresh = not IS_IOS and time.time() - entry.stat().st_mtime < 2 * 86400
                    if entry.name != keep and not fresh:
                        shutil.rmtree(entry, ignore_errors=True)

    def update(self, conf):
        before = dict(self.packages.state['packages'])
        self.packages.ensure(conf['channel'], force=True)
        self.packages.load()
        after = self.packages.state['packages']
        for name in ('yt-dlp', 'yt-dlp-ejs', 'yt-dlp-apple-webkit-jsi', 'gallery-dl'):
            new = before.get(name) != after.get(name)
            self.ui.step(name, f'{after.get(name)}{"  new" if new else ""}', '●' if new else '○', WHITE if new else MARK)
        changed = [n for n in ('yt-dlp', 'gallery-dl') if before.get(n) != after.get(n)]
        return {'status': 'info', 'title': 'Updated' if changed else 'Already up to date',
                'message': f'yt-dlp {after["yt-dlp"]}\ngallery-dl {after["gallery-dl"]}'}

    def doctor(self, conf):
        rows = [('iDLP', VERSION), ('Python', sys.version.split()[0]),
                ('App', f'{os.environ.get("APPNAME", sys.platform)} {os.environ.get("APPVERSION", "")}'.strip())]
        rows.append(('Free space', human(shutil.disk_usage(self.paths.home).free)))
        try:
            self.packages.ensure(conf['channel'], conf['update_every'])
            yt_dlp = self.packages.load()
            rows.append(('yt-dlp', yt_dlp.version.__version__))
            rows.append(('gallery-dl', self.packages.state['packages'].get('gallery-dl', 'missing')))
            solver = self.packages.required_solver()
            have = self.packages.state['packages'].get('yt-dlp-ejs')
            rows.append(('YouTube solver', have if have == solver else f'{have}, needs {solver}'))
        except Exception as error:
            rows.append(('yt-dlp', f'broken: {error}'))
        ffmpeg = quiet_run('ffmpeg', '-version').split('\n')[0]
        rows.append(('ffmpeg', ffmpeg.split(' ')[2] if ffmpeg.startswith('ffmpeg version') else 'missing'))
        cookies = Path(os.environ.get('HOME', '~')) / 'Library/Cookies/Cookies.binarycookies'
        rows.append(('Cookies', 'cookies.txt' if self.paths.cookies.is_file() else
                     'available' if IS_IOS and cookies.is_file() else 'none'))
        for host in ('pypi.org', 'www.youtube.com'):
            try:
                urllib.request.urlopen(urllib.request.Request(f'https://{host}', method='HEAD'), timeout=10).close()
                rows.append((host, 'reachable'))
            except Exception as error:
                rows.append((host, f'unreachable: {error}'))
        for name, value in rows:
            bad = re.search(r'missing|broken|unreachable|needs', value)
            self.ui.step(name, value, '✕' if bad else '●', WHITE if bad else MARK)
        return {'status': 'info', 'title': 'Health check', 'message': '\n'.join(f'{n}: {v}' for n, v in rows)}

    def clean(self):
        freed = 0
        for folder in (self.paths.output, self.paths.work, self.paths.packages):
            for path in folder.rglob('*') if folder.is_dir() else ():
                with contextlib.suppress(OSError):
                    freed += path.stat().st_size if path.is_file() else 0
            shutil.rmtree(folder, ignore_errors=True)
        self.packages.state = {'packages': {}, 'previous': {}}
        self.ui.step('Freed', human(freed))
        return {'status': 'info', 'title': 'Cleaned up',
                'message': f'Freed {human(freed)}. The download tools are reinstalled with your next download.'}

    def report(self, result):
        status = result['status']
        self.ui.clear_live()
        if status == 'retry':
            self.ui.step('Updated yt-dlp', 'trying again')
        elif status == 'success':
            self.ui.step(result['title'], result['message'], '✓', WHITE)
        elif status == 'info':
            self.ui.step(result['title'], '', '✓', WHITE)
        elif status == 'cancelled':
            self.ui.step(result['title'], result['message'], '○', WHITE)
        else:
            self.ui.step(result['title'], '', '✕', WHITE)
            self.ui.note(result['message'])
        self.ui.line()


def subtitle(mode, job, conf):
    bits = [MODES[mode]]
    if is_on(job.get('playlist')):
        bits[0] += ' playlist'
    if mode == 'video':
        label = dict(next(s[5] for s in SETTINGS if s[0] == 'quality'))
        bits.append(label[conf['quality']])
    elif mode == 'audio':
        bits.append(conf['audio_format'].upper() if conf['audio_format'] != 'best' else 'Original')
    urls = find_urls(job.get('url'))
    if len(urls) > 1:
        bits.append(f'{len(urls)} links')
    elif urls and mode in ('video', 'audio', 'gallery', 'subtitles', 'thumbnail'):
        bits.append(urllib.parse.urlsplit(urls[0]).netloc.removeprefix('www.').removeprefix('m.'))
    return ' · '.join(bits)


def failure(title, hint='', detail=''):
    return {'status': 'error', 'title': title, 'message': hint, 'detail': str(detail)[-1500:]}


def finish(engine):
    """Second half of every run. Works even if the first half died."""
    result = read_b64(engine.paths.result)
    job = read_b64(engine.paths.job)
    if result and result.get('status') == 'retry':
        result = engine.run(retry=True)
    elif not result and isinstance(job, dict):
        result = failure('iDLP stopped unexpectedly',
                         'Run iDLP again to continue. If it keeps happening, choose Tools, then Clean up.')
        result.update(app=os.environ.get('APPNAME', ''))
        write_b64(engine.paths.result, result)
        engine.report(result)
    if result and result['status'] == 'cancelled' and IS_IOS:
        engine.paths.result.unlink(missing_ok=True)  # the job stays, so the shortcut offers to continue
    elif IS_IOS and job and result:
        go_back(job.get('callback') or 'iDLP', engine.ui)
    conf = merge_settings(read_b64(engine.paths.settings, {}), *(
        [job.get('settings'), job.get('overrides')] if isinstance(job, dict) else []))
    engine.ui.close(theme=is_on(conf['theme']))
    return 0 if result and result['status'] in ('success', 'info') else 1


def go_back(shortcut, ui, patience=1800):
    """Reopen the shortcut. iOS refuses that from the background, so wait until we are in front.

    The result is already on disk, so if this fails the next run of the shortcut picks it up.
    """
    deadline = time.time() + patience
    told = False
    while time.time() < deadline:
        try:
            if subprocess.run(['isForeground']).returncode != 1:
                break  # 0: in front, 127: older a-Shell without this command
        except Exception:
            break
        if not told:
            ui.live('Waiting for you', None, 'Open a-Shell to continue', force=True)
            told = True
        time.sleep(1)
    ui.step('Returning to Shortcuts', '', '→', WHITE)
    name = urllib.parse.quote(shortcut)
    subprocess.run(['open', f'shortcuts://run-shortcut?name={name}&input=text&text=idlp-result'])


def main(argv):
    command = argv[0] if argv else 'help'
    run_id = argv[1] if len(argv) > 1 and re.fullmatch(r'[\w-]+', argv[1]) else ''
    if not os.environ.get('SSL_CERT_FILE') and os.path.exists('/etc/ssl/cert.pem'):
        os.environ['SSL_CERT_FILE'] = '/etc/ssl/cert.pem'  # python.org builds ship without certificates
    if IS_MAC:
        os.environ['PATH'] = f'{os.environ.get("PATH", "")}:/opt/homebrew/bin:/usr/local/bin'
    paths, ui = Paths(run_id=run_id), UI()
    engine = Engine(paths, ui)
    if command == 'run':
        result = engine.run()
        return 0 if result and result['status'] in ('success', 'info', 'retry') else 1
    if command == 'finish':
        return finish(engine)
    if command in ('update', 'doctor', 'clean'):
        paths.job, paths.result = paths.home / '.cli-job.b64', paths.home / '.cli-result.b64'
        write_b64(paths.job, {'mode': command})
        try:
            result = engine.run()
            if command == 'doctor':
                print(result['message'])
        finally:
            ui.close()
            for path in (paths.job, paths.result):
                path.unlink(missing_ok=True)
        return 0
    if command == 'version':
        print(VERSION)
        return 0
    print(__doc__)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
