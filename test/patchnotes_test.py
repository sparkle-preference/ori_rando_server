"""patchnotes.json is the whole source of truth for /patchnotes, the two feeds
and the Discord announcements, so a malformed release breaks all of them at
once. These pin the shape of the data and who each channel hears about.

Run from the repo root:  python3 -m unittest test.patchnotes_test -v
"""
import contextlib
import io
import json
import os
import unittest
from html import escape
from unittest import mock

import requests

import main
import models
import util
from web import patchnotes as pn

DOC = json.load(open(os.path.join("map", "src", "patchnotes.json"), encoding="utf-8"))


def version_tuple(v):
    return tuple(int(n) for n in v.split("."))


def assert_change_well_formed(case, c, where):
    case.assertIn(c["category"], set(DOC["categories"]), where)
    case.assertIn(c["importance"], ("major", "minor"), where)
    # no badge is a real third state, not an omission
    case.assertIn(c.get("type"), (None, "feature", "fix"), where)
    case.assertTrue(c["text"].strip(), where)
    case.assertIsInstance(c.get("sub", []), list)


def assert_release_well_formed(case, release):
    where = release["version"]
    case.assertRegex(release["date"], r"^\d{4}-\d{2}-\d{2}$", where)
    case.assertIn(release.get("announce", "all"), ("all", "dev", "none"), where)
    case.assertIsInstance(release.get("disclaimer", ""), str, where)
    case.assertTrue(release["changes"], where)
    for c in release["changes"]:
        assert_change_well_formed(case, c, where)


class PatchNotesDataTestCase(unittest.TestCase):
    def test_releases_are_newest_first_and_unique(self):
        versions = [r["version"] for r in DOC["releases"]]
        self.assertEqual(len(versions), len(set(versions)))
        keys = [version_tuple(v) for v in versions]
        self.assertEqual(keys, sorted(keys, reverse=True))

    def test_every_change_is_well_formed(self):
        for release in DOC["releases"]:
            assert_release_well_formed(self, release)

    def test_a_disclaimer_is_optional_text(self):
        release = dict(DOC["releases"][0], disclaimer="AI was involved, [more](/aiuse)")
        assert_release_well_formed(self, release)
        for bad in (["a list"], {"text": "x"}, 1):
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                assert_release_well_formed(self, dict(release, disclaimer=bad))

    def test_no_version_has_a_fifth_part(self):
        # the 3.x notes predate the third number; a fourth is a site-only release
        for r in DOC["releases"]:
            parts = r["version"].split(".")
            self.assertLessEqual(len(parts), 4, r["version"])
            if len(parts) == 4:
                self.assertGreater(int(parts[3]), 0, r["version"])

    def test_the_newest_release_is_the_running_version(self):
        # equal to it, or a site revision sitting on top of it
        newest = version_tuple(DOC["releases"][0]["version"])
        self.assertEqual(newest[:3], tuple(util.VER))

    def test_the_floor_is_not_above_the_running_version(self):
        self.assertLessEqual(util.MIN_VER, util.VER)


class PendingNotesTestCase(unittest.TestCase):
    """Draft lines, written when a change lands and cut into a release later.
    They are held to the same shape as a released one so a bad line fails now
    rather than on release day, and nothing serves them until they move."""

    MARKER = "a pending line no release has claimed yet"

    def setUp(self):
        self.doc = pn.patchnotes_doc()
        draft = {"text": self.MARKER, "category": "Game", "importance": "major"}
        pn._patchnotes_cache = dict(self.doc, pending=[draft])
        # a bare host has no datastore client and no secret key; a request needs both
        self._client = models.client
        models.client = _FakeNdbClient()
        self._secret = main.app.secret_key
        main.app.secret_key = main.app.secret_key or "patchnotes-pending"

    def tearDown(self):
        main.app.secret_key = self._secret
        models.client = self._client
        pn._patchnotes_cache = self.doc

    def test_they_are_well_formed(self):
        for c in DOC.get("pending", []):
            assert_change_well_formed(self, c, "pending")

    def test_nothing_serves_them(self):
        client = main.app.test_client()
        for url in ("/patchnotes.json", "/patchnotes.xml"):
            self.assertNotIn(self.MARKER, client.get(url).get_data(as_text=True), url)


