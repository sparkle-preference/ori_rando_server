"""The scenarios. Each takes a LocalStack, returns a Judge."""
import json
import re
import time

import requests
import simple_websocket

from mockclient.aproom import ApRoom, IMAGE as AP_IMAGE, docker_ok
from mockclient.client import LegacyClient, WsClient
from mockclient.scenario import Judge, Rolled, base_params, run_clients
from mockclient.seedfile import goal_shapes_from
from pickups import Event, Pickup


def _ap_status(stack, gid):
    r = requests.get("%s/netcode/game/%s/ap/status" % (stack.base_url, gid), timeout=30)
    return r.json() if r.status_code == 200 else {"status": "http %s" % r.status_code}


def fetch_goals(stack, gid, pid):
    r = requests.get(stack.base_url + "/netcode/game/%s/player/%s/goals" % (gid, pid),
                     timeout=30)
    return r.status_code, r.text


def _collect_plan(client, count, start=2, spacing=2):
    picks = list(range(min(count, len(client.seed.pickups))))
    client.plan = [(start + i * spacing, "collect", (i,)) for i in picks]
    return picks


def _ap_locs(client, players, picks=None):
    """How many Archipelago locations the client's seed holds, or how many of the picked pickups are one."""
    shadow = "%s," % (players + client.seed.player_id)
    pickups = client.seed.pickups if picks is None else [client.seed.pickups[i] for i in picks]
    return sum(1 for p in pickups
               if p["code"] == "MW" and not -257 <= int(p["loc"]) <= -2 and p["id"].startswith(shadow))


TRACKER_LISTS = {"SK": "skills", "TP": "teleporters", "EV": "events"}


def _tracker_misses(stack, gid, client):
    """(skills, teleporters and events the client was sent, those of them its item tracker leaves out)"""
    r = requests.get("%s/tracker/game/%s/fetch/items/%s" % (stack.base_url, gid, client.pid), timeout=60)
    listed = r.json() if r.status_code == 200 else {}
    got = [i.split("|", 1) for i in client.received_items if i[:2] in TRACKER_LISTS]
    got = [(code, id) for code, id in got if not (code == "EV" and int(id) in Event.untracked)]
    # the tracker drops the " teleporter" off a name
    return got, [(code, id) for code, id in got
                 if Pickup.name(code, id).replace(" teleporter", "") not in listed.get(TRACKER_LISTS[code], [])]


def solo_ws(stack):
    """One current-profile client plays a tracked solo seed end to end."""
    j = Judge("solo_ws")
    rolled = Rolled(stack, base_params("mock-solo-ws"))
    c = WsClient(stack.base_url, rolled.seed_text(1))
    j.check("seed carries the sync line", c.seed.sync_id is not None,
            "line0: %r" % c.seed.lines[0][:120])
    picks = _collect_plan(c, 10)
    c.send_complete = True
    run_clients(c)
    j.check("no client-side exceptions", not c.errors, "; ".join(c.errors))
    j.equal("every pickup acked 200", sorted(set(c.acks.values())), [200])
    j.check("nothing dropped", not c.dropped_pickups, repr(c.dropped_pickups))
    j.equal("complete acked", c.completeack, 200)
    # own finds never re-grant over the wire; the server truth is the tracker's seen list
    status, body = rolled.tracker_update()
    j.equal("tracker fetch/update still serves (post-sweep)", status, 200)
    if status == 200:
        seen = set(body["players"].get("1", {}).get("seen", []))
        want = {int(c.seed.pickups[i]["loc"]) for i in picks}
        j.check("tracker seen list carries every collected loc", want <= seen,
                "missing %r of %r" % (sorted(want - seen)[:6], sorted(want)[:6]))
    return j


def solo_legacy(stack):
    """The 4.1.7 straggler profile: pure http, no version field anywhere."""
    j = Judge("solo_legacy")
    rolled = Rolled(stack, base_params("mock-solo-legacy"))
    c = LegacyClient(stack.base_url, rolled.seed_text(1))
    picks = _collect_plan(c, 8)
    c.send_complete = True
    run_clients(c)
    j.check("no client-side exceptions", not c.errors, "; ".join(c.errors))
    j.equal("every pickup acked 200", sorted(set(c.acks.values())), [200])
    j.equal("complete answered ok", c.completeack, 200)
    status, body = rolled.tracker_update()
    j.equal("tracker still serves the legacy game", status, 200)
    if status == 200:
        seen = set(body["players"].get("1", {}).get("seen", []))
        want = {int(c.seed.pickups[i]["loc"]) for i in picks}
        j.check("tick POST + found GET landed server-side", want <= seen,
                "missing %r" % sorted(want - seen)[:6])
    return j


def mw2(stack):
    """Two-world multiworld: cross-world sends arrive as pickup: signals."""
    j = Judge("mw2")
    rolled = Rolled(stack, base_params("mock-mw-two", players=2))
    j.equal("two players rolled", rolled.player_count, 2)
    cs = [WsClient(stack.base_url, rolled.seed_text(p), tick_period=0.12, rng_seed=p)
          for p in (1, 2)]
    sent = {1: [], 2: []}
    for c in cs:
        # collect every pickup that belongs to someone else, plus a few of our own
        mine = [i for i, p in enumerate(c.seed.pickups) if p["code"] != "MW"][:5]
        theirs = [i for i, p in enumerate(c.seed.pickups)
                  if p["code"] == "MW" and not -257 <= int(p["loc"]) <= -2]
        # what the item tracker lists first, so the check on it below has something to read
        theirs.sort(key=lambda i: c.seed.pickups[i]["id"].split(",")[2] not in TRACKER_LISTS)
        theirs = theirs[:6]
        c.plan = [(2 + n * 2, "collect", (i,)) for n, i in enumerate(mine + theirs)]
        for i in theirs:
            sent[c.pid].append(c.seed.pickups[i])
    run_clients(*cs)
    for c in cs:
        j.check("%s: no exceptions" % c.label, not c.errors, "; ".join(c.errors))
        j.check("%s: no failed acks" % c.label,
                all(s < 300 for s in c.acks.values()), repr(c.acks))
    for finder, owner in ((cs[0], cs[1]), (cs[1], cs[0])):
        want = len(sent[finder.pid])
        got = len(owner.received_items)
        j.check("%s's %d cross-world sends reached %s" % (finder.label, want, owner.label),
                got >= want, "owner saw %d pickup: signals: %r" % (got, owner.received_items))
        tracked, missing = _tracker_misses(stack, rolled.game_id, owner)
        j.check("%s's item tracker lists the skills, teleporters and events it was sent (%d)"
                % (owner.label, len(tracked)), tracked and not missing, "missing %r of %r" % (missing, tracked))
    j.check("names field rode the multiworld tick",
            cs[0].last_tick and len(cs[0].last_tick.fields) >= 8,
            "fields: %r" % (cs[0].last_tick.fields if cs[0].last_tick else None))
    return j


