import io
import unittest
from contextlib import redirect_stdout

from report import monthly, yearly

ROWS = [('a', 100.0), ('b', 50.0)]


class ReportTests(unittest.TestCase):
    def test_monthly_prints_subtotal_tax_and_total(self):
        out = io.StringIO()
        with redirect_stdout(out):
            monthly(ROWS)
        self.assertEqual(out.getvalue(),
                         'Monthly subtotal: 150.00\nTax (8%): 12.00\nMonthly total: 162.00\n')

    def test_yearly_prints_subtotal_tax_and_total(self):
        out = io.StringIO()
        with redirect_stdout(out):
            yearly(ROWS)
        self.assertEqual(out.getvalue(),
                         'Yearly subtotal: 150.00\nTax (8%): 12.00\nYearly total: 162.00\n')


if __name__ == '__main__':
    unittest.main()
