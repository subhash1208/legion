"""Auto-update for Legion: merging the settings entry and the one-line offer, in temp folders."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer import floor, plugins  # noqa: E402
from installer.steps import Context, Options  # noqa: E402
from installer.ui import Ui  # noqa: E402


def ask_from(answers):
    answers = list(answers)

    def read(question):
        if not answers: raise AssertionError(f'unexpected question: {question}')
        return answers.pop(0)
    return read


def offer(home, answers=None, *, interactive=True, assume_yes=False, repo='subhash1208/legion', **opts):
    ui = Ui(assume_yes, interactive, out=lambda _: None, read=ask_from(answers or []))
    env = {'CLAUDE_CONFIG_DIR': str(home), 'LEGION_HOME': str(Path(home) / 'legion')}
    return plugins.offer_auto_update(Context(ui, None, env, Options(**opts)), repo)


class MergeAutoUpdateTest(unittest.TestCase):
    REPO = 'subhash1208/legion'

    def test_merge_auto_update_empty_settings_adds_github_entry(self):
        out, changed = plugins.merge_auto_update({'model': 'opus'}, self.REPO)
        self.assertTrue(changed)
        self.assertEqual(out, {'model': 'opus', 'extraKnownMarketplaces': {'legion': {
            'source': {'source': 'github', 'repo': self.REPO}, 'autoUpdate': True}}})

    def test_merge_auto_update_already_on_changes_nothing(self):
        settings = {'extraKnownMarketplaces': {'legion': {'source': {'source': 'github', 'repo': 'a/b'}, 'autoUpdate': True}}}
        out, changed = plugins.merge_auto_update(settings, self.REPO)
        self.assertFalse(changed)
        self.assertEqual(out, settings)

    def test_merge_auto_update_keeps_existing_source(self):
        settings = {'extraKnownMarketplaces': {'legion': {'source': {'source': 'github', 'repo': 'me/fork'}}}}
        out, changed = plugins.merge_auto_update(settings, self.REPO)
        self.assertTrue(changed)
        self.assertEqual(out['extraKnownMarketplaces']['legion'], {'source': {'source': 'github', 'repo': 'me/fork'}, 'autoUpdate': True})

    def test_merge_auto_update_new_entry_writes_ref_when_pinned(self):
        out, _ = plugins.merge_auto_update({}, self.REPO + '#main')
        self.assertEqual(out['extraKnownMarketplaces']['legion'], {
            'source': {'source': 'github', 'repo': self.REPO, 'ref': 'main'}, 'autoUpdate': True})

    def test_merge_auto_update_existing_source_is_kept_when_pinned(self):
        settings = {'extraKnownMarketplaces': {'legion': {'source': {'source': 'github', 'repo': 'me/fork'}}}}
        out, _ = plugins.merge_auto_update(settings, self.REPO + '#main')
        self.assertEqual(out['extraKnownMarketplaces']['legion']['source'], {'source': 'github', 'repo': 'me/fork'})

    def test_merge_auto_update_string_true_is_not_on(self):
        out, changed = plugins.merge_auto_update({'extraKnownMarketplaces': {'legion': {'autoUpdate': 'true'}}}, self.REPO)
        self.assertTrue(changed)
        self.assertIs(out['extraKnownMarketplaces']['legion']['autoUpdate'], True)

    def test_merge_auto_update_does_not_touch_its_input(self):
        settings = {'extraKnownMarketplaces': {'legion': {}}}
        plugins.merge_auto_update(settings, self.REPO)
        self.assertEqual(settings, {'extraKnownMarketplaces': {'legion': {}}})

    def test_merge_auto_update_second_pass_is_a_no_op(self):  # idempotence over a few shapes
        for settings in ({}, {'extraKnownMarketplaces': {'other': {}}}, {'extraKnownMarketplaces': {'legion': {'autoUpdate': False}}}):
            once, _ = plugins.merge_auto_update(settings, self.REPO)
            twice, changed = plugins.merge_auto_update(once, self.REPO)
            self.assertFalse(changed)
            self.assertEqual(twice, once)

    def test_merge_auto_update_non_object_marketplaces_raises(self):
        with self.assertRaises(floor.FloorError) as cm:
            plugins.merge_auto_update({'extraKnownMarketplaces': []}, self.REPO)
        self.assertIn('"extraKnownMarketplaces" is not an object', str(cm.exception))

    def test_merge_auto_update_non_object_legion_entry_raises(self):
        with self.assertRaises(floor.FloorError) as cm:
            plugins.merge_auto_update({'extraKnownMarketplaces': {'legion': 'x'}}, self.REPO)
        self.assertIn('"extraKnownMarketplaces.legion" is not an object', str(cm.exception))


class OfferAutoUpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='legion-offer-test-')
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.settings, self.backup = self.home / 'settings.json', self.home / 'settings.json.legion-backup'

    def test_offer_yes_writes_entry_and_backs_up_settings(self):
        original = '{"model": "opus"}\n'
        self.settings.write_text(original, encoding='utf-8')
        self.assertIn('Automatic updates are on', offer(self.home, ['y']))
        data = json.loads(self.settings.read_text(encoding='utf-8'))
        self.assertEqual(data['model'], 'opus')
        self.assertIs(data['extraKnownMarketplaces']['legion']['autoUpdate'], True)
        self.assertEqual(self.backup.read_text(encoding='utf-8'), original)

    def test_offer_yes_note_tells_them_legion_update(self):
        self.assertIn('ask Claude to update Legion, or run legion update in your own terminal, to refresh the legion command',
                      offer(self.home, ['y']))

    def test_offer_yes_creates_settings_when_missing(self):
        self.assertIn('Automatic updates are on', offer(self.home, ['y']))
        self.assertIs(json.loads(self.settings.read_text(encoding='utf-8'))['extraKnownMarketplaces']['legion']['autoUpdate'], True)
        self.assertFalse(self.backup.exists())

    def test_offer_existing_backup_is_kept(self):
        self.settings.write_text('{"a": 1}', encoding='utf-8')
        self.backup.write_text('ORIGINAL', encoding='utf-8')
        offer(self.home, ['y'])
        self.assertEqual(self.backup.read_text(encoding='utf-8'), 'ORIGINAL')

    def test_offer_no_leaves_settings_unchanged(self):
        self.settings.write_text('{"model": "opus"}\n', encoding='utf-8')
        note = offer(self.home, ['n'])
        self.assertTrue(note.startswith('Automatic updates are off'))
        self.assertIn('--auto-update', note)
        self.assertEqual(self.settings.read_text(encoding='utf-8'), '{"model": "opus"}\n')
        self.assertFalse(self.backup.exists())

    def test_offer_yes_flag_without_auto_update_never_asks(self):
        note = offer(self.home, None, interactive=True, assume_yes=True)
        self.assertTrue(note.startswith('Automatic updates are off'))
        self.assertFalse(self.settings.exists())

    def test_offer_empty_settings_file_is_treated_as_new(self):
        self.settings.write_text('', encoding='utf-8')
        self.assertIn('Automatic updates are on', offer(self.home, ['y']))
        self.assertIs(json.loads(self.settings.read_text(encoding='utf-8'))['extraKnownMarketplaces']['legion']['autoUpdate'], True)

    def test_offer_auto_update_option_writes_without_asking(self):
        self.assertIn('Automatic updates are on', offer(self.home, None, interactive=False, auto_update=True))
        self.assertIs(json.loads(self.settings.read_text(encoding='utf-8'))['extraKnownMarketplaces']['legion']['autoUpdate'], True)

    def test_offer_dry_run_says_would_and_writes_nothing(self):
        self.settings.write_text('{"model": "opus"}\n', encoding='utf-8')
        note = offer(self.home, None, interactive=True, auto_update=True, dry_run=True)
        self.assertEqual(note, 'Would turn on automatic updates for Legion.')
        self.assertEqual(self.settings.read_text(encoding='utf-8'), '{"model": "opus"}\n')

    def test_offer_local_or_non_github_source_is_silent_and_never_asks(self):
        for repo in (r'C:\dev\legion', 'https://github.com/subhash1208/legion', 'legion', 'a/b/c'):
            with self.subTest(repo=repo):
                self.assertEqual(offer(self.home, None, repo=repo, auto_update=True), '')
        self.assertFalse(self.settings.exists())

    def test_offer_already_on_is_silent_and_never_asks(self):
        self.settings.write_text(json.dumps({'extraKnownMarketplaces': {'legion': {'autoUpdate': True}}}), encoding='utf-8')
        self.assertEqual(offer(self.home, None), '')

    def test_offer_bad_settings_reports_and_keeps_file(self):
        for text in ('{not json', '[1, 2]', '{"extraKnownMarketplaces": []}'):
            with self.subTest(text=text):
                self.settings.write_text(text, encoding='utf-8')
                note = offer(self.home, ['y'])
                self.assertTrue(note.startswith('Could not turn on automatic updates ('))
                self.assertIn('/plugin, Marketplaces, legion', note)
                self.assertEqual(self.settings.read_text(encoding='utf-8'), text)
                self.assertFalse(self.backup.exists())

    def test_offer_unreadable_settings_reports(self):
        self.settings.mkdir()  # a folder where the file should be: an OS error on read
        self.assertTrue(offer(self.home, ['y']).startswith('Could not turn on automatic updates ('))

    def test_offer_non_utf8_settings_reports(self):
        self.settings.write_bytes(b'\xff{')
        self.assertTrue(offer(self.home, ['y']).startswith('Could not turn on automatic updates ('))

    def test_offer_write_failure_reports(self):
        with mock.patch.object(floor, 'write_json_atomic', side_effect=OSError('disk full')):
            self.assertIn('Could not turn on automatic updates (disk full)', offer(self.home, ['y']))



if __name__ == '__main__':
    unittest.main()