def mw_bingo_solo_optin(stack):
    """Two-world multiworld where ONLY world 1 opted into bingo."""
    j = Judge("mw_bingo_solo_optin")
    params = base_params("mock-mw-bingo-solo", players=2,
                         worldSettings=[{"variations": ["Bingo", "ForceTrees"],
                                        "bingoLines": 3},
                                       {}])
    rolled = Rolled(stack, params)
    rolled.start_bingo(lines=3, difficulty="normal")
    s1, s2 = rolled.seed_text(1), rolled.seed_text(2)
    c1 = WsClient(stack.base_url, s1, tick_period=0.12, rng_seed=1)
    c2 = WsClient(stack.base_url, s2, tick_period=0.12, rng_seed=2)
    j.check("world 1's seed has the bingo flag", c1.seed.bingo,
            "flags: %r" % c1.seed.flags)
    j.check("no seed bakes a Goals line anymore", c1.seed.goals_line is None,
            "last lines: %r" % s1.strip().split("\n")[-2:])
    j.check("world 2's seed has NO bingo flag", not c2.seed.bingo,
            "flags: %r" % c2.seed.flags)
    status, goals_body = fetch_goals(stack, rolled.game_id, 1)
    j.equal("the goals route answers the bingo world", status, 200)
    status2, _ = fetch_goals(stack, rolled.game_id, 2)
    j.equal("the goals route refuses the non-bingo world", status2, 404)
    board = rolled.fetch_board()
    j.check("board payload has per-world boards", "boards" in board,
            "keys: %r" % sorted(board.keys()))
    worlds = sorted((board.get("boards") or {}).keys())
    j.equal("exactly world 1 has a board", worlds, ["1"])
    goals = sorted(goal_shapes_from(goals_body))
    j.check("the channel names the board's cards", len(goals) >= 5, "parsed: %r" % goals[:8])
    done = goals[:3]
    c1.plan = [(4 + i, "complete_goal", (g,)) for i, g in enumerate(done)]
    _collect_plan(c2, 4)
    run_clients(c1, c2)
    j.check("bingo posts acked", c1.bingoacks and all(s == 200 for s in c1.bingoacks),
            repr(c1.bingoacks))
    j.check("the client learned its goals over the socket", len(c1.bingo_goals) >= 5,
            repr(sorted(c1.bingo_goals))[:120])
    after = rolled.fetch_board()
    j.check("the first report started the clock",
            (after.get("start_time_posix") or 0) > 0, "keys: %r" % sorted(after)[:12])
    cards = (after.get("boards", {}).get("1") or {}).get("cards", [])
    completed = set()
    for card in cards:
        for pid, prog in (card.get("progress") or {}).items():
            if prog.get("completed"):
                completed.add(card.get("name"))
    j.check("the board shows the completed goals",
            set(done) <= completed, "done %r, board says %r" % (done, sorted(completed)))
    j.check("world 2 played on unbothered",
            all(s < 300 for s in c2.acks.values()) and not c2.errors,
            "%r %r" % (c2.acks, c2.errors))
    # a public overlay probe for the non-bingo world must refuse, not adopt it
    r = requests.get(stack.base_url + "/bingo/bingothon/%s/player/2" % rolled.game_id, timeout=30)
    j.equal("bingothon refuses the non-bingo world", r.status_code, 404)
    r = requests.get(stack.base_url + "/bingo/bingothon/%s/player/1" % rolled.game_id, timeout=30)
    j.equal("bingothon serves the bingo world", r.status_code, 200)
    rolled.fetch_board()
    j.check("the board still fetches after the probes", True)
    return j


def _dealt(cards):
    """The names the goals channel deals for a board: a card counting int goals goes out as those goals."""
    names = set()
    for card in cards:
        subs = list((card.get("subgoals") or {}).values())
        if subs and all(sub.get("target") for sub in subs):
            names.update(sub["name"] for sub in subs)
        else:
            names.add(card.get("name"))
    return sorted(names)


def mw_bingo_two_boards(stack):
    """Both worlds play bingo on their own settings; boards must stay independent."""
    j = Judge("mw_bingo_two_boards")
    params = base_params("mock-mw-bingo-two", players=2,
                         worldSettings=[{"variations": ["Bingo", "ForceTrees"],
                                        "bingoDiff": "easy", "bingoLines": 3},
                                       {"variations": ["Bingo", "ForceTrees"],
                                        "bingoDiff": "hard", "bingoLines": 5}])
    rolled = Rolled(stack, params)
    rolled.start_bingo(lines=3, difficulty="normal")
    c1 = WsClient(stack.base_url, rolled.seed_text(1), tick_period=0.12, rng_seed=1)
    c2 = WsClient(stack.base_url, rolled.seed_text(2), tick_period=0.12, rng_seed=2)
    j.check("both seeds carry bingo", c1.seed.bingo and c2.seed.bingo)
    j.check("neither seed bakes goals",
            c1.seed.goals_line is None and c2.seed.goals_line is None)
    _, g1 = fetch_goals(stack, rolled.game_id, 1)
    _, g2 = fetch_goals(stack, rolled.game_id, 2)
    board = rolled.fetch_board()
    worlds = sorted((board.get("boards") or {}).keys())
    j.equal("a board per world", worlds, ["1", "2"])
    b1 = [c.get("name") for c in board["boards"]["1"]["cards"]]
    b2 = [c.get("name") for c in board["boards"]["2"]["cards"]]
    j.check("the two boards differ", b1 != b2, "identical card list")
    j.equal("world 1's channel matches world 1's board",
            sorted(goal_shapes_from(g1)), _dealt(board["boards"]["1"]["cards"]))
    j.equal("world 2's channel matches world 2's board",
            sorted(goal_shapes_from(g2)), _dealt(board["boards"]["2"]["cards"]))
    done1 = sorted(goal_shapes_from(g1))[:3]
    c1.plan = [(4 + i, "complete_goal", (g,)) for i, g in enumerate(done1)]
    run_clients(c1, c2)
    after = rolled.fetch_board()
    prog2 = [c for c in after["boards"]["2"]["cards"]
             if any(p.get("completed") for p in (c.get("progress") or {}).values())]
    j.check("world 2's board untouched by world 1's play", not prog2,
            "world 2 cards showing progress: %r" % [c.get("name") for c in prog2])
    prog1 = set()
    for card in after["boards"]["1"]["cards"]:
        if any(p.get("completed") for p in (card.get("progress") or {}).values()):
            prog1.add(card.get("name"))
    j.check("world 1's board shows its own progress", set(done1) <= prog1,
            "done %r, board %r" % (done1, sorted(prog1)))
    return j


