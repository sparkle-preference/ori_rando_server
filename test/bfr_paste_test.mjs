// Seed file lines as seedgen preplacements (map/src/bfr_paste.js). Run from the repo root: node test/bfr_paste_test.mjs
import test from "node:test"
import assert from "node:assert/strict"
import {parse_bfr_paste} from "../map/src/bfr_paste.js"

const KNOWN = new Set([2, 919772, -280256])
const locFor = (coords) => KNOWN.has(coords) ? {label: `loc ${coords}`, value: coords} : null
const rows = (read) => read.rows.map(r => [r.coords, r.item, r.owner])

test("placement lines become rows and drop their zone", () => {
    let read = parse_bfr_paste("919772|SK|3|Glades\n2|MU|SK/0/EX/15|Glades\n", locFor, false)
    assert.deepEqual(rows(read), [[919772, "SK|3", null], [2, "MU|SK/0/EX/15", null]])
})

test("the flag line, comments, door lines and manifests are skipped quietly", () => {
    let read = parse_bfr_paste("OpenWorld,Keysanity|seed\n// SEED_FORMAT: 2\n-4|MW|2,0,SK,5|Glades\n19|EN|1|2\n\n", locFor, true)
    assert.deepEqual([read.rows.length, read.bad.length, read.ignored], [0, 0, 4])
})

test("box lines become boxes in order, and an unreadable one is reported", () => {
    let read = parse_bfr_paste("BX|kill|1,2,3,4\nBX|item|convex,1,1,5,1,3,4||SK|2\r\nBX|junk", locFor, false)
    assert.deepEqual(read.boxes.map(b => b.flags), ["kill", "item"])
    assert.deepEqual(read.bad.map(b => b.line), [3])
})

test("an unknown location is reported with its line number", () => {
    let read = parse_bfr_paste("12345|SK|0|Nowhere", locFor, false)
    assert.deepEqual(read.bad.map(b => [b.line, b.why]), [[1, "no such location"]])
})

test("another player's item needs a multiworld, which takes its owner", () => {
    let line = "-280256|MW|3,0,SK,5|Grove"
    assert.deepEqual(parse_bfr_paste(line, locFor, false).bad.map(b => b.why), ["another player's item"])
    assert.deepEqual(rows(parse_bfr_paste(line, locFor, true)), [[-280256, "SK|5", 3]])
})
