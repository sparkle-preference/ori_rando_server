// The plando builder's box line helpers (map/src/boxes.js). Run from the repo root: node test/box_lines_test.mjs
import test from "node:test"
import assert from "node:assert/strict"
import {parse_box_line, box_line, is_box_gone, box_hidden, box_color, box_flag_ok, box_flag_warning, box_flag_choices,
    box_flags_from_chips, box_has_flag, describe_flag, flag_completions, flag_menu, new_box, BOX_COLORS, compact_boxes,
    parse_box_paste, paste_boxes, box_search, parse_shape, box_shape_kind, box_winds, box_rings, box_cuts, box_holds, move_box,
    box_points, set_point, nearest_side, insert_point, remove_point, tidy_shape, reshape_box, add_loop} from "../map/src/boxes.js"
import {multipickup_problem, seed_multipickup_problems} from "../map/src/multipickup.js"

const model = (b) => ({flags: b.flags, box: b.box, color: b.color, give: b.give})
const parsed = (line) => model(parse_box_line(line))
const rewrite = (line) => box_line(parse_box_line(line))

// Boxes.txt's examples, verbatim
const EXAMPLES = [
    "BX|kill|213,-242.7,221,-202.7",
    "BX|ritem|170,-240,175,-230||SH|jump here",
    "BX|solid,renderDepth=-99|190,-258.5,217,-258|ff6b6b",
    "BX|damage=1,solid|158.9,-220.4,164.9,-212.4",
    "BX|once,damage=36/Drowning/Player|185,-206,195,-204|00a2e8|SK|0",
    "BX|damage=1000/LevelUp,renderDepth=399|135,-220,136,-196|ffffffff",
    "BX|unsafe|400,-15,640,1000|none",
]

test("every Boxes.txt example round-trips", () => {
    for(let line of EXAMPLES) {
        let b = parse_box_line(line)
        assert.ok(b && !is_box_gone(b), line)
        assert.deepEqual(parsed(box_line(b)), model(b), line)
        assert.equal(box_line(b), line)
    }
})

test("the model keeps every field as written", () => {
    assert.deepEqual(parsed(EXAMPLES[1]), {flags: "ritem", box: [170, -240, 175, -230], color: "", give: "SH|jump here"})
    assert.deepEqual(parsed(EXAMPLES[2]), {flags: "solid,renderDepth=-99", box: [190, -258.5, 217, -258], color: "ff6b6b", give: ""})
    assert.deepEqual(parsed(EXAMPLES[4]), {flags: "once,damage=36/Drowning/Player", box: [185, -206, 195, -204], color: "00a2e8", give: "SK|0"})
    assert.deepEqual(parsed(EXAMPLES[6]), {flags: "unsafe", box: [400, -15, 640, 1000], color: "none", give: ""})
    assert.deepEqual(parsed("BX|ritem|1,2,3,4||SH|a|b"), {flags: "ritem", box: [1, 2, 3, 4], color: "", give: "SH|a|b"})
    assert.deepEqual(parsed("BX||1,2,3,4|ff0000"), {flags: "", box: [1, 2, 3, 4], color: "ff0000", give: ""})
})

test("flags keep their order, case and spacing, however many presets a box has", () => {
    for(let line of ["BX|once,kill,solid|1,2,3,4", "BX|solid,kill|1,2,3,4", "BX|damage=1,solid,item|1,2,3,4||SK|0",
                     "BX|once, KILL ,unsafe,item|1,2,3,4", "BX|Ritem|1,2,3,4"])
        assert.equal(rewrite(line), line)
    let b = parse_box_line("BX|once,kill,solid|1,2,3,4")
    assert.deepEqual(box_flag_choices(b.flags).chips.map(c => c.value), ["once", "kill", "solid"])
    assert.ok(box_has_flag(b, "once") && box_has_flag(b, "kill") && box_has_flag(b, "solid"))
    assert.ok(box_has_flag(parse_box_line("BX|Ritem|1,2,3,4"), "ritem"))
})

test("editing the chips writes the flags in chip order", () => {
    let b = parse_box_line("BX|solid,damage=1|1,2,3,4")
    assert.equal(box_line({...b, ...box_flags_from_chips(["damage=1", "item", "solid"])}), "BX|damage=1,item,solid|1,2,3,4")
    assert.equal(box_line({...b, ...box_flags_from_chips([])}), "BX||1,2,3,4")
})

test("give is written whenever present, whatever the flags", () => {
    for(let line of ["BX|kill|1,2,3,4||SK|0", "BX|solid|1,2,3,4|ff0000|EX|15", "BX|ritem|1,2,3,4|808080|SH|hi"])
        assert.equal(rewrite(line), line)
})

test("tombstones load and save as the one tombstone line", () => {
    for(let line of ["BX|tombstone|1,2,3,4", "BX|tombstone|0,0,0,0", "BX|none|1,2,3,4", "BX|none|1,2,3,4|", "BX| NONE |1,2,3,4"]) {
        let b = parse_box_line(line)
        assert.ok(is_box_gone(b), line)
        assert.deepEqual(model(b), {flags: "tombstone", box: [0, 0, 0, 0], color: "", give: ""}, line)
        assert.equal(box_line(b), "BX|tombstone|0,0,0,0", line)
    }
})

test("tombstone, or none (its old name), anywhere deletes the box, whatever else the line says", () => {
    for(let line of ["BX|kill,tombstone|1,2,3,4", "BX|once,TombStone,solid|1,2,3,4", "BX|tombstone,kill|1,2,3,4||SK|0",
                     "BX|none|1,2,3,4|808080", "BX|none|1,2,3,4|none", "BX|none,unsafe|1,2,3,4", "BX|none|1,2,3,4||SK|0"]) {
        let b = parse_box_line(line)
        assert.ok(is_box_gone(b), line)
        assert.equal(box_line(b), "BX|tombstone|0,0,0,0", line)
    }
})

test("a box deleted in the editor saves as the tombstone line, whatever it held", () => {
    let b = {...parse_box_line("BX|kill,once|1,2,3,4|ff0000|SK|0"), flags: "tombstone"}
    assert.equal(box_line(b), "BX|tombstone|0,0,0,0")
    assert.equal(box_line(new_box("none", [1, 2, 3, 4])), "BX|tombstone|0,0,0,0")
})

