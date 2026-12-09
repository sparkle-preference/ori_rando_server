// The bingo board's wording and layout helpers (map/src/bingo_text.js). Run from the repo root: node test/bingo_text_test.mjs
import test from "node:test"
import assert from "node:assert/strict"
import {goal_name, split_join, list_layout, journey_legs, text_scale, cell_size, luminance, card_face, touching, in_fog, keep_boards} from "../map/src/bingo_text.js"

test("a new heading passes through", () => {
    for(let name of ["Visit any tree", "Die to each of", "Collect pickups in Grove", "In Misty, defeat each", ""])
        assert.equal(goal_name(name), name)
    assert.equal(goal_name(undefined), "")
})

test("an old heading reads like a new one", () => {
    assert.equal(goal_name("Visit this tree"), "Visit tree")
    assert.equal(goal_name("Visit EITHER tree"), "Visit any tree")
    assert.equal(goal_name("Complete ANY Horu room"), "Complete any Horu room")
    assert.equal(goal_name("Activate BOTH spirit wells"), "Activate each spirit well")
    assert.equal(goal_name("Level up BOTH abilities"), "Level up each ability")
    assert.equal(goal_name("Open EACH Purple Door"), "Open each Purple Door")
    assert.equal(goal_name("Die to this thing"), "Die to")
    assert.equal(goal_name("Die to EITHER thing"), "Die to any of")
    assert.equal(goal_name("Die to BOTH things"), "Die to each of")
})

test("the join word is cut out once, as a whole word", () => {
    assert.deepEqual(split_join("Visit any tree", "any"), ["Visit ", "any", " tree"])
    assert.deepEqual(split_join("Die to each of", "each"), ["Die to ", "each", " of"])
    assert.deepEqual(split_join("In Misty, defeat each", "each"), ["In Misty, defeat ", "each", ""])
    assert.deepEqual(split_join("Reach many beaches", "each"), ["Reach many beaches", "", ""])
    assert.deepEqual(split_join("Journey between spirit wells", undefined), ["Journey between spirit wells", "", ""])
})

test("lists pick their layout from the names", () => {
    assert.equal(list_layout(["Ginso Tree", "Horu Fields"]), "stack")
    assert.equal(list_layout(["L1", "L2", "R3", "R4"]), "row")
    assert.equal(list_layout(["Blackroot", "Misty", "Horu"]), "cols")
    assert.equal(list_layout(["Slime", "Frog", "Fronkey", "Spitter", "Bird"]), "cols")
    assert.equal(list_layout(["Wall Jump", "Charge Flame", "Double Jump"]), "stack")
})

test("a journey splits at its arrow", () => {
    assert.deepEqual(journey_legs("Moon Grotto → Valley of the Wind"), ["Moon Grotto", "Valley of the Wind"])
    assert.equal(journey_legs("Bash"), null)
})

test("textSize takes a multiple or the old vh form", () => {
    assert.equal(text_scale(null), 1)
    assert.equal(text_scale("1.2"), 1.2)
    assert.equal(text_scale("1.5vh"), 1)
    assert.equal(text_scale("1.8vh"), 1.8 / 1.5)
    assert.equal(text_scale("12px"), 1)
    assert.equal(text_scale("0"), 1)
    assert.equal(text_scale("40"), 3)
})

test("squares follow the window between their limits", () => {
    assert.equal(cell_size(500), 120)
    assert.equal(cell_size(1000), 180)
    assert.equal(cell_size(1200), 200)
    assert.equal(cell_size(1580), 252)
    assert.equal(cell_size(2000), 260)
    assert.equal(cell_size(2000, 1160), 212)
    assert.equal(cell_size(2000, 400), 120)
})

test("luminance tells a light fill from a dark one", () => {
    assert.ok(luminance([32, 201, 151]) > .3)
    assert.ok(luminance([142, 68, 173]) < .3)
    assert.equal(luminance([0, 0, 0]), 0)
})

test("a card's face changes with its subgoals and help, not with a copy", () => {
    let card = {disp_name: "Open each Purple Door", join: "each", target: 2, help_lines: ["Doors in Ginso count."],
                subgoals: {a: {disp_name: "Door A"}, b: {disp_name: "Door B"}}}
    let face = JSON.stringify(card_face(card))
    assert.equal(JSON.stringify(card_face({...card, subgoals: {...card.subgoals}})), face)
    assert.notEqual(JSON.stringify(card_face({...card, subgoals: {a: {disp_name: "Door A"}, c: {disp_name: "Door C"}}})), face)
    assert.notEqual(JSON.stringify(card_face({...card, subgoals: {a: {disp_name: "Door A"}, b: {disp_name: "Door Z"}}})), face)
    assert.notEqual(JSON.stringify(card_face({...card, help_lines: ["Doors in Horu count."]})), face)
    assert.deepEqual(card_face({disp_name: "Die"}), ["Die", undefined, undefined, [], []])
})

test("touching is the squares that share a side", () => {
    let sides = (i) => touching(i).sort((a, b) => a - b)
    assert.deepEqual(sides(0), [1, 5])
    assert.deepEqual(sides(4), [3, 9])
    assert.deepEqual(sides(12), [7, 11, 13, 17])
    assert.deepEqual(sides(22), [17, 21, 23])
})

test("fog lifts once the square or one beside it is held", () => {
    let holds = (held) => (i) => held.includes(i)
    assert.equal(in_fog([12], 12, holds([])), true)
    assert.equal(in_fog([12], 12, holds([6, 8, 16, 18])), true)
    assert.equal(in_fog([12], 12, holds([7])), false)
    assert.equal(in_fog([12], 12, holds([12])), false)
    assert.equal(in_fog([12], 11, holds([])), false)
    assert.equal(in_fog([4], 4, holds([5])), true)
})

test("a poll keeps a world's rules and card text", () => {
    let first = {1: {cards: [{name: "A", disp_name: "Visit tree", completed_by: []}], bingo_count: 3, disc_count: 2, discovery: [7, 18]}}
    let held = keep_boards(undefined, first)
    assert.deepEqual(held, first)
    held = keep_boards(held, {1: {cards: [{name: "A", completed_by: [1]}]}})
    assert.deepEqual(held[1].discovery, [7, 18])
    assert.equal(held[1].bingo_count, 3)
    assert.deepEqual(held[1].cards[0], {name: "A", disp_name: "Visit tree", completed_by: [1]})
})

test("a first fetch replaces a world's rules", () => {
    let held = keep_boards({1: {cards: [], disc_count: 2, discovery: [7, 18]}}, {1: {cards: [], disc_count: 0}})
    assert.equal(held[1].discovery, undefined)
})
