"""The plando author routes: upload, delete, rename, hide, download.

Emulator-backed, since the interesting case is what a `put()` does to a taken key. Only
`User.get` is stubbed, so the test client carries an author; the rest is the prod route.

Run from the repo root:  python3 -m unittest test.plando_routes_test -v
"""
import contextlib
import json
import unittest

import main
import models
from models import Seed, User
from seedbuilder.seedparams import SeedGenParams
from test.ndb_base import EmulatorTestCase


class _OuterContext(object):
    """The request middleware opens an ndb context per request, and ndb contexts do not
    nest -- so hand it the one the test case is already inside."""

    def context(self):
        return contextlib.nullcontext()


class _PlandoRoutes(EmulatorTestCase):
    """Stubs only, no tests: a TestCase subclass inherits its parent's."""

    def setUp(self):
        super(_PlandoRoutes, self).setUp()
        self._user_get = User.__dict__["get"]
        self.user = None
        User.get = staticmethod(lambda: self.user)
        self.addCleanup(setattr, User, "get", self._user_get)
        self._ndb_client = models.client
        models.client = _OuterContext()
        self.addCleanup(setattr, models, "client", self._ndb_client)
        self._secret = main.app.secret_key
        main.app.secret_key = main.app.secret_key or "plando-test"
        self.addCleanup(setattr, main.app, "secret_key", self._secret)
        self.client = main.app.test_client()

    def author(self, uid="pl-1", name="pat"):
        user = User(id=uid, email="%s@example.com" % name, name=name,
                    teamname="%s's team" % name)
        user.put()
        self.user = user
        return user

    def seed(self, user, name, desc, hidden=False):
        s = Seed(id="%s:%s" % (user.key.id(), name), name=name, author=user.name,
                 author_key=user.key, description=desc, flags=["ForceTrees"],
                 hidden=hidden)
        s.put()
        return s

    def named(self, user, name):
        return Seed.get_by_id("%s:%s" % (user.key.id(), name))


class RenameTestCase(_PlandoRoutes):
    def test_rename_moves_the_seed(self):
        user = self.author()
        self.seed(user, "alpha", "the original")
        r = self.client.get("/plando/alpha/rename/beta")
        self.assertEqual(r.status_code, 302)
        self.assertIsNone(self.named(user, "alpha"))
        self.assertEqual(self.named(user, "beta").description, "the original")

    def test_an_occupied_name_changes_nothing(self):
        """A rename onto a name the author already uses would put() over that key.
        Both seeds are somebody's work and neither is recoverable."""
        user = self.author()
        self.seed(user, "alpha", "the one being renamed")
        self.seed(user, "beta", "a seed that already exists")
        r = self.client.get("/plando/alpha/rename/beta")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.named(user, "beta").description, "a seed that already exists",
                         "the rename overwrote a seed that was already there")
        self.assertIsNotNone(self.named(user, "alpha"),
                             "the source was deleted into an overwrite")

    def test_a_copy_onto_an_occupied_name_changes_nothing(self):
        user = self.author()
        self.seed(user, "alpha", "the source")
        self.seed(user, "beta", "a seed that already exists")
        r = self.client.get("/plando/alpha/rename/beta?cp=1")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.named(user, "beta").description, "a seed that already exists")
        self.assertEqual(self.named(user, "alpha").description, "the source")

    def test_a_copy_keeps_the_source(self):
        user = self.author()
        self.seed(user, "alpha", "the source")
        r = self.client.get("/plando/alpha/rename/gamma?cp=1")
        self.assertEqual(r.status_code, 302)
        self.assertIsNotNone(self.named(user, "alpha"), "cp=1 must not delete the source")
        self.assertEqual(self.named(user, "gamma").description, "the source")

    def test_renaming_to_the_same_name_is_not_a_way_to_lose_it(self):
        user = self.author()
        self.seed(user, "alpha", "the only copy")
        self.client.get("/plando/alpha/rename/alpha")
        self.assertIsNotNone(self.named(user, "alpha"), "a no-op rename deleted the seed")
        self.assertEqual(self.named(user, "alpha").description, "the only copy")

    def test_a_stranger_cannot_rename(self):
        owner = self.author()
        self.seed(owner, "alpha", "mine")
        self.user = None
        self.assertEqual(self.client.get("/plando/alpha/rename/beta").status_code, 401)
        self.assertIsNotNone(self.named(owner, "alpha"))

    def test_renaming_something_that_is_not_there(self):
        self.author()
        self.assertEqual(self.client.get("/plando/ghost/rename/beta").status_code, 404)


