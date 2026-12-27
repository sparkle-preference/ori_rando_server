// The plando editor's enemy panel: one row per placeholder, the seed's //EnemyRolls= line as its state.
import React from 'react';
import Leaflet from 'leaflet';
import {Tooltip} from 'react-leaflet';
import Select from 'react-select';
import {Button, Input} from 'reactstrap';
import TABLE from './enemies.json';

const PREFIX = "//EnemyRolls=";

const KIND_COLORS = {Bonus: "#bbbbbb", Fronkeys: "#8bc34a", Frogs: "#2e7d32", Slimes: "#9c27b0", Banelings: "#ff5722", DropSlugs: "#795548",
                     Worms: "#ff9800", Rhinos: "#b71c1c", Birds: "#03a9f4", Elementals: "#ffeb3b", Swarms: "#78909c",
                     Spiders: "#e91e63", Fish: "#00bcd4", Sharks: "#3f51b5"};

const placements = TABLE.placements.map((p, i) => ({...p, i}));
const variants = TABLE.variants.map((v, i) => ({...v, i}));
const by_kind = {};
variants.forEach(v => { (by_kind[v.kind] = by_kind[v.kind] || []).push(v) });

const scene_label = (scene) => scene.replace(/([a-z])([A-Z0-9])/g, "$1 $2").replace(/^./, c => c.toUpperCase());
const row_label = (p) => `${scene_label(p.scene)} (${p.x}, ${p.y})`;

const parse_rolls = (line) => {
    if(typeof line !== "string" || !line.startsWith(PREFIX))
        return null
    let [version, body] = line.slice(PREFIX.length).split(":")
    if(version !== TABLE.version)
        return null
    // "b<N>": the game reads bonus N when the placeholder spawns and takes variant N - 1
    let rolls = (body || "").split(",").map(r => r === "" ? null : /^b\d+$/.test(r) ? r : parseInt(r, 10))
    return rolls.length === placements.length && rolls.every(r => r === null || typeof r === "string" || (r >= 0 && r < variants.length)) ? rolls : null
};
const is_bonus = (r) => typeof r === "string";
const bonus_id = (r) => parseInt(r.slice(1), 10);
const rolls_line = (rolls) => PREFIX + TABLE.version + ":" + rolls.map(r => r === null ? "" : r).join(",");
const vanilla_rolls = () => placements.map(() => null);
const roll_kind = (p, r) => r === null ? p.kind : is_bonus(r) ? "Bonus" : variants[r].kind;
// what may stand at a spot by the table alone; the server's finer rules are the author's to mind
const kinds_for = (p) => TABLE.kinds.filter(k => k.spots.includes(p.spot) || (p.spot === "rhino" && k.spots.includes("floor"))
                                                || (k.name === "DropSlugs" && p.ceiling)).map(k => k.name);
const random_variant = (kind) => by_kind[kind][Math.floor(Math.random() * by_kind[kind].length)].i;
const next_variant = (r, step) => {
    let vs = by_kind[variants[r].kind]
    return vs[(vs.findIndex(v => v.i === r) + step + vs.length) % vs.length].i
};
const changed_count = (rolls, mults) => placements.filter(p => (rolls && rolls[p.i] !== null) || (mults && mults[p.i])).length;

// the seed's //EnemyMults= line (seedbuilder/enemymults.py): an hp/dmg pair per placement, a blank side for the zone's
const MULTS_PREFIX = "//EnemyMults=";
const parse_mult = (s) => s === "" ? null : Number(s);
const parse_mults = (line) => {
    if(typeof line !== "string" || !line.startsWith(MULTS_PREFIX))
        return null
    let [version, body] = line.slice(MULTS_PREFIX.length).split(":")
    let entries = (body || "").split(",")
    if(version !== TABLE.version || entries.length !== placements.length)
        return null
    let mults = entries.map(e => {
        if(e === "")
            return null
        let [hp, dmg] = e.split("/")
        let pair = [parse_mult(hp), parse_mult(dmg === undefined ? "x" : dmg)]
        return pair[0] === null && pair[1] === null ? null : pair
    })
    return mults.every(m => m === null || m.every(v => v === null || (isFinite(v) && v > 0))) ? mults : null
};
// null when no placement has one, so the line drops
const mults_line = (mults) => !mults || !mults.some(m => m) ? null
    : MULTS_PREFIX + TABLE.version + ":" + mults.map(m => m ? m.map(v => v === null ? "" : String(v)).join("/") : "").join(",");