def mw_bingo_no_owner(stack):
    """Bingo on worlds 2 and 3, not on world 1. The roller does not play, so the create
    modal has nothing it could move and the build rolls the boards itself."""
    j = Judge("mw_bingo_no_owner")
    params = base_params("mock-mw-bingo-no-owner", players=3,
                         worldSettings=[{},
                                        {"variations": ["Bingo", "ForceTrees"],
                                         "bingoLines": 3},
                                        {"variations": ["Bingo", "ForceTrees"],
                                         "bingoDiff": "hard", "bingoLines": 5}])
    rolled = Rolled(stack, params)
    # no start_bingo(): nothing calls /bingo/from_game on this path, which is the point
    j.check("the build did not send the roller to a board",
            not rolled.build.get("doBingoRedirect"), "build keys: %r" % sorted(rolled.build))
    board = rolled.fetch_board()
    j.equal("the boards exist before anyone asked",
            sorted((board.get("boards") or {}).keys()), ["2", "3"])
    j.equal("no base board nobody plays", board.get("cards"), [])
    j.equal("the roster is the bingo worlds", sorted(board.get("teams") or {}), ["2", "3"])
    j.equal("teams are off on a board-each game", board.get("teams_allowed"), False)
    j.check("no clock before anyone plays", not board.get("start_time_posix"),
            "start_time_posix: %r" % board.get("start_time_posix"))
    r = requests.get(stack.base_url + "/bingo/game/%s/start" % rolled.game_id, timeout=30)
    j.equal("a board-each game refuses to be started", r.status_code, 412)

    c1 = WsClient(stack.base_url, rolled.seed_text(1), tick_period=0.12, rng_seed=1)
    c2 = WsClient(stack.base_url, rolled.seed_text(2), tick_period=0.12, rng_seed=2)
    c3 = WsClient(stack.base_url, rolled.seed_text(3), tick_period=0.12, rng_seed=3)
    j.check("the roller's seed has no bingo flag", not c1.seed.bingo,
            "flags: %r" % c1.seed.flags)
    j.check("both bingo worlds' seeds carry it", c2.seed.bingo and c3.seed.bingo,
            "%r %r" % (c2.seed.flags, c3.seed.flags))
    s1, _ = fetch_goals(stack, rolled.game_id, 1)
    j.equal("the goals route refuses the world that is not playing", s1, 404)
    s2, g2 = fetch_goals(stack, rolled.game_id, 2)
    j.equal("the goals route answers world 2", s2, 200)
    j.equal("world 2's channel matches world 2's board",
            sorted(goal_shapes_from(g2)), _dealt(board["boards"]["2"]["cards"]))

    done2 = sorted(goal_shapes_from(g2))[:3]
    c2.plan = [(4 + i, "complete_goal", (g,)) for i, g in enumerate(done2)]
    _collect_plan(c1, 4)
    run_clients(c1, c2, c3)
    j.check("bingo posts acked", c2.bingoacks and all(s == 200 for s in c2.bingoacks),
            repr(c2.bingoacks))
    after = rolled.fetch_board()
    prog2 = {c.get("name") for c in after["boards"]["2"]["cards"]
             if any(p.get("completed") for p in (c.get("progress") or {}).values())}
    j.check("a prerolled board records what its world plays", set(done2) <= prog2,
            "done %r, board %r" % (done2, sorted(prog2)))
    prog3 = [c.get("name") for c in after["boards"]["3"]["cards"]
             if any(p.get("completed") for p in (c.get("progress") or {}).values())]
    j.check("world 3's board untouched", not prog3, "world 3 shows: %r" % prog3)
    j.check("the world that is not playing bingo played on unbothered",
            all(s < 300 for s in c1.acks.values()) and not c1.errors,
            "%r %r" % (c1.acks, c1.errors))
    return j


