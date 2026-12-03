import json, tempfile, unittest
from pathlib import Path

from installer import profile


class Profile(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())

    def test_write_then_read(self):
        profile.write(self.home, {'agent_name': 'Ava', 'address': 'boss', 'plan': 'max'})
        data = profile.read(self.home)
        self.assertEqual((data['agent_name'], data['address'], data['plan'], data['schema']), ('Ava', 'boss', 'max', 1))

    def test_missing_and_invalid_read_as_none(self):
        self.assertIsNone(profile.read(self.home))
        (self.home / 'profile.json').write_text('{bad', encoding='utf-8')
        self.assertIsNone(profile.read(self.home))
        (self.home / 'profile.json').write_text('[1]', encoding='utf-8')
        self.assertIsNone(profile.read(self.home))

    def test_parsers(self):
        self.assertEqual(profile.FIELDS['plan']('max'), 'max')
        for field, bad in (('plan', 'team'), ('approvals', 'never'), ('agent_name', ''), ('user_name', ''), ('agent_name', 'x' * 41),
                           ('address', 'a<b>'), ('address', 'two\nlines'), ('lite', 'maybe')):
            with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                profile.FIELDS[field](bad)
        self.assertIs(profile.FIELDS['lite']('yes'), True)
        self.assertIs(profile.FIELDS['lite']('false'), False)


if __name__ == '__main__':
    unittest.main()
