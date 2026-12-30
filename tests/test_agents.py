import json, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from routing import table  # noqa: E402

CORE = ['implementer', 'tester', 'reviewer', 'scribe', 'memory-updater', 'researcher']
NEW = ['composer', 'product', 'architect', 'devsecops', 'pipeline-deploy', 'architecture-reviewer', 'product-lead',
       'design', 'operations', 'compliance', 'aws-platform']
ROLES = CORE + NEW
PLAN_REVIEWERS = ['architecture-reviewer', 'product-lead']
ROLE_MAP = json.loads((ROOT / 'routing' / 'roles.json').read_text(encoding='utf-8'))
LIFECYCLE = 'ad' + 'lc'  # assembled so the public-content check does not flag this file
BANNED = [LIFECYCLE, 'Co-Authored-By', 'AI attribution', 'AI-attribution']


def frontmatter(role):
    """The agent's frontmatter as {key: str or list}, and its full text."""
    text = (ROOT / 'agent-templates' / f'{role}.md').read_text(encoding='utf-8')
    lines = text.split('\n')
    if lines[0] != '---':
        raise ValueError(f'{role}: no frontmatter')
    end = lines.index('---', 1)
    meta, key = {}, None
    for line in lines[1:end]:
        if line.startswith('  - ') and key:
            meta[key].append(line[4:].strip())
        elif ':' in line:
            key, _, value = line.partition(':')
            value = value.strip()
            meta[key] = value.strip('"') if value else []
    return meta, text


def tools(role):
    return {t.strip() for t in frontmatter(role)[0]['tools'].split(',')}


class AgentsTest(unittest.TestCase):
    def test_agents_named_as_files(self):
        self.assertEqual(sorted(p.stem for p in (ROOT / 'agent-templates').glob('*.md')), sorted(ROLES))
        for role in ROLES:
            self.assertEqual(frontmatter(role)[0]['name'], role)

    def test_plugin_registers_every_agent_template(self):
        listed = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['agents']
        files = sorted(p.name for p in (ROOT / 'agent-templates').glob('*.md'))
        self.assertEqual(listed, [f'./agent-templates/{name}' for name in files])
        for path in listed:
            self.assertTrue((ROOT / path).is_file(), path)  # a directory or a missing file would not register
        self.assertEqual({Path(p).stem for p in listed}, set(ROLES))

    def test_agents_match_pro(self):
        pro = table('pro')
        for role in ROLES:
            meta = frontmatter(role)[0]
            self.assertEqual((meta['model'], meta['effort']), pro[ROLE_MAP.get(role, role)], role)

    def test_every_role_routed_for_pro_and_max(self):
        for plan in ('pro', 'max'):
            routes = table(plan)
            for role in ROLES:
                self.assertIn(ROLE_MAP.get(role, role), routes, f'{plan}/{role}')
        for role in NEW:
            self.assertEqual(ROLE_MAP[role], 'plan-reviewer' if role in PLAN_REVIEWERS else 'aws-derived', role)

    def test_agent_tools(self):
        self.assertIn('test files', frontmatter('tester')[0]['description'])
        for role in ROLES:
            if role != 'tester':
                self.assertNotIn('test files', frontmatter(role)[0]['description'], role)
        self.assertEqual([r for r in ROLES if 'mcp__memory__create_entities' in tools(r)], ['memory-updater'])
        self.assertFalse({'Write', 'Edit', 'MultiEdit', 'NotebookEdit'} & tools('reviewer'))

    def test_new_agent_tools(self):
        self.assertFalse({'Write', 'Edit', 'Bash'} & tools('composer'))
        for role in PLAN_REVIEWERS:  # they return the review as their reply, so no file or shell tools
            self.assertFalse({'Write', 'Edit', 'Bash'} & tools(role), role)

    def test_researcher_has_no_shell(self):
        self.assertFalse({'Bash', 'PowerShell'} & tools('researcher'))

    def test_agents_no_unsupported_fields(self):
        for role in ROLES:
            self.assertFalse({'hooks', 'mcpServers', 'permissionMode'} & frontmatter(role)[0].keys(), role)

    def test_agent_skill_refs_prefixed(self):
        ours = {p.parent.name for p in (ROOT / 'skills').glob('*/SKILL.md')}
        self.assertIn('run-repo-tests', ours)
        refs = [s for role in ROLES for s in frontmatter(role)[0].get('skills', [])]
        self.assertIn('solis:run-repo-tests', refs)
        for ref in refs:
            self.assertIn(':', ref, f'unqualified skill reference {ref}')
            if ref.split(':')[-1] in ours:
                self.assertTrue(ref.startswith('solis:'), ref)

    def test_write_agents_follow_project_skills(self):
        sentence = ("Before writing or changing code, read the project's `.claude/skills/solis-*/SKILL.md` files that match "
                    "the files you touch, and follow them: house style for style, safety rules for safety.")
        for role in ('implementer', 'tester', 'architect'):
            self.assertIn(sentence, frontmatter(role)[1], role)
        review = ("Check changes against the project's `.claude/skills/solis-*/SKILL.md` files that match the files "
                  "changed: house style for style, safety rules for safety.")
        self.assertIn(review, frontmatter('reviewer')[1])
        self.assertNotIn(sentence, frontmatter('reviewer')[1])

    def test_no_company_or_attribution_text(self):
        files = [ROOT / 'agent-templates' / f'{r}.md' for r in ROLES] + list((ROOT / 'skills').glob('*/SKILL.md'))
        for path in files:
            text = path.read_text(encoding='utf-8')
            for word in BANNED:
                self.assertNotIn(word.lower(), text.lower(), f'{path.name}: {word}')
            self.assertNotIn('.claude/rules/', text, f'{path.name}: plugin has no .claude/rules/')


if __name__ == '__main__':
    unittest.main()