def ap_real_room(stack):
    """The bridge against a real Archipelago server, generated from the apworld and yamls our
    routes serve: the one AP test that doesn't script the room's frames."""
    j = Judge("ap_real_room")
    if not docker_ok():
        j.check("skipped: docker or %s missing" % AP_IMAGE, True)
        return j
    params = base_params("mock-ap-room", players=2, apMode=True,
                         apExport=["skills", "teleporters", "events"])
    rolled = Rolled(stack, params)
    yamls = requests.get("%s/generator/apyamls/%s" % (stack.base_url, rolled.param_id),
                         timeout=90).text
    j.equal("our routes serve a yaml per world", yamls.count("game: Ori DE Rando"), 2)

    with ApRoom(stack, rolled.param_id) as room:
        r = requests.post("%s/netcode/game/%s/ap/connect" % (stack.base_url, rolled.game_id),
                          data={"host": room.host, "port": str(room.port), "password": ""},
                          timeout=90)
        j.equal("ap/connect took the room", r.status_code, 200)
        j.check("the room says our slot joined", room.wait_for(" has joined.", timeout=60),
                room.logs()[-600:])
        j.check("a real room generated from the apworld we ship",
                room.wait_for("data package for game Ori DE Rando", timeout=30),
                "the room never loaded our datapackage")

        # each world's bridge scouts on its own clock and the download gate wants
        # every world's row, so wait for the last one rather than reading the first
        deadline = time.time() + 60
        while True:
            status = _ap_status(stack, rolled.game_id)
            total, done = status.get("names_total") or [], status.get("names_resolved") or []
            if (len(total) == 2 and all(t > 0 for t in total) and done == total) or time.time() > deadline:
                break
            time.sleep(0.5)
        j.equal("the bridge reports connected", status.get("status"), "connected")
        j.equal("both worlds have a slot", status.get("slots"), ["Ori1", "Ori2"])
        j.check("no error on the link", not status.get("last_error"),
                repr(status.get("last_error")))
        # scout -> GetDataPackage -> APNames, all against the room's real datapackage
        j.check("every exported location resolved a real item name",
                len(total) == 2 and done == total, "resolved %r of %r" % (done, total))

        c1 = WsClient(stack.base_url, rolled.seed_text(1), tick_period=0.12, rng_seed=1)
        c2 = WsClient(stack.base_url, rolled.seed_text(2), tick_period=0.12, rng_seed=2)
        picks = [_collect_plan(c1, 14), _collect_plan(c2, 4)]
        run_clients(c1, c2)
        j.check("the clients played without errors", not c1.errors and not c2.errors,
                "%r %r" % (c1.errors, c2.errors))
        j.check("what a world found reached the room",
                room.wait_for("sent", timeout=45),
                "room never narrated an item send:\n%s" % room.logs()[-800:])
        found = [_ap_locs(c, 2, p) for c, p in zip((c1, c2), picks)]
        deadline = time.time() + 30
        while True:
            after = _ap_status(stack, rolled.game_id)
            if after.get("checks_done") == found or time.time() > deadline:
                break
            time.sleep(0.5)
        j.check("the link stayed healthy through play", not after.get("last_error"),
                repr(after.get("last_error")))
        j.equal("the status counts every Archipelago location a world found", after.get("checks_done"), found)
        j.equal("... out of the locations its seed holds", after.get("checks_total"),
                [_ap_locs(c1, 2), _ap_locs(c2, 2)])
        # the room narrates one line per location it takes
        j.equal("... and the room's own log agrees", after.get("checks_done"),
                [room.logs().count(") Ori%s sent " % w) for w in (1, 2)])
        for c in (c1, c2):
            tracked, missing = _tracker_misses(stack, rolled.game_id, c)
            j.check("%s's item tracker lists what the room sent it (%d)" % (c.label, len(tracked)),
                    not missing, "missing %r of %r" % (missing, tracked))
    return j


def bingo_reroll_flow(stack):
    """Reroll is free until the clock starts, and the clock starts with play."""
    j = Judge("bingo_reroll_flow")
    params = base_params("mock-reroll", players=2,
                         worldSettings=[{"variations": ["Bingo", "ForceTrees"],
                                        "bingoLines": 3}, {}])
    rolled = Rolled(stack, params)
    rolled.start_bingo(lines=3, difficulty="normal")
    board = rolled.fetch_board()
    j.check("no clock before anyone plays", "start_time_posix" not in board,
            "keys: %r" % sorted(board)[:12])
    _, before = fetch_goals(stack, rolled.game_id, 1)
    s1 = rolled.seed_text(1)
    r = requests.get(stack.base_url + "/bingo/game/%s/reroll_board" % rolled.game_id,
                     params={"lines": 3}, timeout=60)
    j.equal("reroll allowed before the clock starts (seed already downloaded)",
            r.status_code, 200)
    _, after_reroll = fetch_goals(stack, rolled.game_id, 1)
    j.check("the reroll moved the goals", before != after_reroll, "identical channel body")
    c1 = WsClient(stack.base_url, s1, tick_period=0.12, rng_seed=1)
    done = sorted(goal_shapes_from(after_reroll))[:2]
    c1.plan = [(4 + i, "complete_goal", (g,)) for i, g in enumerate(done)]
    run_clients(c1)
    j.check("the client tracked the REROLLED goals, not its stale seed file",
            sorted(c1.bingo_goals) == sorted(goal_shapes_from(after_reroll)),
            "client: %r" % sorted(c1.bingo_goals)[:6])
    j.check("posts acked", c1.bingoacks and all(s == 200 for s in c1.bingoacks),
            repr(c1.bingoacks))
    board = rolled.fetch_board()
    j.check("the first report started the clock", (board.get("start_time_posix") or 0) > 0)
    r = requests.get(stack.base_url + "/bingo/game/%s/reroll_board" % rolled.game_id,
                     timeout=60)
    j.equal("reroll refused once the game is live", r.status_code, 412)
    return j


def mw4_concurrency(stack):
    """Four worlds hammering the stack at once: transactions, cache, slots."""
    j = Judge("mw4_concurrency")
    rolled = Rolled(stack, base_params("mock-mw-four", players=4))
    j.equal("four players rolled", rolled.player_count, 4)
    cs = [WsClient(stack.base_url, rolled.seed_text(p), tick_period=0.08, rng_seed=p)
          for p in (1, 2, 3, 4)]
    sent = {}
    for c in cs:
        c.linger = 30
        mine = [i for i, p in enumerate(c.seed.pickups) if p["code"] != "MW"][:4]
        theirs = [i for i, p in enumerate(c.seed.pickups) if p["code"] == "MW"][:6]
        # every client acts on the same tick numbers, so the requests collide
        c.plan = [(2 + n, "collect", (i,)) for n, i in enumerate(mine + theirs)]
        sent[c.pid] = len(theirs)
    run_clients(*cs)
    for c in cs:
        j.check("%s: no exceptions" % c.label, not c.errors, "; ".join(c.errors)[:160])
        j.check("%s: no failed acks" % c.label,
                all(s < 300 for s in c.acks.values()),
                repr({k: v for k, v in c.acks.items() if v >= 300}))
    total_sent = sum(sent.values())
    total_got = sum(len(c.received_items) for c in cs)
    j.check("every cross-world send arrived somewhere (%d sent)" % total_sent,
            total_got >= total_sent, "only %d arrived" % total_got)
    status, body = rolled.tracker_update()
    j.equal("tracker serves the four-way game", status, 200)
    if status == 200:
        ok = all(str(c.pid) in body["players"] for c in cs)
        j.check("tracker knows all four players", ok, "players: %r" % sorted(body["players"]))
    return j


