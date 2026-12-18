import os, unittest
from pathlib import Path
from unittest import mock

from engine import state
from tests.tmpdir import TempDir


class FindProject(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.h = Path(self.tmp.name) / 'h'
        (self.h / '.legion').mkdir(parents=True)
        (self.h / '.legion' / 'state.yaml').write_text('x: 1\n', encoding='utf-8')
        self.env = {'LEGION_HOME': str(self.h / '.legion')}

    def tearDown(self):
        self.tmp.cleanup()

    def test_legion_home_is_not_a_project(self):
        app = self.h / 'work' / 'app'
        app.mkdir(parents=True)
        self.assertEqual(state.find_project(self.env, cwd=app), app)

    def test_search_stops_at_legion_home_and_does_not_climb_past_it(self):
        # a Legion home above h (e.g. the real ~/.legion) must not be taken as a project either
        (Path(self.tmp.name) / '.legion').mkdir()
        app = self.h / 'work' / 'app'
        app.mkdir(parents=True)
        self.assertEqual(state.find_project(self.env, cwd=app), app)

    def test_user_home_is_never_a_project_even_with_another_legion_home(self):
        # the user's own home folder (and its .legion) is never a project, whatever LEGION_HOME says
        app = self.h / 'work' / 'app'
        app.mkdir(parents=True)
        (self.h / '.legion' / 'state.yaml').unlink()
        with mock.patch.object(Path, 'home', return_value=self.h):
            self.assertEqual(state.find_project({'LEGION_HOME': str(self.h / 'elsewhere')}, cwd=app), app)

    def test_project_below_home_with_own_legion_still_found(self):
        app = self.h / 'work' / 'app'
        (app / '.legion').mkdir(parents=True)
        (app / '.legion' / 'state.yaml').write_text('x: 1\n', encoding='utf-8')
        src = app / 'src'
        src.mkdir()
        self.assertEqual(state.find_project(self.env, cwd=src), app)
