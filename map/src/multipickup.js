// Multipickup ids (MU, RP, RG): CODE/id pieces joined by "/", a "/" inside a piece doubled.
// No imports, so plain node can load it.

function decompose_pickup(code, id) {
    if (code === "NO" && id === "1") {
        return [];
    }

    if (code != "MU" && code != "RP" && code != "RG") {
        return [[code, id]];
    }
    
    if (id === "") {
        return [];
    }

    let parts = [];
    let firstPiece = null;
    let part = '';
    for(let i = 0; i < id.length; ++i) {
        let c = id[i];
        if (c == '/') {
            if (i < id.length - 1 && id[i + 1] == '/') {
                part += '/';
                ++i;
            } else {
                if (firstPiece === null) {
                    firstPiece = part;
                    part = '';
                } else {
                    parts.push([firstPiece, part]);
                    firstPiece = null;
                    part = '';
                }
            }
        } else {
            part += c;
        }
    }
    // an odd trailing piece is dropped, as the client does
    if (firstPiece !== null) {
        parts.push([firstPiece, part]);
    }
    return parts;
}

// one CODE|id piece as a multipickup holds it; a leading "/" in the id gets a space, or its "//" would read as part of the code
const pack_piece = (piece) => piece.replace(/^([^|]*)\|\//, "$1| /").replaceAll("/", "//").replace(/\|/g, "/")

// the offset in a multipickup id of the first piece the client would drop, or null
function multipickup_problem(id) {
    if (!id) {
        return null;
    }
    let starts = [0];
    for (let i = 0; i < id.length; ++i) {
        if (id[i] === '/') {
            if (id[i + 1] === '/') {
                ++i;
            } else {
                starts.push(i + 1);
            }
        }
    }
    for (let k = 0; k < starts.length; k += 2) {
        let code = id.slice(starts[k], k + 1 < starts.length ? starts[k + 1] - 1 : id.length);
        if (!/^[A-Z]{2}$/.test(code)) {
            return starts[k];
        }
    }
    return starts.length % 2 ? starts[starts.length - 1] : null;
}

// [{line, near}] for each seed line holding a multipickup the client would read wrong; lines count from 1
function seed_multipickup_problems(text) {
    let out = [];
    text.split("\n").forEach((raw, n) => {
        let f = raw.replace(/\r$/, "").split("|"), code = f[1], id = f[2];
        if (n === 0 || raw.startsWith("//")) {
            return;
        }
        if (f[0] === "BX") {
            code = f[4];
            id = f.slice(5).join("|");
        } else if (code === "MW") {
            let mw = (f[2] || "").split(",");
            code = mw[2];
            id = mw.slice(3).join(",");
        }
        if (code !== "MU" && code !== "RP") {
            return;
        }
        let at = multipickup_problem(id);
        if (at !== null) {
            out.push({line: n + 1, near: id.slice(Math.max(0, at - 16), at + 16)});
        }
    });
    return out;
}

export {decompose_pickup, pack_piece, multipickup_problem, seed_multipickup_problems};