test("color 0 is none", () => {
    let b = parse_box_line("BX|kill|1,2,3,4|0")
    assert.ok(box_hidden(b) && !is_box_gone(b))
    assert.equal(box_color(b), BOX_COLORS.kill)
    assert.equal(box_line(b), "BX|kill|1,2,3,4|0")
    assert.ok(box_hidden(parse_box_line("BX|kill|1,2,3,4|none")))
    assert.equal(box_color(parse_box_line("BX|solid|1,2,3,4|FF6B6B80")), "#ff6b6b")
    assert.equal(box_color(parse_box_line("BX||1,2,3,4")), "#808080")
    // no flag names a color, but something is given: again and again, or once
    assert.equal(box_color(parse_box_line("BX||1,2,3,4||SK|0")), BOX_COLORS.ritem)
    assert.equal(box_color(parse_box_line("BX|Once|1,2,3,4||SK|0")), BOX_COLORS.item)
    assert.equal(box_color(parse_box_line("BX|solid|1,2,3,4||SK|0")), BOX_COLORS.solid)
})

test("the last preset flag picks the default color, as in game", () => {
    assert.equal(box_color(parse_box_line("BX|solid,kill|1,2,3,4")), BOX_COLORS.kill)
    assert.equal(box_color(parse_box_line("BX|kill,once,Solid|1,2,3,4")), BOX_COLORS.solid)
    assert.equal(box_color(parse_box_line("BX|damage=1,unsafe|1,2,3,4")), "#808080")
})

test("writing rounds corners and keeps the flags field whole", () => {
    assert.equal(box_line(new_box("kill,once|,unsafe", [1.044, 2.056, -3.001, 4])), "BX|kill,once,unsafe|1.04,2.06,-3,4")
})

test("malformed lines are skipped", () => {
    for(let line of ["BX|kill|1,2,3", "XX|kill|1,2,3,4", "BX|kill|a,b,c,d", "BX|kill"])
        assert.equal(parse_box_line(line), null, line)
})

const SHAPED = [
    "BX|solid|convex,0,0,4,0,2,3",
    "BX|kill|Convex,1.5,-2,4,0,2,3,2,1|ff6b6b",
    "BX|solid,renderDepth=-99|loop,0,0,4,0,4,4,0,4,LOOP,2,2,6,2,6,6||SH|hi",
]

test("a shaped box keeps its shape as written and reads its corners from the points", () => {
    for(let line of SHAPED) {
        let b = parse_box_line(line)
        assert.ok(b && !is_box_gone(b), line)
        assert.equal(b.shape, line.split("|")[2])
        assert.equal(box_line(b), line)
    }
    assert.deepEqual(SHAPED.map(l => parse_box_line(l).box), [[0, 0, 4, 3], [1.5, -2, 4, 3], [0, 0, 6, 6]])
    assert.deepEqual(SHAPED.map(l => box_shape_kind(parse_box_line(l))), ["convex", "convex", "loop"])
    assert.equal(parse_box_line("BX|kill|1,2,3,4").shape, "")
    assert.equal(box_shape_kind(parse_box_line("BX|kill|1,2,3,4")), "")
})

test("a shape reads as the game reads it", () => {
    let loops = (text) => (parse_shape(text) || {loops: null}).loops
    assert.deepEqual(loops("convex,0,0,4,0,2,3"), [[[0, 0], [4, 0], [2, 3]]])
    assert.deepEqual(loops("LOOP,0,0,4,0,2,3,Loop,1,1,2,1,2,2"), [[[0, 0], [4, 0], [2, 3]], [[1, 1], [2, 1], [2, 2]]])
    // a last x without its y is dropped
    assert.deepEqual(loops("loop, 0 ,0,4,0,+2,.5,9"), [[[0, 0], [4, 0], [2, 0.5]]])
    assert.deepEqual(loops("previewLoop,1,2"), [[[1, 2]]])
    assert.deepEqual(loops("previewLoop"), [[]])
    assert.deepEqual(loops("orientedLoop,0,0,4,0,2,3,loop,1,1,2,1,2,2"), [[[0, 0], [4, 0], [2, 3]], [[1, 1], [2, 1], [2, 2]]])
    assert.equal(box_shape_kind(parse_box_line("BX|solid|ORIENTEDLOOP,0,0,4,0,2,3")), "loop")
    for(let text of ["", "1,2,3,4", "convex", "convex,0,0,4,0", "orientedLoop,0,0,4,0", "oriented,0,0,4,0,2,3", "loop,0,0,4,0,2,3,loop", "loop,loop,0,0,4,0,2,3", "loop,0,0,4,0,2,3,loop,1,1,2,2",
                     "convex,0,0,4,0,2,3,loop,1,1,2,1,2,2", "loop,0,0,4,0,2,x", "loop,0,0,4,0,2,1e3", " convex,0,0,4,0,2,3", "hull,0,0,4,0,2,3"])
        assert.equal(parse_shape(text), null, text)
})

test("a line whose shape the game can't read is skipped; a deleted shaped box is the one tombstone line", () => {
    for(let line of ["BX|kill|convex,0,0,4,0", "BX|kill|loop,0,0,4,0,2,3,loop", "BX|kill|convex,a,b,c,d,e,f"])
        assert.equal(parse_box_line(line), null, line)
    let gone = parse_box_line("BX|solid,tombstone|convex,0,0,4,0,2,3|ff0000")
    assert.equal(gone.shape, "")
    assert.equal(box_line(gone), "BX|tombstone|0,0,0,0")
})

test("a convex box draws its hull, a loop box each loop, a rectangle its corners", () => {
    assert.deepEqual(box_rings(parse_box_line("BX|kill|convex,0,0,4,0,2,1,4,4,0,4,2,2,2,0")), [[[0, 0], [4, 0], [4, 4], [0, 4]]])
    assert.deepEqual(box_rings(parse_box_line(SHAPED[2])), [[[0, 0], [4, 0], [4, 4], [0, 4]], [[2, 2], [6, 2], [6, 6]]])
    assert.deepEqual(box_rings(parse_box_line("BX|kill|1,2,3,4")), [[[1, 2], [3, 2], [3, 4], [1, 4]]])
})

test("a box holds what is inside an outline, each loop even-odd, not all of its corners' rectangle", () => {
    let b = parse_box_line(SHAPED[2])
    assert.deepEqual([[1, 1], [3, 2.5], [5, 4], [5, 3], [1, 5]].map(([x, y]) => box_holds(b, x, y)), [true, true, true, true, false])
    // the middle of a star is wound twice
    let star = parse_box_line("BX|solid|loop,0,3,4,-3,-4,1,4,1,-4,-3")
    assert.deepEqual([[0, 0], [0, 2], [3, 0.75]].map(([x, y]) => box_holds(star, x, y)), [false, true, true])
})

