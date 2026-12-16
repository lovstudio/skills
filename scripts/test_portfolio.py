import unittest
from validate_deps import validate


class PortfolioTest(unittest.TestCase):
    def test_grouping_is_not_a_dependency_or_an_entitlement(self):
        product = dict.fromkeys(("zh", "en", "label_zh", "label_en", "summary_zh", "summary_en"), "Example")
        root = dict(name="root", portfolio=dict(product, rank=1, members=["child"]))
        child = dict(name="child", paid=True, repo="example/source")
        self.assertEqual(validate([root, child]), [])
        self.assertNotIn("depends_on", root)
        self.assertTrue(child["paid"])
        for attrs in [dict(test=True), dict(pricing=dict(visibility="internal")), dict(name="elsewhere")]:
            self.assertTrue(validate([root, dict(child, **attrs)]))
        other = dict(name="other", portfolio=dict(product, rank=1, members=["child"]))
        problems = validate([root, child, other])
        self.assertTrue(any("already listed" in error for error in problems))
        self.assertTrue(any("rank" in error for error in problems))
