"""Plain-words output and the only two kinds of question the installer asks."""
from __future__ import annotations
from typing import Callable


class Ui:
    def __init__(self, assume_yes: bool, interactive: bool,
                 out: Callable[[str], None] = print, read: Callable[[str], str] = input):
        self.assume_yes, self.interactive, self.out, self.read = assume_yes, interactive, out, read

    def say(self, text: str) -> None:
        self.out(text)

    def step(self, n: int, total: int, title: str, why: str) -> None:
        self.out(f'\nStep {n} of {total}: {title}\n  {why}')

    def ask_yes_no(self, question: str, default: bool = False) -> bool:
        if self.assume_yes: return True
        if not self.interactive: return False
        try:
            answer = self.read(f'{question} [{"Y/n" if default else "y/N"}] ').strip().lower()
        except EOFError: return default  # no answer can come: take the default
        return default if not answer else answer[0] == 'y'

    def choose(self, question: str, options: list[tuple[str, str]]) -> str | None:
        """Return the chosen key; None without a terminal. Nothing is preselected."""
        if not self.interactive: return None
        self.out(question)
        for i, (key, text) in enumerate(options, 1): self.out(f'  {i}. {key}: {text}')
        while True:
            try:
                answer = self.read(f'Type a number 1-{len(options)}: ').strip()
            except EOFError: return None  # no answer can come: caller reports nothing chosen
            if answer.isdigit() and 1 <= int(answer) <= len(options): return options[int(answer) - 1][0]
            self.out('Please type one of the numbers shown.')