class DisclaimerFeedTestCase(unittest.TestCase):
    """The Atom entry leads with the disclaimer; /patchnotes.json hands it over raw."""

    DISCLAIMER = "(Made with tools. Learn more [here](/aiuse))"

    def setUp(self):
        self.doc = pn.patchnotes_doc()
        newest = dict(self.doc["releases"][0], disclaimer=self.DISCLAIMER)
        pn._patchnotes_cache = dict(self.doc, releases=[newest] + self.doc["releases"][1:])
        self._client = models.client
        models.client = _FakeNdbClient()
        self._secret = main.app.secret_key
        main.app.secret_key = main.app.secret_key or "patchnotes-disclaimer"
        self._canon, util.CANONICAL_HOST = util.CANONICAL_HOST, ""

    def tearDown(self):
        util.CANONICAL_HOST = self._canon
        main.app.secret_key = self._secret
        models.client = self._client
        pn._patchnotes_cache = self.doc

    def test_the_feed_entry_opens_with_it_in_small_text(self):
        feed = main.app.test_client().get("/patchnotes.xml", base_url="https://x").get_data(as_text=True)
        content = feed.split("<content type=\"html\">", 1)[1]
        self.assertTrue(content.startswith(escape(
            '<p><small>(Made with tools. Learn more <a href="https://x/aiuse">here</a>)</small></p>')),
            content[:200])

    def test_the_json_passes_it_through(self):
        got = json.loads(main.app.test_client().get("/patchnotes.json").get_data(as_text=True))
        self.assertEqual(got["releases"][0]["disclaimer"], self.DISCLAIMER)


class LatestNoteVersionTestCase(unittest.TestCase):
    """The changelog link and current= both hang off this; a site-only release
    is the whole reason it isn't just VERSION."""

    def setUp(self):
        self.doc = pn.patchnotes_doc()

    def tearDown(self):
        pn._patchnotes_cache = self.doc

    def _with_newest(self, version):
        release = dict(DOC["releases"][0], version=version)
        pn._patchnotes_cache = dict(self.doc, releases=[release] + DOC["releases"])
        return pn.latest_note_version()

    def test_it_is_the_newest_release(self):
        self.assertEqual(pn.latest_note_version(), DOC["releases"][0]["version"])

    def test_a_website_release_moves_it_without_moving_ver(self):
        site = "%s.%s.%s.1" % tuple(util.VER)
        self.assertEqual(self._with_newest(site), site)
        self.assertEqual(util.VERSION, "%s.%s.%s" % tuple(util.VER))

    def test_a_missing_file_falls_back_to_the_dll_version(self):
        pn._patchnotes_cache = None
        real = pn.patchnotes_doc

        def boom():
            raise pn.PatchnotesMissing("gone")
        pn.patchnotes_doc = boom
        try:
            self.assertEqual(pn.latest_note_version(), util.VERSION)
        finally:
            pn.patchnotes_doc = real


