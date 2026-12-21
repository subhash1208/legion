"""Remove functions next to each install step: each takes settings (or a folder) and returns what is left.
Nothing here prompts, prints or reads the real home: every folder is under a temp folder."""
import copy, shutil, tempfile, unittest
from pathlib import Path

from installer import command, floor, plugins, projects, routing_apply, security

KEY = floor.FORK_KEY
RULES = ['Bash(rm -rf /)', 'Edit(/x)']


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)


class FloorRemoveTest(Temp):
    def test_legion_backup_suffix_is_fixed(self):
        self.assertEqual(floor.LEGION_BACKUP, '.legion-backup')

    def test_unmerge_floor_removes_legion_rules_and_drops_emptied_containers(self):
        merged, added = floor.merge_floor({}, RULES)
        self.assertEqual(floor.unmerge_floor(merged, RULES), ({}, added))
        self.assertEqual(added, RULES)

    def test_unmerge_floor_keeps_users_own_deny_rule_and_other_keys(self):
        before = {'permissions': {'allow': ['Read'], 'deny': ['Bash(mine)']}}
        merged, _ = floor.merge_floor(before, RULES)
        self.assertEqual(floor.unmerge_floor(merged, RULES), (before, RULES))

    def test_unmerge_floor_removes_only_the_rules_present(self):
        out, removed = floor.unmerge_floor({'permissions': {'deny': ['A', 'B']}}, ['A', 'C'])
        self.assertEqual((out, removed), ({'permissions': {'deny': ['B']}}, ['A']))

    def test_unmerge_floor_nothing_to_remove_keeps_empty_deny_list(self):
        s = {'permissions': {'deny': []}}
        self.assertEqual(floor.unmerge_floor(s, RULES), (s, []))

    def test_unmerge_floor_odd_shapes_leave_settings_alone(self):
        for s in ({}, {'permissions': 'odd'}, {'permissions': {'deny': 'odd'}}):
            with self.subTest(s=s):
                self.assertEqual(floor.unmerge_floor(s, RULES), (s, []))

    def test_unmerge_floor_does_not_change_its_input(self):
        s = {'permissions': {'deny': list(RULES)}}
        original = copy.deepcopy(s)
        floor.unmerge_floor(s, RULES)
        self.assertEqual(s, original)

    def test_unmerge_fork_removes_zero_and_drops_emptied_env(self):
        merged, _ = floor.merge_fork({})
        self.assertEqual(floor.unmerge_fork(merged, False), ({}, True))

    def test_unmerge_fork_keeps_user_value_unless_forced(self):
        s = {'env': {KEY: '1', 'OTHER': 'x'}}
        self.assertEqual(floor.unmerge_fork(s, False), (s, False))
        self.assertEqual(floor.unmerge_fork(s, True), ({'env': {'OTHER': 'x'}}, True))

    def test_unmerge_fork_zero_keeps_other_env_keys(self):
        self.assertEqual(floor.unmerge_fork({'env': {KEY: '0', 'X': '1'}}, False), ({'env': {'X': '1'}}, True))

    def test_unmerge_fork_absent_or_odd_env_changes_nothing(self):
        for s in ({}, {'env': []}, {'env': {'X': '1'}}):
            with self.subTest(s=s):
                self.assertEqual(floor.unmerge_fork(s, True), (s, False))


