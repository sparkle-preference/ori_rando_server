// The plando editor's spawns and multipliers through the page's own handlers (map/src/PlandoBuilder.js, enemies.js).
// Run from the repo root: node --test test/plando_enemies_test.mjs
import "./jsx_loader.mjs"
import test from "node:test"
import assert from "node:assert/strict"
import {draft_hash} from "../map/src/plando_draft.js"

// setState as React 16 runs it: batched while an event is handled, at once outside one
let queue = [], handling = false
const flush = () => {
    while(queue.length) {
        let work = queue, next = new Map()
        queue = []
        for(let [at, change] of work) {
            let prev = next.get(at) || at.state
            next.set(at, {...prev, ...(typeof change === "function" ? change(prev) : change)})
        }
        next.forEach((state, at) => { at.state = state })
        work.forEach(([at, , then]) => then && then.call(at))
    }
}
const event = (fn) => {
    handling = true
    try { fn() } finally { handling = false }
    flush()
}
const React = globalThis.__stub
React.Component.prototype.setState = function(change, then) { queue.push([this, change, then]); if(!handling) flush() }
React.createElement = (type, props, ...kids) => ({type, props: props || {}, kids})

const KEYSTONE = -280256
globalThis.__xhr["/pickupandlocinfo"] = JSON.stringify({str_ids: ["TP", "SH"], picks_by_type: {
    ...Object.fromEntries(["Ma", "HC", "SK", "Pl", "MS", "EC", "AC", "EV", "CS", "MP"].map(t => [t, []])),
    EX: [{loc: 919772, name: "EX15", zone: "Glades", area: "FirstPickup", x: 92, y: -227}],
    KS: [{loc: KEYSTONE, name: "KS", zone: "Glades", area: "GladesKeystone1", x: -28, y: -256}]}})
const {default: PlandoBuilder, __private__: {COOP_MODES}} = await import("../map/src/PlandoBuilder.js")
const {EnemyPanel, rolls_line, parse_rolls, vanilla_rolls, mults_line, parse_mults,
       __private__: {EnemyRow, placements, with_end, unset_mult}} = await import("../map/src/enemies.js")

// every reach request, answered by the test or not at all
const asked = []
globalThis.XMLHttpRequest = class {
    open() {}
    setRequestHeader() {}
    send(body) { this.form = new URLSearchParams(body); asked.push(this) }
    answer(...areas) {
        Object.assign(this, {readyState: 4, status: 200, responseText: JSON.stringify(Object.fromEntries(areas.map(a => [a, []])))})
        this.onreadystatechange()
    }
}

// {spot: variant} and {spot: [hp, dmg]} as the seed's lines, and the spots a line sets
const rolls = (at) => rolls_line(Object.assign(vanilla_rolls(), at))
const mults = (at) => mults_line(Object.assign(vanilla_rolls(), at))
const VANILLA = rolls({})
const spots = (set) => set && set.flatMap((s, i) => s === null ? [] : [i])
const rolled = (line) => spots(parse_rolls(line))
const scaled = (line) => spots(parse_mults(line))

// the editor with a saved plando open
function open(flags, {worlds = 1, ...saved} = {}) {
    asked.length = 0
    let page = new PlandoBuilder({})
    page.componentWillMount()
    let placements = [{loc: String(KEYSTONE), stuff: Array.from({length: worlds}, (_, k) => ({player: String(k + 1), code: "SK", id: "3"}))}]
    page.loadSeed({placements: placements, boxes: [], flagline: flags + "|p", ...saved})
    return page
}
function find(node, match) {
    if(Array.isArray(node))
        return node.map(n => find(n, match)).find(n => n)
    return node && typeof node === "object" && (match(node) ? node : find(node.kids, match))
}
// the Enemies panel as the page draws it now
function panel(page) {
    page.state = {...page.state, boxes_mounted: true, display_boxes: true, drawer_tab: "enemies"}
    return new EnemyPanel(find(page.render(), n => n.type === EnemyPanel).props)
}
// one box of a spot's row, left with this text in it
function type(page, spot, side, value) {
    let p = panel(page), at = (set) => set ? set[spot] : null
    let row = new EnemyRow({p: placements[spot], r: at(p.props.rolls), m: at(p.props.mults), onChange: p.setRoll, onMult: p.setMult})
    event(() => row.setMult(side, {target: {value}}))
}
const spawn = (page, spot, variant) => event(() => panel(page).setRoll(spot, variant))
// a seed pasted into the Import panel
const seed = (flagline, ...lines) => [flagline, ...lines, `${KEYSTONE}|SK|0|Glades`, ""].join("\n")
function paste(page, overwrite, text) {
    page.state = {...page.state, import_overwrite: overwrite}
    event(() => find(page.render(), n => n.props && n.props.id === "import-seed-area").props.onChange({target: {value: text}}))
}
const click = (page, label) => event(() => find(page.render(), n => n.props && n.props.onClick && n.kids.includes(label)).props.onClick({}))
const show = (page, player) => event(() => page.switchPlayer({value: player}))
const flags = (page) => page.state.seedFlags.map(f => f.value)
const saved = (page) => JSON.stringify(page.snapshot())
const enemies = (page, world) => [rolled(page.state.enemy_rolls[world]), scaled(page.state.enemy_mults[world])]
const worlds = (page) => Object.keys(page.state.placements).map(w => enemies(page, w))

