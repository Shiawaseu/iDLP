#!/usr/bin/env python3
"""Download real files with the real tools, in a throwaway folder.

    python3 scripts/smoke.py             a direct video, audio and a gallery
    python3 scripts/smoke.py --youtube   also YouTube (often blocked on CI servers)
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent / 'src' / 'idlp.py'
JOBS = [
    ('video', 'https://www.w3schools.com/html/mov_bbb.mp4', '.mp4'),
    ('audio', 'https://www.w3schools.com/html/mov_bbb.mp4', '.m4a'),
    ('gallery', 'https://commons.wikimedia.org/wiki/File:Blood_orange_sliced.jpg', '.jpg'),
]
YOUTUBE = [('video', 'https://www.youtube.com/watch?v=jNQXAC9IVRw', '.mp4')]


def main():
    failed = 0
    with tempfile.TemporaryDirectory() as home:
        env = {**os.environ, 'IDLP_HOME': home}
        for number, (mode, url, ending) in enumerate(JOBS + (YOUTUBE if '--youtube' in sys.argv else [])):
            job = {'mode': mode, 'url': url,
                   'settings': {'mac_folder': f'{home}/done', 'mac_after': 'nothing', 'audio_format': 'm4a'}}
            Path(home, f'job-{number}.b64').write_bytes(base64.b64encode(json.dumps(job).encode()))
            for step in ('run', 'finish'):
                subprocess.run([sys.executable, ENGINE, step, str(number)], env=env)
            result = json.loads(base64.b64decode(Path(home, f'result-{number}.b64').read_bytes()))
            good = result['status'] == 'success' and result['files'][0]['name'].endswith(ending)
            failed += not good
            print('PASS' if good else 'FAIL', mode, url, '' if good else json.dumps(result, indent=2), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