class AnnounceEmbedTestCase(unittest.TestCase):
    RELEASE = {
        "version": "9.9.9",
        "date": "2026-01-01",
        "changes": [
            {"text": "Big one.", "category": "Game", "importance": "major",
             "sub": ["with a detail"]},
            {"text": "Small one.", "category": "Game", "importance": "minor"},
        ],
    }

    def _body(self, **kw):
        return pn.announce_embed(self.RELEASE, "https://x", **kw)["description"]

    def test_main_channel_gets_majors_only(self):
        body = self._body()
        self.assertIn("Big one.", body)
        self.assertIn("with a detail", body)
        self.assertNotIn("Small one.", body)

    def test_dev_channel_gets_everything(self):
        body = self._body(everything=True)
        self.assertIn("Big one.", body)
        self.assertIn("Small one.", body)

    def test_an_all_minor_release_still_says_something(self):
        minor_only = dict(self.RELEASE,
                          changes=[c for c in self.RELEASE["changes"]
                                   if c["importance"] == "minor"])
        self.assertIn("Small fixes only", pn.announce_embed(minor_only, "https://x")["description"])
        # ...but the dev channel gets the actual list instead
        dev = pn.announce_embed(minor_only, "https://x", everything=True)["description"]
        self.assertIn("Small one.", dev)
        self.assertNotIn("Small fixes only", dev)

    def test_the_embed_links_the_release_anchor(self):
        self.assertEqual(pn.announce_embed(self.RELEASE, "https://x")["url"],
                         "https://x/patchnotes#9.9.9")

    def test_the_dev_link_opens_the_page_unfolded(self):
        # the channel that gets every entry should not land on Highlights
        self.assertEqual(pn.announce_embed(self.RELEASE, "https://x", everything=True)["url"],
                         "https://x/patchnotes?all=1#9.9.9")

    def test_an_ordinary_release_says_nothing_about_dlls(self):
        self.assertIsNone(pn.site_only_note(self.RELEASE["version"]))
        self.assertNotIn("site-only", self._body())

    def test_a_site_only_release_names_the_dll_it_sits_on(self):
        site = dict(self.RELEASE, version="9.9.9.2")
        body = pn.announce_embed(site, "https://x")["description"]
        # first line, italicised, and pointing at the three-part version
        self.assertTrue(body.startswith("-# *(this is a site-only update. 9.9.9 is still the latest dll)*"), body)
        # the aside is not a change: it must not stand in for the small-fixes line
        minor_only = dict(site, changes=[c for c in site["changes"] if c["importance"] == "minor"])
        self.assertIn("Small fixes only", pn.announce_embed(minor_only, "https://x")["description"])

    def _long(self, n, text_len, sub_len):
        return dict(self.RELEASE, version="9.9.9.1", headline="The headline.", changes=[
            {"text": "Change %02d %s" % (i, "t" * text_len), "category": "Game",
             "importance": "major", "sub": ["detail %02d %s" % (i, "s" * sub_len)]}
            for i in range(n)])

    def test_an_overlong_body_drops_its_sub_lines_before_it_cuts(self):
        release = self._long(20, 20, 300)
        body = pn.announce_embed(release, "https://x")["description"]
        for c in release["changes"]:
            self.assertIn(c["text"], body)
        self.assertNotIn("detail", body)
        self.assertFalse(body.endswith("- ..."), body[-40:])
        self.assertTrue(body.startswith("-# *(this is a site-only update."), body[:60])
        self.assertIn("The headline.", body)

    def test_a_body_still_too_long_without_sub_lines_is_cut(self):
        body = pn.announce_embed(self._long(60, 100, 10), "https://x")["description"]
        self.assertNotIn("detail", body)
        self.assertTrue(body.endswith("\n- ..."), body[-40:])
        self.assertLessEqual(len(body), 3900 + len("\n- ..."))
        self.assertIn("Change 00", body)

    def test_a_line_that_lost_its_sub_lines_loses_its_colon(self):
        release = self._long(20, 20, 300)
        release["changes"][0]["text"] = "Several fixes:"
        release["changes"][1] = {"text": "No list here:", "category": "Game", "importance": "major"}
        body = pn.announce_embed(release, "https://x")["description"]
        self.assertIn("- Several fixes\n", body)
        self.assertIn("- No list here:\n", body)
        # a body that keeps its sub-lines keeps the colon that introduces them
        short = dict(release, changes=release["changes"][:1])
        self.assertIn("- Several fixes:\n  - detail 00", pn.announce_embed(short, "https://x")["description"])

    def test_a_dev_body_too_long_for_everything_lists_the_majors(self):
        release = self._long(10, 20, 10)
        release["changes"] += [{"text": "Minor %02d %s" % (i, "m" * 100), "category": "Game", "importance": "minor"}
                               for i in range(60)]
        body = pn.announce_embed(release, "https://x", everything=True)["description"]
        for c in release["changes"][:10]:
            self.assertIn(c["text"], body)
        self.assertNotIn("Minor", body)
        self.assertNotIn("detail", body)
        self.assertTrue(body.endswith("\n- ..."), body[-40:])
        self.assertLessEqual(len(body), 3900)
        self.assertIn("The headline.", body)

    def test_a_long_all_minor_dev_body_is_still_cut(self):
        release = dict(self.RELEASE, changes=[
            {"text": "Minor %02d %s" % (i, "m" * 100), "category": "Game", "importance": "minor"} for i in range(60)])
        body = pn.announce_embed(release, "https://x", everything=True)["description"]
        self.assertIn("Minor 00", body)
        self.assertTrue(body.endswith("\n- ..."), body[-40:])

    DISCLAIMER = "(Made with tools. Learn more [here](/aiuse))"

    def test_a_disclaimer_is_the_first_line_as_subtext(self):
        body = pn.announce_embed(dict(self.RELEASE, disclaimer=self.DISCLAIMER), "https://x")["description"]
        self.assertTrue(body.startswith("-# (Made with tools. Learn more [here](https://x/aiuse))\n"), body)

    def test_a_disclaimer_survives_the_sub_line_drop_and_the_cut(self):
        for release in (self._long(20, 20, 300), self._long(60, 100, 10)):
            body = pn.announce_embed(dict(release, disclaimer=self.DISCLAIMER), "https://x")["description"]
            self.assertNotIn("detail", body)
            self.assertTrue(body.startswith("-# (Made with tools."), body[:60])
            self.assertIn("site-only update", body)