class SecurityRestoreTest(Temp):
    def test_restore_puts_before_value_back(self):
        out = security.restore({'permissions': {'defaultMode': 'acceptEdits'}}, {'permissions.defaultMode': {'before': 'auto'}})
        self.assertEqual(out, ({'permissions': {'defaultMode': 'auto'}}, ['permissions.defaultMode']))

    def test_restore_deletes_absent_key_and_drops_emptied_section(self):
        out = security.restore({'sandbox': {'enabled': True}}, {'sandbox.enabled': {'absent': True}})
        self.assertEqual(out, ({}, ['sandbox.enabled']))

    def test_restore_absent_key_keeps_other_keys_in_section(self):
        s = {'permissions': {'defaultMode': 'x', 'deny': []}}
        self.assertEqual(security.restore(s, {'permissions.defaultMode': {'absent': True}}),
                         ({'permissions': {'deny': []}}, ['permissions.defaultMode']))

    def test_restore_creates_missing_section_for_before_value(self):
        self.assertEqual(security.restore({}, {'sandbox.enabled': {'before': False}}),
                         ({'sandbox': {'enabled': False}}, ['sandbox.enabled']))

    def test_restore_already_as_before_or_absent_changes_nothing(self):
        s = {'permissions': {'defaultMode': 'auto'}}
        self.assertEqual(security.restore(s, {'permissions.defaultMode': {'before': 'auto'}, 'sandbox.enabled': {'absent': True}}), (s, []))

    def test_restore_ignores_malformed_states_and_non_dict_sections(self):
        s = {'sandbox': 'odd'}
        self.assertEqual(security.restore(s, {'permissions.x': 'auto', 'sandbox.enabled': {'before': True}}), (s, []))

    def test_befores_then_restore_gives_back_the_old_settings(self):
        old = {'permissions': {'defaultMode': 'auto'}}
        new = {'permissions': {'defaultMode': 'acceptEdits', 'deny': ['x']}, 'sandbox': {'enabled': True}}
        marks = security.befores(old, new)
        self.assertEqual(marks, {'permissions.defaultMode': {'before': 'auto'}, 'permissions.deny': {'absent': True},
                                 'sandbox.enabled': {'absent': True}})
        self.assertEqual(security.restore(new, marks)[0], old)


class PluginsRemoveTest(Temp):
    REPO = 'subhash1208/legion'

    def test_unmerge_auto_update_removes_legion_and_keeps_other_marketplaces(self):
        before = {'extraKnownMarketplaces': {'other': {'source': {'source': 'github', 'repo': 'a/b'}}}}
        merged, _ = plugins.merge_auto_update(before, self.REPO)
        self.assertEqual(plugins.unmerge_auto_update(merged), (before, True))

    def test_unmerge_auto_update_drops_emptied_marketplaces(self):
        merged, _ = plugins.merge_auto_update({}, self.REPO)
        self.assertEqual(plugins.unmerge_auto_update(merged), ({}, True))

    def test_unmerge_auto_update_absent_or_odd_changes_nothing(self):
        for s in ({}, {'extraKnownMarketplaces': []}, {'extraKnownMarketplaces': {'other': {}}}):
            with self.subTest(s=s):
                self.assertEqual(plugins.unmerge_auto_update(s), (s, False))


class RoutingRemoveTest(Temp):
    REC = {'main_model': 'opus', 'main_effort': 'high'}

    def test_unset_main_model_removes_model_and_matching_effort(self):
        s = {'model': 'opus', 'modelSettings': {'opus': {'effortLevel': 'high'}}}
        self.assertEqual(routing_apply.unset_main_model(s, self.REC), ({}, True))

    def test_unset_main_model_keeps_user_picked_model(self):
        s = {'model': 'sonnet', 'modelSettings': {'opus': {'effortLevel': 'high'}}}
        self.assertEqual(routing_apply.unset_main_model(s, self.REC), (s, False))

    def test_unset_main_model_keeps_user_changed_effort(self):
        s = {'model': 'opus', 'modelSettings': {'opus': {'effortLevel': 'low'}}}
        self.assertEqual(routing_apply.unset_main_model(s, self.REC), ({'modelSettings': {'opus': {'effortLevel': 'low'}}}, True))

    def test_unset_main_model_keeps_other_keys_and_models(self):
        s = {'model': 'opus', 'modelSettings': {'opus': {'effortLevel': 'high', 'x': 1}, 'haiku': {'effortLevel': 'low'}}}
        self.assertEqual(routing_apply.unset_main_model(s, self.REC),
                         ({'modelSettings': {'opus': {'x': 1}, 'haiku': {'effortLevel': 'low'}}}, True))

    def test_unset_main_model_odd_or_missing_record_changes_nothing(self):
        s = {'model': 'opus', 'modelSettings': 'odd'}
        self.assertEqual(routing_apply.unset_main_model(s, self.REC), ({'modelSettings': 'odd'}, True))
        self.assertEqual(routing_apply.unset_main_model(s, {'main_model': 5}), (s, False))
        self.assertEqual(routing_apply.unset_main_model(s, {}), (s, False))
        self.assertEqual(routing_apply.unset_main_model({'model': 'opus'}, self.REC), ({}, True))

    def test_legion_agents_lists_marked_legion_files_only(self):
        agents = self.tmp / 'agents'
        agents.mkdir()
        marked = f'---\nname: x\n{routing_apply.MARKER} v1 -->\n'
        for name in ('legion-implementer.md', 'legion-reviewer.md'):
            (agents / name).write_text(marked, encoding='utf-8')
        (agents / 'legion-notes.md').write_text('my own notes\n', encoding='utf-8')
        (agents / 'other.md').write_text(marked, encoding='utf-8')
        (agents / 'legion-old.txt').write_text(marked, encoding='utf-8')
        (agents / 'legion-dir.md').mkdir()
        self.assertEqual(routing_apply.legion_agents(agents),
                         [agents / 'legion-implementer.md', agents / 'legion-reviewer.md'])

    def test_legion_agents_missing_folder_is_empty(self):
        self.assertEqual(routing_apply.legion_agents(self.tmp / 'nope'), [])