test("an orientedLoop fills by winding: a loop wound against the one around it is a hole", () => {
    let holds = (shape) => [[1, 1], [5, 5], [11, 5]].map(([x, y]) => box_holds(parse_box_line("BX|solid|" + shape), x, y))
    let outer = "0,0,10,0,10,10,0,10", against = "3,3,3,7,7,7,7,3", along = "3,3,7,3,7,7,3,7"
    assert.deepEqual(holds("orientedLoop," + outer + ",loop," + against), [true, false, false])
    assert.deepEqual(holds("orientedLoop," + outer + ",loop," + along), [true, true, false])
    assert.deepEqual(holds("loop," + outer + ",loop," + against), [true, true, false])
    // the middle of a star turns twice the same way, so it fills
    assert.equal(box_holds(parse_box_line("BX|solid|orientedLoop,0,3,4,-3,-4,1,4,1,-4,-3"), 0, 0), true)
    assert.deepEqual(["orientedLoop," + outer, "loop," + outer, "convex," + outer].map(s => box_winds(parse_box_line("BX|solid|" + s))),
                     [true, false, false])
    // a new loop turns with the box, clockwise here
    assert.equal(add_loop(parse_box_line("BX|solid|orientedLoop,0,0,0,4,4,4,4,0")).shape, "orientedLoop,0,0,0,4,4,4,4,0,loop,6,2,7,0,5,0")
})

test("a loop after subtract takes ground from the loops before it", () => {
    let outer = "0,0,10,0,10,10,0,10", inner = "3,3,7,3,7,7,3,7", past = "8,4,14,4,14,6,8,6"
    let box = (shape) => parse_box_line("BX|solid|" + shape)
    let holds = (shape) => [[1, 1], [5, 5], [9, 5], [12, 5]].map(([x, y]) => box_holds(box(shape), x, y))
    assert.deepEqual(holds(`loop,${outer},subtract,${inner}`), [true, false, true, false])
    assert.deepEqual(holds(`loop,${outer},subtract,${past}`), [true, true, false, false])
    assert.deepEqual(holds(`loop,${outer},SUBTRACT,${past},loop,${past}`), [true, true, true, true])
    // an orientedLoop reads the word as loop
    assert.deepEqual(holds(`orientedLoop,${outer},subtract,${inner}`), [true, true, true, false])
    assert.deepEqual(box_cuts(box(`loop,${outer},subtract,${inner},loop,${past}`)), [false, true, false])
    assert.deepEqual(box_cuts(box(`orientedLoop,${outer},subtract,${inner}`)), [false, false])
    for(let text of ["subtract,0,0,4,0,2,3", "loop,subtract,0,0,4,0,2,3", "loop,0,0,4,0,2,3,subtract", "convex,0,0,4,0,2,3,subtract,1,1,2,1,2,2"])
        assert.equal(parse_shape(text), null, text)
})

test("an edited box keeps its cuts, and never keeps only cuts", () => {
    let b = parse_box_line("BX|solid|loop,0,0,8,0,4,8,subtract,3,1,5,1,4,2,loop,9,0,12,0,9,3")
    assert.equal(move_box(b, 1, 0).shape, "loop,1,0,9,0,5,8,subtract,4,1,6,1,5,2,loop,10,0,13,0,10,3")
    assert.equal(set_point(b, 1, 2, 4, 3).shape, "loop,0,0,8,0,4,8,subtract,3,1,5,1,4,3,loop,9,0,12,0,9,3")
    assert.equal(add_loop(b).shape, b.shape + ",loop,13,0,15,0,14,2")
    assert.equal(remove_point(b, 1, 0).shape, "loop,0,0,8,0,4,8,loop,9,0,12,0,9,3")
    // the cut goes with the only loop before it
    assert.equal(remove_point(b, 0, 0).shape, "loop,9,0,12,0,9,3")
    assert.equal(remove_point(parse_box_line("BX|solid|loop,0,0,8,0,4,8,subtract,3,1,5,1,4,2"), 0, 0), null)
    assert.equal(reshape_box(parse_box_line("BX|solid|loop,0,0,8,0,4,8,subtract,3,-1,5,-1,4,2"), "convex").shape, "convex,0,0,8,0,4,8")
})

test("moving a shaped box moves every point by whole hundredths and its corners with them", () => {
    let b = parse_box_line(SHAPED[2])
    let moved = {...b, ...move_box(b, 1.004, -2.5)}
    assert.equal(box_line(moved), "BX|solid,renderDepth=-99|loop,1,-2.5,5,-2.5,5,1.5,1,1.5,loop,3,-0.5,7,-0.5,7,3.5||SH|hi")
    assert.deepEqual(moved.box, [1, -2.5, 7, 3.5])
    assert.equal(box_line({...moved, ...move_box(moved, -1, 2.5)}), SHAPED[2].replace("LOOP", "loop"))
    assert.equal(move_box(parse_box_line("BX|solid|previewLoop,1,2"), 1, 1).shape, "previewLoop,2,3")
    assert.deepEqual(move_box(parse_box_line("BX|kill|1,2,3,4"), 0.5, -1), {box: [1.5, 1, 3.5, 3]})
})

test("a point moves, joins and leaves a shape, and the corners follow", () => {
    let b = parse_box_line(SHAPED[2]), edit = (b, patch) => ({...b, ...patch})
    assert.deepEqual(box_points(b).map(p => [p.loop, p.k, p.x, p.y]).slice(3, 6), [[0, 3, 0, 4], [1, 0, 2, 2], [1, 1, 6, 2]])
    assert.deepEqual(box_points(parse_box_line("BX|kill|1,2,3,4")), [])
    let moved = edit(b, set_point(b, 1, 2, 8.004, 7))
    assert.equal(moved.shape, "loop,0,0,4,0,4,4,0,4,loop,2,2,6,2,8,7")
    assert.deepEqual(moved.box, [0, 0, 8, 7])
    assert.equal(insert_point(b, 0, 1, 2, -1).shape, "loop,0,0,2,-1,4,0,4,4,0,4,loop,2,2,6,2,6,6")
    assert.equal(remove_point(b, 0, 3).shape, "loop,0,0,4,0,4,4,loop,2,2,6,2,6,6")
    // a loop at three points goes whole, and the last loop stays
    let one = edit(b, remove_point(b, 1, 0))
    assert.equal(one.shape, "loop,0,0,4,0,4,4,0,4")
    assert.deepEqual(one.box, [0, 0, 4, 4])
    assert.equal(remove_point(parse_box_line(SHAPED[0]), 0, 1), null)
})

