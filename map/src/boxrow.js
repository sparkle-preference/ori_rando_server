// The plando builder's box row, also the seedgen page's box editor.
import React from 'react';
import ReactDOM from 'react-dom';
import {Creatable, components, createFilter} from 'react-select';
import {Button, Input} from 'reactstrap';
import {FaEye, FaEyeSlash, FaLock, FaLockOpen} from 'react-icons/fa';
import {PickupSelect, select_theme} from './common.js';
import {select_styles} from './shared_map.js';
import {BOX_TOMBSTONE, box_hidden, box_has_flag, box_flags_from_chips, box_color, box_flag_ok, box_flag_choices, describe_flag,
        flag_completions, flag_menu, box_shape_kind, move_box, reshape_box, add_loop} from './boxes.js';

const SHAPE_TIP = "Shape: a rectangle, the hull around its points (convex), or outlines drawn point by point (loop)"

// a preset chip wears its color, a warning chip the warning color, and a warning is hatched over either
const flag_chip_color = (data) => data.color || (data.warn ? "var(--warning)" : null)
const FLAG_HATCH = "repeating-linear-gradient(135deg, rgba(0, 0, 0, 0.3) 0 2px, transparent 2px 6px)"
const chip_style = (data) => flag_chip_color(data) ? {backgroundColor: flag_chip_color(data), backgroundImage: data.warn ? FLAG_HATCH : undefined} : {}
const BOX_FLAG_STYLES = {...select_styles,
    control: (base) => ({...base, minHeight: 30, backgroundColor: "transparent"}),
    valueContainer: (base) => ({...base, padding: "0 4px"}),
    indicatorsContainer: () => ({display: "none"}),
    multiValue: (base, {data}) => ({...base, ...chip_style(data)}),
    multiValueLabel: (base, {data}) => flag_chip_color(data) ? {...base, color: "#222"} : base,
    menu: (base, state) => ({...select_styles.menu(base, state), width: "max-content", minWidth: "100%"}),
    // select_styles' black option text is for a white menu; select_theme makes this one dark
    option: (base, state) => ({...select_styles.option(base, state), color: state.isFocused ? "white" : "inherit",
                               backgroundColor: state.isFocused ? "#2f6fd6" : base.backgroundColor}),
}
// beside a shape chip the placeholder flows inline instead of sitting over it
const BOX_FLAG_STYLES_SHAPED = {...BOX_FLAG_STYLES, placeholder: (base) => ({...base, position: "static", transform: "none"})}
// the item picker sits on the row's own background
const BOX_GIVE_STYLES = {control: (base) => ({...base, backgroundColor: "transparent"})}
const flag_tip = (data) => [data.tip, "Double-click to edit"].filter(t => t).join("\n")
const BOX_FLAG_COMPONENTS = {
    // the chip being edited dims until the edit lands
    MultiValue: (props) => (
        <components.MultiValue {...props} innerProps={{...props.innerProps,
            style: props.selectProps.value.indexOf(props.data) === props.selectProps.editingFlag ? {opacity: 0.45, outline: "2px dashed #888"} : undefined}}/>
    ),
    // a second click on the same spot counts even when the first one woke the select under it
    ValueContainer: (props) => (
        <components.ValueContainer {...props}>{props.selectProps.shapeChip}{props.children}</components.ValueContainer>
    ),
    MultiValueLabel: (props) => (
        <div title={flag_tip(props.data)}
             onMouseDown={e => { if(e.detail > 1) { e.preventDefault(); e.stopPropagation(); props.selectProps.onEditFlag(props.data) } }}>
            <components.MultiValueLabel {...props}/>
        </div>
    ),
}
const flag_create_label = (text, editing) => {
    let {text: says, warn} = describe_flag(text)
    return <span>{editing ? "Set" : "Add"} {text}<span className={"box-flag-desc" + (warn ? " box-flag-desc-warn" : "")}>{says}</span></span>
}
const flag_menu_label = (o, {context}) => context === "menu" && o.desc ? (
    <span>
        {o.color ? <span className="box-flag-swatch" style={{background: o.color}}/> : null}{o.label}
        <span className="box-flag-desc">{o.desc}</span>
    </span>
) : o.label
// a completion of what's typed, as a menu line (flag_completions has the rules)
const completion_option = (c) => {
    if(c.next)
        return {value: c.value, label: `${c.value}<${c.next.hint}>`, desc: c.next.fallback ? `${c.next.fallback} if left out` : " ",
                fill: true, completion: true}
    let {text, warn} = describe_flag(c.value)
    return {value: c.value, label: c.value, desc: warn ? " " : text.charAt(0).toLowerCase() + text.slice(1), fill: c.fill, completion: true}
}
// completions are already matched to what's typed
const default_filter = createFilter()
const flag_filter = (option, input) => !!option.data.completion || default_filter(option, input)
// a flag being retyped as itself is still an option, not the chip it replaces
const flag_selected = (option, chips) => !option.__isNew__ && chips.some(c => c.value === option.value)
const flag_no_options = ({inputValue}) => /[,|]/.test(inputValue) ? "One flag per chip: no , or |" : "No more suggestions"