// what the game scales a spot by with no multiplier set: the client's Factors(); unknown for a bonus read
const zone_factors = (p, r) => {
    if(r === null)
        return [1, 1]
    let strength = TABLE.zones && TABLE.zones[p.zone], home = !is_bonus(r) && variants[r].home
    return strength && home ? [0, 1].map(k => Math.min(4, Math.max(0.25, strength[k] / home[k]))) : null
};

// the seed's //Enemies= line (seedbuilder/enemyopts.py), of which the editor keeps what scales a rolled enemy with no
// multiplier: per side "vanilla" or "lo-hi", absent for the zone's
const OPTS_PREFIX = "//Enemies=";
const range_of = (mode) => {
    let m = /^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)$/.exec(mode || "")
    let [lo, hi] = m ? [Number(m[1]), Number(m[2])] : []
    return m && lo >= 0.25 && lo <= hi && hi <= 4 ? [lo, hi] : null
};
const parse_opts = (line) => {
    if(typeof line !== "string" || !line.startsWith(OPTS_PREFIX))
        return null
    let opts = {}
    for(let part of line.slice(OPTS_PREFIX.length).split(";")) {
        let [key, ...rest] = part.split("=")
        opts[key.trim()] = rest.join("=").trim()
    }
    return Object.fromEntries(["hp", "dmg"].filter(k => opts[k] === "vanilla" || range_of(opts[k])).map(k => [k, opts[k]]))
};
// null when both sides are the zone's, so the line drops
const opts_line = (opts) => ["hp", "dmg"].some(k => opts[k]) ? OPTS_PREFIX + ["hp", "dmg"].filter(k => opts[k]).map(k => `${k}=${opts[k]}`).join(";") : null;
// a random mode with one end typed anew, or null if the game wouldn't take it; an end typed past the other takes it along
const with_end = (mode, end, text) => {
    let [lo, hi] = range_of(mode), v = Number(text)
    let next = (end ? [Math.min(lo, v), v] : [v, Math.max(v, hi)]).join("-")
    return range_of(next) ? next : null
};
// a row's empty box: what scales that side of the spot, as the box and its tooltip say it
const unset_mult = (p, r, label, mode, factor) => {
    if(r === null)
        return ["1.00", "Blank leaves it alone"]
    if(p.arena && label === "hp")
        return ["auto", "Blank gives it the health of the enemy it replaces"]
    if(mode === "vanilla")
        return ["1.00", "Blank uses its own"]
    if(range_of(mode))
        return ["rand", `Blank uses the zone's${factor ? ` (×${factor.toFixed(2)})` : ""} times a random ${range_of(mode).join(" to ")}`]
    return [factor ? factor.toFixed(2) : "zone", `Blank uses the zone's${factor ? ` (×${factor.toFixed(2)})` : ""}`]
};

const marker_icon = (kind, selected) => Leaflet.divIcon({
    className: "enemy-marker" + (selected ? " enemy-marker-selected" : ""), iconSize: [14, 14],
    html: `<span style="background:${KIND_COLORS[kind] || "#fff"}"></span>`,
});

function enemy_markers(rolls, selected, onSelect) {
    rolls = rolls || vanilla_rolls()
    return placements.map(p => {
        let kind = roll_kind(p, rolls[p.i])
        return {
            key: `enemy-${p.i}`, position: [p.y, p.x], icon: marker_icon(kind, p.i === selected), opacity: rolls[p.i] === null ? 0.6 : 1,
            inner: <Tooltip><span>{row_label(p)}: {is_bonus(rolls[p.i]) ? `from bonus ${bonus_id(rolls[p.i])}` : kind}{rolls[p.i] === null || is_bonus(rolls[p.i]) ? "" : ` #${rolls[p.i] + 1}`}</span></Tooltip>,
            onClick: () => onSelect(p.i),
        }
    })
}