class AnnounceChannelSelectionTestCase(unittest.TestCase):
    """announce_patchnotes(channels=...) is what keeps catching one channel up
    from reposting to the other, so it has to reach the webhook lookup for
    exactly the channels asked for and no others."""

    def setUp(self):
        self.asked = []
        self.real = pn.announce_webhook
        # record which channels get as far as looking up a hook, and report
        # every one as unconfigured so nothing tries to POST
        pn.announce_webhook = lambda channel: self.asked.append(channel) or ""

    def tearDown(self):
        pn.announce_webhook = self.real

    def test_no_channels_means_every_channel(self):
        pn.announce_patchnotes("https://x")
        self.assertEqual(sorted(self.asked), sorted(pn.ANNOUNCE_CHANNELS))

    def test_naming_one_channel_leaves_the_other_alone(self):
        for channel in pn.ANNOUNCE_CHANNELS:
            with self.subTest(channel=channel):
                self.asked = []
                out = pn.announce_patchnotes("https://x", channels={channel})
                self.assertEqual(self.asked, [channel])
                # an unconfigured hook is reported when it was asked for by name
                self.assertEqual(out, {channel: "no webhook configured"})

    def test_an_unconfigured_channel_is_silent_on_the_boot_path(self):
        self.assertEqual(pn.announce_patchnotes("https://x"), {})


class AnnounceFailureTestCase(unittest.TestCase):
    """A webhook's url is its password, so neither the log nor the reply may quote it."""
    def failed(self, **post):
        doc = {"releases": [{"version": "9.9.9", "changes": []}]}
        with mock.patch.object(pn, "announce_webhook", return_value="https://discord.com/api/webhooks/1/s3cret"), \
                mock.patch.object(pn, "patchnotes_doc", return_value=doc), \
                mock.patch.object(pn.AnnouncedPatchNotes, "claim", return_value=None), \
                mock.patch.object(pn.requests, "post", **post), self.assertLogs(level="ERROR") as logs:
            out = pn.announce_patchnotes("https://x", force=True, channels={"dev"})["dev"]
        self.assertNotIn("s3cret", out + "".join(logs.output))
        return out

    def test_refused(self):
        resp = requests.Response()
        resp.status_code, resp.reason, resp.url = 404, "Not Found", "https://discord.com/api/webhooks/1/s3cret"
        self.assertEqual(self.failed(return_value=resp), "FAILED: 404 Not Found")

    def test_no_answer(self):
        error = requests.ConnectionError("Max retries exceeded with url: /api/webhooks/1/s3cret")
        self.assertEqual(self.failed(side_effect=error), "FAILED: ConnectionError")


