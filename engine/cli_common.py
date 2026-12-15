"""Shared by the legion CLIs: a parser that prints a plain error (exit 2), and UTF-8 console output."""
import argparse, sys


class Quiet(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f'{self.prog}: {message}\nTry: {self.prog} --help', file=sys.stderr)
        raise SystemExit(2)


def utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):  # a project name with an emoji must not crash a cp1252 console
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
