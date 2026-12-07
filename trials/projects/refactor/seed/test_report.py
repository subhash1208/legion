import io
import unittest
from contextlib import redirect_stdout

from report import monthly, yearly

# (rows, monthly output, yearly output), pinned from the current report.py.
CASES = [
    ([('a', 100.0), ('b', 50.0)],
     'Monthly subtotal: 150.00\nTax (8%): 12.00\nMonthly total: 162.00\n',
     'Yearly subtotal: 150.00\nTax (8%): 12.00\nYearly total: 162.00\n'),
    # Tax is 0.804, shown as 0.80; total 10.854 is shown as 10.85.
    ([('a', 10.05)],
     'Monthly subtotal: 10.05\nTax (8%): 0.80\nMonthly total: 10.85\n',
     'Yearly subtotal: 10.05\nTax (8%): 0.80\nYearly total: 10.85\n'),
    ([],
     'Monthly subtotal: 0.00\nTax (8%): 0.00\nMonthly total: 0.00\n',
     'Yearly subtotal: 0.00\nTax (8%): 0.00\nYearly total: 0.00\n'),
]


def capture(fn, rows):
    out = io.StringIO()
    with redirect_stdout(out):
        fn(rows)
    return out.getvalue()


class ReportTests(unittest.TestCase):
    def test_monthly_prints_exact_output(self):
        for rows, expected, _ in CASES:
            with self.subTest(rows=rows):
                self.assertEqual(capture(monthly, rows), expected)

    def test_yearly_prints_exact_output(self):
        for rows, _, expected in CASES:
            with self.subTest(rows=rows):
                self.assertEqual(capture(yearly, rows), expected)


if __name__ == '__main__':
    unittest.main()
