import hashlib
import http.client
import io
import json
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
import idlp  # noqa: E402


def wheel(name, version, body='', requires=''):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as file:
        file.writestr(f'{name}.py', body)
        file.writestr(f'{name}-{version}.dist-info/METADATA', f'Name: {name}\n{requires}\n')
    return data.getvalue()


class PyPI:
    """An in-memory package index."""

    def __init__(self):
        self.files, self.projects, self.online = {}, {}, True

    def add(self, name, version, python='>=3.8', yanked=False, damaged=False, **kwargs):
        data = wheel(name.replace('-', '_'), version, **kwargs)
        url = f'https://files/{name}-{version}.whl'
        self.files[url] = data + (b'x' if damaged else b'')
        self.projects.setdefault(name, {'releases': {}})['releases'][version] = [{
            'filename': f'{name}-{version}-py3-none-any.whl', 'url': url, 'yanked': yanked,
            'requires_python': python, 'digests': {'sha256': hashlib.sha256(data).hexdigest()}}]

    def fetch(self, url, timeout=0):
        if not self.online:
            raise OSError('offline')
        if url in self.files:
            return self.files[url]
        return json.dumps(self.projects[url.split('/')[4]]).encode()


class Base(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.ui = idlp.UI(io.StringIO(), color=False)


class Install(Base):
    def setUp(self):
        super().setUp()
        self.pypi = PyPI()
        for name in [*idlp.CORE, *idlp.SUPPORT, 'imageio-ffmpeg']:
            self.pypi.add(name, '1.0')
        self.release('2026.1.1', '0.8.0')
        self.pypi.add('yt-dlp-ejs', '0.8.0')
        self.pypi.add('yt-dlp-ejs', '0.9.0')
        patcher = mock.patch.object(idlp, 'fetch', self.pypi.fetch)
        patcher.start()
        self.addCleanup(patcher.stop)
        saved = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), saved))

    def release(self, version, solver, body='', **kwargs):
        self.pypi.add('yt-dlp', version, body=body or f'V = {version!r}',
                      requires=f'Requires-Dist: yt-dlp-ejs=={solver}; extra == "default"', **kwargs)

    def packages(self):
        return idlp.Packages(idlp.Paths(self.home), self.ui)

    def test_solver_matches_yt_dlp(self):
        """SW-DLT #140, #150: a newer yt-dlp-ejs silently disables YouTube."""
        packages = self.packages()
        packages.ensure()
        self.assertEqual(self.packages().state['packages']['yt-dlp-ejs'], '0.8.0')
        self.release('2026.2.1', '0.9.0')
        self.assertIn('yt-dlp-ejs', packages.ensure(force=True))
        self.assertEqual(packages.state['packages']['yt-dlp-ejs'], '0.9.0')

    def test_only_checks_when_due(self):
        packages = self.packages()
        packages.ensure()
        self.release('2026.2.1', '0.8.0')
        self.assertEqual(packages.ensure(every='daily'), [])
        packages.state['checked_at'] = time.time() - 90000
        self.assertEqual(packages.ensure(every='never'), [])
        self.assertEqual(packages.ensure(every='daily'), ['yt-dlp'])

    def test_offline(self):
        packages = self.packages()
        self.pypi.online = False
        with self.assertRaises(idlp.EngineError):
            packages.ensure()
        self.pypi.online = True
        packages.ensure()
        self.pypi.online = False
        packages.state['checked_at'] = 0
        self.assertEqual(packages.ensure(), [])
        with self.assertRaises(idlp.EngineError):
            packages.ensure(force=True)
        for error in (http.client.IncompleteRead(b''), ValueError('login page')):
            with mock.patch.object(idlp, 'fetch', side_effect=error):
                self.assertEqual(packages.ensure(), [])

    def test_skips_unusable_releases(self):
        self.release('2026.3.1', '0.8.0', python='>=9.0')
        self.release('2026.3.2', '0.8.0', yanked=True)
        self.release('2026.3.3.1.dev0', '0.8.0')
        packages = self.packages()
        packages.ensure()
        self.assertEqual(packages.state['packages']['yt-dlp'], '2026.1.1')
        packages.ensure(channel='nightly', force=True)
        self.assertEqual(packages.state['packages']['yt-dlp'], '2026.3.3.1.dev0')

    def test_damaged_update_keeps_the_old_version(self):
        packages = self.packages()
        packages.ensure()
        self.release('2026.2.1', '0.8.0', damaged=True)
        packages.state['checked_at'] = 0
        self.assertEqual(packages.ensure(), [])
        self.assertEqual(packages.load().V, '2026.1.1')

    def test_broken_release_rolls_back(self):
        packages = self.packages()
        packages.ensure()
        self.release('2026.2.1', '0.9.0', body='raise ImportError("broken release")')
        packages.ensure(force=True)
        self.assertEqual(packages.load().V, '2026.1.1')
        self.assertEqual(packages.state['packages']['yt-dlp-ejs'], '0.8.0')

    def test_missing_folder_is_reinstalled(self):
        """SW-DLT #146, #147: "No module named yt_dlp"."""
        packages = self.packages()
        packages.ensure()
        shutil.rmtree(packages.folder('yt-dlp', '2026.1.1'))
        self.assertIn('yt-dlp', packages.ensure(every='never'))


