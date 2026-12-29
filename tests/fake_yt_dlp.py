"""Stands in for yt-dlp in the tests. What it does depends on the link."""
import argparse
import os


class version:
    __version__ = '2026.1.1'


class cookies:
    @staticmethod
    def extract_cookies_from_browser(browser):
        raise RuntimeError('no cookies in tests')


def parse_options(args):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--paths', action='append')
    known, _ = parser.parse_known_args(args)

    class Parsed:
        ydl_opts = {'home': next(p[5:] for p in known.paths if p.startswith('home:'))}
    return Parsed


class YoutubeDL:
    def __init__(self, options):
        self.options, self._pps = options, {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def download(self, urls):
        log = self.options['logger']
        for url in urls:
            if 'interrupt' in url:
                part = os.path.join(self.options['home'], 'first.mp4')
                if not os.path.exists(part):
                    open(part, 'w').close()
                    raise KeyboardInterrupt
            if 'crash' in url:
                os._exit(9)
            if 'private' in url:
                log.error('ERROR: [x] 1: This video is private. Sign in if you have been granted access')
                continue
            for name in (['one.mp4', 'two.jpg', 'song 100%?.opus'] if 'many' in url else ['clip.mp4']):
                info = {'id': name, 'title': name, 'vcodec': 'h264', 'acodec': 'aac'}
                for hook in self.options['progress_hooks']:
                    hook({'status': 'downloading', 'downloaded_bytes': 5, 'total_bytes': 10, 'info_dict': info})
                    hook({'status': 'finished', 'filename': name, 'total_bytes': 10, 'info_dict': info})
                with open(os.path.join(self.options['home'], name), 'w') as file:
                    file.write('x' * 10)
