"""A small compiler for Apple Shortcuts, standard library only.

Build actions in Python and get the property list that `shortcuts sign` expects:

    s = Shortcut('Hello')
    name = s.ask('Your name?')
    with s.when(name, 'is', 'Ada'):
        s.alert('Hi', text('Hello ', name))

Every action returns a reference to its output. References and variables can be
mixed into text with `text(...)`.
"""
import copy
import uuid
from contextlib import contextmanager

SLOT = '\ufffc'  # the character Shortcuts uses to mark an attachment in text


class Ref:
    """Something that can be put into a parameter: an action's output, a variable, the input."""

    def __init__(self, attachment):
        self.attachment = attachment

    def _with(self, **aggrandizement):
        attachment = copy.deepcopy(self.attachment)
        attachment.setdefault('Aggrandizements', []).append(aggrandizement)
        return Ref(attachment)

    def as_text(self):
        return self._with(Type='WFCoercionVariableAggrandizement', CoercionItemClass='WFStringContentItem')

    def as_dictionary(self):
        return self._with(Type='WFCoercionVariableAggrandizement', CoercionItemClass='WFDictionaryContentItem')

    def as_contacts(self):
        return self._with(Type='WFCoercionVariableAggrandizement', CoercionItemClass='WFContactContentItem')

    def token(self):
        return {'Value': copy.deepcopy(self.attachment), 'WFSerializationType': 'WFTextTokenAttachment'}


def var(name):
    return Ref({'Type': 'Variable', 'VariableName': name})


INPUT = Ref({'Type': 'ExtensionInput'})
CLIPBOARD = Ref({'Type': 'Clipboard'})


def text(*parts):
    """Text with references in it. Ranges are UTF-16 offsets, as Shortcuts counts them."""
    string, ranges = '', {}
    for part in parts:
        if isinstance(part, Ref):
            position = len(string.encode('utf-16-le')) // 2
            ranges[f'{{{position}, 1}}'] = copy.deepcopy(part.attachment)
            string += SLOT
        else:
            string += str(part)
    value = {'string': string}
    if ranges:
        value['attachmentsByRange'] = ranges
    return {'Value': value, 'WFSerializationType': 'WFTextTokenString'}


def as_text(value):
    return value if isinstance(value, dict) else text(value)


def as_input(value):
    return value.token() if isinstance(value, Ref) else as_text(value)


