import os, unittest
from pathlib import Path
from unittest import mock

from engine import state
from tests.tmpdir import TempDir


class FindProject(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.h = Path(self.tmp.name) / 'h'
        (self.h / '.solis').mkdir(parents=True)
        (self.h / '.solis' / 'state.yaml').write_text('x: 1\n', encoding='utf-8')
        self.env = {'SOLIS_HOME': str(self.h / '.solis')}

    def tearDown(self):
        self.tmp.cleanup()

    def test_solis_home_is_not_a_project(self):
        app = self.h / 'work' / 'app'
        app.mkdir(parents=True)
        self.assertEqual(state.find_project(self.env, cwd=app), app)

    def test_search_stops_at_solis_home_and_does_not_climb_past_it(self):
        # a Solis home above h (e.g. the real ~/.solis) must not be taken as a project either
        (Path(self.tmp.name) / '.solis').mkdir()
        app = self.h / 'work' / 'app'
        app.mkdir(parents=True)
        self.assertEqual(state.find_project(self.env, cwd=app), app)

    def test_user_home_is_never_a_project_even_with_another_solis_home(self):
        # the user's own home folder (and its .solis) is never a project, whatever SOLIS_HOME says
        app = self.h / 'work' / 'app'
        app.mkdir(parents=True)
        (self.h / '.solis' / 'state.yaml').unlink()
        with mock.patch.object(Path, 'home', return_value=self.h):
            self.assertEqual(state.find_project({'SOLIS_HOME': str(self.h / 'elsewhere')}, cwd=app), app)

    def test_project_below_home_with_own_solis_still_found(self):
        app = self.h / 'work' / 'app'
        (app / '.solis').mkdir(parents=True)
        (app / '.solis' / 'state.yaml').write_text('x: 1\n', encoding='utf-8')
        src = app / 'src'
        src.mkdir()
        self.assertEqual(state.find_project(self.env, cwd=src), app)