def shared_bingo_teams(stack):
    """A teams lobby board: three teammates and a rival post square progress
    into the same cards at the same time."""
    j = Judge("shared_bingo_teams")
    r = requests.get(stack.base_url + "/bingo/new",
                     params={"difficulty": "normal", "lines": 3, "teams": 1,
                             "seed": "contend"}, timeout=60)
    j.equal("lobby created", r.status_code, 200)
    gid = r.json()["gameId"]

    def join(pid, team=None):
        q = {"joinTeam": team} if team else {}
        return requests.get(stack.base_url + "/bingo/game/%s/add/%s" % (gid, pid),
                            params=q, timeout=60)

    j.equal("P1 opens team", join(1).status_code, 200)
    j.equal("P2 joins it", join(2, team=1).status_code, 200)
    j.equal("P3 joins it", join(3, team=1).status_code, 200)
    j.equal("P4 goes alone", join(4).status_code, 200)

    def seed_for(pid):
        rr = requests.get(stack.base_url + "/bingo/game/%s/seed/%s" % (gid, pid), timeout=60)
        assert rr.status_code == 200, rr.status_code
        return rr.text

    status, goals_body = fetch_goals(stack, gid, 2)
    j.equal("the channel serves a legacy lobby joiner", status, 200)
    goals = sorted(goal_shapes_from(goals_body))
    j.check("a real goal set", len(goals) >= 8, repr(goals[:6]))
    cs = [WsClient(stack.base_url, seed_for(p), tick_period=0.1, rng_seed=p)
          for p in (1, 2, 3, 4)]
    for c in cs:
        c.linger = 25
    # disjoint thirds for the teammates, all posting on the same beats
    thirds = [goals[0:2], goals[2:4], goals[4:6]]
    for c, mine in zip(cs[:3], thirds):
        c.plan = [(4 + n, "complete_goal", (g,)) for n, g in enumerate(mine)]
    cs[3].plan = [(4 + n, "complete_goal", (g,)) for n, g in enumerate(goals[6:8])]
    run_clients(*cs)
    for c in cs:
        j.check("%s: no exceptions" % c.label, not c.errors, "; ".join(c.errors)[:160])
        j.check("%s: every bingo post acked 200" % c.label,
                c.bingoacks and all(s == 200 for s in c.bingoacks), repr(c.bingoacks))
    rr = requests.get(stack.base_url + "/bingo/game/%s/fetch" % gid,
                      params={"first": 1}, timeout=30)
    board = rr.json()
    by_name = {card["name"]: card for card in board["cards"]}
    team_done = set(thirds[0] + thirds[1] + thirds[2])
    lost = [g for g in team_done if 1 not in by_name.get(g, {}).get("completed_by", [])]
    j.check("the team's union survived concurrent posts (no lost updates)",
            not lost, "missing from team 1: %r" % lost)
    rival_lost = [g for g in goals[6:8] if 4 not in by_name.get(g, {}).get("completed_by", [])]
    j.check("the rival's own squares landed", not rival_lost, repr(rival_lost))
    leaked = [g for g in goals[6:8] if 1 in by_name.get(g, {}).get("completed_by", [])
              and g not in team_done]
    j.check("no cross-team leakage", not leaked, repr(leaked))
    return j


def ws_fallback_limit(stack):
    """A full websocket house: late arrivals ride http and lose nothing.
    Runs its own stack so WS_CONN_LIMIT can be pinned low."""
    j = Judge("ws_fallback_limit")
    from mockclient.stack import LocalStack
    with LocalStack(port=8096, env={"WS_CONN_LIMIT": "2"}) as fb:
        fb.reset()
        rolled = Rolled(fb, base_params("mock-fallback", players=4))
        cs = [WsClient(fb.base_url, rolled.seed_text(p), tick_period=0.15, rng_seed=p)
              for p in (1, 2, 3, 4)]
        for c in cs:
            c.linger = 20
            mine = [i for i, p in enumerate(c.seed.pickups) if p["code"] != "MW"][:3]
            theirs = [i for i, p in enumerate(c.seed.pickups) if p["code"] == "MW"][:4]
            c.plan = [(3 + n * 2, "collect", (i,)) for n, i in enumerate(mine + theirs)]
        run_clients(*cs)
        on_http = [c for c in cs if c.went_http]
        j.check("the limit pushed somebody onto http (limit 2, clients 4)",
                len(on_http) >= 2, "on http: %r" % [c.label for c in on_http])
        for c in cs:
            j.check("%s: no exceptions" % c.label, not c.errors, "; ".join(c.errors)[:160])
            j.check("%s: no failed acks" % c.label,
                    all(s < 300 for s in c.acks.values()),
                    repr({k: v for k, v in c.acks.items() if v >= 300}))
        for c in on_http:
            j.check("%s actually played over http" % c.label,
                    any(d == "http" and "tick -> 200" in t for _, d, t in c.events),
                    "no http ticks in the log")
        total_got = sum(len(c.received_items) for c in cs)
        j.check("cross-world delivery crossed the transport line (16 sent)",
                total_got >= 16, "only %d arrived" % total_got)
    return j