test("a multiplier that brings the flag along leaves every spawn vanilla", () => {
    let page = open("Standard")
    type(page, 7, 0, "3")
    assert.deepEqual(flags(page), ["Standard", "EnemyRando"])
    assert.deepEqual(page.getLines().slice(1, 3), [VANILLA, mults({7: [3, null]})])
    assert.equal(page.getUploadData().enemyRolls[1], VANILLA)
})

test("an edit in one world that brings the flag along leaves the others as their panels show them", () => {
    for(let edit of [page => type(page, 7, 0, "3"), page => spawn(page, 7, 5)]) {
        let page = open("Standard,mode=Multiworld", {worlds: 3, enemyRolls: {3: rolls({2: 6})}})
        edit(page)
        assert.ok(flags(page).includes("EnemyRando"))
        assert.deepEqual([2, 3].map(w => rolled(page.getUploadData().enemyRolls[w])), [[], [2]])
    }
})

test("spawns set before the flag came off stay when a multiplier brings it back", () => {
    let page = open("Standard", {enemyRolls: {1: rolls({3: 5})}})
    type(page, 7, 1, "0.5")
    assert.ok(flags(page).includes("EnemyRando"))
    assert.deepEqual(rolled(page.state.enemy_rolls[1]), [3])
})

test("a plando flagged without rolls still rolls from its name when a multiplier is set", () => {
    let page = open("Standard,EnemyRando")
    type(page, 7, 0, "3")
    assert.deepEqual(scaled(page.state.enemy_mults[1]), [7])
    assert.equal(page.getUploadData().enemyRolls[1], undefined)
})

test("a spawn set where the flag is already on leaves the other worlds rolling from the name", () => {
    let page = open("EnemyRando,mode=Multiworld", {worlds: 2})
    spawn(page, 7, 5)
    assert.deepEqual(rolled(page.state.enemy_rolls[1]), [7])
    assert.equal(page.getUploadData().enemyRolls[2], undefined)
})

test("a multiplier box left as it was changes nothing", () => {
    for(let line of ["Standard", "Standard,EnemyRando"]) {
        for(let enemyMults of [{}, {1: mults({4: [2, null]})}]) {
            let page = open(line, {enemyMults}), was = saved(page), requests = asked.length
            type(page, 4, 0, enemyMults[1] ? "2.0" : "")
            type(page, 4, 1, "")
            type(page, 9, 0, "zone")
            assert.equal(saved(page), was)
            assert.equal(asked.length, requests)
        }
    }
})

test("a cleared multiplier brings no flag along", () => {
    let page = open("Standard", {enemyMults: {1: mults({4: [2, null]})}})
    type(page, 4, 0, "")
    assert.equal(page.enemyMults(), null)
    assert.deepEqual(flags(page), ["Standard"])
})

test("the reach starts over when a multiplier brings the flag, and stays when it only scales an enemy", () => {
    let page = open("Standard")
    asked.pop().answer("SunkenGladesRunaway", "FarAway")
    asked.length = 0
    type(page, 7, 0, "3")
    assert.deepEqual(Object.keys(page.state.reachable), ["SunkenGladesRunaway"])
    assert.deepEqual(asked.map(r => r.form.get("enemyRolls")), [VANILLA])
    asked.pop().answer("SunkenGladesRunaway", "FarAway")
    asked.length = 0
    type(page, 7, 0, "4")
    assert.deepEqual(Object.keys(page.state.reachable), ["SunkenGladesRunaway", "FarAway"])
    assert.equal(asked.length, 0)
})

