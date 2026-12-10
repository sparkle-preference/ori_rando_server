"""The unit tier installs requirements.txt alone: no *_test.py may import hypothesis or what needs it.

Run from the repo root:  python3 -m unittest test.unit_tier_test -v
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
NEEDS_HYPOTHESIS = re.compile(r"^\s*(?:from|import)\s+(?:hypothesis|test\.strategies|test\.\w+_props)\b", re.M)


class UnitTierTestCase(unittest.TestCase):

    def test_no_unit_test_imports_hypothesis_or_the_strategies(self):
        named = []
        for name in sorted(os.listdir(HERE)):
            if name.endswith("_test.py"):
                with open(os.path.join(HERE, name), encoding="utf-8") as f:
                    if NEEDS_HYPOTHESIS.search(f.read()):
                        named.append(name)
        self.assertEqual(named, [])