class Shortcut:
    CONDITIONS = {'is': 4, 'is not': 5, 'contains': 99, 'has value': 100, 'is empty': 101}

    def __init__(self, name, color=255, glyph=59771):
        self.name, self.color, self.glyph = name, color, glyph
        self.actions = []
        self._count = 0

    def _id(self):
        # Stable identifiers keep builds reproducible.
        self._count += 1
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f'idlp/{self.name}/{self._count}')).upper()

    def add(self, identifier, output=None, **parameters):
        if '.' not in identifier or identifier.count('.') < 3:
            identifier = f'is.workflow.actions.{identifier}'
        parameters = {k: v for k, v in parameters.items() if v is not None}
        ref = None
        if output:
            parameters['UUID'] = self._id()
            ref = Ref({'Type': 'ActionOutput', 'OutputName': output, 'OutputUUID': parameters['UUID']})
        self.actions.append({'WFWorkflowActionIdentifier': identifier, 'WFWorkflowActionParameters': parameters})
        return ref

    # ── control flow ──
    def _flow(self, kind, group, mode, **parameters):
        self.add(kind, GroupingIdentifier=group, WFControlFlowMode=mode, **parameters)

    @contextmanager
    def when(self, ref, condition, value=None):
        if condition in ('has text', 'has no text'):
            # Whether empty text counts as "a value" is not documented, so never rely on it.
            ref = self.match(ref, r'\S')
            condition = {'has text': 'has value', 'has no text': 'is empty'}[condition]
        group = self._id()
        if value is not None:
            ref = ref.as_text()
        self._flow('conditional', group, 0, WFCondition=self.CONDITIONS[condition],
                   WFInput={'Type': 'Variable', 'Variable': ref.token()}, WFConditionalActionString=value)
        yield lambda: self._flow('conditional', group, 1)
        self._flow('conditional', group, 2)

    @contextmanager
    def repeat(self, count):
        group = self._id()
        self._flow('repeat.count', group, 0, WFRepeatCount=count)
        yield
        self._flow('repeat.count', group, 2)

    @contextmanager
    def each(self, ref):
        """Yields (item, results). `results` holds the last output of every pass."""
        group, end = self._id(), self._id()

        def item_at(suffix):
            open_loops = sum({0: 1, 2: -1}.get(a['WFWorkflowActionParameters'].get('WFControlFlowMode'), 0)
                             for a in self.actions if a['WFWorkflowActionIdentifier'].endswith(suffix))
            return var('Repeat Item' if open_loops == 0 else f'Repeat Item {open_loops + 1}')
        by_each, by_all = item_at('repeat.each'), item_at(('repeat.each', 'repeat.count'))
        self._flow('repeat.each', group, 0, WFInput=ref.token())
        item = by_each
        if by_all.attachment != by_each.attachment:
            # Loops are numbered by nesting. Whether plain Repeat loops count is not documented
            # (Cherri says they do), so use whichever variable is filled.
            item = self.set('item', by_each)
            with self.when(by_all, 'has text'):
                self.set('item', by_all)
        yield item, Ref({'Type': 'ActionOutput', 'OutputName': 'Repeat Results', 'OutputUUID': end})
        self._flow('repeat.each', group, 2, UUID=end)

    def menu(self, prompt, *titles):
        """with s.menu('Pick', 'A', 'B') as choose:  with choose('A'): ..."""
        return _Menu(self, prompt, titles)

    # ── actions ──
    def comment(self, message):
        self.add('comment', WFCommentActionText=message)

    def set(self, name, value):
        if not isinstance(value, Ref):
            value = self.text(value)
        self.add('setvariable', WFVariableName=name, WFInput=value.token())
        return var(name)

    def append(self, name, ref):
        self.add('appendvariable', WFVariableName=name, WFInput=ref.token())

    def text(self, value, output='Text'):
        return self.add('gettext', output, WFTextActionText=as_text(value))

    def parse(self, ref, output='Dictionary'):
        return self.add('detect.dictionary', output, WFInput=ref.token())

    def links(self, ref):
        return self.add('detect.link', 'URLs', WFInput=text(ref))

    def lookup(self, dictionary, *key):
        return self.add('getvalueforkey', 'Dictionary Value', WFInput=dictionary.token(),
                        WFGetDictionaryValueType='Value', WFDictionaryKey=text(*key))

    def assign(self, dictionary, key, value):
        return self.add('setvalueforkey', 'Dictionary', WFDictionary=dictionary.token(),
                        WFDictionaryKey=as_text(key if isinstance(key, dict) else text(key)),
                        WFDictionaryValue=as_text(value if isinstance(value, dict) else text(value)))

    def match(self, ref, pattern):
        return self.add('text.match', 'Matches', text=text(ref), WFMatchTextPattern=pattern,
                        WFMatchTextCaseSensitive=True)

    def decode(self, ref):
        return self.add('base64encode', 'Base64 Encoded', WFInput=ref.token(), WFEncodeMode='Decode')

    def encode(self, ref):
        return self.add('base64encode', 'Base64 Encoded', WFInput=ref.token(), WFEncodeMode='Encode',
                        WFBase64LineBreakMode='None')

    def join(self, ref, separator='\n'):
        custom = separator != '\n'
        return self.add('text.combine', 'Combined Text', text=ref.token(),
                        WFTextSeparator='Custom' if custom else 'New Lines',
                        WFTextCustomSeparator=separator if custom else None)

    def ask(self, prompt, default=None):
        return self.add('ask', 'Provided Input', WFAskActionPrompt=as_text(prompt), WFInputType='Text',
                        WFAskActionDefaultAnswer=as_text(default) if default is not None else None,
                        WFAllowsMultilineText=False)

    def pick(self, ref, prompt):
        return self.add('choosefromlist', 'Chosen Item', WFInput=ref.token(),
                        WFChooseFromListActionPrompt=as_text(prompt))

    def alert(self, title, message, cancel=False):
        self.add('alert', WFAlertActionTitle=as_text(title), WFAlertActionMessage=as_text(message),
                 WFAlertActionCancelButtonShown=cancel)

    def notify(self, title, body):
        self.add('notification', WFNotificationActionTitle=as_text(title), WFNotificationActionBody=as_text(body),
                 WFNotificationActionSound=False)

    def open_url(self, url):
        self.add('openurl', WFInput=as_text(url))

    def rename(self, ref, name):
        return self.add('setitemname', 'Renamed Item', WFInput=ref.token(), WFName=name,
                        WFDontIncludeFileExtension=True)

    def stop(self):
        self.add('exit')

    def shell(self, script, stdin=None):
        """macOS only."""
        return self.add('runshellscript', 'Shell Script Result', Script=as_text(script), Shell='/bin/zsh',
                        InputMode='to stdin', Input=stdin.token() if stdin else None)

    def ashell(self, command, in_app=False):
        """a-Shell or a-Shell mini; both answer to this identifier."""
        return self.add('AsheKube.app.a-Shell.ExecuteCommandIntent', 'output', ShowWhenRun=False,
                        command=as_text(command), keepGoing=True, openWindow='open' if in_app else 'close')

    def app_file(self, bundle, folder, path):
        """Read from an app's folder in Files with the native action (a-Shell's Get File breaks on iOS 27.2)."""
        return self.add('documentpicker.open', 'File', WFGetFilePath=as_text(path), WFFileErrorIfNotFound=False,
                        WFFile={'displayName': folder, 'filename': folder, 'fileLocation': {
                            'WFFileLocationType': 'LocalStorage', 'appContainerBundleIdentifier': bundle,
                            'fileProviderDomainID': 'com.apple.FileProvider.LocalStorage', 'relativeSubpath': folder}})

    def plist(self):
        return {
            'WFWorkflowName': self.name,
            'WFWorkflowActions': self.actions,
            'WFWorkflowClientVersion': '3612.0.1.2',
            'WFWorkflowMinimumClientVersion': 900,
            'WFWorkflowMinimumClientVersionString': '900',
            'WFWorkflowIcon': {'WFWorkflowIconStartColor': self.color, 'WFWorkflowIconGlyphNumber': self.glyph},
            'WFWorkflowImportQuestions': [],
            'WFWorkflowInputContentItemClasses': [
                'WFURLContentItem', 'WFStringContentItem', 'WFRichTextContentItem', 'WFSafariWebPageContentItem'],
            'WFWorkflowOutputContentItemClasses': [],
            'WFWorkflowTypes': ['ActionExtension', 'NCWidget', 'MenuBar', 'QuickActions'],
            'WFQuickActionSurfaces': ['Services'],
            'WFWorkflowHasShortcutInputVariables': True,
            'WFWorkflowHasOutputFallback': False,
        }


class _Menu:
    def __init__(self, shortcut, prompt, titles):
        self.s, self.prompt, self.titles, self.group = shortcut, prompt, titles, shortcut._id()

    def __enter__(self):
        self.s._flow('choosefrommenu', self.group, 0, WFMenuPrompt=as_text(self.prompt), WFMenuItems=list(self.titles))
        self.left = list(self.titles)
        return self.choice

    @contextmanager
    def choice(self, title):
        assert self.left and title == self.left.pop(0), f'menu items must follow the declared order: {title}'
        self.s._flow('choosefrommenu', self.group, 1, WFMenuItemTitle=title)
        yield

    def __exit__(self, kind, *_):
        if kind is None:
            assert not self.left, f'menu items without a body: {self.left}'
            self.s._flow('choosefrommenu', self.group, 2)