test("a right click finds the side it is on and where its point goes", () => {
    let side = (line, x, y) => { let s = nearest_side(parse_box_line(line), x, y); return s && [s.loop, s.k, s.x, s.y, s.d] }
    assert.deepEqual(side(SHAPED[2], 4.5, 1), [0, 2, 4, 1, 0.5])
    assert.deepEqual(side(SHAPED[2], 5, 1.75), [1, 1, 5, 2, 0.25])
    // the closing side runs from the last point back to the first, so its point goes last
    assert.deepEqual(side(SHAPED[2], -1, 2).slice(0, 2), [0, 4])
    // a convex box's sides are its hull's, and a new point goes after every listed one
    assert.deepEqual(side("BX|kill|convex,0,0,4,0,2,1,4,4,0,4", 4.25, 2), [0, 5, 4, 2, 0.25])
    assert.equal(side("BX|kill|1,2,3,4", 1, 2), null)
})

test("a convex box drops the points inside its hull and keeps the ones on its outline", () => {
    let tidy = (shape) => tidy_shape(parse_box_line("BX|kill|" + shape)).shape
    assert.equal(tidy("convex,0,0,4,0,2,1,4,4,0,4"), "convex,0,0,4,0,4,4,0,4")
    assert.equal(tidy("convex,0,0,4,0,4,4,0,4,2,0,3.99,2"), undefined)
    assert.equal(tidy("convex,0,0,4,0,4,4,0,4,2,0.02"), "convex,0,0,4,0,4,4,0,4")
    assert.equal(tidy("convex,0,0,1,1,2,2"), undefined)
    assert.deepEqual(tidy_shape(parse_box_line(SHAPED[2])), {})
})

test("a box changes kind over the same ground", () => {
    let as = (line, kind) => { let b = parse_box_line(line); return box_line({...b, ...reshape_box(b, kind)}) }
    assert.equal(as("BX|kill|3,4,1,2", "convex"), "BX|kill|convex,1,2,3,2,3,4,1,4")
    assert.equal(as("BX|kill|3,4,1,2", "loop"), "BX|kill|loop,1,2,3,2,3,4,1,4")
    assert.equal(as("BX|kill|convex,0,0,4,0,2,1,4,4,0,4", "loop"), "BX|kill|loop,0,0,4,0,4,4,0,4")
    assert.equal(as(SHAPED[2], "convex"), "BX|solid,renderDepth=-99|convex,0,0,4,0,6,2,6,6,0,4||SH|hi")
    assert.equal(as(SHAPED[2], ""), "BX|solid,renderDepth=-99|0,0,6,6||SH|hi")
    assert.equal(as(SHAPED[2], "loop"), SHAPED[2])
    assert.equal(as("BX|kill|1,2,1,5", "convex"), "BX|kill|1,2,1,5")
    let more = add_loop(parse_box_line(SHAPED[2]))
    assert.equal(more.shape, "loop,0,0,4,0,4,4,0,4,loop,2,2,6,2,6,6,loop,7,0,9,0,8,2")
    assert.deepEqual(more.box, [0, 0, 9, 6])
    assert.deepEqual(add_loop(parse_box_line(SHAPED[0])), {})
})

test("a flag its box's shape can't honor warns", () => {
    let warns = (flags, give, kind) => box_flag_choices(flags, give, kind).chips.filter(c => c.warn).map(c => c.label)
    assert.deepEqual(warns("unsafe,goal,kill,unlit", "", "convex"), ["unsafe", "goal"])
    assert.deepEqual(warns("unsafe,goal,kill,unlit", "", ""), [])
    assert.deepEqual(warns("kill,damage=1,once,item,ritem,unlit,renderDepth=5", "", "loop"), ["kill", "damage=1", "once"])
    assert.deepEqual(warns("item,ritem", "SK|0", "loop"), ["item", "ritem"])
    assert.deepEqual(warns("Solid,kill,once,item", "SK|0", "loop"), ["kill"])
    assert.match(box_flag_choices("once", "", "loop").chips[0].tip, /must be solid/)
    assert.equal(describe_flag("unlit").warn, undefined)
})

test("a flag chip with a comma or pipe is refused", () => {
    for(let flag of ["once", "damage=36/Drowning/Player", "parallaxDepth=40", "foo"])
        assert.ok(box_flag_ok(flag), flag)
    for(let flag of ["once,unsafe", "SK|0", "", "  "])
        assert.ok(!box_flag_ok(flag), flag)
})

test("unknown names and value flags without a value warn, the rest in any case do not", () => {
    for(let flag of ["once", "Damage=1", "renderDepth=3", "ON=Tick", "parallaxdepth=4", "kill", "tombstone"])
        assert.equal(box_flag_warning(flag), "", flag)
    for(let flag of ["foo", "bar=2", "damage", "damage=", "renderDepth", "parallaxDepth= ", "on"])
        assert.ok(box_flag_warning(flag), flag)
})

test("chips are the flags as written; the menu offers presets first, then suggestions and the box's own flags", () => {
    let {chips, options} = box_flag_choices("solid,foo,once,kill")
    assert.deepEqual(chips.map(c => c.value), ["solid", "foo", "once", "kill"])
    assert.ok(!chips[0].warn && chips[1].warn && !chips[2].warn && !chips[3].warn)
    assert.equal(chips[0].color, BOX_COLORS.solid)
    assert.equal(chips[2].color, undefined)
    let offered = options.map(o => o.value)
    assert.deepEqual(offered.slice(0, 4), ["kill", "item", "solid", "ritem"])
    assert.ok(offered.includes("unsafe") && offered.includes("foo") && !offered.includes("none") && !offered.includes("goal"))
    assert.equal(offered.filter(v => v === "once").length, 1)
    assert.ok(options.every(o => o.value === "foo" || o.desc))
    assert.deepEqual(box_flag_choices("").chips, [])
})

test("a flag describes itself from its values, and warns where the game would log a parse error", () => {
    assert.equal(describe_flag("damage=36/Drowning/Player").text, "Does 36 Drowning damage to Ori and grenades inside the box")
    assert.equal(describe_flag("DAMAGE=5/lava/all/normal").text, "Does 5 Lava damage to anything inside the box, by normal hitboxes")
    assert.equal(describe_flag("damage=1").text, "Does 1 Spikes damage to anything inside the box")
    assert.ok(describe_flag("On=tick").text && !describe_flag("On=tick").warn)
    for(let flag of ["damage=x", "damage=1/Foo", "damage=1/Spikes/Enemies", "damage=1/Spikes/All/Big", "damage=1/Spikes/All/Normal/x",
                     "on=Update", "renderDepth=400", "renderDepth=deep", "parallaxDepth=-20", "foo", "damage"])
        assert.ok(describe_flag(flag).warn, flag)
    for(let flag of ["kill", "once", "unsafe", "renderDepth=-99", "parallaxDepth=4979"])
        assert.ok(describe_flag(flag).text && !describe_flag(flag).warn, flag)
})

