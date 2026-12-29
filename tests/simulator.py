"""Runs a compiled shortcut without the Shortcuts app.

It interprets the property list action by action: variables, menus, dictionaries and
regular expressions behave as in Shortcuts, shell actions run for real in a sandboxed
home folder, and the person using it is a list of scripted answers.
"""
import base64
import json
import os
import re
import subprocess
from pathlib import Path

SLOT = '\ufffc'


class Exit(Exception):
    pass


class File:
    def __init__(self, path):
        self.path = Path(path)

    def __str__(self):
        return self.path.name


def flat(value):
    return [] if value is None else value if isinstance(value, list) else [value]


def to_text(value):
    if value is None:
        return ''
    if isinstance(value, dict):
        return json.dumps(value)
    if isinstance(value, list):
        return '\n'.join(to_text(v) for v in value)
    return str(value)


def to_dict(value):
    value = flat(value)[0] if flat(value) else None
    if value is None or isinstance(value, dict):
        return value
    parsed = json.loads(to_text(value))
    assert isinstance(parsed, dict), f'not a dictionary: {value!r}'
    return parsed


class Simulator:
    def __init__(self, actions, home, bin_dir, device='iPhone', answers=(), clipboard='', shared=None,
                 empty_is_value=False, app='a-Shell-mini', photos_full=False):
        self.app, self.photos_full = app, photos_full
        self.actions, self.home, self.device = actions, Path(home), device
        self.answers, self.clipboard, self.shared = list(answers), clipboard, shared
        self.empty_is_value = empty_is_value  # also decides whether Repeat loops count for "Repeat Item 2"
        self.depth = 0
        self.env = {**os.environ, 'HOME': str(home), 'PATH': f'{bin_dir}:/usr/bin:/bin:/usr/sbin:/sbin'}
        self.vars, self.out, self.events = {}, {}, []
        self.pairs = self._pair()

    def _pair(self):
        """Map every control-flow action to the positions of its group."""
        groups = {}
        for i, action in enumerate(self.actions):
            group = action['WFWorkflowActionParameters'].get('GroupingIdentifier')
            if group:
                groups.setdefault(group, []).append(i)
        return groups

    # ── values ──
    def resolve(self, attachment):
        kind = attachment['Type']
        if kind == 'Variable':
            value = self.vars.get(attachment['VariableName'])
        elif kind == 'ActionOutput':
            assert attachment['OutputUUID'] in self.out, f'read before it ran: {attachment}'
            value = self.out[attachment['OutputUUID']]
        elif kind == 'ExtensionInput':
            value = self.shared
        elif kind == 'Clipboard':
            value = self.clipboard
        else:
            raise AssertionError(kind)
        for step in attachment.get('Aggrandizements', []):
            wanted = step.get('CoercionItemClass')
            if wanted == 'WFStringContentItem' and value is not None:
                value = to_text(value)
            elif wanted == 'WFDictionaryContentItem':
                value = to_dict(value)
            elif wanted == 'WFContactContentItem':
                value = [dict(line.split(':', 1) for line in card.split('\n') if ':' in line)['FN']
                         for card in to_text(value).split('BEGIN:VCARD') if card.strip()]
        return value

    def value(self, parameter):
        if not isinstance(parameter, dict):
            return parameter
        if parameter.get('WFSerializationType') == 'WFTextTokenAttachment':
            return self.resolve(parameter['Value'])
        if parameter.get('WFSerializationType') == 'WFTextTokenString':
            value = parameter['Value']
            data, ranges = value['string'].encode('utf-16-le'), value.get('attachmentsByRange', {})
            assert value['string'].count(SLOT) == len(ranges)
            out, cursor = '', 0
            for spot in sorted(ranges, key=lambda r: int(r[1:].split(',')[0])):
                start = int(spot[1:].split(',')[0]) * 2
                assert data[start:start + 2].decode('utf-16-le') == SLOT, 'range does not point at a slot'
                out += data[cursor:start].decode('utf-16-le') + to_text(self.resolve(ranges[spot]))
                cursor = start + 2
            return out + data[cursor:].decode('utf-16-le')
        return parameter

    def answer(self, kind, options=None):
        assert self.answers, f'nobody answers this {kind}: {options}; so far: {self.events}'
        answer = self.answers.pop(0)
        if options is not None:
            hits = [o for o in options if to_text(o) == answer] or \
                   [o for o in options if to_text(o).startswith(answer)]
            assert hits, f'{answer!r} is not in {options}'
            return hits[0]
        return answer

    # ── running ──
    def run(self):
        try:
            self.block(0, len(self.actions))
        except Exit:
            pass
        return self

    def block(self, start, end):
        i = start
        while i < end:
            action = self.actions[i]
            name = action['WFWorkflowActionIdentifier'].removeprefix('is.workflow.actions.')
            p = action['WFWorkflowActionParameters']
            if 'GroupingIdentifier' in p:
                marks = self.pairs[p['GroupingIdentifier']]
                assert marks[0] == i
                getattr(self, 'flow_' + name.replace('.', '_'))(p, marks)
                i = marks[-1] + 1
                continue
            method = getattr(self, 'do_' + name.replace('.', '_').replace('-', '_'))
            result = method(p)
            self.last = result
            if 'UUID' in p:
                self.out[p['UUID']] = result
            i += 1

    def flow_conditional(self, p, marks):
        value = self.value(p['WFInput']['Variable'])
        code, wanted = p['WFCondition'], p.get('WFConditionalActionString')
        has = value not in (None, []) and (self.empty_is_value or value != '')
        truth = {4: has and to_text(value) == wanted, 5: to_text(value) != wanted,
                 99: bool(wanted) and wanted in to_text(value), 100: has, 101: not has}[code]
        if truth:
            self.block(marks[0] + 1, marks[1])
        elif len(marks) == 3:
            self.block(marks[1] + 1, marks[2])

    def flow_repeat_count(self, p, marks):
        self.depth += self.empty_is_value
        for _ in range(p['WFRepeatCount']):
            self.block(marks[0] + 1, marks[1])
        self.depth -= self.empty_is_value

    def flow_repeat_each(self, p, marks):
        self.depth += 1
        name = 'Repeat Item' if self.depth == 1 else f'Repeat Item {self.depth}'
        results = []
        for item in flat(self.value(p['WFInput'])):
            self.vars[name] = item
            self.last = None
            self.block(marks[0] + 1, marks[1])
            results.append(self.last)
        self.depth -= 1
        self.out[self.actions[marks[1]]['WFWorkflowActionParameters']['UUID']] = results

    def flow_choosefrommenu(self, p, marks):
        titles = [self.actions[m]['WFWorkflowActionParameters'].get('WFMenuItemTitle') for m in marks[1:-1]]
        assert titles == p['WFMenuItems']
        self.events.append(('menu', self.value(p['WFMenuPrompt'])))
        at = titles.index(self.answer('menu', titles)) + 1
        self.block(marks[at] + 1, marks[at + 1])

    # ── actions ──
    def do_comment(self, p):
        return self.last if hasattr(self, 'last') else None

    def do_getdevicedetails(self, p):
        return self.device

    def do_setvariable(self, p):
        self.vars[p['WFVariableName']] = self.value(p['WFInput'])
        return self.vars[p['WFVariableName']]

    def do_appendvariable(self, p):
        name = p['WFVariableName']
        self.vars[name] = flat(self.vars.get(name)) + flat(self.value(p['WFInput']))

    def do_gettext(self, p):
        return self.value(p['WFTextActionText'])

    def do_detect_dictionary(self, p):
        return to_dict(self.value(p['WFInput']))

    def do_detect_link(self, p):
        return re.findall(r'https?://\S+', self.value(p['WFInput'])) or None

    def do_getvalueforkey(self, p):
        value = to_dict(self.value(p['WFInput']))
        for part in self.value(p['WFDictionaryKey']).split('.'):
            value = value.get(part) if isinstance(value, dict) else None
        return value

    def do_setvalueforkey(self, p):
        # Shortcuts stops with an error when the key or the value is empty.
        for part in ('WFDictionaryKey', 'WFDictionaryValue'):
            assert self.value(p[part]) not in (None, ''), f'empty {part} for {self.value(p["WFDictionaryKey"])!r}'
        return {**to_dict(self.value(p['WFDictionary'])),
                self.value(p['WFDictionaryKey']): self.value(p['WFDictionaryValue'])}

    def do_text_match(self, p):
        return [m[0] for m in re.finditer(p['WFMatchTextPattern'], self.value(p['text']))] or None

    def do_text_split(self, p):
        return self.value(p['text']).split('\n')

    def do_text_combine(self, p):
        value = self.value(p['text'])
        return None if value is None else '\n'.join(map(to_text, flat(value)))

    def do_base64encode(self, p):
        value = to_text(self.value(p['WFInput']))
        if p['WFEncodeMode'] == 'Decode':
            return base64.b64decode(value).decode()
        assert p['WFBase64LineBreakMode'] == 'None'
        return base64.b64encode(value.encode()).decode()

    def do_setitemname(self, p):
        return self.value(p['WFInput'])

    def do_choosefromlist(self, p):
        options = flat(self.value(p['WFInput']))
        self.events.append(('list', self.value(p['WFChooseFromListActionPrompt']), options))
        return self.answer('list', options)

    def do_ask(self, p):
        self.events.append(('ask', self.value(p['WFAskActionPrompt'])))
        return self.answer('question')

    def do_alert(self, p):
        self.events.append(('alert', self.value(p['WFAlertActionTitle']), self.value(p['WFAlertActionMessage'])))

    def do_notification(self, p):
        self.events.append(('notify', self.value(p['WFNotificationActionTitle']),
                            self.value(p['WFNotificationActionBody'])))

    def do_openurl(self, p):
        self.events.append(('url', self.value(p['WFInput'])))

    def do_openapp(self, p):
        self.events.append(('app', p['WFSelectedApp']['BundleIdentifier']))

    def do_delay(self, p):
        pass

    def do_exit(self, p):
        raise Exit

    def _files(self, kind, p):
        self.events.append((kind, [str(f) for f in flat(self.value(p['WFInput']))]))

    def do_share(self, p):
        self._files('share', p)

    def do_savetocameraroll(self, p):
        if self.photos_full:
            raise Exit
        self._files('photos', p)

    def do_documentpicker_save(self, p):
        self._files('files', p)

    def do_previewdocument(self, p):
        self._files('preview', p)

    def do_documentpicker_open(self, p):
        place = p['WFFile']['fileLocation']
        self.events.append(('read', place['appContainerBundleIdentifier']))
        path = self.home / 'Documents' / place['relativeSubpath'] / self.value(p['WFGetFilePath'])
        assert path.is_file() or not p['WFFileErrorIfNotFound'], f'no such file: {path}'
        return File(path) if path.is_file() else None

    def do_runshellscript(self, p):
        assert self.device.startswith('Mac'), 'Run Shell Script does not exist on iOS'
        done = subprocess.run([p['Shell'], '-c', self.value(p['Script'])], env=self.env, text=True,
                              input=to_text(self.value(p['Input'])) if 'Input' in p else '',
                              stdout=subprocess.PIPE, check=True)
        return done.stdout.rstrip('\n')

    def do_AsheKube_app_a_Shell_ExecuteCommandIntent(self, p):
        assert not self.device.startswith('Mac'), 'a-Shell action on a Mac'
        command = self.value(p['command'])
        self.events.append(('ashell', p['openWindow'], command))
        output = ''
        env = {**self.env, 'APPNAME': self.app, 'COLUMNS': '48'}
        lines = command.split('\n')
        # a-Shell runs line by line and keeps the directory.
        directory = self.home
        for line in lines:
            done = subprocess.run(['/bin/sh', '-c', f'{line}\npwd > "$HOME/.pwd"'], env=env, cwd=directory, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            output += done.stdout
            directory = (self.home / '.pwd').read_text().strip() if (self.home / '.pwd').exists() else directory
        self.terminal = output
        return output