const reach = (page) => Object.keys(page.state.reachable)

test("a reach answer from before a spawn or door change adds nothing", () => {
    const connect = (page) => {
        page.state = {...page.state, entrance_from: {value: "GinsoOuterDoor"}, entrance_to: {value: "ForlornInnerDoor"}}
        event(page.addEntrance)
    }
    for(let change of [page => spawn(page, 7, 5), page => type(page, 7, 0, "3"), connect]) {
        let page = open("Standard,Entrance"), old = asked.pop()
        asked.length = 0
        change(page)
        old.answer("SunkenGladesRunaway", "ClosedNow")
        assert.deepEqual(reach(page), ["SunkenGladesRunaway"])
        asked.pop().answer("SunkenGladesRunaway", "StillOpen")
        assert.deepEqual(reach(page), ["SunkenGladesRunaway", "StillOpen"])
    }
})

test("the answer for the empty page adds nothing to the plando loaded after it", () => {
    let page = open("Standard,EnemyRando", {enemyRolls: {1: rolls({3: 5})}})
    assert.deepEqual(asked.map(r => rolled(r.form.get("enemyRolls"))), [null, [3]])
    asked[0].answer("SunkenGladesRunaway", "OpenInVanilla")
    assert.deepEqual(reach(page), ["SunkenGladesRunaway"])
})

test("a change made with Hide Unreachable off drops the older reach answers too", () => {
    let page = open("Standard,EnemyRando"), old = asked.pop()
    page.state = {...page.state, flags: []}
    spawn(page, 7, 5)
    old.answer("SunkenGladesRunaway", "ClosedNow")
    assert.deepEqual(reach(page), ["SunkenGladesRunaway"])
})

test("turning Hide Unreachable on asks for the reach of the player on show", () => {
    let page = open("Standard,mode=Multiworld", {worlds: 2})
    event(() => page.flagsChanged([]))
    show(page, "2")
    asked.length = 0
    event(() => page.flagsChanged(["hide_unreachable"]))
    assert.equal(asked.length, 1)
    asked[0].answer("SunkenGladesRunaway", "FarAway")
    assert.deepEqual(reach(page), ["SunkenGladesRunaway", "FarAway"])
})

test("the reach is asked for with the dungeons closed or the world open as the flags say", () => {
    for(let [flag, mode] of [["ClosedDungeons", "CLOSED_DUNGEON"], ["OpenWorld", "OPEN_WORLD"]]) {
        open("Standard," + flag)
        assert.ok(JSON.parse(asked.pop().form.get("modes")).includes(mode))
    }
})

test("other logic paths, and a flag that can close places, start the reach over", () => {
    const flag = (v) => (page) => page.onFlags([{value: "Standard"}, {value: v}])
    for(let change of [page => page.onPathModeChange({value: "casual"}), page => page.onMode("master-core")(),
                       flag("ClosedDungeons"), flag("OpenWorld"), flag("Shards")]) {
        let page = open("Standard")
        asked.pop().answer("SunkenGladesRunaway", "ClosedNow")
        asked.length = 0
        event(() => change(page))
        assert.deepEqual(reach(page), ["SunkenGladesRunaway"])
        assert.equal(asked.length, 1)
    }
})

test("a fill rolls enemies unless the plando only scales vanilla ones", () => {
    const fill = (page) => { asked.length = 0; event(page.doFillGen); return asked.pop().form }
    let scaling = open("Standard"), mode = {label: "Standard", value: "standard"}
    type(scaling, 7, 0, "3")
    event(() => scaling.onPathModeChange(mode))
    let form = fill(scaling)
    assert.deepEqual(form.getAll("var"), [])
    assert.deepEqual(form.getAll("path").filter(p => p.endsWith("-lure")), [])
    let scaled = {enemyMults: {1: mults({7: [3, null]})}}
    for(let set of [{}, {enemyRolls: {1: VANILLA}}, scaled, {...scaled, enemyRolls: {1: rolls({3: 5})}}])
        assert.deepEqual(fill(open("Standard,EnemyRando", set)).getAll("var"), ["EnemyRando"])
})