test("on=Tick takes a delay and a repeat, in ticks or never, as the game parses them", () => {
    let says = (flag) => describe_flag(flag).text
    assert.equal(says("on=Tick/30/60"), "Grants after 30 ticks (0.5 s) inside, then every 60 ticks (1 s)")
    assert.equal(says("on=tick/60/never"), "Grants after 60 ticks (1 s) inside, then not again until Ori leaves and comes back")
    assert.equal(says("on=Tick/30"), "Grants after 30 ticks (0.5 s) inside, then every tick")
    assert.equal(says("on=Tick/1/1"), says("on=Tick"))
    assert.equal(says("on=Tick/never"), "Never grants")
    for(let flag of ["on=Tick/x", "on=Tick/1/x", "on=Tick/1/2/3", "on=Tick/", "on=Tick/1.5", "on=Tick/99999999999",
                     "on=Enter/30", "on=Frame/1/1"])
        assert.ok(describe_flag(flag).warn, flag)
    for(let flag of ["on=Tick/ 30 /60", "on=Tick/+5", "on=TICK/30/NEVER", "on=Enter", "on=Frame"])
        assert.ok(!describe_flag(flag).warn, flag)
})

test("on=Tick offers its delay, then its repeat; Enter and Frame take neither", () => {
    let values = (text) => flag_completions(text).map(c => c.value)
    assert.deepEqual(values("on=Tick"), ["on=Tick/"])
    assert.equal(flag_completions("on=Tick")[0].next.hint, "delay in ticks")
    assert.deepEqual(values("on=Enter"), [])
    assert.deepEqual(values("on=Tick/30"), ["on=Tick/30/"])
    assert.equal(flag_completions("on=Tick/30")[0].next.hint, "repeat in ticks, or never")
    assert.deepEqual(values("on=Tick/30/n"), ["on=Tick/30/never"])
    for(let text of ["on=Tick/30/60", "on=Tick/30/never", "on=Tick/x"])
        assert.deepEqual(values(text), [], text)
    assert.deepEqual(flag_completions("on=Tick/").map(c => [c.value, c.fill, c.next.hint]), [["on=Tick/", true, "delay in ticks"]])
})

test("numbers are plain decimals, as the game reads them", () => {
    for(let flag of ["renderDepth=1e2", "renderDepth=0x10", "renderDepth=.", "renderDepth=-", "renderDepth=1.2.3", "damage=1e2",
                     "damage=0x10/Lava", "damage=Infinity"])
        assert.ok(describe_flag(flag).warn, flag)
    for(let flag of ["renderDepth=-5", "renderDepth=+5", "renderDepth=.5", "renderDepth=5.", "renderDepth=-0.25", "damage=1.5",
                     "damage= 2 /Lava"])
        assert.ok(!describe_flag(flag).warn, flag)
    assert.deepEqual(flag_completions("damage=1e2").map(c => c.value), [])
})

test("a value flag being typed offers its names, then its next part", () => {
    let values = (text) => flag_completions(text).map(c => c.value)
    assert.deepEqual(values("on="), ["on=Enter", "on=Tick", "on=Frame"])
    assert.deepEqual(values("ON=t"), ["ON=Tick", "ON=Enter"])
    // only Tick has more to come
    assert.deepEqual(flag_completions("on=T").map(c => c.fill), [true, false])
    assert.deepEqual(values("damage=1"), ["damage=1/"])
    assert.equal(flag_completions("damage=1")[0].next.hint, "damage type")
    assert.equal(values("damage=1/").length, 26)
    assert.deepEqual(values("damage=1/").slice(0, 3), ["damage=1/Acid", "damage=1/Bash", "damage=1/Bat"])
    assert.deepEqual(values("damage=1/s").slice(0, 6), ["damage=1/SlugSpike", "damage=1/Spikes", "damage=1/SpiritFlame",
                                                        "damage=1/SpiritFlameSplatter", "damage=1/Stomp", "damage=1/StompBlast"])
    assert.equal(values("damage=1/s").length, 12)
    assert.deepEqual(values("damage=1/pik"), ["damage=1/SlugSpike", "damage=1/Spikes"])
    assert.ok(flag_completions("damage=1/pik")[0].fill)
    assert.deepEqual(values("damage=1/lava"), ["damage=1/lava/"])
    assert.deepEqual(values("damage=1/Grenade"), ["damage=1/GrenadeSplatter", "damage=1/Grenade/"])
    assert.deepEqual(values("damage=1/spiritflame"), ["damage=1/SpiritFlameSplatter", "damage=1/spiritflame/"])
    assert.deepEqual(values("damage=1/Stomp"), ["damage=1/StompBlast", "damage=1/Stomp/"])
    assert.ok(flag_completions("damage=1/Stomp")[0].fill)
    assert.deepEqual(values("damage=1/Lava/p"), ["damage=1/Lava/Player"])
    assert.deepEqual(values("damage=1/Lava/All/"), ["damage=1/Lava/All/Normal", "damage=1/Lava/All/Extended"])
    assert.deepEqual(flag_completions("damage=1/Lava/All/n").map(c => c.fill), [false, false])
    for(let text of ["damage=x", "damage=1/Lava/All/Normal", "damage=1/Lava/All/Normal/", "once", "renderDepth=5", "foo="])
        assert.deepEqual(values(text), [], text)
})

test("an empty part without names offers its hint, which the menu line shows", () => {
    for(let [text, hint] of [["renderDepth=", "-99 to 399"], ["PARALLAXDEPTH=", "-19 to 4979"], ["damage=", "amount"]]) {
        let c = flag_completions(text)
        assert.deepEqual(c.map(x => [x.value, x.fill, x.next.hint]), [[text, true, hint]], text)
    }
    assert.deepEqual(flag_completions("parallaxDepth=40"), [])
    let {options} = box_flag_choices("")
    let menu = flag_menu(options, flag_completions("renderDepth=").map(c => ({value: c.value, completion: true})), false)
    assert.equal(menu[0].value, "renderDepth=")
})

test("the menu offers both depth flags", () => {
    let offered = box_flag_choices("").options
    assert.ok(offered.some(o => o.value === "parallaxDepth=10" && o.desc && !o.warn))
    assert.ok(offered.some(o => o.value === "renderDepth=-99" && !o.warn))
})

