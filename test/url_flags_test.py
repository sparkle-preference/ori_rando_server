"""Yes/no params on the url seedgen routes: an explicit 0 or false is off."""
import unittest

from werkzeug.datastructures import MultiDict

from seedbuilder.seedparams import MultiplayerOptions


def mp_wait(*pairs):
    return MultiplayerOptions.from_url(MultiDict([("players", "2"), ("sync_mode", "Multiworld")] + list(pairs))).mp_wait


class UrlFlagTests(unittest.TestCase):
    def test_mp_wait_is_off_unless_asked_for(self):
        self.assertFalse(mp_wait())
        for off in ("0", "false", "False", "no", "off", ""):
            self.assertFalse(mp_wait(("mp_wait", off)), off)

    def test_mp_wait_is_on_when_asked_for(self):
        for on in ("1", "true", "True", "yes", "on"):
            self.assertTrue(mp_wait(("mp_wait", on)), on)


if __name__ == "__main__":
    unittest.main()