def ap_enemy_rando(stack):
    """An AP seed with enemy rando and shuffled doors: the yaml drops lure paths and names the miniboss killers and the
    doors, and a real room generates from it with the apworld we ship."""
    j = Judge("ap_enemy_rando")
    if not docker_ok():
        j.check("skipped: docker or %s missing" % AP_IMAGE, True)
        return j
    params = base_params("mock-ap-enemies", players=2, apMode=True, apExport=["skills", "teleporters", "events"],
                         variations=["ForceTrees", "EnemyRando", "Entrance"])
    rolled = Rolled(stack, params)
    yamls = requests.get("%s/generator/apyamls/%s" % (stack.base_url, rolled.param_id), timeout=90).text
    j.equal("a yaml per world", yamls.count("game: Ori DE Rando"), 2)
    pathsets = re.findall(r"^    pathsets:\n((?:      - .*\n)+)", yamls, re.M)
    j.equal("a pathset list per world", len(pathsets), 2)
    j.check("no lure pathset in the yaml", not any("Lure" in p for p in pathsets), repr(pathsets)[:400])
    j.check("the yaml names the miniboss killers", "arena_killers" in yamls, "no arena_killers key")
    j.check("the yaml says enemy rando", "enemy_rando" in yamls, "no enemy_rando variation")
    j.equal("each yaml names its doors", len(re.findall(r"^    entrances:\n(?:      \w+Door: \w+Door\n){24}", yamls, re.M)), 2)
    with ApRoom(stack, rolled.param_id) as room:
        r = requests.post("%s/netcode/game/%s/ap/connect" % (stack.base_url, rolled.game_id),
                          data={"host": room.host, "port": str(room.port), "password": ""}, timeout=90)
        j.equal("ap/connect took the room", r.status_code, 200)
        j.check("the room says our slot joined", room.wait_for(" has joined.", timeout=60), room.logs()[-600:])
        # the download gate wants every world's scout row
        deadline = time.time() + 60
        while time.time() < deadline:
            status = _ap_status(stack, rolled.game_id)
            total, done = status.get("names_total") or [], status.get("names_resolved") or []
            if status.get("status") == "connected" and len(total) == 2 and done == total:
                break
            time.sleep(0.5)
        j.equal("the bridge reports connected", status.get("status"), "connected")
        j.equal("both worlds resolved their names", len(total), 2)
        j.check("no error on the link", not status.get("last_error"), repr(status.get("last_error")))
        # the download opens once the room is connected
        j.check("the seed carries the rolls", "//EnemyRolls=" in rolled.seed_text(1), rolled.seed_text(1)[:200])
    return j


def ap_bingo_goal(stack):
    """An Archipelago bingo seed: each world plays its own board, and winning one is that world's
    goal in a real room. World 1 wins; world 2 plays a little and stays open."""
    j = Judge("ap_bingo_goal")
    if not docker_ok():
        j.check("skipped: docker or %s missing" % AP_IMAGE, True)
        return j
    params = base_params("mock-ap-bingo", players=2, apMode=True,
                         apExport=["skills", "teleporters", "events"], variations=["Bingo", "ForceTrees"])
    rolled = Rolled(stack, params)
    rolled.start_bingo(lines=1, difficulty="easy")
    board = rolled.fetch_board()
    j.equal("a board per world", sorted((board.get("boards") or {}).keys()), ["1", "2"])

    with ApRoom(stack, rolled.param_id) as room:
        r = requests.post("%s/netcode/game/%s/ap/connect" % (stack.base_url, rolled.game_id),
                          data={"host": room.host, "port": str(room.port), "password": ""}, timeout=90)
        j.equal("ap/connect took the room", r.status_code, 200)
        j.check("the room says our slot joined", room.wait_for(" has joined.", timeout=60), room.logs()[-600:])
        # the download gate wants every world's scout row
        deadline = time.time() + 60
        while time.time() < deadline:
            status = _ap_status(stack, rolled.game_id)
            total, done = status.get("names_total") or [], status.get("names_resolved") or []
            if status.get("status") == "connected" and len(total) == 2 and done == total:
                break
            time.sleep(0.5)
        j.equal("the bridge reports connected", status.get("status"), "connected")
        j.equal("no world has its goal yet", status.get("goal_worlds"), [])

        c1 = WsClient(stack.base_url, rolled.seed_text(1), tick_period=0.12, rng_seed=1)
        c2 = WsClient(stack.base_url, rolled.seed_text(2), tick_period=0.12, rng_seed=2)
        j.check("both seeds carry bingo", c1.seed.bingo and c2.seed.bingo)
        _, g1 = fetch_goals(stack, rolled.game_id, 1)
        _, g2 = fetch_goals(stack, rolled.game_id, 2)
        # every square on world 1's board: one line wins it; world 2 finishes a single square
        c1.plan = [(4 + i, "complete_goal", (g,)) for i, g in enumerate(sorted(goal_shapes_from(g1)))]
        c2.plan = [(4, "complete_goal", (sorted(goal_shapes_from(g2))[0],))]
        run_clients(c1, c2)
        j.check("the clients played without errors", not c1.errors and not c2.errors,
                "%r %r" % (c1.errors, c2.errors))
        hints = requests.get("%s/netcode/game/%s/ap/hints" % (stack.base_url, rolled.game_id), timeout=30)
        j.equal("the hint panel lists both worlds",
                [w.get("world") for w in hints.json().get("worlds", [])] if hints.ok else hints.status_code, [1, 2])

        deadline = time.time() + 45
        while time.time() < deadline:
            status = _ap_status(stack, rolled.game_id)
            if status.get("goal_worlds"):
                break
            time.sleep(0.5)
        j.equal("world 1's win is its goal, and only its", status.get("goal_worlds"), [1])
        j.check("the room heard the goal", room.wait_for("has completed their goal", timeout=45),
                "room never logged a goal: %s" % room.logs()[-800:])
        j.check("the link stayed healthy", not status.get("last_error"), repr(status.get("last_error")))
        teams = rolled.fetch_board().get("teams") or {}
        j.check("the board places world 1", (teams.get("1") or {}).get("place"), json.dumps(teams)[:400])
        j.check("world 2 has not won", not (teams.get("2") or {}).get("place"), json.dumps(teams)[:400])
    return j