class Helpers(Base):
    def test_versions(self):
        ordered = ['2025.12.8', '2026.1.1', '2026.1.1.232800.dev0', '2026.10.2']
        self.assertEqual(sorted(reversed(ordered), key=idlp.version_key), ordered)
        for spec, python, expected in (('>=3.10', (3, 13, 1), True), ('>=3.14', (3, 13, 9), False),
                                       ('>=3.8,<3.13', (3, 13, 0), False), ('!=3.9.*,>=3.8', (3, 9, 2), False),
                                       ('<4', (3, 13, 0), True), ('', (3, 13, 0), True), (None, (3, 9, 0), True)):
            self.assertEqual(idlp.python_ok(spec, python), expected, spec)

    def test_settings(self):
        conf = idlp.merge_settings({'quality': '720', 'nonsense': 1}, '{"quality": "9000", "fps": "30"}', None, 'x')
        self.assertEqual((conf['quality'], conf['fps']), ('720', '30'))
        self.assertNotIn('nonsense', conf)
        for key, _, _, _, default, choices in idlp.SETTINGS:
            if choices:
                self.assertIn(default, [c[0] for c in choices], key)

    def test_urls(self):
        self.assertEqual(idlp.find_urls('see https://a.b/c?d=1&e=2, and (https://x.y/z_(1)) https://a.b/c?d=1&e=2.'),
                         ['https://a.b/c?d=1&e=2', 'https://x.y/z_(1)'])
        self.assertEqual(idlp.find_urls(None), [])

    def args(self, job, **settings):
        return idlp.ytdlp_args({'url': 'https://a.b/c', **job}, idlp.merge_settings(settings), 'O', 'W', 'A')

    def test_arguments(self):
        args = self.args({'mode': 'video'}, quality='720', fps='30')
        self.assertIn('lang,vcodec:h264,res:720,fps:30,acodec:aac', args)
        self.assertFalse(any('[height' in a for a in args), 'quality must never be a hard filter (SW-DLT #142)')
        self.assertEqual(args[-2:], ['--', 'https://a.b/c'])
        self.assertIn('--no-playlist', args)
        args = self.args({'mode': 'audio', 'playlist': 'yes'}, audio_format='wav', playlist_items='1, 3', archive='on')
        self.assertIn('1,3', args)
        self.assertIn('--download-archive', args)
        self.assertNotIn('--embed-thumbnail', args)
        self.assertIn('*0:10-1:00', self.args({'mode': 'video', 'section': '0:10 - 1:00'}))
        self.assertIn('--write-pages', self.args({'mode': 'video'}, ytdlp_args='--write-pages'))
        gallery = idlp.gallery_args({'url': 'https://a.b/c'}, idlp.merge_settings({}), 'O', 'C')
        self.assertEqual(gallery[-1], 'https://a.b/c')
        self.assertIn('--cookies', gallery)

    def test_webkit_navigation_is_removed(self):
        """SW-DLT #134, #139, #151: the solver opened the YouTube app."""
        script = 'x;globalThis.location = new URL("https://www.youtube.com/watch?v=yt-dlp-wins");' \
                 'if (globalThis.location === y) z;'
        safe = idlp.safe_script(script)
        self.assertNotRegex(safe, r'globalThis\.location\s*=[^=]')
        self.assertIn('globalThis.location === y', safe)

    def test_errors(self):
        for message, title, repairable in (
            ("Sign in to confirm you’re not a bot", 'The site wants you to sign in', False),
            ('unable to download video data: HTTP Error 403: Forbidden', 'The site refused the download', True),
            ('This video is private', 'This is private', False),
            ('[youtube] x: This video is unavailable', 'This link is unavailable', True),
            ('Unsupported URL: https://a', 'This website is not supported', True),
            ('[Errno 28] No space left on device', 'Your device is full', False),
            ('<urlopen error timed out>', 'Connection problem', False),
            ('something new', 'The download failed', True)):
            found = idlp.explain(message)
            self.assertEqual((found[0], found[2]), (title, repairable), message)

    def test_names(self):
        self.assertEqual(idlp.safe_name('100% real? #1.mp4'), '100_ real_ _1.mp4')
        self.assertEqual(idlp.safe_name('...'), 'download')
        self.assertLessEqual(len(idlp.safe_name('語' * 300 + '.mp4').encode()), 255)

    def test_collect(self):
        out = self.home / 'out'
        out.mkdir()
        for name in ('a%.mp4', 'a_.mp4', 'b.part', '.hidden', 'c.txt'):
            (out / name).write_text('x')
        files = idlp.collect(out, 'separate', 'T')
        self.assertEqual(sorted(f['name'] for f in files), ['a_ 2.mp4', 'a_.mp4', 'c.txt'])
        self.assertEqual({f['name']: f['photos'] for f in files}['c.txt'], 'no')
        files = idlp.collect(out, 'zip', 'T')
        self.assertEqual([f['name'] for f in files], ['T.zip'])
        with zipfile.ZipFile(files[0]['path']) as bundle:
            self.assertEqual(len(bundle.namelist()), 3)

    def test_collect_long_and_decomposed_names(self):
        out = self.home / 'out'
        out.mkdir()
        for ending in 'ab':
            (out / ('x' * 210 + ending + '.jpg')).write_text('x')
        (out / 'cafe\u0301.jpg').write_text('x')
        names = sorted(f['name'] for f in idlp.collect(out, 'separate', 'T'))
        self.assertEqual(names, ['caf\u00e9.jpg', 'x' * 200 + ' 2.jpg', 'x' * 200 + '.jpg'])

    def test_theme_is_undone_by_finish(self):
        paths = idlp.Paths(self.home)
        idlp.write_b64(paths.job, {'mode': 'clean'})
        for command in ('run', 'finish'):
            ui = idlp.UI(io.StringIO(), color=True)
            engine = idlp.Engine(paths, ui)
            engine.run() if command == 'run' else idlp.finish(engine)
            self.assertIn('\x1b]11;' if command == 'run' else '\x1b]111', ui.out.getvalue())

    def test_unwritable_mac_folder_keeps_the_files(self):
        paths = idlp.Paths(self.home)
        paths.home.joinpath('blocked').write_text('a file, not a folder')
        engine = idlp.Engine(paths, self.ui)
        job = {'mode': 'video', 'url': 'https://a.b/c', 'settings': {'mac_folder': str(self.home / 'blocked')}}

        def download(yt_dlp, args, ui, recorder):
            home = next(a[5:] for a in args if a.startswith('home:'))
            Path(home, 'v.mp4').write_text('x')
            calls.append(len(list(Path(home).iterdir())))
        calls = []
        engine.packages.state['packages'] = {'yt-dlp': '1'}
        with mock.patch.multiple(idlp, IS_IOS=False, run_ytdlp=download, tame_webkit=lambda log: None), \
                mock.patch.object(engine.packages, 'ensure', return_value=[]), \
                mock.patch.object(engine.packages, 'load'):
            for _ in range(2):
                idlp.write_b64(paths.job, job)
                self.assertEqual(engine.run()['title'], 'Could not save to your download folder')
            self.assertEqual(len(list(paths.output.rglob('v.mp4'))), 1)

    def test_amount(self):
        self.assertEqual(idlp.amount(6_600_000, 10_300_000), '6.6 of 10.3 MB')
        self.assertEqual(idlp.amount(500_000, 10_300_000), '500 KB of 10.3 MB')
        self.assertEqual(idlp.amount(0, 10), '0 of 10 B')

    def test_interface_fits_a_phone(self):
        with mock.patch.dict('os.environ', COLUMNS='40'):
            self.ui.live_ok = True
            self.ui.header('Video · Best available · a-very-long-domain-name.example.com')
            self.ui.step('Found', 'とても長い日本語のタイトル' * 5)
            self.ui.note('word ' * 40)
            self.ui.live('Downloading video', 0.42, '12 MB/s  43 MB of 80 MB  1:20:05 left and more text', force=True)
            for line in self.ui.out.getvalue().replace('\r', '').replace('\x1b[2K', '').split('\n'):
                self.assertLessEqual(idlp.cells(line), 40, line)


if __name__ == '__main__':
    unittest.main()