class CommandRemoveTest(Temp):
    MARKED = f'#!/bin/sh\n# {command.SCRIPT_MARK}, written by the Legion installer.\n'

    def env(self):
        return {'LEGION_BIN': str(self.tmp / 'bin')}

    def test_legion_scripts_lists_both_marked_shims(self):
        bins = self.tmp / 'bin'
        bins.mkdir()
        (bins / 'legion').write_text(self.MARKED)
        (bins / 'legion.cmd').write_text(f'rem {command.SCRIPT_MARK}\r\n')
        self.assertEqual(command.legion_scripts(self.env()), [bins / 'legion', bins / 'legion.cmd'])

    def test_legion_scripts_skips_users_own_legion_without_marker(self):
        bins = self.tmp / 'bin'
        bins.mkdir()
        (bins / 'legion').write_text('#!/bin/sh\necho mine\n')
        (bins / 'legion.cmd').write_text(f'rem {command.SCRIPT_MARK}\r\n')
        self.assertEqual(command.legion_scripts(self.env()), [bins / 'legion.cmd'])

    def test_legion_scripts_ignores_other_names_and_folders(self):
        bins = self.tmp / 'bin'
        bins.mkdir()
        (bins / 'legion.bak').write_text(self.MARKED)
        (bins / 'legion').mkdir()
        self.assertEqual(command.legion_scripts(self.env()), [])

    def test_legion_scripts_missing_bin_folder_is_empty(self):
        self.assertEqual(command.legion_scripts(self.env()), [])


class ProjectsRemoveTest(Temp):
    def test_legion_skills_lists_legion_skill_folders_only(self):
        skills = self.tmp / '.claude' / 'skills'
        for name in ('legion-reviewer', 'legion-implementer', 'other'):
            (skills / name).mkdir(parents=True, exist_ok=True)
        for name in ('legion-reviewer', 'legion-implementer'):
            (skills / name / 'SKILL.md').write_text('<!-- legion-skill: generated by /legion:setup-project on 2026-12-21; edit freely, rerun keeps your edits -->\n')
        (skills / 'legion-notes.md').write_text('x')
        (self.tmp / '.legion' / 'run').mkdir(parents=True)
        self.assertEqual(projects.legion_skills(self.tmp), [skills / 'legion-implementer', skills / 'legion-reviewer'])

    def test_legion_skills_never_lists_project_run_folder(self):
        (self.tmp / '.legion' / '.claude' / 'skills' / 'legion-a').mkdir(parents=True)
        self.assertEqual(projects.legion_skills(self.tmp), [])

    def test_legion_skills_no_skills_folder_is_empty(self):
        self.assertEqual(projects.legion_skills(self.tmp), [])


class RoundTripTest(Temp):
    SHAPES = ({}, {'permissions': {'allow': ['Read']}}, {'permissions': {'deny': ['Bash(mine)']}}, {'env': {'X': '1'}})

    def test_merge_then_unmerge_floor_restores_each_settings_shape(self):
        rules = floor.floor_rules()
        for s in self.SHAPES:
            with self.subTest(s=s):
                merged, added = floor.merge_floor(s, rules)
                self.assertEqual(floor.unmerge_floor(merged, added)[0], s)

    def test_merge_then_unmerge_fork_restores_each_settings_shape(self):
        for s in self.SHAPES:
            with self.subTest(s=s):
                merged, _ = floor.merge_fork(s)
                self.assertEqual(floor.unmerge_fork(merged, False)[0], s)


if __name__ == '__main__':
    unittest.main()