class DeleteAndHideTestCase(_PlandoRoutes):
    def test_delete_removes_it(self):
        user = self.author()
        self.seed(user, "alpha", "doomed")
        self.assertEqual(self.client.get("/plando/alpha/delete").status_code, 302)
        self.assertIsNone(self.named(user, "alpha"))

    def test_delete_needs_an_author(self):
        user = self.author()
        self.seed(user, "alpha", "mine")
        self.user = None
        self.assertEqual(self.client.get("/plando/alpha/delete").status_code, 401)
        self.assertIsNotNone(self.named(user, "alpha"), "an anonymous delete went through")

    def test_deleting_something_that_is_not_there(self):
        self.author()
        self.assertEqual(self.client.get("/plando/ghost/delete").status_code, 404)

    def test_hide_toggles_both_ways(self):
        user = self.author()
        self.seed(user, "alpha", "seen")
        self.client.get("/plando/alpha/hideToggle")
        self.assertTrue(self.named(user, "alpha").hidden)
        self.client.get("/plando/alpha/hideToggle")
        self.assertFalse(self.named(user, "alpha").hidden)

    def test_hide_needs_an_author(self):
        user = self.author()
        self.seed(user, "alpha", "seen")
        self.user = None
        self.assertEqual(self.client.get("/plando/alpha/hideToggle").status_code, 401)
        self.assertFalse(self.named(user, "alpha").hidden)