test("a reach walk asks again with what each answer opens, until one opens nothing", () => {
    let page = open("Standard")
    asked.length = 0
    event(page.updateReachable)
    asked[0].answer("SunkenGladesRunaway", "GladesKeystone1")
    assert.deepEqual(asked.map(r => JSON.parse(r.form.get("inventory"))), [{}, {"SK|3": 1}])
    asked[1].answer("SunkenGladesRunaway", "GladesKeystone1", "FarAway")
    asked[2].answer("SunkenGladesRunaway", "GladesKeystone1", "FarAway")
    assert.deepEqual(reach(page), ["SunkenGladesRunaway", "GladesKeystone1", "FarAway"])
    assert.equal(asked.length, 3)
})

const SET = {enemyRolls: {1: rolls({3: 5})}, enemyMults: {1: mults({4: [2, null]})}}

test("Reset all clears the spawns and the multipliers", () => {
    let page = open("Standard,EnemyRando", SET)
    event(() => panel(page).resetAll())
    assert.deepEqual(enemies(page, 1), [[], null])
})

test("an overwriting import takes the seed's spawns and multipliers, or none", () => {
    for(let [lines, after] of [[[rolls({8: 2}), mults({9: [null, 3]})], [[8], [9]]], [[rolls({8: 2})], [[8], null]], [[], [[], null]]]) {
        let page = open("Standard,EnemyRando", SET)
        paste(page, true, seed("Standard|other", ...lines))
        assert.deepEqual(enemies(page, 1), after)
    }
})

test("an overwriting import of a seed without rolls leaves a plando that rolls from its name doing so", () => {
    let page = open("Standard,EnemyRando")
    paste(page, true, seed("Standard|other"))
    assert.equal(page.getUploadData().enemyRolls[1], undefined)
})

test("a merging import and a fill keep what the seed has no line for", () => {
    for(let bring of [(page, text) => paste(page, false, text), (page, text) => page.parseUploadedSeed(text, "1")]) {
        for(let [lines, after] of [[[], [[3], [4]]], [[rolls({8: 2})], [[8], [4]]], [[mults({9: [null, 3]})], [[3], [9]]]]) {
            let page = open("Standard,EnemyRando", SET)
            bring(page, seed("Standard|other", ...lines))
            assert.deepEqual(enemies(page, 1), after)
        }
    }
})

// world n has spawn n and multiplier 10 + n set
const THREE = {worlds: 3, enemyRolls: {1: rolls({1: 5}), 2: rolls({2: 5}), 3: rolls({3: 5})},
               enemyMults: {1: mults({11: [2, null]}), 2: mults({12: [2, null]}), 3: mults({13: [2, null]})}}

test("the worlds left when a player is removed have their own spawns and multipliers", () => {
    for(let gone of [1, 2, 3]) {
        let page = open("EnemyRando,mode=Multiworld", THREE)
        show(page, String(gone))
        click(page, "Remove Player")
        let left = [1, 2, 3].filter(w => w !== gone)
        assert.deepEqual(worlds(page), left.map(w => [[w], [10 + w]]))
        assert.deepEqual(rolled(asked.pop().form.get("enemyRolls")), [left[0]])
        assert.deepEqual(Object.keys(page.getUploadData().enemyRolls), ["1", "2"])
    }
})

test("removing any of eleven players leaves the other ten their own items, in order", () => {
    let all = Array.from({length: 11}, (_, k) => k + 1)
    for(let gone of all) {
        let page = open("Standard,mode=Multiworld", {placements: [{loc: String(KEYSTONE), stuff: all.map(w => ({player: String(w), code: "EX", id: String(w)}))}]})
        show(page, String(gone))
        click(page, "Remove Player")
        assert.deepEqual(Object.values(page.state.placements).map(p => p[KEYSTONE].value), all.filter(w => w !== gone).map(w => `EX|${w}`))
    }
})

test("an item for another player follows them when players are removed, and is the holder's own once they are gone", () => {
    // world 1 holds an item for player 3, world 2 its own, world 3 one for player 2
    let owners = {1: "3", 3: "2"}
    for(let [gone, left] of [["1", [null, "1"]], ["2", ["2", null]], ["3", [null, null]]]) {
        let page = open("Standard,mode=Multiworld", {placements: [{loc: String(KEYSTONE), stuff: ["1", "2", "3"].map(w => ({player: w, code: "EX", id: w, owner: owners[w]}))}]})
        show(page, gone)
        click(page, "Remove Player")
        assert.deepEqual(Object.values(page.state.placements).map(p => p[KEYSTONE].owner || null), left)
    }
})

