// Seed file lines as seedgen preplacements. Imports only pure modules, so plain node can load it.
import {parse_box_line} from './boxes.js';

// {rows: [{coords, loc, item, owner}], boxes, bad: [{line, text, why}], ignored}. locFor(coords) is the
// location option or null; owner is set only by an MW line, which only a multiworld can take.
function parse_bfr_paste(text, locFor, multiworld) {
    let rows = [], boxes = [], bad = [], ignored = 0
    ;(text || "").split(/\r\n|\r|\n/).forEach((raw, k) => {
        let line = raw.trim(), f = line.split("|")
        if(!line)
            return
        if(f[0].trim().toUpperCase() === "BX") {
            let box = parse_box_line(line)
            if(box)
                boxes.push(box)
            else
                bad.push({line: k + 1, text: line, why: "not a box the game reads"})
            return
        }
        // the flag line, comments and door (EN) lines place nothing
        if(!/^-?\d+$/.test(f[0].trim()) || f.length < 3 || f[1].trim() === "EN") {
            ignored++
            return
        }
        let coords = parseInt(f[0], 10), code = f[1].trim(), id = f[2], owner = null
        // a manifest line lists another world's slots; that world's own MW line places the item
        if(coords <= -2 && coords >= -257) {
            ignored++
            return
        }
        if(code === "MW") {
            let m = id.split(",")
            if(!multiworld || !/^[A-Z]{2}$/.test(m[2] || "")) {
                bad.push({line: k + 1, text: line, why: multiworld ? "not a pickup" : "another player's item"})
                return
            }
            owner = parseInt(m[0], 10)
            code = m[2]
            id = m.slice(3).join(",")
        }
        let loc = locFor(coords)
        if(!loc) {
            bad.push({line: k + 1, text: line, why: "no such location"})
            return
        }
        rows.push({coords: coords, loc: loc, item: `${code}|${id}`, owner: owner})
    })
    return {rows: rows, boxes: boxes, bad: bad, ignored: ignored}
}

export {parse_bfr_paste};