test("a completion the menu already has stands in its place, once", () => {
    let {options} = box_flag_choices("")
    let menu = (text) => flag_menu(options, flag_completions(text).map(c => ({value: c.value, completion: true})), !describe_flag(text).warn)
    let values = (text) => menu(text).map(o => o.value)
    assert.deepEqual(values("on=T").slice(0, 2), ["on=Tick", "on=Enter"])
    assert.deepEqual(values("ON=t").slice(0, 2), ["on=Tick", "ON=Enter"])
    assert.equal(values("on=T").filter(v => v === "on=Tick").length, 1)
    assert.equal(values("on=T").length, options.length + 1)
    let tick = menu("on=T")[0]
    assert.equal(tick.desc, options.find(o => o.value === "on=Tick").desc)
    assert.ok(tick.completion)
    // whole as typed, the usual lines stay first
    assert.deepEqual(values("damage=1"), [...options.map(o => o.value), "damage=1/"])
    assert.equal(menu("once"), options)
    assert.equal(menu("foo"), options)
})

test("a kill anywhere on a box that gives something warns; an empty give does not", () => {
    assert.ok(box_flag_choices("kill", "SK|0").chips[0].warn)
    assert.ok(box_flag_choices("once,solid,Kill", "SK|0").chips[2].warn)
    assert.ok(!box_flag_choices("kill", "").chips[0].warn && !box_flag_choices("kill", "NO|1").chips[0].warn)
    assert.ok(!box_flag_choices("solid,once", "SK|0").chips.some(c => c.warn))
})

test("chips back to the model: joined in order, as typed", () => {
    assert.deepEqual(box_flags_from_chips(["once", "Kill", "solid"]), {flags: "once,Kill,solid"})
    assert.deepEqual(box_flags_from_chips([]), {flags: ""})
    let b = {...new_box("", [1, 2, 3, 4]), ...box_flags_from_chips(["solid", "kill"])}
    assert.equal(box_line(b), "BX|solid,kill|1,2,3,4")
    assert.ok(box_has_flag(b, "kill") && box_has_flag(b, "solid") && !box_has_flag(b, "item"))
})

const world = (...lines) => lines.map(parse_box_line)
const lines_of = (out) => Object.fromEntries(Object.entries(out.worlds).map(([w, bs]) => [w, bs.map(box_line)]))
const here = (value, extra) => ({value: value, world: "1", where: value, ...extra})

// 0 kill, 1 hole, 2 solid, 3 hole, 4 item naming box 2, 5 and 6 holes at the end
const HOLEY = () => ({1: world("BX|kill|0,0,1,1", "BX|tombstone|1,0,2,1", "BX|solid|2,0,3,1", "BX|tombstone|3,0,4,1",
                           "BX|item|4,0,5,1||BM|2=1", "BX|tombstone|5,0,6,1", "BX|tombstone|6,0,7,1")})

test("compacting drops holes in the middle and at the end and renumbers before, between and after them", () => {
    let out = compact_boxes(HOLEY(), [here("BM|0"), here("BM|2=0"), here("BM|4"), here("SK|0")])
    assert.deepEqual(out.problems, [])
    assert.deepEqual(lines_of(out), {1: ["BX|kill|0,0,1,1", "BX|solid|2,0,3,1", "BX|item|4,0,5,1||BM|1=1"]})
    assert.deepEqual(out.renumber, {1: {0: 0, 2: 1, 4: 2}})
    assert.deepEqual(out.pickups, ["BM|0", "BM|1=0", "BM|2", "SK|0"])
})

test("multipickup pieces are renumbered and repacked with their escapes", () => {
    let out = compact_boxes(HOLEY(), [here("MU|SK/0/BM/4=1/EX/15"), here("RP|BM/2/SH/a//b"), here("RG|EX/1/BM/0")])
    assert.deepEqual(out.problems, [])
    assert.deepEqual(out.pickups, ["MU|SK/0/BM/2=1/EX/15", "RP|BM/1/SH/a//b", "RG|EX/1/BM/0"])
})

test("a multipickup is broken where a piece's code isn't a code, or when the last piece has no value", () => {
    assert.equal(multipickup_problem("SK/0/BM/4=1/SH/a//b"), null)
    assert.equal(multipickup_problem(""), null)
    assert.equal(multipickup_problem("BM/622=0//RI/101=5/BM/14=0"), 13)
    assert.equal(multipickup_problem("RI/109=0BM/621=0/BM/622=0"), 11)
    assert.equal(multipickup_problem("SK/0/SK"), 5)
})

test("an imported seed's broken multipickups are found by line, in boxes, placements and MW lines", () => {
    let seed = ["MU|header", "//EnemyRolls=MU|a", "-280256|MU|SK/0/EX/15|Glades", "BX|ritem|0,0,1,1|none|MU|SH/hi/BM/0=0//SK/3",
                "919772|RP|SK//0|Glades", "-280256|MW|2,1,MU,SK/0/EV|Glades", "BX|item|0,0,1,1|none|SK|0"].join("\r\n")
    assert.deepEqual(seed_multipickup_problems(seed).map(b => [b.line, b.near]),
                     [[4, "H/hi/BM/0=0//SK/3"], [5, "SK//0"], [6, "SK/0/EV"]])
})

test("only the box number moves: {slot} and comparisons after = are slots", () => {
    let out = compact_boxes(HOLEY(), [here("BM|4={8000}"), here("BM|2=({8000} >= 3)"), here("MU|BM/4={8000}/RI/8000+=1")])
    assert.deepEqual(out.pickups, ["BM|2={8000}", "BM|1=({8000} >= 3)", "MU|BM/2={8000}/RI/8000+=1"])
})

test("a reference to a deleted box or past the end is a problem, and that tombstone stays", () => {
    let out = compact_boxes(HOLEY(), [here("BM|1", {where: "A"}), here("BM|9", {where: "B"}), here("BM|4")])
    assert.equal(out.problems.length, 2)
    assert.ok(out.problems[0].startsWith("A: ") && out.problems[1].startsWith("B: "))
    assert.deepEqual(lines_of(out)[1], ["BX|kill|0,0,1,1", "BX|tombstone|0,0,0,0", "BX|solid|2,0,3,1", "BX|item|4,0,5,1||BM|2=1"])
    assert.deepEqual(out.pickups, ["BM|1", "BM|9", "BM|3"])
})

test("a pickup runs in its owner's world, and an MU piece in the world its @ names", () => {
    let worlds = {1: world("BX|tombstone|0,0,1,1", "BX|kill|1,0,2,1"), 2: world("BX|kill|0,0,1,1", "BX|tombstone|1,0,2,1", "BX|kill|2,0,3,1")}
    let out = compact_boxes(worlds, [here("BM|1"), here("BM|2", {owner: "2"}), here("BM|1", {owner: "1"}),
                                     here("MU|BM/2@2/BM/1"), {value: "BM|2", world: "2", where: "P2"}])
    assert.deepEqual(out.problems, [])
    assert.deepEqual(out.pickups, ["BM|0", "BM|1", "BM|0", "MU|BM/1@2/BM/0", "BM|1"])
})