def ap_board_after_connect(stack):
    """A bingo board made once a real room has already delivered items: the boards start blank and
    the items stay, with no reconnect to ask the room for them again."""
    j = Judge("ap_board_after_connect")
    if not docker_ok():
        j.check("skipped: docker or %s missing" % AP_IMAGE, True)
        return j
    params = base_params("mock-ap-late-board", players=2, apMode=True,
                         apExport=["skills", "teleporters", "events"], variations=["Bingo", "ForceTrees"])
    rolled = Rolled(stack, params)
    with ApRoom(stack, rolled.param_id) as room:
        r = requests.post("%s/netcode/game/%s/ap/connect" % (stack.base_url, rolled.game_id),
                          data={"host": room.host, "port": str(room.port), "password": ""}, timeout=90)
        j.equal("ap/connect took the room", r.status_code, 200)
        j.check("the room says our slot joined", room.wait_for(" has joined.", timeout=60), room.logs()[-600:])
        early = [WsClient(stack.base_url, rolled.seed_text(w), tick_period=0.12, rng_seed=w) for w in (1, 2)]
        for c in early:
            _collect_plan(c, 40)
        run_clients(*early)
        # a bingo seed opened before its board has no goals to fetch
        j.check("the clients played, short only of a board",
                all(set(c.errors) <= {"server err frame: goals:404"} for c in early),
                repr([c.errors for c in early]))
        held = [set(c._granted_slots) for c in early]
        j.check("the room delivered items before any board existed", held[0] and held[1], repr(held))
        before = _ap_status(stack, rolled.game_id)

        rolled.start_bingo(lines=1, difficulty="easy")
        j.equal("a board per world", sorted((rolled.fetch_board().get("boards") or {}).keys()), ["1", "2"])
        late = [WsClient(stack.base_url, rolled.seed_text(w), tick_period=0.12, rng_seed=w + 2) for w in (1, 2)]
        run_clients(*late)
        j.check("the clients came back without errors", not any(c.errors for c in late),
                repr([c.errors for c in late]))
        for w, c in enumerate(late, 1):
            j.equal("world %s still holds what the room sent it" % w, set(c._granted_slots), held[w - 1])
        after = _ap_status(stack, rolled.game_id)
        j.equal("the room was not asked again", after.get("recv_index"), before.get("recv_index"))
        j.check("the link stayed healthy", after.get("status") == "connected" and not after.get("last_error"),
                "%r %r" % (after.get("status"), after.get("last_error")))
    return j


def _lobby_board(stack, j, players=(1, 2), **extra):
    """A lobby board with these seats; returns its game id."""
    params = {"difficulty": "normal", "lines": 3, "seed": "wait"}
    params.update(extra)
    r = requests.get(stack.base_url + "/bingo/new", params=params, timeout=60)
    j.equal("board created", r.status_code, 200)
    gid = r.json()["gameId"]
    for pid in players:
        rr = requests.get(stack.base_url + "/bingo/game/%s/add/%s" % (gid, pid), timeout=60)
        j.equal("P%s seated" % pid, rr.status_code, 200)
    return gid


def _board(stack, gid):
    return requests.get(stack.base_url + "/bingo/game/%s/fetch" % gid, timeout=30).json()


def _sock(stack, gid, pid):
    return simple_websocket.Client("%s/netcode/game/%d/player/%d/ws" % (stack.ws_base, gid, pid))


def _wait_frame(sock, timeout=5):
    """The next wait: frame as (go, roster), go None while waiting."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        got = sock.receive(timeout=deadline - time.time())
        if got and got.startswith("wait:"):
            go, _, roster = got[len("wait:"):].partition("|")
            return (int(go) if go else None), roster
    return "no frame", ""


def mp_wait_bingo(stack):
    """Synced start: nobody goes until every seat is ready, then all at once."""
    j = Judge("mp_wait_bingo")
    gid = _lobby_board(stack, j, mpWait=1)
    seed = requests.get(stack.base_url + "/bingo/game/%s/seed/1" % gid, timeout=60).text
    flags = seed.split("\n")[0].split("|")[0].split(",")
    j.check("the seed carries the flag", "MPWait" in flags, repr(flags))
    j.equal("only the Sync id starts with sync",
            [f for f in flags if f.lower().startswith("sync")], ["Sync%s.1" % gid])
    board = _board(stack, gid)
    j.check("the board says it is waiting", board.get("mp_wait") is True, repr(sorted(board)))

    s1, s2 = _sock(stack, gid, 1), _sock(stack, gid, 2)
    s1.send("ready:1")
    go, roster = _wait_frame(s1)
    j.equal("one ready seat waits", go, None)
    j.equal("the roster names who is in", [e.split(":")[:2] for e in roster.split(";")],
            [["1", "1"], ["2", "0"]])
    j.equal("the board page sees it", _board(stack, gid).get("ready"), [1])

    s2.send("ready:1")
    go2, _ = _wait_frame(s2)
    go1, _ = _wait_frame(s1)
    j.check("the last seat's answer is the countdown", isinstance(go2, int) and 2000 < go2 <= 3000, repr(go2))
    j.check("the first seat is pushed the same", isinstance(go1, int) and 2000 < go1 <= 3000, repr(go1))

    s2.send("ready:0")
    go1, roster = _wait_frame(s1)
    j.equal("backing out cancels it", go1, None)
    j.check("the board has no clock again", "start_time_posix" not in _board(stack, gid))

    s2.send("ready:1")
    _wait_frame(s2)
    _wait_frame(s1)
    s2.close()
    go1, _ = _wait_frame(s1)
    j.equal("a dropped socket cancels too", go1, None)

    s2 = _sock(stack, gid, 2)
    s2.send("ready:1")
    _wait_frame(s2)
    go1, _ = _wait_frame(s1)
    j.check("ready again starts it again", isinstance(go1, int) and go1 > 2000, repr(go1))
    started = time.time() + go1 / 1000.0
    time.sleep(3.5)
    board = _board(stack, gid)
    j.check("the clock is the start, not the first report",
            abs((board.get("start_time_posix") or 0) - started) < 2,
            "posix %r vs %r" % (board.get("start_time_posix"), started))
    j.check("a started board stops saying it waits", "mp_wait" not in board)
    s2.close()
    s2 = _sock(stack, gid, 2)
    s2.send("ready:1")
    late, _ = _wait_frame(s2)
    j.check("a late player goes at once", isinstance(late, int) and late <= 0, repr(late))
    s1.close()
    s2.close()
    return j


def mp_wait_start_now(stack):
    """The owner's Start now sends whoever is ready, and backing out no longer cancels."""
    j = Judge("mp_wait_start_now")
    plain = _lobby_board(stack, j, players=(1,))
    r = requests.get(stack.base_url + "/bingo/game/%s/start" % plain, timeout=30)
    j.equal("a board that is not waiting has nothing to start", r.status_code, 412)

    gid = _lobby_board(stack, j, mpWait=1, seed="wait2")
    s1 = _sock(stack, gid, 1)
    s1.send("ready:1")
    go, _ = _wait_frame(s1)
    j.equal("waiting on the other seat", go, None)
    # the scenario stack signs every request in as the board's creator
    r = requests.get(stack.base_url + "/bingo/game/%s/start" % gid, timeout=30)
    j.equal("start now accepted", r.status_code, 200)
    go, roster = _wait_frame(s1)
    j.check("the ready seat gets the countdown", isinstance(go, int) and 2000 < go <= 3000, repr(go))
    s1.send("ready:0")
    time.sleep(0.5)
    j.check("backing out does not take it back", "start_time_posix" in _board(stack, gid))
    r = requests.get(stack.base_url + "/bingo/game/%s/start" % gid, timeout=30)
    j.equal("a second start now is refused", r.status_code, 412)
    s1.close()
    return j