class UploadTestCase(_PlandoRoutes):
    BODY = {"name": "alpha", "oldName": "alpha", "desc": "d", "flags": ["ForceTrees"],
            "placements": [], "hidden": False}

    def _post(self, **over):
        body = dict(self.BODY, **over)
        return self.client.post("/plando/%s/upload" % body["name"],
                                data={"seed": json.dumps(body)})

    def test_upload_needs_an_author(self):
        self.user = None
        self.assertEqual(self._post().status_code, 401)

    def test_upload_creates_and_then_updates(self):
        user = self.author()
        self.assertEqual(self._post().status_code, 200)
        self.assertEqual(self.named(user, "alpha").description, "d")
        self.assertEqual(self._post(desc="second pass").status_code, 200)
        self.assertEqual(self.named(user, "alpha").description, "second pass",
                         "a second upload under the same name did not update it")

    def test_box_lines_reach_the_seed_as_written(self):
        """The builder owns the box format; the server only carries the lines."""
        user = self.author()
        lines = ["BX|kill,once|1,2,3,4", "BX|tombstone|5,6,7,8", "BX|none|9,10,11,12",
                 "BX|damage=1/Lava,foo|1,2,3,4|0|MU|SK/0/EX/15", "BX|ritem|1,2,3,4||SH|a|b"]
        boxes = [{"player": "1", "line": line, "locked": False} for line in lines]
        self.assertEqual(self._post(boxes=boxes).status_code, 200)
        seed = self.named(user, "alpha")
        self.assertEqual([b.line for b in seed.boxes], lines)
        text = SeedGenParams.from_plando(seed, False).get_seed(1)
        self.assertEqual(text.rstrip("\n").split("\n")[-len(lines):], lines)

    def test_ids_and_box_lines_past_1500_bytes_upload_and_download(self):
        user = self.author()
        give = "SH/s=true," + "x" * 3000
        line = "BX|ritem|1,2,3,4|none|MU|" + give
        plc = [{"loc": "2", "zone": "Glades", "stuff": [{"player": "1", "code": "MU", "id": give}]}]
        box = {"player": "1", "line": line, "locked": False}
        self.assertEqual(self._post(placements=plc, boxes=[box]).status_code, 200)
        self.assertEqual(self._post(placements=plc, boxes=[box], desc="again").status_code, 200)
        text = SeedGenParams.from_plando(self.named(user, "alpha"), False).get_seed(1).split("\n")
        self.assertIn(line, text)
        self.assertTrue(any(l.startswith("2|MU|" + give + "|") for l in text))


    def test_a_fills_enemy_rolls_survive_upload_and_reach_the_download(self):
        from seedbuilder import enemyroll
        user = self.author()
        line = enemyroll.meta_line(enemyroll.roll("a fill", 1, None))
        self.assertEqual(self._post(flags=["EnemyRando"], enemyRolls={"1": line}).status_code, 200)
        seed = self.named(user, "alpha")
        self.assertIn(line, SeedGenParams.from_plando(seed, False).get_seed(1).split("\n"))
        # a save that says nothing about rolls keeps them; a junk line drops them
        self.assertEqual(self._post(desc="again").status_code, 200)
        self.assertIsNotNone(self.named(user, "alpha").enemy_rolls)
        self.assertEqual(self._post(enemyRolls={"1": "junk"}).status_code, 200)
        self.assertIsNone(self.named(user, "alpha").enemy_rolls)

    def test_enemy_multipliers_survive_upload_and_reach_the_download(self):
        from seedbuilder import enemymults, enemyroll
        user = self.author()
        mults = [None] * len(enemyroll.table()["placements"])
        mults[4] = [2.5, None]
        line = enemymults.meta_line(mults)
        self.assertEqual(self._post(flags=["EnemyRando"], enemyMults={"1": line}).status_code, 200)
        self.assertIn(line, SeedGenParams.from_plando(self.named(user, "alpha"), False).get_seed(1).split("\n"))
        self.assertEqual(self._post(desc="again").status_code, 200)
        self.assertEqual(self.named(user, "alpha").enemy_mults, {"1": mults})
        self.assertEqual(self._post(enemyMults={"1": "junk"}).status_code, 200)
        self.assertIsNone(self.named(user, "alpha").enemy_mults)

    def test_each_worlds_health_and_damage_survive_upload_and_reach_its_download(self):
        user = self.author()
        lines = {"1": "//Enemies=hp=vanilla", "2": "//Enemies=hp=0.5-2;dmg=2-2"}
        placements = [{"loc": "919772", "zone": "Glades", "stuff": [{"code": "EX", "id": "15", "player": w} for w in "12"]}]
        self.assertEqual(self._post(flags=["EnemyRando", "mode=Multiworld"], enemyOpts=lines, placements=placements).status_code, 200)
        self.assertEqual(json.loads(self.named(user, "alpha").get_plando_json())["enemyOpts"], lines)
        params = SeedGenParams.from_plando(self.named(user, "alpha"), False)
        for world, line in lines.items():
            self.assertEqual([l for l in params.get_seed(int(world)).split("\n") if l.startswith("//Enemies=")], [line])
        self.assertEqual(self._post(desc="again").status_code, 200)
        self.assertIsNotNone(self.named(user, "alpha").enemy_opts)
        self.assertEqual(self._post(enemyOpts={}).status_code, 200)
        self.assertIsNone(self.named(user, "alpha").enemy_opts)


class DownloadTestCase(_PlandoRoutes):
    def test_a_hidden_seed_is_not_served_to_a_stranger(self):
        owner = self.author()
        self.seed(owner, "alpha", "secret", hidden=True)
        self.user = None
        r = self.client.get("/plando/pat/alpha/download")
        self.assertEqual(r.status_code, 404)

    def test_a_missing_seed_is_a_404(self):
        self.author()
        self.assertEqual(self.client.get("/plando/pat/ghost/download").status_code, 404)


if __name__ == "__main__":
    unittest.main()