// A row away from the list's view is an empty row as tall as the last one measured (--box-row-h).
// One watcher per list; it fills rows as they come near and empties them as they leave.
const ROW_MARGIN_PX = 600
const row_watchers = new WeakMap(), watched_rows = new WeakMap()
const row_watcher = (list) => {
    let w = row_watchers.get(list)
    if(!w) {
        w = new IntersectionObserver(seen => ReactDOM.unstable_batchedUpdates(() => seen.forEach(e => {
            let row = watched_rows.get(e.target)
            if(row)
                row.seen(e)
        })), {root: list, rootMargin: `${ROW_MARGIN_PX}px 0px`})
        w.rows = new Set()
        // rows change height as the panel's width eases, and the watcher can miss one crossing: a resize asks them all again
        if(window.ResizeObserver) {
            let asked = null
            new ResizeObserver(() => {
                cancelAnimationFrame(asked)
                asked = requestAnimationFrame(() => w.rows.forEach(el => { w.unobserve(el); w.observe(el) }))
            }).observe(list)
        }
        row_watchers.set(list, w)
    }
    return w
}

// pure, with handlers bound once, so only rows whose box object changed re-render.
// noReshape shows the shape as a fixed chip among the flags; noLock and noShow drop the lock and the color/visibility column.
class BoxRow extends React.PureComponent {
    // the flags select mounts on first use: every react-select in the list is paid for when the panel opens
    state = {live: false, flagsLive: false, flagText: "", flagEdit: null, flagMenu: true}
    ref = (el) => { this.el = el; this.props.onRegister(this.props.b._id, el) }
    componentDidMount() {
        let list = this.el && this.el.closest(".box-list")
        if(!list || !window.IntersectionObserver)
            return this.setState({live: true})
        this.watcher = row_watcher(list)
        this.watched = this.el
        watched_rows.set(this.el, this)
        this.watcher.rows.add(this.el)
        this.watcher.observe(this.el)
        // near the view on mount: filled before the first paint, not a frame later
        let r = this.el.getBoundingClientRect(), view = list.getBoundingClientRect()
        if(view.height && r.bottom > view.top - ROW_MARGIN_PX && r.top < view.bottom + ROW_MARGIN_PX)
            this.setState({live: true})
    }
    componentDidUpdate(prev, prevState) {
        let list = this.watcher && this.state.live && !prevState.live && this.el.parentNode
        let h = list && this.el.offsetHeight + "px"
        if(h && list.style.getPropertyValue("--box-row-h") !== h)
            list.style.setProperty("--box-row-h", h)
    }
    componentWillUnmount() {
        if(this.watcher) {
            this.watcher.unobserve(this.watched)
            this.watcher.rows.delete(this.watched)
            watched_rows.delete(this.watched)
        }
    }
    // a row being typed in keeps its cells
    seen = (e) => {
        if(!this.el)
            return
        if(e.isIntersecting && !this.state.live)
            this.setState({live: true})
        else if(!e.isIntersecting && this.state.live && !this.el.contains(document.activeElement))
            this.setState({live: false, flagsLive: false, flagText: "", flagEdit: null})
    }
    select = () => this.props.onSelect(this.props.b._id)
    remove = (ev) => this.props.onRemove(this.props.i, ev)
    setColor = (ev) => this.props.onColor(this.props.i, ev.target.value)
    wakeFlags = () => { if(!this.props.b.locked) this.setState({flagsLive: true, flagMenu: true}) }
    // mid-edit, the picked or typed flag replaces the edited chip; flagEdit is read before the
    // menu closing clears it, since react batches both
    setFlags = (chips, action) => {
        // a completion that more can follow goes to the text box, and editing carries on
        if(action.action === "select-option" && action.option && action.option.fill) {
            this.setState({flagText: action.option.value, flagMenu: true, flagEdit: this.state.flagEdit})
            return
        }
        let list = (chips || []).map(c => c.value.trim())
        let at = this.state.flagEdit
        let adding = ["select-option", "create-option"].includes(action.action)
        if(at !== null && adding && list.length === this.flags.chips.length + 1)
            list[at] = list.pop()
        // any other change moves the chips out from under the edited index
        if(!adding)
            this.setState({flagEdit: null})
        this.props.onUpdate(this.props.i, box_flags_from_chips(list))
    }
    editFlag = (chip) => this.setState({flagEdit: this.flags.chips.indexOf(chip), flagText: chip.value, flagMenu: true}, () => {
        let sel = this.flagSelect && this.flagSelect.select && this.flagSelect.select.select
        if(sel && sel.focus)
            sel.focus()
    })
    typeFlag = (text, {action}) => {
        if(action === "input-change")
            this.setState({flagText: text})
        else
            this.setState({flagText: "", flagEdit: null})
    }
    openFlagMenu = () => this.setState({flagMenu: true})
    closeFlagMenu = () => this.setState({flagMenu: false})
    // a typed tombstone (or none, its old name) would delete the box
    // the chip being edited isn't a duplicate of itself, so its unchanged text still shows what it does
    newFlagOk = (text, chips, options) => {
        let t = text.trim().toLowerCase()
        let edited = this.state.flagEdit !== null && this.flags.chips[this.state.flagEdit]
        return box_flag_ok(text) && t !== BOX_TOMBSTONE && t !== "none" &&
               ![...chips, ...options].some(o => o.value.toLowerCase() === t && !(edited && edited.value.toLowerCase() === t))
    }
    createLabel = (text) => flag_create_label(text, this.state.flagEdit !== null)
    // the menu with what's typed finished for it, in flag_menu's order
    flagOptions = (flags, text) => {
        if(!this.completed || this.completed.flags !== flags || this.completed.text !== text) {
            let completions = flag_completions(text).map(completion_option)
            this.completed = {flags: flags, text: text, options: flag_menu(flags.options, completions, !describe_flag(text).warn)}
        }
        return this.completed.options
    }
    // kept while the flags are, so the select is handed the same arrays
    flagChoices = (flags, give, kind) => {
        if(!this.flags || this.flags.flags !== flags || this.flags.give !== give || this.flags.kind !== kind)
            this.flags = {flags: flags, give: give, kind: kind, ...box_flag_choices(flags, give, kind)}
        return this.flags
    }
    // an emptied picker says NO|1, which would be written as an explicit give
    setGive = (code) => this.props.onUpdate(this.props.i, {give: code === "NO|1" ? "" : code})
    toggleHidden = () => this.props.onUpdate(this.props.i, {color: box_hidden(this.props.b) ? "" : "none"})
    toggleLock = () => this.props.onUpdate(this.props.i, {locked: !this.props.b.locked})
    setCoord = (k) => (ev) => {
        let b = this.props.b, v = parseFloat(ev.target.value) || 0
        // a shaped box keeps its size: its low corner moves all of it
        if(b.shape)
            return this.props.onUpdate(this.props.i, move_box(b, k === 0 ? v - b.box[0] : 0, k === 1 ? v - b.box[1] : 0))
        let box = [...b.box]
        box[k] = v
        this.props.onUpdate(this.props.i, {box: box})
    }
    coordSetters = [this.setCoord(0), this.setCoord(1), this.setCoord(2), this.setCoord(3)]
    setShape = (ev) => {
        let b = this.props.b, kind = ev.target.value
        this.props.onUpdate(this.props.i, kind === "add" ? add_loop(b) : reshape_box(b, kind))
    }
    render() {
        let {b, i, selected, noReshape, noLock, noShow} = this.props
        let className = "box-row" + (selected ? " box-row-selected" : "") + (b.locked ? " box-row-locked" : "")
        // the same div either way, so the watcher keeps its element
        if(!this.state.live)
            return <div className={className + " box-row-stub"} ref={this.ref} onClick={this.select}/>
        let hidden = box_hidden(b)
        let kind = box_shape_kind(b)
        let flags = this.flagChoices(b.flags, b.give, kind)
        let shapeChip = noReshape ? <span className="box-flag box-flag-shape" title="Shape (fixed here)">{kind || "rect"}</span> : null
        return (
            <div className={className}
                 ref={this.ref} onClick={this.select}>
                <span className="box-num" title={`BM|${i}`}>{i}</span>
                <Button size="sm" color="danger" outline className="box-del" disabled={b.locked} title="Remove this box" onClick={this.remove}>&times;</Button>
                <div className="box-flags">
                    {this.state.flagsLive ? (
                        <Creatable isMulti autoFocus isClearable={false} isDisabled={b.locked} placeholder="flags" ref={el => this.flagSelect = el}
                                   styles={shapeChip ? BOX_FLAG_STYLES_SHAPED : BOX_FLAG_STYLES} theme={select_theme} components={BOX_FLAG_COMPONENTS}
                                   shapeChip={shapeChip}
                                   options={this.flagOptions(flags, this.state.flagText)} value={flags.chips} onChange={this.setFlags}
                                   isValidNewOption={this.newFlagOk} filterOption={flag_filter}
                                   createOptionPosition={describe_flag(this.state.flagText).warn ? "last" : "first"}
                                   inputValue={this.state.flagText} onInputChange={this.typeFlag}
                                   menuIsOpen={this.state.flagMenu} onMenuOpen={this.openFlagMenu} onMenuClose={this.closeFlagMenu}
                                   onEditFlag={this.editFlag} editingFlag={this.state.flagEdit} isOptionSelected={flag_selected}
                                   backspaceRemovesValue={this.state.flagEdit === null}
                                   formatCreateLabel={this.createLabel} formatOptionLabel={flag_menu_label} noOptionsMessage={flag_no_options}/>
                    ) : (
                        <div className="box-flags-idle" tabIndex={b.locked ? undefined : 0} onFocus={this.wakeFlags} onMouseDown={this.wakeFlags}>
                            {shapeChip}
                            {flags.chips.length ? flags.chips.map((c, k) => (
                                <span key={k} className="box-flag" title={flag_tip(c)}
                                      style={flag_chip_color(c) ? {...chip_style(c), color: "#222"} : undefined}>{c.label}</span>
                            )) : <span className="box-flags-empty">flags</span>}
                        </div>
                    )}
                </div>
                {[0, 1, 2, 3].map(k => (
                    <Input key={k} type="number" step="0.01" bsSize="sm" className={"box-coord box-c" + k} disabled={b.locked || (!!b.shape && k > 1)}
                           title={["x1", "y1", "x2", "y2"][k]} value={b.box[k]} onChange={this.coordSetters[k]}/>
                ))}
                {noReshape ? null : (
                    <select className="box-shape" disabled={b.locked} title={SHAPE_TIP} value={kind} onChange={this.setShape}>
                        <option value="">rect</option>
                        <option value="convex">convex</option>
                        <option value="loop">loop</option>
                        {kind === "loop" ? <option value="add">+ loop</option> : null}
                    </select>
                )}
                {/* color and visibility are the same question, so they share a column */}
                {noShow ? null : (
                    <div className="box-show">
                        <input type="color" className="box-color" title="color" list="box-color-history" value={box_color(b)} disabled={b.locked || hidden}
                               onChange={this.setColor}/>
                        <button type="button" className={"box-toggle" + (hidden ? " box-toggle-on" : "")} disabled={b.locked}
                                title={hidden ? "Invisible in game (dashed here). Click to show it." : "Visible in game. Click to hide it."}
                                onClick={this.toggleHidden}>{hidden ? <FaEyeSlash/> : <FaEye/>}</button>
                    </div>
                )}
                {noLock ? null : (
                    <button type="button" className={"box-toggle box-lock" + (b.locked ? " box-toggle-on" : "")}
                            title={b.locked ? "Locked: no edits, no dragging. Click to unlock." : "Unlocked. Click to lock: no edits, no dragging, no corners."}
                            onClick={this.toggleLock}>{b.locked ? <FaLock/> : <FaLockOpen/>}</button>
                )}
                <div className="box-give">
                    <PickupSelect value={b.give} placeholder={box_has_flag(b, "kill") ? "kills Ori" : "what the box gives"}
                                  styles={BOX_GIVE_STYLES} disabled={b.locked} updater={this.setGive}/>
                </div>
            </div>
        )
    }
}

export {BoxRow, SHAPE_TIP};