test("owners it can't settle are problems", () => {
    let worlds = {1: world("BX|tombstone|0,0,1,1", "BX|kill|1,0,2,1"), 2: world("BX|kill|0,0,1,1")}
    for(let pickup of [here("MU|BM/0@2/SK/0", {owner: "2"}), here("BM|0", {owner: "2", spawn: true}), here("BM|1@2"),
                       here("RP|BM/1@2/SK/0"), here("BM|x=1")])
        assert.equal(compact_boxes(worlds, [pickup]).problems.length, 1, pickup.value)
    assert.deepEqual(compact_boxes(worlds, [here("BM|1", {spawn: true})]).problems, [])
})

test("box state read or written by slot is a problem", () => {
    for(let value of ["RI|1700=0", "SH|{1850}", "BM|0={1999}", "MU|EX/1/RI/1999+=1"])
        assert.equal(compact_boxes(HOLEY(), [here(value)]).problems.length, 1, value)
    assert.deepEqual(compact_boxes(HOLEY(), [here("RI|8000=1"), here("SH|{2000}"), here("SH|{1699}")]).problems, [])
})

test("BR names its box like BM, and {Bn} reads anywhere follow their boxes", () => {
    let out = compact_boxes(HOLEY(), [here("BR|4=1,2"), here("BR|2+=0.5,{B4.y}"), here("RI|8000={B4}+{b2.X}"),
                                      here("SH|box at {B4.x}"), here("MU|BR/4-=1,1/SH/{B2}"), here("BR|0")])
    assert.deepEqual(out.problems, [])
    assert.deepEqual(out.pickups, ["BR|2=1,2", "BR|1+=0.5,{B2.y}", "RI|8000={B2}+{b1.X}", "SH|box at {B2.x}",
                                   "MU|BR/2-=1,1/SH/{B1}", "BR|0"])
    let more = compact_boxes(HOLEY(), [here("BR|4={B4.xi},{b4.YI},{B2.r}+{Bash}"), here("SH|{B4.R} {B4.z}")])
    assert.deepEqual(more.pickups, ["BR|2={B2.xi},{b2.YI},{B1.r}+{Bash}", "SH|{B2.R} {B4.z}"])
})

test("a box's own give is renumbered for its reads too", () => {
    let worlds = {1: world("BX|tombstone|0,0,1,1", "BX|kill|1,0,2,1", "BX|item|2,0,3,1||BR|1=0,{B1.y}+1")}
    assert.deepEqual(lines_of(compact_boxes(worlds, [])), {1: ["BX|kill|1,0,2,1", "BX|item|2,0,3,1||BR|0=0,{B0.y}+1"]})
})

test("a read of a deleted box or past the end is a problem, and that tombstone stays", () => {
    let out = compact_boxes(HOLEY(), [here("RI|8000={B1}", {where: "A"}), here("SH|{B9.x}", {where: "B"})])
    assert.equal(out.problems.length, 2)
    assert.ok(out.problems[0].startsWith("A: ") && out.problems[1].startsWith("B: "))
    assert.equal(lines_of(out)[1][1], "BX|tombstone|0,0,0,0")
})

test("a range closes up around the boxes it still has", () => {
    let out = compact_boxes(HOLEY(), [here("BM|0..4=0"), here("BM|1..3"), here("BR|2..6+=1,{B4.y}"), here("BR|0 .. 1-=1,1"),
                                      here("MU|BM/3..4=0/SK/0"), here("BM|0..0")])
    assert.deepEqual(out.problems, [])
    assert.deepEqual(out.pickups, ["BM|0..2=0", "BM|1", "BR|1..2+=1,{B2.y}", "BR|0-=1,1", "MU|BM/2=0/SK/0", "BM|0..0"])
})

test("a range that runs past the end, backwards or over deleted boxes only is a problem", () => {
    for(let value of ["BM|2..7=0", "BM|0..99999999999", "BM|4..2", "BM|5..6=1", "BR|1..1+=1,1", "BM|0..1+=1", "BM|0-2=1", "BM|0..{8000}"])
        assert.equal(compact_boxes(HOLEY(), [here(value)]).problems.length, 1, value)
    assert.equal(lines_of(compact_boxes(HOLEY(), [here("BM|5..6=1")]))[1].length, 5)
})

test("a box number worked out in game is a problem wherever it is read", () => {
    for(let value of ["BM|{8000}=1", "BM|{8000}", "BR|{8000}+12+=0,-0.5", "BM|0={B{8000}}", "SH|at {b{8000}+1.x}", "RI|8001=({B{8000}.y}<-50)",
                      "MU|SK/0/BM/{8000}=1", "RI|8001={B2+{8000}*2.r}"])
        assert.equal(compact_boxes(HOLEY(), [here(value)]).problems.length, 1, value)
    for(let free of ["BM|2={8000}", "SH|{Bob has {8000}}", "RI|8000={B2}+{8001}", "SH|a {8000} {B2.x}"])
        assert.deepEqual(compact_boxes(HOLEY(), [here(free)]).problems, [], free)
})

test("a BR without a box number, or an offset without =, is a problem", () => {
    for(let value of ["BR|x=1,2", "BR|4+", "BM|4+=1"])
        assert.equal(compact_boxes(HOLEY(), [here(value)]).problems.length, 1, value)
    assert.deepEqual(compact_boxes(HOLEY(), [here("SH|{1750}")]).problems.length, 1)
    for(let free of ["SH|{11000}", "SH|{2750}", "RI|2800=5"])
        assert.deepEqual(compact_boxes(HOLEY(), [here(free)]).problems.length, 0, free)
})

test("compacting twice changes nothing the second time", () => {
    let first = compact_boxes(HOLEY(), [here("BM|4"), here("MU|BM/2/SK/0")])
    let second = compact_boxes(first.worlds, first.pickups.map(v => here(v)))
    assert.deepEqual(second.problems, [])
    assert.deepEqual(lines_of(second), lines_of(first))
    assert.deepEqual(second.pickups, first.pickups)
    assert.deepEqual(second.renumber, {1: {0: 0, 1: 1, 2: 2}})
})

const NAMES = {"SK|0": "Bash", "BS|*": "Random bonus skill", "HC|1": "Health Cell", "EX|15": "15 Experience", "SH|kill it": 'Print "kill it"'}
const give_name = (give) => NAMES[give] || give
const found = (text, ...lines) => {
    let test = box_search(text, give_name)
    return lines.map(parse_box_line).filter(test).map(box_line)
}
const SEARCHED = ["BX|kill|0,0,1,1", "BX|item|1,0,2,1||BS|*", "BX|ritem,once|2,0,3,1||HC|1", "BX|once,Kill,solid|3,0,4,1||SK|0",
                  "BX|damage=1/Lava|4,0,5,1||EX|15", "BX|unsafe|5,0,6,1|808080|SH|kill it"]