class EnemyRow extends React.PureComponent {
    ref = React.createRef()
    componentDidUpdate(prev) {
        if(this.props.selected && !prev.selected && this.ref.current)
            this.ref.current.scrollIntoView({block: "nearest"})
    }
    setKind = (opt) => {
        let {p, r, onChange} = this.props
        if(opt.value === "vanilla")
            onChange(p.i, null)
        else if(opt.value === "bonus")
            onChange(p.i, is_bonus(r) ? r : "b100")
        else if(roll_kind(p, r) !== opt.value || r === null)
            onChange(p.i, random_variant(opt.value))
    }
    setBonus = (ev) => {
        let n = parseInt(ev.target.value, 10)
        this.props.onChange(this.props.p.i, isNaN(n) || n < 0 ? "b0" : `b${n}`)
    }
    // typed freely, read on blur or Enter; a blank or a bad number goes back to the zone's
    setMult = (side, ev) => {
        let v = Number(ev.target.value)
        let pair = [...(this.props.m || [null, null])]
        pair[side] = ev.target.value.trim() === "" || !isFinite(v) || v <= 0 ? null : v
        this.props.onMult(this.props.p.i, pair[0] === null && pair[1] === null ? null : pair)
        ev.target.value = pair[side] === null ? "" : String(pair[side])
    }
    mult_input = (side, label, zone) => {
        let {p, r, m} = this.props
        let set = m ? m[side] : null
        let [shown, says] = unset_mult(p, r, label, this.props[label], zone && zone[side])
        return (
            <label className="enemy-mult" title={`${label} multiplier for this spot. ${says}; a number replaces it.`} onClick={e => e.stopPropagation()}>
                {label}×<Input key={set === null ? "zone" : set} type="text" inputMode="decimal" bsSize="sm" defaultValue={set === null ? "" : set}
                               placeholder={shown} className={set === null ? "" : "enemy-mult-set"}
                               onBlur={e => this.setMult(side, e)} onKeyDown={e => { if(e.key === "Enter") e.target.blur() }}/>
            </label>
        )
    }
    render() {
        let {p, r, selected, onSelect, onChange, styles} = this.props
        let zone = zone_factors(p, r)
        let kind = roll_kind(p, r)
        let options = [{label: `Vanilla (${p.kind})`, value: "vanilla"}].concat(kinds_for(p).map(k => ({label: k, value: k})), {label: "Dynamic (RB id)", value: "bonus"})
        return (
            <div className={"enemy-row" + (selected ? " enemy-row-selected" : "")} ref={this.ref} onClick={() => onSelect(p.i)}>
                <span className="enemy-num" title={`placeholder ${p.i}`}>{p.i}</span>
                <span className="enemy-swatch" style={{background: KIND_COLORS[kind]}}/>
                <span className="enemy-where" title={p.scene}>({p.x}, {p.y}) {p.spot}{p.arena ? " (purple door)" : ""}</span>
                <Select className="enemy-kind" styles={styles} isSearchable={false} onChange={this.setKind}
                        options={options} value={r === null ? options[0] : is_bonus(r) ? options[options.length - 1] : {label: kind, value: kind}}/>
                {is_bonus(r) ? (
                    <span className="enemy-variant" title="The value of this bonus id is used to pick the enemy variant (as long as it is a valid variant number).">
                        RB|<Input type="number" bsSize="sm" className="enemy-bonus" min={0} value={bonus_id(r)} onChange={this.setBonus} onClick={e => e.stopPropagation()}/>
                    </span>
                ) : r !== null ? (
                    <span className="enemy-variant" title="Select enemy variant (changes health, damage, and occasionally the visuals.)">
                        <Button size="sm" color="secondary" outline onClick={e => { e.stopPropagation(); onChange(p.i, next_variant(r, -1)) }}>◀</Button>
                        #{r + 1}
                        <Button size="sm" color="secondary" outline onClick={e => { e.stopPropagation(); onChange(p.i, next_variant(r, 1)) }}>▶</Button>
                    </span>
                ) : null}
                <span className="enemy-mults">
                    {this.mult_input(0, "hp", zone)}
                    {this.mult_input(1, "dmg", zone)}
                </span>
            </div>
        )
    }
}

// Health or Damage, as the seed page sets it for every rolled enemy at once
class EnemyScale extends React.PureComponent {
    state = {typing: null}
    // read on blur or Enter
    setEnd = () => {
        let {mode, onChange} = this.props, {typing} = this.state
        let next = typing && with_end(mode, ...typing)
        this.setState({typing: null})
        if(next)
            onChange(next)
    }
    render() {
        let {label, mode, onChange} = this.props, {typing} = this.state, range = range_of(mode)
        return (
            <label className="enemy-scale" title={`Zone: scaled to the current zone. Vanilla: the enemy's own vanilla health and damage. Random: Zone times a random number in the range you set (0.25 to 4). (Manually set values override this setting.)`}>
                {label}
                <Input type="select" bsSize="sm" value={range ? "random" : mode || "zone"}
                       onChange={e => onChange(e.target.value === "random" ? "0.5-2" : e.target.value === "zone" ? null : e.target.value)}>
                    <option value="zone">Zone</option><option value="vanilla">Vanilla</option><option value="random">Random</option>
                </Input>
                {range ? range.map((v, i) => (
                    <React.Fragment key={i}>{i ? "to" : "×"}<Input type="text" inputMode="decimal" bsSize="sm" value={typing && typing[0] === i ? typing[1] : v}
                                                                   onChange={e => this.setState({typing: [i, e.target.value]})} onBlur={this.setEnd}
                                                                   onKeyDown={e => { if(e.key === "Enter") e.target.blur() }}/></React.Fragment>
                )) : null}
            </label>
        )
    }
}

