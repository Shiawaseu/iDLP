import base64
import json
import re
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'tests'), str(ROOT / 'src')]
import build  # noqa: E402
import idlp  # noqa: E402
from simulator import Simulator  # noqa: E402

VERSION = '9.9.9'
LINK = 'https://example.com/watch?v=1&list=a\'b"$(x)'
ENGINE = build.engine_source(VERSION, 'me/iDLP')
BUILD = re.search(r"^BUILD = '(\w{12})'", ENGINE, re.M)[1]


def b64(data):
    return base64.b64encode(json.dumps(data).encode()).decode()


class Flow(unittest.TestCase):
    empty_is_value = False

    @classmethod
    def setUpClass(cls):
        cls.actions = build.build(VERSION, 'me/iDLP', ENGINE).plist()['WFWorkflowActions']

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.bin = self.home / 'bin'
        self.bin.mkdir()
        self.opened = self.home / 'opened'
        for name, body in {
            'python': f'exec "{sys.executable}" "$@"',
            'python3': f'exec "{sys.executable}" "$@"',
            'hideKeyboard': '', 'isForeground': 'exit 0', 'config': '', 'internalbrowser': 'echo "$@"',
            'open': f'case "$1" in -a) "$3" >/dev/null 2>&1 & ;; *) echo "$1" >> "{self.opened}";; esac',
        }.items():
            path = self.bin / name
            path.write_text(f'#!/bin/sh\n{body}\n')
            path.chmod(0o755)

    def folder(self, mac=False):
        return self.home / ('Library/Application Support/iDLP' if mac else 'Documents/iDLP')

    def install(self, mac=False, engine=BUILD, **settings):
        """Pretend iDLP ran before, with a fake yt-dlp."""
        folder = self.folder(mac)
        names = [*idlp.CORE, *idlp.SUPPORT, 'yt-dlp-ejs', 'imageio-ffmpeg']
        for name in names:
            (folder / 'packages' / f'{name}-1').mkdir(parents=True)
        shutil.copy(ROOT / 'tests' / 'fake_yt_dlp.py', folder / 'packages' / 'yt-dlp-1' / 'yt_dlp.py')
        (folder / 'idlp.py').write_text(ENGINE, 'utf-8')
        (folder / 'state.b64').write_text(b64({
            'engine': engine, 'app': 'a-Shell-mini', 'packages': dict.fromkeys(names, '1'),
            'checked_at': time.time() + 1000, 'repaired_at': time.time()}))
        if settings:
            (folder / 'settings.b64').write_text(b64(settings))

    def play(self, *answers, device='iPhone', **options):
        sim = Simulator(self.actions, self.home, self.bin, device, answers,
                        empty_is_value=self.empty_is_value, **options).run()
        self.assertEqual(sim.answers, [], f'unused answers; {sim.events}')
        return sim

    def result(self):
        return json.loads(base64.b64decode((self.folder() / 'result.b64').read_bytes()))

    def saved(self, mac=False):
        return json.loads(base64.b64decode((self.folder(mac) / 'settings.b64').read_bytes()))

    def kinds(self, sim, *wanted):
        return [e for e in sim.events if e[0] in wanted]

    # ── iPhone ──
    def test_share_video_and_save_to_photos(self):
        self.install()
        sim = self.play('Video', shared=LINK)
        self.assertIn('return', sim.terminal.lower())
        self.assertEqual(self.opened.read_text().strip(),
                         'shortcuts://run-shortcut?name=iDLP&input=text&text=idlp-result')
        self.assertEqual(self.result()['files'][0]['name'], 'clip.mp4')
        sim = self.play('Save to Photos', shared='idlp-result')
        self.assertEqual(self.kinds(sim, 'photos', 'share'), [('photos', ['clip.mp4'])])
        self.assertIn(('read', 'AsheKube.app.a-Shell-mini'), sim.events)
        self.assertFalse((self.folder() / 'result.b64').exists())
        self.assertFalse((self.folder() / 'job.b64').exists())

    def test_link_survives_quoting(self):
        self.install()
        self.play('Audio', shared=LINK)
        job = json.loads(base64.b64decode((self.folder() / 'job.b64').read_bytes()))
        self.assertEqual((job['url'], job['mode'], job['shortcut']), (LINK, 'audio', VERSION))

    def test_first_run_installs_the_engine(self):
        sim = Simulator(self.actions, self.home, self.bin, answers=['Video'], shared=LINK,
                        empty_is_value=self.empty_is_value)
        commands = []
        real = sim.do_AsheKube_app_a_Shell_ExecuteCommandIntent

        def ashell(p):
            command = sim.value(p['command'])
            if p['openWindow'] == 'open':
                commands.append(command)
                p = {**p, 'command': command.replace('python idlp.py run', 'python idlp.py version')
                     .replace('python idlp.py finish', 'true')}
            return real(p)
        sim.do_AsheKube_app_a_Shell_ExecuteCommandIntent = ashell
        sim.run()
        self.assertEqual([e[1] for e in self.kinds(sim, 'alert')], ['First run'])
        self.assertNotIn('curl', commands[0])
        for leftover in ('idlp.pack', 'idlp.new', 'idlp.new.gz'):
            self.assertFalse((self.folder() / leftover).exists(), leftover)
        self.assertEqual((self.folder() / 'idlp.py').read_text('utf-8'), ENGINE)
        self.assertIn(VERSION, sim.terminal)

    def test_engine_updates_with_the_shortcut(self):
        self.install(engine='same version, older build')
        (self.folder() / 'idlp.py').write_text('raise SystemExit("old engine")')
        sim = self.play('Video', shared=LINK)
        self.assertEqual(self.kinds(sim, 'alert'), [])
        self.assertEqual(self.result()['status'], 'success')
        state = json.loads(base64.b64decode((self.folder() / 'state.b64').read_bytes()))
        self.assertEqual(state['engine'], BUILD)

    def test_clipboard_and_mixed_files(self):
        self.install(after='photos')
        self.play('Video', clipboard='look https://example.com/many')
        sim = self.play(shared='idlp-result')
        self.assertEqual(self.kinds(sim, 'photos', 'share'),
                         [('photos', ['one.mp4', 'two.jpg']), ('share', ['song 100__.opus'])])

    def test_no_link_asks_for_one(self):
        self.install()
        sim = self.play('Video', 'nothing here')
        self.assertEqual(sim.events[-1][1], 'No link found')
        self.play('Video', 'https://example.com/x')
        self.assertEqual(self.result()['status'], 'success')

    def test_default_action_skips_the_menu(self):
        self.install(default_action='audio', after='share')
        sim = self.play(shared='https://example.com/x')
        self.assertEqual(self.kinds(sim, 'list', 'menu'), [])
        sim = self.play(shared='idlp-result')
        self.assertEqual(self.kinds(sim, 'share'), [('share', ['clip.mp4'])])

    def test_error_details_and_retry(self):
        self.install()
        self.play('Video', shared='https://example.com/private')
        sim = self.play('Show details', shared='idlp-result')
        self.assertIn('This is private', self.kinds(sim, 'menu')[0][1])
        self.assertIn('yt-dlp 1', sim.events[-2][2])
        self.play('Video', shared='https://example.com/private')
        sim = self.play('Try again', shared='idlp-result')
        self.assertEqual(self.kinds(sim, 'ashell')[-1][1], 'open')
        self.assertEqual(self.result()['status'], 'error')

    def test_new_link_beats_old_error(self):
        self.install()
        self.play('Video', shared='https://example.com/private')
        self.play('Video', shared='https://example.com/x')
        self.assertEqual(self.result()['status'], 'success')

    def test_missed_result_is_offered_on_next_run(self):
        self.install()
        self.play('Video', shared='https://example.com/x')
        sim = self.play('Preview', 'Settings', 'Done')
        self.assertEqual(self.kinds(sim, 'preview'), [('preview', ['clip.mp4'])])

    def test_cancelled_download_can_continue(self):
        self.install()
        self.play('Video', shared='https://example.com/interrupt')
        self.assertFalse(self.opened.exists())
        self.assertFalse((self.folder() / 'result.b64').exists())
        sim = self.play('Continue')
        self.assertIn('https://example.com/interrupt', self.kinds(sim, 'menu')[0][1])
        self.assertEqual(self.result()['count'], 2, 'the first file must survive the interruption')
        (self.folder() / 'result.b64').unlink()
        self.play('Discard', 'Settings', 'Done')
        self.assertFalse((self.folder() / 'job.b64').exists())

    def test_hard_crash_still_returns(self):
        self.install()
        self.play('Video', shared='https://example.com/crash')
        self.assertEqual(self.result()['title'], 'iDLP stopped unexpectedly')
        self.assertTrue(self.opened.exists())

    def test_playlist_and_options(self):
        self.install()
        for answers, expected in (
            (['Playlist', 'Audio', '1-3'], {'mode': 'audio', 'playlist': 'yes', 'o': {'playlist_items': '1-3'}}),
            (['Playlist', 'Video', ''], {'mode': 'video', 'playlist': 'yes', 'o': {}}),
            (['Choose options', 'Video in another quality', '4K', 'Best quality'],
             {'mode': 'video', 'o': {'quality': '2160', 'codec': 'any'}}),
            (['Choose options', 'Audio in another format', 'MP3'], {'mode': 'audio', 'o': {'audio_format': 'mp3'}}),
            (['Choose options', 'Video with subtitles', 'en,ar'],
             {'mode': 'video', 'o': {'sub_langs': 'en,ar ', 'subtitles': 'embed'}}),
            (['Choose options', 'Clip from a video', '0:10', '1:00'], {'mode': 'video', 'section': '0:10-1:00'}),
            (['Choose options', 'Subtitles only', 'ja'], {'mode': 'subtitles', 'o': {'sub_langs': 'ja '}}),
            (['Choose options', 'Cover image only'], {'mode': 'thumbnail'}),
        ):
            with self.subTest(answers):
                self.play(*answers, shared='https://example.com/x')
                job = json.loads(base64.b64decode((self.folder() / 'job.b64').read_bytes()))
                overrides = expected.pop('o', None)
                self.assertEqual({k: job[k] for k in expected}, expected)
                if overrides is not None:
                    self.assertEqual(idlp.as_dict(job['overrides']), overrides)
                (self.folder() / 'result.b64').unlink()

    def test_every_setting_can_be_changed(self):
        self.install()
        for key, group, title, _, default, choices in idlp.SETTINGS:
            with self.subTest(title):
                value, answer = choices[-1] if choices else ('"quoted" value', '"quoted" value')
                sim = self.play('Settings', group, title, answer, 'Done')
                self.assertEqual(self.saved()[key], value)
                shown = [e for e in self.kinds(sim, 'list') if e[1] == group][0][2]
                label = dict(choices)[default] if choices else default or 'Not set'
                self.assertIn(f'{title} · {label}', shown)
        self.assertEqual(len(self.saved()), len(idlp.SETTINGS))

    def test_tools(self):
        self.install(quality='720')
        sim = self.play('Tools', 'Sign in', 'https://instagram.com')
        self.assertEqual(sim.events[-1], ('ashell', 'open', 'internalbrowser https://instagram.com'))
        sim = self.play('Tools', 'Get the latest')
        self.assertEqual(sim.events[-1], ('url', 'https://github.com/me/iDLP/releases/latest'))
        self.play('Tools', 'Reset')
        self.assertFalse((self.folder() / 'settings.b64').exists())
        self.play('Tools', 'Clean up')
        sim = self.play(shared='idlp-result')
        self.assertEqual(sim.events[-1][1], 'Cleaned up')
        self.play('Tools', 'Uninstall')
        self.assertFalse(self.folder().exists())

    def test_old_a_shell_without_a_name(self):
        self.install()
        state = json.loads(base64.b64decode((self.folder() / 'state.b64').read_bytes()))
        (self.folder() / 'state.b64').write_text(b64({**state, 'app': ''}))
        sim = self.play('Video', 'a-Shell', shared='https://example.com/x', app='')
        self.assertIn(('app', 'AsheKube.app.a-Shell'), sim.events)

    def test_failed_delivery_never_blocks(self):
        self.install(after='photos')
        self.play('Video', shared='https://example.com/x')
        self.play(shared='idlp-result', photos_full=True)
        sim = self.play('Save it now', 'Share')
        self.assertEqual(self.kinds(sim, 'share'), [('share', ['clip.mp4'])])
        self.play('Settings', 'Done')
        self.play('Video', shared='https://example.com/x')
        self.play(shared='idlp-result', photos_full=True)
        self.play('Video', shared='https://example.com/many')
        self.assertEqual(self.result()['count'], 3)
        shutil.rmtree(self.folder() / 'output')
        sim = self.play(shared='idlp-result')
        self.assertEqual(sim.events[-2][1], 'File not found')
        self.play('Settings', 'Done')

    def test_tools_without_a_link(self):
        self.install()
        for title, mode in (('Health check', 'doctor'), ('Clean up', 'clean'), ('Update yt-dlp and gallery-dl', 'update')):
            for clipboard in ('', LINK):
                with self.subTest(title, clipboard=clipboard):
                    sim = Simulator(self.actions, self.home, self.bin, answers=['Tools', title], clipboard=clipboard,
                                    empty_is_value=self.empty_is_value)
                    jobs, real = [], sim.do_AsheKube_app_a_Shell_ExecuteCommandIntent

                    def ashell(p):
                        if p['openWindow'] != 'open':
                            return real(p)
                        jobs.append(json.loads(base64.b64decode((self.folder() / 'job.b64').read_bytes())))
                    sim.do_AsheKube_app_a_Shell_ExecuteCommandIntent = ashell
                    sim.run()
                    self.assertEqual([job['mode'] for job in jobs], [mode])
                    (self.folder() / 'job.b64').unlink()

    def test_cleared_subtitle_languages(self):
        self.install()
        for title in ('Video with subtitles', 'Subtitles only'):
            self.play('Choose options', title, '', clipboard='https://example.com/x')
            self.assertEqual(self.result()['status'], 'success')
            (self.folder() / 'result.b64').unlink()
            (self.folder() / 'job.b64').unlink()

    def test_cleared_text_setting(self):
        self.install()
        self.play('Settings', 'Playlists', 'Gallery items', '', 'Done')
        self.assertEqual(self.saved()['gallery_items'], 'none')
        self.assertEqual(idlp.merge_settings(self.saved())['gallery_items'], '')

    def test_full_a_shell(self):
        self.install(after='files')
        sim = self.play('Video', shared='https://example.com/x', app='a-Shell')
        self.assertIn(('app', 'AsheKube.app.a-Shell'), sim.events)
        sim = self.play(shared='idlp-result', app='a-Shell')
        self.assertIn(('read', 'AsheKube.app.a-Shell'), sim.events)

    # ── Mac ──
    @unittest.skipUnless(os.path.exists('/bin/zsh') or shutil.which('zsh'), 'needs zsh')
    def test_mac(self):
        target = self.home / 'My Movies'
        for window in ('on', 'off'):
            with self.subTest(window):
                self.install(mac=True, mac_folder=str(target), mac_after='nothing', mac_terminal=window)
                sim = self.play('Video', shared=LINK, device='MacBook Pro')
                self.assertEqual(sim.events[-1][0], 'notify')
                self.assertEqual(sorted(p.name for p in self.folder(True).iterdir()),
                                 ['idlp.log', 'idlp.py', 'output', 'packages', 'settings.b64', 'state.b64', 'work'])
                shutil.rmtree(self.folder(True))
        self.assertEqual(sorted(p.name for p in target.iterdir()), ['clip 2.mp4', 'clip.mp4'])
        self.install(mac=True, mac_terminal='off')
        sim = self.play('Video', 'Show details', shared='https://example.com/private', device='MacBook Pro')
        self.assertEqual(sim.events[-1][1], 'Details')
        self.play('Settings', 'Video', 'Quality', '720p', 'Done', device='MacBook Pro')
        self.assertEqual(self.saved(True)['quality'], '720')


class FlowWhenEmptyTextCounts(Flow):
    """The same flows, if Shortcuts treats empty text as a value."""
    empty_is_value = True


class Structure(unittest.TestCase):
    def test_groups_and_references(self):
        actions = build.build(VERSION, 'me/iDLP', ENGINE).plist()['WFWorkflowActions']
        stack, seen, uuids = [], set(), set()

        def references(value):
            if isinstance(value, dict):
                if value.get('Type') == 'ActionOutput':
                    self.assertIn(value['OutputUUID'], seen)
                for child in value.values():
                    references(child)
            elif isinstance(value, list):
                for child in value:
                    references(child)
        for action in actions:
            p = action['WFWorkflowActionParameters']
            references(p)
            if 'UUID' in p:
                self.assertNotIn(p['UUID'], uuids)
                uuids.add(p['UUID'])
                seen.add(p['UUID'])
            if 'GroupingIdentifier' in p:
                if p['WFControlFlowMode'] == 0:
                    stack.append(p['GroupingIdentifier'])
                else:
                    self.assertEqual(stack[-1], p['GroupingIdentifier'])
                    if p['WFControlFlowMode'] == 2:
                        stack.pop()
        self.assertEqual(stack, [])


if __name__ == '__main__':
    unittest.main()