test("a co-op plando has player 1's spawns and multipliers whoever is removed", () => {
    for(let gone of ["1", "2"]) {
        let page = open("EnemyRando,mode=Shared", {...THREE, worlds: 2})
        show(page, gone)
        click(page, "Remove Player")
        assert.deepEqual(worlds(page), [[[1], [11]]])
    }
})

test("a duplicated player has the spawns and multipliers of its source", () => {
    let page = open("EnemyRando,mode=Multiworld", THREE)
    show(page, "2")
    click(page, "Duplicate")
    assert.deepEqual(worlds(page), [[[1], [11]], [[2], [12]], [[3], [13]], [[2], [12]]])
})

test("an added world is vanilla beside worlds with set spawns, and rolls beside worlds that roll", () => {
    let page = open("EnemyRando,mode=Multiworld", THREE)
    click(page, "Add Player")
    assert.deepEqual(worlds(page).pop(), [[], null])
    page = open("EnemyRando,mode=Multiworld")
    click(page, "Add Player")
    assert.deepEqual(page.getUploadData().enemyRolls, {})
})

test("an added world has none of the enemies saved for a world without items", () => {
    let page = open("EnemyRando,mode=Multiworld", {...THREE, worlds: 1})
    click(page, "Add Player")
    assert.deepEqual(worlds(page), [[[1], [11]], [[], null]])
})

test("every player of a co-op plando has the one set of enemies, player 1's", () => {
    let page = open("EnemyRando,mode=Shared", THREE)
    show(page, "2")
    assert.deepEqual(rolled(asked.pop().form.get("enemyRolls")), [1])
    let {rolls: r, mults: m, player_select} = panel(page).props
    assert.deepEqual([spots(r), spots(m), player_select], [[1], [11], null])
    spawn(page, 7, 5)
    type(page, 7, 0, "3")
    assert.deepEqual(enemies(page, 1), [[1, 7], [7, 11]])
    assert.deepEqual(page.getLines().slice(1, 3).map(line => rolled(line) || scaled(line)), enemies(page, 1))
})

test("an import into a co-op plando brings the one set of enemies, whoever is on show", () => {
    for(let overwrite of [true, false]) {
        let page = open("EnemyRando,mode=Shared", THREE)
        show(page, "2")
        paste(page, overwrite, seed("Standard|other", rolls({8: 2}), mults({9: [null, 3]})))
        assert.deepEqual(enemies(page, 1), [[8], [9]])
    }
})

test("a multiworld player's enemies are its own, from the moment the mode says so", () => {
    let page = open("EnemyRando,mode=Shared", THREE)
    show(page, "2")
    asked.pop().answer("SunkenGladesRunaway", "FarAway")
    asked.length = 0
    event(() => find(page.render(), n => n.props && n.props.options === COOP_MODES).props.onChange({label: "Multiworld", value: "Multiworld"}))
    assert.deepEqual(reach(page), ["SunkenGladesRunaway"])
    assert.deepEqual(asked.map(a => rolled(a.form.get("enemyRolls"))), [[2]])
    let {rolls: r, mults: m, player_select} = panel(page).props
    assert.deepEqual([spots(r), spots(m)], [[2], [12]])
    assert.ok(player_select)
})

// what a draft of open("Standard") was written against by a page that knew no multipliers
const OLD_SNAPSHOT = '{"flagLine":"Standard|newSeed","name":"newSeed","desc":"","flags":["Standard"],"hidden":false,"enemyRolls":{},' +
    '"placements":[{"loc":"-280256","zone":"Glades","stuff":[{"player":"1","code":"SK","id":"3"}]}],"boxes":[]}'

test("a draft from before multipliers is offered without claiming a later save", () => {
    let page = open("Standard"), draft = {v: 1, at: 5, tab: "t", base: draft_hash(OLD_SNAPSHOT), data: {...JSON.parse(OLD_SNAPSHOT), desc: "edited"}}
    window.localStorage = {getItem: () => JSON.stringify(draft)}
    page.startDrafts()
    delete window.localStorage
    assert.deepEqual(page.state.draft_offer, {at: 5, saved_since: false})
})

test("a multiplier set and cleared again is no unsaved change", () => {
    let page = open("Standard,EnemyRando"), was = saved(page)
    type(page, 4, 0, "2")
    assert.notEqual(saved(page), was)
    type(page, 4, 0, "")
    assert.equal(saved(page), was)
})

test("a save says that no multiplier is set, or the server keeps the ones it has", () => {
    assert.deepEqual(open("Standard").getUploadData().enemyMults, {})
})