class EnemyPanel extends React.Component {
    state = {filter: "", open: {}}
    setRoll = (i, r) => {
        let rolls = [...(this.props.rolls || vanilla_rolls())]
        rolls[i] = r
        this.props.onChange(rolls)
    }
    setMult = (i, m) => {
        let mults = [...(this.props.mults || placements.map(() => null))]
        mults[i] = m
        this.props.onMults(mults)
    }
    resetAll = () => {
        this.props.onChange(vanilla_rolls())
        if(this.props.mults)
            this.props.onMults(null)
    }
    toggleScene = (scene) => this.setState(prev => ({open: {...prev.open, [scene]: !prev.open[scene]}}))
    render() {
        let {rolls, mults, opts, onOpts, selected, onSelect, onDone, styles, player_select} = this.props
        let {filter} = this.state
        let match = filter.trim().toLowerCase()
        let shown = placements.filter(p => !match || row_label(p).toLowerCase().includes(match) || roll_kind(p, (rolls || [])[p.i] === undefined ? null : rolls[p.i]).toLowerCase().includes(match))
        let scenes = []
        shown.forEach(p => { if(!scenes.length || scenes[scenes.length - 1].scene !== p.scene) scenes.push({scene: p.scene, rows: []}); scenes[scenes.length - 1].rows.push(p) })
        let selected_scene = selected !== null && selected !== undefined ? placements[selected].scene : null
        return (
            <div id="box-controls">
                <hr style={{backgroundColor: 'gray', height: 2}}/>
                <div className="box-panel-head">
                    <span className="box-panel-title">Enemies</span>
                    <span className="box-panel-count">{changed_count(rolls, mults)}</span>
                    {player_select}
                    <Button color="secondary" className="box-panel-done" onClick={onDone}>Done</Button>
                </div>
                <div className="box-buttons">
                    <Button color="secondary" disabled={!changed_count(rolls, mults)} onClick={this.resetAll}
                            title="Reset all enemy location assignments to default.">Reset all</Button>
                    <Input className="enemy-filter" placeholder="Filter by scene, coordinates or kind" value={filter}
                           onChange={e => this.setState({filter: e.target.value})}/>
                    <a className="enemy-list-link" href="/enemies.txt" target="_blank" rel="noopener noreferrer" title="Lists each enemy variant and their base stats">variant list</a>
                </div>
                <div className="enemy-scales">
                    <span>Rolled enemies:</span>
                    {[["hp", "Health"], ["dmg", "Damage"]].map(([key, label]) => (
                        <EnemyScale key={key} label={label} mode={opts[key]} onChange={mode => onOpts({...opts, [key]: mode})}/>
                    ))}
                </div>
                <div className="enemy-list">
                    {scenes.map(({scene, rows}) => {
                        let open = match || this.state.open[scene] || scene === selected_scene
                        let changed = rows.filter(p => (rolls && rolls[p.i] !== null) || (mults && mults[p.i])).length
                        return (
                            <div key={scene}>
                                <div className="enemy-scene" onClick={() => this.toggleScene(scene)}>
                                    <span>{open ? "▾" : "▸"} {scene_label(scene)}</span>
                                    <span className="enemy-scene-count">{changed ? `${changed} changed of ` : ""}{rows.length}</span>
                                </div>
                                {open ? rows.map(p => (
                                    <EnemyRow key={p.i} p={p} r={rolls ? rolls[p.i] : null} m={mults ? mults[p.i] : null} hp={opts.hp} dmg={opts.dmg} selected={p.i === selected}
                                              onSelect={onSelect} onChange={this.setRoll} onMult={this.setMult} styles={styles}/>
                                )) : null}
                            </div>
                        )
                    })}
                    {!shown.length ? <div className="box-list-empty">No placeholders match.</div> : null}
                </div>
            </div>
        )
    }
}

export {EnemyPanel, enemy_markers, parse_rolls, rolls_line, vanilla_rolls, changed_count, parse_mults, mults_line, MULTS_PREFIX, parse_opts, opts_line, OPTS_PREFIX};