class LinkTestCase(unittest.TestCase):
    """A note writes [label](url). Both feeds are read off-site, so a
    site-rooted href must come out absolute in each of them."""

    def test_discord_keeps_the_markdown_and_gains_the_host(self):
        self.assertEqual(pn.markdown_links("see the [faq](/faq)", "https://x"),
                         "see the [faq](https://x/faq)")

    def test_an_absolute_href_is_left_alone(self):
        for text in ("[ap](https://archipelago.gg)", "[ap](http://archipelago.gg)"):
            self.assertEqual(pn.markdown_links(text, "https://x"), text)
            self.assertIn("href=", pn.html_links(text, "https://x"))

    def test_the_feed_gets_an_anchor(self):
        self.assertEqual(pn.html_links("see the [faq](/faq)", "https://x"),
                         'see the <a href="https://x/faq">faq</a>')

    def test_an_href_that_is_not_a_link_renders_as_its_label(self):
        for href in ("javascript:void", "faq", "mailto:a@b.c"):
            with self.subTest(href=href):
                text = "read [this](%s) first" % href
                self.assertEqual(pn.markdown_links(text, "https://x"), "read this first")
                self.assertEqual(pn.html_links(text, "https://x"), "read this first")

    def test_escaping_runs_first_so_a_query_string_survives(self):
        # the feed escapes, then linkifies: & is &amp;, which is what an
        # HTML attribute wants anyway
        got = pn.html_links(escape("[practice](/faq?g=practice&x=1)"), "https://x")
        self.assertEqual(got, '<a href="https://x/faq?g=practice&amp;x=1">practice</a>')

    def test_bold_becomes_b_in_the_feed_and_stays_markdown_for_discord(self):
        text = "turn on **Rando Options=>Dirty Water** and [read](/faq)"
        self.assertEqual(pn.html_rich(text, "https://x"),
                         'turn on <b>Rando Options=&gt;Dirty Water</b> and <a href="https://x/faq">read</a>')
        self.assertIn("**Rando Options=>Dirty Water**", pn.markdown_links(text, "https://x"))

    def test_a_lone_or_spaced_star_pair_is_not_bold(self):
        for text in ("ES|** is any of the twelve", "a ** b ** c", "x**y"):
            self.assertNotIn("<b>", pn.html_rich(text, "https://x"))

    def test_code_is_verbatim_in_the_feed_and_stays_markdown_for_discord(self):
        text = "write `RI|1=**2` or `[a](/b)` & **Rando Binds=>Map Warp**"
        self.assertEqual(pn.html_rich(text, "https://x"),
                         "write <code>RI|1=**2</code> or <code>[a](/b)</code> &amp; <b>Rando Binds=&gt;Map Warp</b>")
        self.assertIn("`RI|1=**2`", pn.markdown_links(text, "https://x"))

    def test_bold_does_not_reach_across_a_code_span(self):
        self.assertNotIn("<b>", pn.html_rich("a**b `c` d**e", "https://x"))

    def test_a_lone_backtick_is_not_code(self):
        self.assertEqual(pn.html_rich("it`s fine", "https://x"), "it`s fine")

    def test_every_link_in_the_notes_is_one_we_render(self):
        for release in DOC["releases"]:
            texts = [release.get("headline") or "", release.get("disclaimer") or ""]
            for c in release["changes"]:
                texts.append(c["text"])
                texts.extend(c.get("sub", []))
            for text in texts:
                for label, href in pn.LINK_RE.findall(text):
                    self.assertIsNotNone(pn.link_href(href, "https://x"),
                                         "%s: %s" % (release["version"], href))
                    self.assertTrue(label.strip(), release["version"])


if __name__ == "__main__":
    unittest.main()


class AnnounceBaseTestCase(unittest.TestCase):
    """Where a posted note points. The embed outlives the request that sent it,
    so it must not carry whichever host happened to trigger the announce."""

    def setUp(self):
        self._canon = util.CANONICAL_HOST

    def tearDown(self):
        util.CANONICAL_HOST = self._canon

    def base_for(self, host):
        with main.app.test_request_context("/", base_url=host):
            return pn.announce_base()

    def test_the_canonical_host_wins_when_it_is_set(self):
        util.CANONICAL_HOST = "bf.orirando.com"
        self.assertEqual(self.base_for("http://localhost:8080"), "https://bf.orirando.com")

    def test_without_one_it_takes_the_host_it_was_asked_on(self):
        util.CANONICAL_HOST = ""
        self.assertEqual(self.base_for("https://bfdev.eiko.blue"), "https://bfdev.eiko.blue")

    def test_a_local_host_is_not_somewhere_to_send_people(self):
        for host in ("http://localhost:8080", "http://127.0.0.1", "http://0.0.0.0:5000",
                     "http://box.local"):
            util.CANONICAL_HOST = ""
            self.assertFalse(pn.is_public(self.base_for(host)), host)

    def test_a_real_host_is(self):
        for host in ("https://orirando.com", "https://bfdev.eiko.blue", "http://bf.orirando.com:8080"):
            util.CANONICAL_HOST = ""
            self.assertTrue(pn.is_public(self.base_for(host)), host)


