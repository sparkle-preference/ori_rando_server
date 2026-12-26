"""A plando's per-placement enemy multipliers: the //EnemyMults= line, its storage and its download."""
import unittest


def blank():
    from seedbuilder.enemyroll import table
    return [None] * len(table()["placements"])


class MultsLineTestCase(unittest.TestCase):
    def test_a_line_reads_back_as_written(self):
        from seedbuilder import enemymults
        mults = blank()
        mults[0] = [2.0, None]
        mults[3] = [None, 0.5]
        mults[-1] = [12.0, 0.05]
        line = enemymults.meta_line(mults)
        self.assertIn(":2/,", line)
        self.assertEqual(enemymults.mults_of(line), mults)

    def test_only_positive_numbers_against_this_table_are_kept(self):
        from seedbuilder import enemymults
        mults = blank()
        mults[1] = [1.5, 2.0]
        line = enemymults.meta_line(mults)
        body = line.split(":", 1)[1]
        for bad in (enemymults.META_PREFIX + "00000000:" + body,  # another table
                    line + ",",                                    # one placement too many
                    line.replace("1.5/2", "0/2"), line.replace("1.5/2", "-1/2"), line.replace("1.5/2", "inf/2"),
                    line.replace("1.5/2", "x/2"), line.replace("1.5/2", "1.5"),
                    "//EnemyRolls=" + body, None, 5):
            self.assertIsNone(enemymults.mults_of(bad), bad)

    def test_a_line_with_nothing_set_is_none(self):
        from seedbuilder import enemymults
        mults = blank()
        mults[2] = [None, None]
        self.assertIsNone(enemymults.mults_of(enemymults.meta_line(mults)))

    def test_the_seed_keeps_good_worlds_only(self):
        from models import Seed
        from seedbuilder import enemymults
        mults = blank()
        mults[5] = [3.0, None]
        line = enemymults.meta_line(mults)
        self.assertEqual(Seed.get_enemy_mults({"1": line, "2": "junk", "w": line}), {"1": mults})
        self.assertIsNone(Seed.get_enemy_mults({"1": "junk"}))
        self.assertIsNone(Seed.get_enemy_mults(None))


class MultsDownloadTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import google.auth.credentials
        from google.cloud import ndb
        cls.ndb_client = ndb.Client(project="unit-test", credentials=google.auth.credentials.AnonymousCredentials())

    def setUp(self):
        self._ctx = self.ndb_client.context()
        self._ctx.__enter__()

    def tearDown(self):
        self._ctx.__exit__(None, None, None)

    def _seed(self, **kw):
        from models import Seed
        from seedbuilder.seedparams import SeedGenParams
        put, SeedGenParams.put = SeedGenParams.put, lambda self: None
        try:
            params = SeedGenParams.from_plando(Seed(id="uid:En", name="En", players=1, placements=[], flags=["EnemyRando"], **kw))
        finally:
            SeedGenParams.put = put
        params.tracking = False
        return params.get_seed(1).splitlines()

    def test_the_line_follows_the_rolls(self):
        from models import Seed
        from seedbuilder import enemymults
        mults = blank()
        mults[7] = [None, 4.0]
        line = enemymults.meta_line(mults)
        lines = self._seed(enemy_mults=Seed.get_enemy_mults({"1": line}))
        self.assertEqual(lines[lines.index(line) - 1].split(":")[0], "//EnemyRolls=" + enemymults.table()["version"])

    def test_health_and_damage_go_above_the_rolls_and_nothing_else_of_the_options_does(self):
        from models import Seed
        lines = self._seed(enemy_opts=Seed.get_enemy_opts({"1": "//Enemies=pool=Frogs;hp=0.5-2;dmg=vanilla;floors=on"}))
        at = lines.index("//Enemies=hp=0.5-2;dmg=vanilla")
        self.assertTrue(lines[at + 1].startswith("//EnemyRolls="))
        self.assertIsNone(Seed.get_enemy_opts({"1": "//Enemies=hp=9-1;respawn=0.25-1", "2": "junk", "x": "//Enemies=hp=vanilla", "3": None}))
        self.assertFalse(any(l.startswith("//Enemies=") for l in self._seed()))

    def test_a_plando_without_mults_has_no_line(self):
        from seedbuilder import enemymults
        self.assertFalse(any(l.startswith(enemymults.META_PREFIX) for l in self._seed()))


if __name__ == "__main__":
    unittest.main()