// Health and Damage set in the panel; what each world's saved line says
const scale = (page, opts) => event(() => panel(page).props.onOpts(opts))
const opts = (page) => page.getUploadData().enemyOpts

test("Health and Damage go out above the rolls once the flag writes those, and wait for it", () => {
    let page = open("Standard")
    scale(page, {hp: "vanilla", dmg: "0.5-2"})
    assert.deepEqual(flags(page), ["Standard"])
    assert.ok(!page.getLines().some(line => line.startsWith("//Enemies=")))
    spawn(page, 7, 5)
    assert.deepEqual(page.getLines().slice(1, 3), ["//Enemies=hp=vanilla;dmg=0.5-2", rolls({7: 5})])
    assert.deepEqual(opts(page), {1: "//Enemies=hp=vanilla;dmg=0.5-2"})
    scale(page, {dmg: "0.5-2"})
    assert.deepEqual(panel(page).props.opts, {dmg: "0.5-2"})
    scale(page, {})
    assert.deepEqual(opts(page), {})
})

test("an import takes Health and Damage from the seed's options and leaves the rest of them", () => {
    let line = "//Enemies=pool=Frogs+Slimes;hp=vanilla;hp=0.5-2;dmg=vanilla;dmg=9-1;respawn=0.25-1;floors=on"
    for(let overwrite of [true, false]) {
        let page = open("Standard,EnemyRando", {enemyOpts: {1: "//Enemies=dmg=vanilla"}})
        paste(page, overwrite, seed("Standard|other", rolls({8: 2})))
        assert.deepEqual(opts(page), overwrite ? {} : {1: "//Enemies=dmg=vanilla"})
        paste(page, overwrite, seed("Standard|other", line, rolls({8: 2})))
        assert.deepEqual(opts(page), {1: "//Enemies=hp=0.5-2"})
    }
})

test("Health and Damage follow their player when one is removed, duplicated or added, and co-op has player 1's", () => {
    let own = {1: "//Enemies=hp=1-1", 2: "//Enemies=hp=2-2", 3: "//Enemies=hp=3-3"}
    let page = open("EnemyRando,mode=Multiworld", {...THREE, enemyOpts: own})
    show(page, "2")
    click(page, "Duplicate")
    click(page, "Add Player")
    assert.deepEqual(opts(page), {...own, 4: own[2]})
    show(page, "1")
    click(page, "Remove Player")
    assert.deepEqual(opts(page), {1: own[2], 2: own[3], 3: own[2]})
    page = open("EnemyRando,mode=Shared", {...THREE, enemyOpts: own})
    show(page, "2")
    assert.deepEqual(panel(page).props.opts, {hp: "1-1"})
    assert.equal(page.getLines()[1], own[1])
})

test("a plando without Health and Damage set is saved as before they existed, so its drafts still match", () => {
    let page = open("Standard,EnemyRando", SET)
    assert.ok(!("enemyOpts" in page.snapshot()))
    scale(page, {hp: "vanilla"})
    assert.deepEqual(page.snapshot().enemyOpts, {1: "//Enemies=hp=vanilla"})
})

test("a random range takes only what the game does", () => {
    for(let [end, typed, mode] of [[0, "0.25", "0.25-2"], [1, "4", "0.5-4"], [0, "1.", "1-2"], [0, "3", "3-3"], [1, "0.3", "0.3-0.3"],
                                   [1, "5", null], [0, "0.1", null], [1, "", null], [0, "0,75", null]])
        assert.equal(with_end("0.5-2", end, typed), mode)
})

test("an empty multiplier box shows what scales the spot", () => {
    let shown = (r, mode, at = 7) => find(new EnemyRow({p: placements[at], r, m: null, hp: mode}).render(), n => n.props && n.props.placeholder).props.placeholder
    assert.equal(shown(null, "0.5-2"), "1.00")
    assert.equal(shown(5, "vanilla"), "1.00")
    assert.equal(shown(5, "0.5-2"), "rand")
    assert.match(shown(5, undefined), /^\d\.\d\d$/)
    // the game gives a purple door's enemy the health of the one it replaces
    let arena = placements.findIndex(p => p.arena)
    assert.deepEqual([shown(5, "vanilla", arena), shown(null, "vanilla", arena)], ["auto", "1.00"])
    assert.equal(unset_mult(placements[arena], 5, "dmg", "vanilla", 1)[0], "1.00")
})
