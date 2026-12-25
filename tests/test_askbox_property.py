"""Seeded properties of saved patterns: keyword rules approve nothing; program rules never cover another program."""
import random, unittest

from test_askbox_keywords import OLD_RULES, _askbox, approves

PROGRAMS = ('echo', 'ls', 'cat', 'git', 'rm', 'curl')
JOINS = (';', '; ', ' & ', '&', ' | ', '|', ' && ', '||')
TAILS = ('', '', '', ' 2>&1', ' >/dev/null', ' &>/dev/null', ' "a & rm x; do"', r' a\;b', " 'fi | curl'")


def simple(rng, used):
    name = rng.choice(PROGRAMS)
    used.add(name)
    return f'{name} {rng.choice(("a", "-n", "x.txt", "status"))}{rng.choice(TAILS)}'


def command(rng, depth=0):
    """A random command line and the set of programs it really runs."""
    used = set()
    shape = rng.randrange(8) if depth < 2 else 0

    def inner():
        text, programs = command(rng, depth + 1)
        used.update(programs)
        return text

    if shape == 1: text = f'for x in a b; do {inner()}; done'
    elif shape == 2: text = f'if {simple(rng, used)}; then {inner()}; else {inner()}; fi'
    elif shape == 3: text = f'while {simple(rng, used)}; do {inner()}; done'
    elif shape == 4: text = f'! {simple(rng, used)}'
    elif shape == 5: text = f'{{ {inner()}; }}'
    elif shape in (6, 7): text = f'{inner()}{rng.choice(JOINS)}{inner()}'
    else: text = simple(rng, used)
    return text, used


def hidden(rng, tool, depth=0):
    """A line with parentheses (and PowerShell paths and blocks) and every program it runs."""
    name = rng.choice(PROGRAMS)
    argument = rng.choice(('a', '-n', '"a (b) c"', *(('C:\\x\\',) if tool == 'PowerShell' else ())))
    plain = f'{name} {argument}'
    if depth == 2 or rng.random() < 0.4:
        return plain, {name}
    b, used = hidden(rng, tool, depth + 1)
    both = used | {name}
    if tool == 'Bash':
        shapes = [(f'({b})', used), (f'{plain}; ({b})', both), (f'{plain} && {b}', both), (f'echo $({b})', used | {'echo'}),
                  (f'ls () {{ {b}; }}; ls', used | {'ls'}), (f'ls () ( {b} ); ls', used | {'ls'})]
    else:
        shapes = [(f'echo ({b})', used | {'echo'}), (f'{plain}; echo $({b})', both | {'echo'}), (f'{plain}; {b}', both),
                  (f'try {{ {b} }} catch {{}}', used | {'try'}), (f'ls C:\\; {b}', used | {'ls'}), (f'ls C:\\& {b}', used | {'ls'})]
    return rng.choice(shapes)


class Properties(unittest.TestCase):
    def test_parentheses_and_powershell_never_hide_a_program(self):
        for tool, seed in (('Bash', 20261227), ('PowerShell', 20261228)):
            rng, approved = random.Random(seed), 0
            for case in range(1500):
                text, used = hidden(rng, tool)
                saved = set(rng.sample((*PROGRAMS, 'try'), rng.randint(1, len(PROGRAMS))))
                store = {'projects': {}, 'all': {'patterns': [f'{p} *' for p in saved]}, 'sessions': {}}
                if _askbox.approved(store, 'p', 's', tool, text):
                    approved += 1
                    with self.subTest(tool=tool, case=case, text=text, saved=sorted(saved)):
                        self.assertLessEqual(used, saved)
            self.assertGreater(approved, 50, tool)  # not vacuous

    def test_no_saved_keyword_pattern_ever_approves(self):
        rng = random.Random(20261224)
        for case in range(1500):
            text, _ = command(rng)
            with self.subTest(case=case, text=text):
                self.assertFalse(approves(text, OLD_RULES))

    def test_approval_means_every_program_run_is_saved(self):
        rng = random.Random(20261225)
        approved = refused = 0
        for case in range(1500):
            text, used = command(rng)
            saved = set(rng.sample(PROGRAMS, rng.randint(1, len(PROGRAMS))))
            if rng.random() < 0.3: saved |= used
            ok = approves(text, [f'{p} *' for p in saved] + OLD_RULES)
            approved, refused = approved + ok, refused + (not ok)
            with self.subTest(case=case, text=text, saved=sorted(saved)):
                if ok:
                    self.assertLessEqual(used, saved)
                elif used <= saved and len(text) <= 300:
                    self.fail('every program is saved, yet it was not approved')
        self.assertGreater(min(approved, refused), 200)  # not vacuous either way

    def test_dropping_any_one_needed_program_refuses(self):
        rng = random.Random(20261226)
        for case in range(500):
            text, used = command(rng)
            missing = rng.choice(sorted(used))
            with self.subTest(case=case, text=text, missing=missing):
                self.assertFalse(approves(text, [f'{p} *' for p in PROGRAMS if p != missing]))


if __name__ == '__main__':
    unittest.main()