def mp_wait_older_dll(stack):
    """A seat that only ticks (a dll that ignores the flag) counts as ready."""
    j = Judge("mp_wait_older_dll")
    gid = _lobby_board(stack, j, mpWait=1)
    s1 = _sock(stack, gid, 1)
    s1.send("ready:1")
    go, _ = _wait_frame(s1)
    j.equal("waiting on the other seat", go, None)
    seed2 = requests.get(stack.base_url + "/bingo/game/%s/seed/2" % gid, timeout=60).text
    old = WsClient(stack.base_url, seed2, tick_period=0.2, rng_seed=2)
    old.peers = []
    old.start()
    go, roster = _wait_frame(s1, timeout=10)
    j.check("their first tick starts the countdown", isinstance(go, int) and go > 2000, repr(go))
    old.join(60)
    s1.close()
    return j


def mp_wait_older_dlls_only(stack):
    """With no seat on a dll that readies, the seats' ticks start the board by themselves."""
    j = Judge("mp_wait_older_dlls_only")
    gid = _lobby_board(stack, j, mpWait=1, seed="wait3")
    j.check("the board waits", _board(stack, gid).get("mp_wait") is True)
    _, goals = fetch_goals(stack, gid, 1)
    goal = sorted(goal_shapes_from(goals))[0]
    clients = []
    for pid in (1, 2):
        seed = requests.get(stack.base_url + "/bingo/game/%s/seed/%s" % (gid, pid), timeout=60).text
        c = WsClient(stack.base_url, seed, tick_period=0.12, rng_seed=pid)
        # well past the 3 s countdown
        c.plan = [(60, "complete_goal", (goal,))]
        clients.append(c)
    began = time.time()
    run_clients(*clients)
    j.check("the clients played without errors", not any(c.errors for c in clients),
            repr([c.errors for c in clients]))
    board = _board(stack, gid)
    posix = board.get("start_time_posix") or 0
    j.check("their ticks started it without a ready or Start now", began + 2 < posix < began + 8,
            "posix %r, began %r" % (posix, began))
    by_name = {card["name"]: card for card in board.get("cards", [])}
    done = by_name.get(goal, {}).get("completed_by") or []
    j.equal("reports after the start land", sorted(done), [1, 2])
    return j


def bingo_clock_backdate(stack):
    """Without a synced start the clock is the first reporter's New Game."""
    j = Judge("bingo_clock_backdate")
    gid = _lobby_board(stack, j, players=(1,))
    j.check("no clock before anyone plays", "start_time_posix" not in _board(stack, gid))
    time.sleep(4)
    seed = requests.get(stack.base_url + "/bingo/game/%s/seed/1" % gid, timeout=60).text
    c = WsClient(stack.base_url, seed, tick_period=0.1, rng_seed=1)
    c.rta_ms = 3000
    _, goals = fetch_goals(stack, gid, 1)
    c.plan = [(3, "complete_goal", (sorted(goal_shapes_from(goals))[0],))]
    reported = time.time()
    run_clients(c)
    posix = _board(stack, gid).get("start_time_posix") or 0
    j.check("the clock sits behind the first report by the run time",
            reported - 5.5 < posix < reported - 1.5, "posix %r, reported %r" % (posix, reported))
    return j


NEWER_SQUARES = {"Corners", "Neighbors", "Balance", "Breadth", "ClearOut", "CleanEscape"}


def bingo_blackout(stack):
    """A board holding each newer square blacks out on what the goals channel deals its client."""
    j = Judge("bingo_blackout")
    owed, refused = set(NEWER_SQUARES), []
    for n in range(60):
        if not owed:
            break
        r = requests.get(stack.base_url + "/bingo/new", timeout=60, params={
            "seed": "blackout%d" % n, "difficulty": ("normal", "hard")[n % 2], "lines": 3, "meta": 1})
        if r.status_code != 200:
            refused.append((n, r.status_code))
            continue
        gid = r.json()["gameId"]
        first = requests.get(stack.base_url + "/bingo/game/%s/fetch" % gid, params={"first": 1}, timeout=30).json()
        # a Clear out card is named for its area
        held = {"ClearOut" if c["name"].startswith("Clear") else c["name"] for c in first["cards"]} & owed
        if not held:
            continue
        requests.get(stack.base_url + "/bingo/game/%s/add/1" % gid, timeout=60)
        seed = requests.get(stack.base_url + "/bingo/game/%s/seed/1" % gid, timeout=60).text
        c = WsClient(stack.base_url, seed, tick_period=0.1, rng_seed=1)
        _, goals = fetch_goals(stack, gid, 1)
        c.plan = [(3, "complete_goal", (g,)) for g in sorted(goal_shapes_from(goals))]
        run_clients(c)
        cards = requests.get(stack.base_url + "/bingo/game/%s/fetch" % gid, params={"first": 1}, timeout=30).json()["cards"]
        left = sorted(card["name"] for card in cards if not ((card.get("progress") or {}).get("1") or {}).get("completed"))
        j.equal("board %d with %s blacks out" % (n, ", ".join(sorted(held))), left, [])
        owed -= held
    j.equal("every board was created", refused, [])
    j.equal("every newer square was dealt", sorted(owed), [])
    return j


ALL = [solo_ws, solo_legacy, mw2, mw_bingo_solo_optin, mw_bingo_two_boards,
       mw_bingo_no_owner, ap_real_room, ap_enemy_rando, ap_bingo_goal, ap_board_after_connect,
       bingo_reroll_flow,
       mw4_concurrency, shared_bingo_teams, ws_fallback_limit,
       mp_wait_bingo, mp_wait_start_now, mp_wait_older_dll, mp_wait_older_dlls_only,
       bingo_clock_backdate, bingo_blackout]
