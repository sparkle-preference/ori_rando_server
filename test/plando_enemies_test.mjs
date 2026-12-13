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
const {default: PlandoBuilder} = await import("../map/src/PlandoBuilder.js")
const {EnemyPanel, rolls_line, parse_rolls, vanilla_rolls, mults_line, parse_mults,
       __private__: {EnemyRow, placements}} = await import("../map/src/enemies.js")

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
// a seed pasted into the Import panel
const seed = (flagline, ...lines) => [flagline, ...lines, `${KEYSTONE}|SK|0|Glades`, ""].join("\n")
function paste(page, overwrite, text) {
    page.state = {...page.state, import_overwrite: overwrite}
    event(() => find(page.render(), n => n.props && n.props.id === "import-seed-area").props.onChange({target: {value: text}}))
}
const flags = (page) => page.state.seedFlags.map(f => f.value)
const saved = (page) => JSON.stringify(page.snapshot())
const enemies = (page, world) => [rolled(page.state.enemy_rolls[world]), scaled(page.state.enemy_mults[world])]

test("a multiplier that brings the flag along leaves every spawn vanilla", () => {
    let page = open("Standard")
    type(page, 7, 0, "3")
    assert.deepEqual(flags(page), ["Standard", "EnemyRando"])
    assert.deepEqual(page.getLines().slice(1, 3), [VANILLA, mults({7: [3, null]})])
    assert.equal(page.getUploadData().enemyRolls[1], VANILLA)
})

test("an edit in one world that brings the flag along leaves the others as their panels show them", () => {
    for(let edit of [page => type(page, 7, 0, "3")]) {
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

const SET = {enemyRolls: {1: rolls({3: 5})}, enemyMults: {1: mults({4: [2, null]})}}

test("Reset all clears the spawns and the multipliers", () => {
    let page = open("Standard,EnemyRando", SET)
    event(() => panel(page).resetAll())
    assert.deepEqual(enemies(page, 1), [[], null])
})

test("an overwriting import takes the seed's spawns and multipliers, or none", () => {
    for(let [lines, after] of [[[rolls({8: 2}), mults({9: [null, 3]})], [[8], [9]]], [[rolls({8: 2})], [[8], null]]]) {
        let page = open("Standard,EnemyRando", SET)
        paste(page, true, seed("Standard|other", ...lines))
        assert.deepEqual(enemies(page, 1), after)
    }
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
