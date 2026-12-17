import csv
import unittest
from week3.diagnostics import USAGE, describe, luna_summary


class DiagnosticTests(unittest.TestCase):
    def test_alternate_reference(self):
        data = luna_summary()
        for key, hits in (("reference", 286), ("remaining", 388)):
            matrix = data[key]
            self.assertEqual(sum(map(sum, matrix)), data["n"])
            self.assertEqual(sum(matrix[i][i] for i in range(3)), hits)
            self.assertEqual(list(map(sum, zip(*matrix))), [153, 261, 13])
        self.assertEqual((data["missed"], data["reusable"]), (111, 110))
        self.assertEqual(sum(data["remaining"][2]), 1)

    def test_require_complete_data(self):
        with USAGE.open() as f:
            rows = list(csv.DictReader(f))
        with self.assertRaises(ValueError):
            describe(rows[:-1])
        with self.assertRaises(ValueError):
            describe(rows[:-1] + [rows[0]])