class AnnounceOnFirstRequestTestCase(unittest.TestCase):
    """The flag is set before the POST so a failure cannot retry forever -- which
    also means whichever request fires first decides the links for the process."""

    def setUp(self):
        self._canon, self._checked = util.CANONICAL_HOST, pn._announce_checked
        self._main, self._dev = util.PATCHNOTES_WEBHOOK_MAIN, util.PATCHNOTES_WEBHOOK_DEV
        self._announce = pn.announce_patchnotes
        util.CANONICAL_HOST = ""
        util.PATCHNOTES_WEBHOOK_MAIN = "https://discord.example/hook"
        pn._announce_checked = False
        self.bases = []
        pn.announce_patchnotes = lambda base, **kw: self.bases.append(base)

    def tearDown(self):
        pn.announce_patchnotes = self._announce
        util.PATCHNOTES_WEBHOOK_MAIN, util.PATCHNOTES_WEBHOOK_DEV = self._main, self._dev
        util.CANONICAL_HOST, pn._announce_checked = self._canon, self._checked

    def fire(self, host, path="/"):
        with main.app.test_request_context(path, base_url=host):
            pn.announce_on_first_request()

    def test_a_health_check_does_not_get_to_pick_the_link(self):
        self.fire("http://localhost:8080")
        self.assertEqual(self.bases, [])
        self.assertFalse(pn._announce_checked, "a local hit must not burn the one shot")
        # the browser request that follows still announces, and to a real host
        self.fire("https://bfdev.eiko.blue")
        self.assertEqual(self.bases, ["https://bfdev.eiko.blue"])

    def test_it_still_runs_once_only(self):
        self.fire("https://bfdev.eiko.blue")
        self.fire("https://bfdev.eiko.blue")
        self.assertEqual(self.bases, ["https://bfdev.eiko.blue"])

    def test_netcode_never_pays_for_the_webhook(self):
        self.fire("https://bfdev.eiko.blue", "/netcode/game/1/player/1/tick")
        self.assertEqual(self.bases, [])
        self.assertFalse(pn._announce_checked)


class _FakeNdbClient(object):
    def context(self):
        return contextlib.nullcontext()


class DisplayVersionTestCase(unittest.TestCase):
    """A release is named the same in the Discord post as on the page it links to."""

    def test_a_version_is_itself(self):
        for v in ("4.2.17", "4.9.2", "5.0.0", "3.0"):
            self.assertEqual(util.display_version(v), v)

    def test_a_site_only_rev_rides_on_top(self):
        self.assertEqual(util.display_version("4.2.17.2"), "4.2.17 %s Web Update 2" % chr(8212))

    def test_the_page_and_the_server_agree(self):
        """PatchNotes.js names releases too; if one moves the other must."""
        js = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                  "map", "src", "PatchNotes.js"), encoding="utf-8").read()
        self.assertIn('Web Update', js)


class EverythingLinkTestCase(unittest.TestCase):
    """/patchnotes/all is a way to link someone the unfolded list."""

    def setUp(self):
        self._client = models.client
        models.client = _FakeNdbClient()
        self._secret = main.app.secret_key
        main.app.secret_key = main.app.secret_key or "patchnotes-all"
        self.client = main.app.test_client()

    def tearDown(self):
        main.app.secret_key = self._secret
        models.client = self._client

    def test_all_opens_the_page_with_everything_showing(self):
        res = self.client.get("/patchnotes/all")
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers["Location"].endswith("/patchnotes?all=1"),
                        res.headers["Location"])

    def test_a_version_still_anchors_to_its_release(self):
        res = self.client.get("/patchnotes/4.9.2")
        self.assertTrue(res.headers["Location"].endswith("/patchnotes#4.9.2"),
                        res.headers["Location"])

    def test_an_alias_still_resolves(self):
        res = self.client.get("/patchnotes/3.x")
        self.assertTrue(res.headers["Location"].endswith("/patchnotes#3.0"),
                        res.headers["Location"])
