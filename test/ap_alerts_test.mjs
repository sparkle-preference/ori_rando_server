// The seed page's Archipelago alerts through its own handlers (map/src/MainPage.js).
// Run from the repo root: node --test test/ap_alerts_test.mjs
import "./jsx_loader.mjs"
import test from "node:test"
import assert from "node:assert/strict"

// the page lists every zone's pickups as it loads
globalThis.__xhr["/pickupandlocinfo"] = JSON.stringify({str_ids: [], picks_by_type: {
    ...Object.fromEntries(["Ma", "HC", "SK", "Pl", "MS", "EC", "AC", "EV", "CS", "MP", "KS"].map(t => [t, []])),
    EX: ["Glades", "Grove", "Grotto", "Blackroot", "Swamp", "Ginso", "Valley", "Misty", "Forlorn", "Sorrow", "Horu", "Mapstone"].map((zone, i) =>
        ({loc: i + 3, name: "EX15", zone: zone, area: zone, x: i, y: 0}))}})
window.document.location = {href: "http://node/"}
const {default: MainPage} = await import("../map/src/MainPage.js")

const FIRST = {status: 200, responseText: JSON.stringify({name: "Ori", received: 4, alerts: [], in_logic: [], logic: true})}

// the page with world 1's alerts just turned on, answered for the first time
function answered(Notification) {
    let kept = {"apAlerts.7": JSON.stringify({1: null})}
    window.localStorage = {getItem: (k) => kept[k] || null, setItem: (k, v) => { kept[k] = v }, removeItem: (k) => { delete kept[k] }}
    globalThis.Notification = Notification
    let page = new MainPage({})
    page.state = {...page.state, gameId: 7}
    page.apAlertsCallback(7, "1", null, FIRST)
    delete globalThis.Notification
    delete window.localStorage
    return kept["apAlerts.7"] && JSON.parse(kept["apAlerts.7"])
}

test("alerts stay on once the browser has shown the first one", () => {
    let shown = []
    assert.deepEqual(answered(class { constructor(title) { shown.push(title) } }), {1: 4})
    assert.deepEqual(shown, ["Alerts on for Ori"])
})

test("alerts turn off again in a browser that can't show them", () => {
    assert.equal(answered(class { constructor() { throw new TypeError("Illegal constructor") } }), undefined)
})
