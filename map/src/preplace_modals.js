// The seedgen page's box editor and its paste-from-seed-file dialog.
import React from 'react';
import {Button, ButtonGroup, FormFeedback, Input, Modal, ModalHeader, ModalBody, ModalFooter} from 'reactstrap';
import {name_from_str} from './common.js';
import {parse_box_line, box_line, is_box_gone, box_flags, box_shape_kind, BOXES_TXT} from './boxes.js';
import {BoxRow} from './boxrow.js';
import {parse_bfr_paste} from './bfr_paste.js';

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : word.endsWith("x") ? "es" : "s"}`
const noop = () => {}
const box_unplaced = (b) => !b.shape && b.box.every(v => !v)

// a box row's one-line summary in the preplacement list
function box_summary(b) {
    if(is_box_gone(b))
        return "deleted (keeps the boxes after it numbered)"
    let where = box_unplaced(b) ? "no corners yet" : (b.shape ? box_shape_kind(b) + " " : "") + b.box.map(v => Math.round(v * 100) / 100).join(", ")
    return [box_flags(b).join(", ") || "no flags", b.give ? name_from_str(b.give) : "", where].filter(s => s).join(" · ")
}

// The line field shows the box as written; typing a line the game reads replaces the box.
class BoxEditModal extends React.Component {
    state = {text: null}
    update = (i, changes) => this.props.onChange({...this.props.box, ...changes})
    color = (i, color) => this.update(i, {color: color.replace("#", "")})
    editLine = () => this.setState({text: box_line(this.props.box)})
    leaveLine = () => this.setState({text: null})
    typeLine = (ev) => {
        let text = ev.target.value, read = parse_box_line(text)
        this.setState({text: text})
        if(read && !is_box_gone(read))
            this.props.onChange({...read, _id: this.props.box._id})
    }
    render() {
        let {box, num, onClose, onRemove, style} = this.props
        let text = box && this.state.text !== null ? this.state.text : box ? box_line(box) : ""
        let read = parse_box_line(text)
        return (
            <Modal isOpen={!!box} toggle={onClose} size="lg" className="modal-dialog-centered">
                <ModalHeader style={style} toggle={onClose}>Editing Box {num}</ModalHeader>
                {box ? (
                    <ModalBody style={style}>
                        <div id="box-controls" className="seedgen-box">
                            <BoxRow b={box} i={num} noReshape noLock noShow onRegister={noop} onSelect={noop} onRemove={onRemove}
                                    onUpdate={this.update} onColor={this.color}/>
                        </div>
                        <div className="seedgen-box-line">
                            <Input type="text" spellCheck={false} value={text} invalid={!read || is_box_gone(read)} style={style}
                                   onFocus={this.editLine} onBlur={this.leaveLine} onChange={this.typeLine}/>
                            <FormFeedback>Not a box line the game reads</FormFeedback>
                        </div>
                        <div className="seedgen-box-help">
                            {box_unplaced(box) ? <b>Set its corners: x1, y1, x2, y2 are in-game positions. </b> : null}
                            {box.shape ? "Shaped boxes move by x1 and y1; edit their points in the plando builder. " : ""}
                            Flags are explained in <a target="_blank" rel="noopener noreferrer" href={BOXES_TXT}>Boxes.txt</a>.
                            Boxes are outside logic: the item pool keeps what a box gives.
                        </div>
                    </ModalBody>
                ) : null}
                <ModalFooter style={style}>
                    <Button color="danger" outline onClick={onRemove}>Remove box</Button>
                    <Button color="primary" onClick={onClose}>Done</Button>
                </ModalFooter>
            </Modal>
        )
    }
}

// current: the world's rows, for what a paste would replace
class BfrPasteModal extends React.PureComponent {
    state = {text: "", replace: false}
    setText = (ev) => this.setState({text: ev.target.value})
    setAppend = () => this.setState({replace: false})
    setReplace = () => this.setState({replace: true})
    focusText = () => { if(this.textArea) this.textArea.focus() }
    close = () => { this.setState({replace: false}); this.props.onClose() }
    read = () => {
        let {locFor, multiworld, players} = this.props
        let read = parse_bfr_paste(this.state.text, locFor, multiworld)
        let away = read.rows.filter(r => r.owner && (r.owner < 1 || r.owner > players))
        return {...read, rows: read.rows.filter(r => !away.includes(r)),
                bad: read.bad.concat(away.map(r => ({line: "", text: `${r.coords}|${r.item}`, why: `player ${r.owner} isn't in this game`})))}
    }
    apply = () => {
        this.props.onApply(this.read(), this.state.replace)
        this.setState({text: "", replace: false})
    }
    render() {
        let {isOpen, current, style, title} = this.props
        let {text, replace} = this.state
        let read = isOpen ? this.read() : {rows: [], boxes: [], bad: [], ignored: 0}
        let held = new Set(current.filter(f => !f.box && f.item !== "NO|1").map(f => f.loc.value))
        let replacing = replace ? 0 : new Set(read.rows.filter(r => held.has(r.loc.value)).map(r => r.loc.value)).size
        let summary = text.trim() ? [plural(read.rows.length, "placement"), plural(read.boxes.length, "box"),
                                     replacing ? `${replacing} replacing rows here` : null,
                                     read.ignored ? `${plural(read.ignored, "other line")} skipped` : null].filter(s => s).join(", ") : ""
        let some = [read.rows.length ? plural(read.rows.length, "placement") : null, read.boxes.length ? plural(read.boxes.length, "box") : null]
                       .filter(s => s).join(" and ")
        return (
            <Modal isOpen={isOpen} toggle={this.close} size="lg" autoFocus={false} onOpened={this.focusText} className="modal-dialog-centered">
                <ModalHeader style={style} toggle={this.close}>{title}</ModalHeader>
                <ModalBody style={style}>
                    <textarea className="form-control seedgen-paste-text" rows={10} spellCheck={false} ref={el => this.textArea = el} style={style}
                              placeholder={"Lines from a .bfr seed file: loc|code|id|zone placements and BX box lines"} value={text} onChange={this.setText}/>
                    <div className="seedgen-paste-mode">
                        <ButtonGroup>
                            <Button color={replace ? "secondary" : "primary"} onClick={this.setAppend}
                                    title="Keep the rows here; a pasted location replaces its row">Append</Button>
                            <Button color={replace ? "primary" : "secondary"} onClick={this.setReplace}
                                    title="Clear this world's rows and boxes first">Replace</Button>
                        </ButtonGroup>
                        <span className="seedgen-paste-summary">{summary}</span>
                    </div>
                    {read.bad.length ? (
                        <div className="seedgen-paste-bad">
                            Skipping {plural(read.bad.length, "line")}:
                            {read.bad.slice(0, 4).map((b, k) => <code key={k}>{b.line ? `line ${b.line}: ` : ""}{b.text} ({b.why})</code>)}
                            {read.bad.length > 4 ? <div>and {read.bad.length - 4} more</div> : null}
                        </div>
                    ) : null}
                </ModalBody>
                <ModalFooter style={style}>
                    <Button color="secondary" onClick={this.close}>Cancel</Button>
                    <Button color="primary" disabled={!some} onClick={this.apply}>{replace ? "Replace with" : "Add"} {some || "nothing"}</Button>
                </ModalFooter>
            </Modal>
        )
    }
}

export {BoxEditModal, BfrPasteModal, box_summary};
