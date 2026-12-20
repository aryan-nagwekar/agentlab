import unittest
from workflow import route, vector


class Routing(unittest.TestCase):
    def test_empty(self):
        self.assertFalse(vector("unknown").any())
        self.assertEqual(route({"matches":[]}),"review")

    def test_ambiguous(self):
        self.assertEqual(route({"matches":[("a","",.9),("b","",.87)]}),"review")

    def test_threshold(self):
        self.assertEqual(route({"matches":[("a","",.699)]}),"review")
        self.assertEqual(route({"matches":[("a","",.71)]}),"suggest")
