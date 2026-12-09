// How the bingo board words and lays out a square. No React here, so node can test it.

// boards made before the rewording store headings like "Visit EITHER tree"
const OLD_JOINS = {EITHER: "any", ANY: "any", BOTH: "each", EACH: "each"}
const goal_name = (name) => {
    let m = /^(.+?) (EITHER|BOTH|ANY|EACH|this) (.+)$/.exec(name || "")
    if(!m)
        return name || ""
    let [, verb, old, noun] = m
    if(/^things?$/.test(noun))
        return old === "this" ? verb : `${verb} ${OLD_JOINS[old]} of`
    if(old === "BOTH")
        noun = noun.replace(/ies$/, "y").replace(/s$/, "")
    return old === "this" ? `${verb} ${noun}` : `${verb} ${OLD_JOINS[old]} ${noun}`
}

// [before, join word, after]; the join word is "" when the heading has none
const split_join = (name, join) => {
    let m = join ? new RegExp(`^(.*?)\\b(${join})\\b(.*)$`).exec(name) : null
    return m ? [m[1], m[2], m[3]] : [name, "", ""]
}

// short words pair up in two columns, short codes (L1, B2) share a line, anything longer gets its own
const list_layout = (labels) => {
    if(labels.length < 3 || labels.some(l => l.length > 10))
        return "stack"
    return labels.some(l => l.length > 3) ? "cols" : "row"
}

const journey_legs = (text) => {
    let legs = (text || "").split(" → ")
    return legs.length === 2 ? legs : null
}

// ?textSize is a multiple of the normal size; the old vh form scales against its old default of 1.5vh
const text_scale = (param) => {
    let m = /^([\d.]+)(vh)?$/.exec(param || "")
    let n = m ? parseFloat(m[1]) / (m[2] ? 1.5 : 1) : 1
    return n > 0 && isFinite(n) ? Math.min(3, Math.max(.5, n)) : 1
}

const CELL_MIN = 120, CELL_MAX = 260
// 18% of the window's height up to 200px, past that whatever still fits under the page header; never wider than the window
const cell_size = (height, width = Infinity) => {
    let tall = Math.max(Math.min(200, .18 * height), Math.min(CELL_MAX, (height - 320) / 5))
    return Math.max(CELL_MIN, Math.min(tall, (width - 100) / 5))
}

// WCAG relative luminance of [r, g, b] in 0-255
const luminance = (rgb) => {
    let [r, g, b] = rgb.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4) })
    return .2126 * r + .7152 * g + .0722 * b
}

// the squares sharing a side with square i
const touching = (i) => [i > 4 && i - 5, i < 20 && i + 5, i % 5 !== 0 && i - 1, i % 5 !== 4 && i + 1].filter(j => j !== false)

// fog lifts from a square once the viewer holds it or a square beside it
const in_fog = (fog, i, holds) => fog.includes(i) && ![i].concat(touching(i)).some(holds)

// everything a square draws from its card, for its update check
const card_face = (card) => [card.disp_name, card.join, card.target, card.help_lines || [],
    Object.keys(card.subgoals || {}).map(key => [key, card.subgoals[key].disp_name])]

// only a first fetch carries a world's rules and card text, so a poll's progress lands over what we hold
const keep_boards = (was, fresh) => {
    let out = {}
    Object.keys(fresh || {}).forEach(w => {
        let old = (was || {})[w]
        let rules = old && !("disc_count" in fresh[w]) ? old : {}
        out[w] = !old ? fresh[w] : {...rules, ...fresh[w], cards: (fresh[w].cards || []).map((c, i) => {
            let had = (old.cards || [])[i]
            return had && had.name === c.name ? {...had, ...c} : c
        })}
    })
    return out
}

export {goal_name, split_join, list_layout, journey_legs, text_scale, cell_size, luminance, card_face, touching, in_fog, keep_boards}