test("an empty search is no filter", () => {
    for(let text of ["", "   ", null, undefined])
        assert.equal(box_search(text, give_name), null, String(text))
})

test("the search finds flags, a give's name and a give as written, in any case", () => {
    assert.deepEqual(found("KILL", ...SEARCHED), [SEARCHED[0], SEARCHED[3], SEARCHED[5]])
    assert.deepEqual(found("bash", ...SEARCHED), [SEARCHED[3]])
    assert.deepEqual(found("sk|0", ...SEARCHED), [SEARCHED[3]])
    assert.deepEqual(found("health", ...SEARCHED), [SEARCHED[2]])
    assert.deepEqual(found("lava", ...SEARCHED), [SEARCHED[4]])
    assert.deepEqual(found("damage=1", ...SEARCHED), [SEARCHED[4]])
    assert.deepEqual(found("experience", ...SEARCHED), [SEARCHED[4]])
})

test("a searched word starts a word, so a preset name doesn't find a longer one", () => {
    assert.deepEqual(found("item", ...SEARCHED), [SEARCHED[1]])
    assert.deepEqual(found("ritem", ...SEARCHED), [SEARCHED[2]])
    assert.deepEqual(found("skill", ...SEARCHED), [SEARCHED[1]])
    assert.deepEqual(found("ill", ...SEARCHED), [])
    // punctuation first matches anywhere
    assert.deepEqual(found("=1", ...SEARCHED), [SEARCHED[4]])
})

test("every word has to match, in any field", () => {
    assert.deepEqual(found("kill once", ...SEARCHED), [SEARCHED[3]])
    assert.deepEqual(found("once  health", ...SEARCHED), [SEARCHED[2]])
    assert.deepEqual(found("kill lava", ...SEARCHED), [])
})

test("a paste reads its BX lines, counts the others and reports the ones that don't read", () => {
    let text = ["OpenWorld,Clues|mySeed", "", "BX|kill|1,2,3,4", "   ", "919772|SK|0|Glades", "BX|once,kill|5,6,7,8|ff0000|SK|0",
                "BX|kill|1,2,3", "bx|kill|1,2,3,4", " BX|solid|9,9,10,10 ", "BX", "-2|MW|1,1,SK,0|Glades"].join("\n")
    let {boxes, bad, ignored} = parse_box_paste(text)
    assert.deepEqual(boxes.map(box_line), ["BX|kill|1,2,3,4", "BX|once,kill|5,6,7,8|ff0000|SK|0", "BX|solid|9,9,10,10"])
    assert.deepEqual(bad, [{line: 7, text: "BX|kill|1,2,3"}, {line: 8, text: "bx|kill|1,2,3,4"}, {line: 10, text: "BX"}])
    assert.equal(ignored, 3)
})

test("a paste reads CRLF and lone CR line ends, and nothing is nothing", () => {
    for(let sep of ["\r\n", "\r", "\n"]) {
        let {boxes, bad, ignored} = parse_box_paste(["BX|kill|1,2,3,4", "BX|item|1,2,3,4||SK|0", ""].join(sep))
        assert.deepEqual(boxes.map(box_line), ["BX|kill|1,2,3,4", "BX|item|1,2,3,4||SK|0"], JSON.stringify(sep))
        assert.equal(bad.length + ignored, 0)
    }
    for(let text of ["", "\r\n\r\n", null])
        assert.deepEqual(parse_box_paste(text), {boxes: [], bad: [], ignored: 0})
    assert.ok(!is_box_gone(parse_box_paste("﻿BX|kill|1,2,3,4").boxes[0]))
})

test("appending pasted boxes skips deleted ones and lines the world already has", () => {
    let mine = world("BX|kill|0,0,1,1", "BX|tombstone|1,0,2,1", "BX|solid|2,0,3,1")
    let pasted = world("BX|solid|2,0,3,1", "BX|item|5,5,6,6||SK|0", "BX|tombstone|7,7,8,8", "BX|item|5,5,6,6||SK|0",
                       "BX|kill,tombstone|9,9,10,10")
    let out = paste_boxes(mine, pasted, false)
    assert.deepEqual(out.boxes.map(box_line), ["BX|kill|0,0,1,1", "BX|tombstone|0,0,0,0", "BX|solid|2,0,3,1",
                                               "BX|item|5,5,6,6||SK|0", "BX|item|5,5,6,6||SK|0"])
    assert.equal(out.boxes[0], mine[0])
    assert.deepEqual([out.added, out.dupes, out.gone], [2, 1, 2])
})

test("appending to a world with no boxes keeps the deleted ones, so every number holds", () => {
    let copied = parse_box_paste("BX|kill|0,0,1,1\nBX|tombstone|0,0,0,0\nBX|item|4,0,5,1||BM|0\n").boxes
    let out = paste_boxes([], copied, false)
    assert.deepEqual(out.boxes.map(box_line), ["BX|kill|0,0,1,1", "BX|tombstone|0,0,0,0", "BX|item|4,0,5,1||BM|0"])
    assert.deepEqual([out.added, out.dupes, out.gone], [2, 0, 1])
})

test("a world of only deleted boxes takes a paste as an empty one does", () => {
    let mine = world("BX|tombstone|0,0,0,0", "BX|tombstone|0,0,0,0")
    let copied = parse_box_paste("BX|kill|0,0,1,1\nBX|tombstone|0,0,0,0\nBX|item|4,0,5,1||BM|0\n").boxes
    let out = paste_boxes(mine, copied, false)
    assert.deepEqual(out.boxes.map(box_line), ["BX|kill|0,0,1,1", "BX|tombstone|0,0,0,0", "BX|item|4,0,5,1||BM|0"])
    assert.deepEqual([out.added, out.dupes, out.gone], [2, 0, 1])
})

test("replacing with a copied list keeps its deleted boxes in place, so every number holds", () => {
    let mine = world("BX|kill|0,0,1,1", "BX|solid|2,0,3,1")
    let copied = parse_box_paste("BX|kill|0,0,1,1\nBX|tombstone|1,0,2,1\nBX|item|4,0,5,1||BM|0\n").boxes
    let swap = paste_boxes(mine, copied, true)
    assert.deepEqual(swap.boxes.map(box_line), ["BX|kill|0,0,1,1", "BX|tombstone|0,0,0,0", "BX|item|4,0,5,1||BM|0"])
    assert.ok(is_box_gone(swap.boxes[1]))
    assert.deepEqual([swap.added, swap.dupes, swap.gone], [2, 0, 1])
})
