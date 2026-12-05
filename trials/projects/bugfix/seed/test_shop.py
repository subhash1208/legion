import unittest

from shop import total


class TotalTests(unittest.TestCase):
    def test_big_order_takes_10_off(self):
        self.assertEqual(total([50.0, 30.0], 'SAVE10'), 70.0)

    def test_small_order_never_negative(self):
        self.assertEqual(total([5.0], 'SAVE10'), 0.0)


if __name__ == '__main__':
    unittest.main()
