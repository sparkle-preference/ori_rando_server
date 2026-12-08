import React, {Component} from 'react';
import {Container, Row, Col, Collapse, Button, ButtonGroup, Modal, ModalHeader, Popover, PopoverBody, Badge,
        ModalBody, ModalFooter, Input, Card, Media, UncontrolledButtonDropdown, DropdownToggle, DropdownMenu, DropdownItem} from 'reactstrap';
import {NotificationContainer, NotificationManager} from 'react-notifications';
import {FaSave} from 'react-icons/fa';
import { confirmAlert } from 'react-confirm-alert';
import 'react-confirm-alert/src/react-confirm-alert.css'
import 'react-notifications/lib/notifications.css';
import './bingo.css';

import {download} from './shared_map.js'
import {Cent, ordinal_suffix, doNetRequest, player_icons, get_random_loader, PickupSelect, resolve_dark, get_param, dev,
        seed_link_pref, remember_seed_link} from './common.js'
import SiteBar from "./SiteBar.js";
import SiteFooter from "./SiteFooter.js";
import {goal_name, split_join, list_layout, journey_legs, text_scale, cell_size, luminance, card_face, in_fog} from './bingo_text.js'


const iniUrl = new URL(window.document.URL);
const textScale = text_scale(iniUrl.searchParams.get("textSize"))
const hideFooter = iniUrl.searchParams.has("hideFooter")
const hideLabels = iniUrl.searchParams.has("hideLabels")
const blindRace = iniUrl.searchParams.has("blindRace")
// a multiworld splits the board per world; nothing there starts a shared clock
const perWorldSeed = iniUrl.searchParams.has("perWorld")
// a finished square colors its text instead of filling its background
const altComplete = iniUrl.searchParams.has("altCmplt")
// status-0 failures retry with backoff: a banner after this many, a toast after the next
const NET_FAIL_BANNER = 3;
const NET_FAIL_TOAST = 8;
const NET_BACKOFF_MAX = 30000;
// clicks settle this long before a player's marks go out; each write carries the whole set
const MARK_DEBOUNCE = 400;
const MARK_RETRY = 2000;
const MARK_RETRIES = 5;
// a line mark's bit, in models.py lines_by_index order
const LINE_NAMES = ["Row 1", "Row 2", "Row 3", "Row 4", "Row 5", "Col A", "Col B", "Col C", "Col D", "Col E", "A1-E5", "E1-A5"]
const markKey = ({bits, lines}) => `${bits}/${lines}`

// display only: bingo.py's bump_board_seed decides the seed a reroll really uses
const bumpBoardSeed = (seed) => {
    let match = /RR(\d+)$/.exec(seed || "")
    return match ? (seed || "").slice(0, match.index) + `RR${parseInt(match[1], 10) + 1}` : `${seed || ""}RR1`
}

// the spectate page takes its game_id as 4 + 7n
const spectateLink = (gameId) => {
    let url = new URL(window.document.location.href)
    url.pathname = url.pathname.replace("board", "spectate")
    if(gameId > 0)
        url.searchParams.set("game_id", 4 + gameId * 7)
    return url.href
}

const make_icons = players => players.map(p => (<Media key={`playerIcon${p}`} object style={{width: "25px", height: "25px"}} src={player_icons(p, false)} alt={"Icon for player "+p} />))
// a diagonal's letter with its own stroke run on into an arrow down the line; a half turn makes the far corner's
const arrowHead = (x1, y1, x2, y2) => [-.5, .5].map(d => {
    let a = Math.atan2(y2 - y1, x2 - x1) + Math.PI + d
    return `M${x2} ${y2}L${(x2 + 5 * Math.cos(a)).toFixed(1)} ${(y2 + 5 * Math.sin(a)).toFixed(1)}`
}).join("")
const DIAG_GLYPHS = {
    X: "M3 3L20.3 22.2M14 3L3 15.2" + arrowHead(3, 3, 20.3, 22.2),
    Z: "M12.5 3H20.5L5.3 21M12.5 12.5H20.5" + arrowHead(20.5, 3, 5.3, 21),
}
const DiagGlyph = ({letter, far}) => (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" role="img" aria-label={letter}>
        <path d={DIAG_GLYPHS[letter]} transform={far ? "rotate(180 12 12)" : undefined}/>
    </svg>
)

// text sizes a square tries, largest first: [scale, subgoal names kept on one line]
const FIT_STEPS = [[1, true], [.92, true], [.92, false], [.84, false], [.76, false], [.68, false]]

// colors live in bingo.css as classes, so a browser source's custom CSS can restyle them
class BingoCard extends Component {
    body = React.createRef()
    cut = 0
    // sig holds everything a square draws from: the page re-renders on every timer tick
    shouldComponentUpdate(next) { return next.sig !== this.props.sig }
    componentDidMount() { this.fit() }
    componentDidUpdate() { this.fit() }

    // takes the largest text size that fits; past the smallest, a list under a count hides whole and any other cuts to "+N more"
    fit() {
        let body = this.body.current
        if(!body || !body.clientHeight)
            return
        let stack = body.firstChild, more = stack.querySelector(".bingo-more")
        let subs = Array.from(stack.querySelectorAll(".bingo-subgoal")), cols = stack.querySelector(".bingo-subs.is-cols")
        let stacked = !stack.querySelector(".bingo-subs.is-cols, .bingo-subs.is-row")
        let counted = stack.querySelector(".bingo-count + .bingo-subs")
        subs.forEach(s => { s.style.display = "" })
        if(counted)
            counted.style.display = ""
        if(more)
            more.textContent = ""
        this.cut = 0
        let cs = window.getComputedStyle(body)
        let room = body.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom)
        let over = (oneLine) => stack.offsetHeight > room + .5
            || (oneLine && stacked && subs.some(s => s.firstChild.offsetWidth > s.clientWidth + .5))
            || (cols && cols.scrollWidth > cols.clientWidth + .5)
        let fits = () => FIT_STEPS.some(([scale, oneLine]) => {
            body.style.setProperty("--bingo-fit", scale)
            body.classList.toggle("is-one-line", oneLine)
            return !over(oneLine)
        })
        if(fits())
            return
        if(counted) {
            counted.style.display = "none"
            this.cut = subs.length
            fits()
            return
        }
        while(more && over(false) && subs.length - this.cut > 1) {
            subs[subs.length - 1 - this.cut].style.display = "none"
            more.textContent = `+${++this.cut} more`
        }
    }

    render() {
        let {card, progress, players, locked, help, marked, onMark, hide, lightFill} = this.props
        if(hide)
            return (<Card className="bingo-square is-hidden"/>)

        let {open, toggle, i} = help
        let {help_lines, target} = card
        // a subgoal with a target of its own is a count: its number stands where the check will go
        let subgoals = Object.keys(card.subgoals || {}).map(key => (
            {key: key, text: card.subgoals[key].disp_name, done: !!progress.subgoals && progress.subgoals.includes(key),
             count: card.subgoals[key].target ? (progress.sub_counts || {})[key] || 0 : null}
        ))
        let tally = !!target && subgoals.length > 0 && subgoals[0].count !== null
        let done = subgoals.filter(s => s.done).length
        let [before, join, after] = split_join(goal_name(card.disp_name), card.join)
        let legs = subgoals.length === 1 ? journey_legs(subgoals[0].text) : null
        let line = (s, lead) => (
            <div className={"bingo-subgoal" + (s.done ? " is-done" : s.count ? " has-tally" : "")} key={s.key}>
                <span>{s.done ? (<span className="bingo-check">{"✓"}</span>) : s.count ? (<span className="bingo-tally">{s.count}</span>) : null}{lead}{s.text}</span>
            </div>
        )

        let detail = null, filled = 0
        if(legs) {
            // a journey under way has left its first well
            let left = !progress.completed && !!progress.in_progress
            filled = left ? .5 : 0
            detail = (
                <div className="bingo-subs">
                    {line({key: "from", text: legs[0], done: left})}
                    {line({key: "to", text: legs[1], done: false}, (<span className="bingo-join">{"→ "}</span>))}
                </div>
            )
        } else if(subgoals.length > 0) {
            let layout = list_layout(subgoals.map(s => s.text))
            filled = tally ? Math.min(1, (progress.count || 0) / target) : card.join === "each" ? done / subgoals.length : 0
            let list = (<div className={"bingo-subs" + (layout === "stack" ? "" : ` is-${layout}`)}>{subgoals.map(s => line(s))}</div>)
            detail = tally ? (<React.Fragment><div className="bingo-count">{progress.count || 0} / {target}</div>{list}</React.Fragment>) : list
        } else if(target) {
            filled = Math.min(1, (progress.count || 0) / target)
            detail = (<div className="bingo-count">{progress.count || 0} / {target}</div>)
        }

        let classes = ["bingo-square"]
        if(progress.completed) {
            classes.push(altComplete ? "is-complete-alt" : "is-complete")
            if(lightFill && !altComplete)
                classes.push("is-light-fill")
            // an any-of square shows which of its subgoals did it
            if(card.join === "any" && done > 0)
                classes.push("some-done")
        } else if(progress.count > 0 || done > 0)
            classes.push("is-partial")
        // finishing a square outranks marking it
        if(marked && !progress.completed)
            classes.push("is-marked")
        if(locked)
            classes.push("is-taken")

        let footer = null
        if(hideFooter || blindRace)
            classes.push("no-footer")
        else {
            let helpLines = (help_lines || []).map((l, n) => (<div key={`help-line-${n}`}>{l}</div>))
            // a list the square had to cut short is spelled out here
            let fullList = this.cut > 0 ? subgoals.map(s => (<div key={`help-sub-${s.key}`}>{s.done ? "✓ " : s.count ? `${s.count} ` : ""}{s.text}</div>)) : []
            let hasHelp = helpLines.length > 0 || subgoals.length > 1
            footer = (
                <React.Fragment>
                    {hasHelp ? (<button type="button" className="bingo-help" id={"help-"+i} onClick={toggle} aria-label="About this goal">?</button>) : null}
                    {hasHelp ? (
                        <Popover placement="top" isOpen={open} target={"help-"+i} toggle={toggle}>
                            <PopoverBody>{fullList}{helpLines}</PopoverBody>
                        </Popover>
                    ) : null}
                    <div className="bingo-players">
                        {players.map(p => (<img key={`playerIcon${p}`} className="bingo-player" src={player_icons(p, false)} alt={"Icon for player "+p}/>))}
                    </div>
                </React.Fragment>
            )
        }

        return (
            <Card className={classes.join(" ")}>
                <div className="bingo-body" ref={this.body} onClick={onMark || undefined}>
                    <div className="bingo-stack">
                        <div className="bingo-goal">{before}{join ? (<span className="bingo-join">{join}</span>) : null}{after}</div>
                        {detail ? (<div className="bingo-rule"><div className="bingo-rule-fill" style={{width: `${Math.round(filled * 100)}%`}}/></div>) : null}
                        {detail}
                        {subgoals.length > 1 ? (<div className="bingo-more"/>) : null}
                    </div>
                </div>
                {footer}
            </Card>
        )
    }
}

class BingoBoard extends Component {
    constructor(props) {
        super(props);
        let {cards} = props
        this.state = {helpOpen: cards.map(_ => false), height: window.innerHeight, width: window.innerWidth, lightFill: false, layout: 0}
    }
    table = React.createRef()
    componentDidMount() {
        window.addEventListener("resize", this.relayout)
        window.addEventListener("load", this.relayout)
        if(document.fonts && document.fonts.addEventListener)
            document.fonts.addEventListener("loadingdone", this.relayout)
        // an OBS source adds its custom CSS only once the page has loaded
        this.late = setTimeout(this.relayout, 2000)
        this.relayout()
    }
    componentWillUnmount() {
        window.removeEventListener("resize", this.relayout)
        window.removeEventListener("load", this.relayout)
        if(document.fonts && document.fonts.removeEventListener)
            document.fonts.removeEventListener("loadingdone", this.relayout)
        clearTimeout(this.late)
    }
    // squares refit when the window, the fonts or the stylesheets change
    relayout = () => this.setState(prev => ({height: window.innerHeight, width: window.innerWidth, lightFill: this.fillIsLight(), layout: prev.layout + 1}))
    // a light finished-square color takes dark text, whatever a custom stylesheet made it
    fillIsLight = () => {
        let table = this.table.current
        if(!table)
            return false
        let probe = document.createElement("div")
        probe.className = "card bingo-square is-complete"
        probe.style.display = "none"
        table.parentNode.appendChild(probe)
        let rgb = (window.getComputedStyle(probe).backgroundColor.match(/[\d.]+/g) || []).map(Number)
        table.parentNode.removeChild(probe)
        return rgb.length >= 3 && luminance(rgb) > .3
    }
    helpToggle = (cardNum) => () => this.setState(prev => {
        prev.helpOpen[cardNum]  = !prev.helpOpen[cardNum]
        return {helpOpen: prev.helpOpen}
    })
    render() {
        let {cards, bingos, hiddenPlayers, activePlayer, activeTeam, dark, discovery, fog, marks, onMark, lineMarks, onMarkLine} = this.props
        if(!cards || cards.length < 25) {
            return null
        }
        let holds = (j) => cards[j].completed_by.includes(activePlayer) || cards[j].completed_by.includes(activeTeam)
        let fogged = (j) => !iniUrl.searchParams.has("SHOWALLSQUARES") && in_fog(fog, j, holds)
        let hide = false, showSquares = [].concat(discovery);
        if(discovery.length > 0 && !iniUrl.searchParams.has("SHOWALLSQUARES"))
        {
            hide = true;
            let discQueue = [].concat(discovery)
            let nfilter = (j) => !showSquares.includes(j)
            while(discQueue.length > 0) {
                let i = discQueue.pop()
                let c = cards[i]
                if(c.completed_by.includes(activePlayer) || c.completed_by.includes(activeTeam)) {
                    let neighbors = []
                    if(i % 5 !== 4)
                        neighbors.push(i+1)
                    if(i % 5 !== 0)
                        neighbors.push(i-1)
                    if(i > 4)
                        neighbors.push(i-5)
                    if(i < 20)
                        neighbors.push(i+5)
                    discQueue = discQueue.concat(neighbors.filter(nfilter))
                    showSquares.push(i)
                    showSquares = showSquares.concat(neighbors)
                }
            }
        }
        let {height, width, lightFill, layout} = this.state
        let cell = cell_size(height, width), font = Math.max(10, cell * .088 * textScale)
        // the strip under the text keeps the help button and player icons off it
        let boardStyle = {"--bingo-cell": `${cell}px`, "--bingo-font": `${font}px`, "--bingo-strip": `${Math.max(27, cell * .125)}px`}
        let rows = [], i = 0;
        // a finished line outranks a marked one, as a square does
        let label = (b) => "rounded bingo-label" + (bingos.includes(b) ? " is-bingo" + (lightFill ? " is-light-fill" : "") : (lineMarks & (1 << LINE_NAMES.indexOf(b))) ? " is-marked" : "")
        let markLine = (b) => onMarkLine ? () => onMarkLine(LINE_NAMES.indexOf(b)) : undefined
        let colStyle = {height: "22px", textAlign: 'center'}
        let rowStyle = {textAlign: 'center', visibility: hideLabels ? 'hidden' : 'inherit', width: "22px"}
        let colLabel = (b, text) => (<td><div className={label(b)} style={colStyle} onClick={markLine(b)}>{text}</div></td>)
        while(rows.length < 5) {
            let row = []
            while(row.length < 5) {
                let card = cards[i];
                let players = card.completed_by.filter(p => !hiddenPlayers.includes(parseInt(p, 10)));
                let locked = card.owner && card.owner !== activePlayer && card.owner !== activeTeam;
                let progress = card.progress.hasOwnProperty(activePlayer) ? card.progress[activePlayer] : {'completed': false, 'count': 0, 'subgoals': []}
                // temp bullshit
                progress.completed = card.completed_by.includes(activePlayer) || card.completed_by.includes(activeTeam)
                let sq = i
                let hidden = (hide && !showSquares.includes(i)) || fogged(i), isMarked = (marks & (1 << i)) !== 0
                let sig = JSON.stringify([card_face(card), progress, players, !!locked, isMarked, hidden, this.state.helpOpen[i], !!onMark, cell, font, lightFill, layout])
                row.push((<td key={i} className="bingo-cell"><BingoCard sig={sig} hide={hidden} marked={isMarked} onMark={onMark ? () => onMark(sq) : null} card={card} progress={progress} help={{i: i, open: this.state.helpOpen[i], toggle: this.helpToggle(i)}} players={players} locked={locked} lightFill={lightFill} /></td>))
                i++
            }
            let rowNum = rows.length + 1
            let rowLabel = (<td className={label(`Row ${rowNum}`)} style={rowStyle} onClick={markLine(`Row ${rowNum}`)}><div>{rowNum}</div></td>)
            rows.push((<tr key={`row-${rowNum}`}>{rowLabel}{row}{rowLabel}</tr>))
        }

        return (<table className={"bingo-board" + (dark ? " bingo-dark" : "")} style={boardStyle} ref={this.table}>
                    <tbody>
                        <tr style={{visibility: hideLabels ? 'hidden' : 'inherit'}}>
                            {colLabel("A1-E5", (<DiagGlyph letter="X"/>))}
                            {colLabel("Col A", "A")}
                            {colLabel("Col B", "B")}
                            {colLabel("Col C", "C")}
                            {colLabel("Col D", "D")}
                            {colLabel("Col E", "E")}
                            {colLabel("E1-A5", (<DiagGlyph letter="Z"/>))}
                        </tr>
                        {rows}
                        <tr style={{visibility: hideLabels ? 'hidden' : 'inherit', textAlign: 'center'}}>
                            {colLabel("E1-A5", (<DiagGlyph letter="Z" far/>))}
                            {colLabel("Col A", "A")}
                            {colLabel("Col B", "B")}
                            {colLabel("Col C", "C")}
                            {colLabel("Col D", "D")}
                            {colLabel("Col E", "E")}
                            {colLabel("A1-E5", (<DiagGlyph letter="X" far/>))}
                        </tr>
                    </tbody>
                </table>);
    }
}

// what they reached for last time, and the setting only until they have
const seedLinkIsPlay = (paramId) => {
    let pref = seed_link_pref()
    return paramId > 0 && (pref ? pref === "play" : get_param("hideplay") !== "True")
}

const playHref = (gameId, paramId, pid) => {
    let endpoint = get_param("endpoint")
    return `bfr:/play/params/${paramId}?game_id=${gameId}&player_id=${pid}` + (endpoint ? `&endpoint=${endpoint}` : "")
}

// seats whose seed was taken, per game, so a reload doesn't bring the button back
const SEEDS_TAKEN_KEY = "bingo_seeds_taken"
const SEEDS_TAKEN_GAMES = 20

const loadSeedsTaken = (gameId) => {
    try {
        let all = JSON.parse(localStorage.getItem(SEEDS_TAKEN_KEY) || "{}")
        return Array.isArray(all[gameId]) ? all[gameId] : []
    } catch(e) {
        return []
    }
}

const saveSeedsTaken = (gameId, pids) => {
    try {
        let all = JSON.parse(localStorage.getItem(SEEDS_TAKEN_KEY) || "{}")
        delete all[gameId]
        all[gameId] = pids
        let keep = Object.keys(all).slice(-SEEDS_TAKEN_GAMES)
        localStorage.setItem(SEEDS_TAKEN_KEY, JSON.stringify(Object.fromEntries(keep.map(g => [g, all[g]]))))
    } catch(e) { /* storage off: taken lasts this page load */ }
}

// Play or Download for one player; gone once used or dismissed (the dropdown keeps both)
const GetSeedButton = ({gameId, paramId, pid, name, taken, onTaken}) => {
    if(taken)
        return null
    let play = seedLinkIsPlay(paramId)
    let href = play ? playHref(gameId, paramId, pid) : `/bingo/game/${gameId}/seed/${pid}`
    let who = name || `player ${pid}`
    return (
        <React.Fragment>
            <Button color={play ? "success" : "primary"} href={href} target={play ? undefined : "_blank"}
                    title={play ? `Open seed for player ${who} via the Rando App` : `Download the seed for player ${who}`}
                    onClick={() => { remember_seed_link(play ? "play" : "download"); onTaken(pid) }}>
                {play ? "Play" : <FaSave/>}
            </Button>
            <Button color={play ? "success" : "primary"} className="px-2" title={`Dismiss: ${who} has their seed`}
                    onClick={() => onTaken(pid)}>&times;</Button>
        </React.Fragment>
    )
}

const PlayerList = ({activePlayer, teams, viewOnly, isOwner, timerTime, onPlayerListAction, userBoard, userBoardParams, gameId, paramId, teamMax, teamsDisabled, boardsByWorld, seedsTaken, onSeedTaken, mpWaiting, ready}) => {
    if(!teams)
        return null
    // while a synced start waits, each seat shows whether its player is ready
    let readyMark = (pid) => !mpWaiting ? null : (ready || []).includes(pid)
        ? (<Badge color="success" className="ml-1">Ready</Badge>)
        : (<Badge color="secondary" className="ml-1">Not ready</Badge>)
    // the seed is for whoever is playing; a spectator and the userboard get the board alone
    let showSeed = !viewOnly && !userBoard
    let playItem = (pid) => showSeed && seedsTaken.includes(pid) && seedLinkIsPlay(paramId) ? (
        <DropdownItem href={playHref(gameId, paramId, pid)} onClick={() => remember_seed_link("play")}>
            Play
        </DropdownItem>
    ) : null
    let team_list = Object.keys(teams).map(cid => teams[cid])
    let players = team_list.map(({hidden, cap, teammates, name, bingos, place, score}) => {
            if(hidden)
                return null
            place = place || 0
            score = score || 0
            let hasTeam = teammates.length > 0
            let canJoin = teamMax === -1 ? true : teammates.length + 1 < teamMax
            let text = `${name}`
            let number = (bingos && bingos.length) || 0
            if(!blindRace) {
                text += ` | ${number} lines`
                if(score)
                    text += `, (${score}/25)`
            }
            let badge = place > 0 ? (<Badge color='primary'>{ordinal_suffix(place)}</Badge>) : null
            let active = activePlayer === cap.pid
            let joinButton = viewOnly || !canJoin || teamsDisabled ? null : (
                <DropdownItem onClick={onPlayerListAction("joinTeam", cap.pid)}>
                    Join Team
                </DropdownItem>
            )
            let removeButton = isOwner ? ( 
                <DropdownItem onClick={onPlayerListAction("deleteTeam", cap.pid)}>
                    Remove {teamsDisabled ? "Player" : "Team"}
                </DropdownItem>

            ) : null
            if(active)
                text = (<b>{text}</b>)
            let rows = [(
                <Row key={`player-list-${cap.pid}`} className="px-1 text-center pb-2">
                    <Col className="p-0">
                    <UncontrolledButtonDropdown className="w-100 px-1">
                        <Button color="secondary" active={active} block onClick={onPlayerListAction("selectPlayer", cap.pid)}>
                            <Cent>{badge}{" "}{make_icons([cap.pid])} {text}{readyMark(cap.pid)}</Cent>
                        </Button>
                        {showSeed ? (<GetSeedButton gameId={gameId} paramId={paramId} pid={cap.pid} name={name}
                                       taken={seedsTaken.includes(cap.pid)} onTaken={onSeedTaken}/>) : null}
                        <DropdownToggle caret color="secondary" />
                        <DropdownMenu right>
                            {joinButton}
                            {removeButton}
                            <DropdownItem onClick={onPlayerListAction("hidePlayer", cap.pid)}>
                                Hide Player
                            </DropdownItem>
                            {playItem(cap.pid)}
                            <DropdownItem href={`/bingo/game/${gameId}/seed/${cap.pid}`} target="_blank" onClick={() => remember_seed_link("download")}>
                                Redownload seed
                            </DropdownItem>
                        </DropdownMenu>
                        </UncontrolledButtonDropdown>
                    </Col>
                </Row>
            )]
            if(hasTeam)
                rows = rows.concat(teammates.map(({pid, name}) => {
                let removePlayer = isOwner ? ( 
                            <DropdownItem onClick={onPlayerListAction("deleteTeam", pid, name)}>
                                Remove Player
                            </DropdownItem>
                ) : null
                    return (
                    <Row key={`subplayer-list-${pid}`} className="px-2 text-center pb-2">
                        <Col xs={{offset: 2, size: 10}} className="p-0">
                            <UncontrolledButtonDropdown className="w-100 px-1">
                                <Button size="sm" color="secondary" active={pid === activePlayer} block onClick={onPlayerListAction("selectPlayer", pid)}>
                                    <Cent>{make_icons([pid])}{name}{readyMark(pid)}</Cent>
                                </Button>
                                {showSeed ? (<GetSeedButton gameId={gameId} paramId={paramId} pid={pid} name={name}
                                               taken={seedsTaken.includes(pid)} onTaken={onSeedTaken}/>) : null}
                                <DropdownToggle caret color="secondary" />
                                <DropdownMenu right>
                                    {removePlayer}
                                    {playItem(pid)}
                                    <DropdownItem  href={`/bingo/game/${gameId}/seed/${pid}`} target="_blank" onClick={() => remember_seed_link("download")}>
                                        Redownload seed
                                    </DropdownItem>
                                </DropdownMenu>
                            </UncontrolledButtonDropdown>
                        </Col>
                    </Row>
                )}))
            if(place > 0)
                number += (team_list.length - place) * 12
            if(userBoard && active)
                number += 1000
            return [number, rows]
        })

    let hiddenButton = team_list.some(t => t.hidden) ? (
        <Row className="pb-2">
            <Button block size="sm" color="link" onClick={onPlayerListAction("showHidden", 0)}>
                Show all hidden
            </Button>
        </Row>
    ): null

    // a world with a board but no seat was removed; only the owner can put it back
    let seated = new Set(Object.keys(teams).map(Number))
    let emptyRows = !isOwner ? [] : Object.keys(boardsByWorld || {}).map(Number)
        .filter(w => !seated.has(w)).sort((a, b) => a - b).map(w => (
            <Row key={`empty-world-${w}`} className="px-1 text-center pb-2">
                <Col className="p-0">
                    <UncontrolledButtonDropdown className="w-100 px-1">
                        <Button size="sm" color="secondary" outline block disabled>
                            <Cent>{make_icons([w])} World {w} (removed)</Cent>
                        </Button>
                        <DropdownToggle caret color="secondary" outline size="sm"/>
                        <DropdownMenu right>
                            <DropdownItem onClick={onPlayerListAction("reseatWorld", w)}>
                                Put back
                            </DropdownItem>
                        </DropdownMenu>
                    </UncontrolledButtonDropdown>
                </Col>
            </Row>
        ))

    players = players.filter(p => p != null).sort((a, b) => b[0] - a[0]).map(p => p[1])

    let colStyle= {minWidth: '200px', maxWidth: '420px'}
    if(userBoard) {
        colStyle = {width: `${userBoardParams.listWidth}px`, height: `${userBoardParams.listHeight}px`}
    }
    // a board each is not a race, so there is no clock to show
    let perWorld = Object.keys(boardsByWorld || {}).length > 0
    let timerText = timerTime ? timerTime : `Time Elapsed: 00.00`
    return (
        <Col xs="auto" style={colStyle} className="border border-info">
            {perWorld ? null : (<Row  className="px-1 pb-2"><h6>{timerText}</h6></Row>)}
            <Row  className="px-1 pb-2"><Cent><h4>Players</h4></Cent></Row>
            {players}
            {emptyRows}
            {hiddenButton}
        </Col>
    );
}

export default class Bingo extends React.Component {
    constructor(props) {
        super(props);
        let viewOnly = iniUrl.href.includes("bingo/spectate")
        let userBoard = iniUrl.href.includes("bingo/userboard")
        let userBoardParams = userBoard ? {
            showLog: iniUrl.searchParams.has("eventLog") || false,
            showList: iniUrl.searchParams.has("playerList") || false,
            logWidth: parseInt(iniUrl.searchParams.get("logWidth") || 500, 10),
            logHeight: parseInt(iniUrl.searchParams.get("logHeight") || 200, 10),
            listWidth: parseInt(iniUrl.searchParams.get("listWidth") || 300, 10),
            listHeight: parseInt(iniUrl.searchParams.get("listHeight") || 400, 10),
        } : {}


        let gameId = parseInt(iniUrl.searchParams.get("game_id") || -1, 10);
        if(viewOnly && gameId)
            gameId = (gameId - 4)/7;
        let fromGen = iniUrl.searchParams.has("fromGen");
        let teamMax = parseInt(iniUrl.searchParams.get("teamMax") || -1, 10);
        let seed = iniUrl.searchParams.get("seed") || String(Math.floor(Math.random() * 100000));
        let dark = resolve_dark();
        let user = get_param("user");
        let targetCount = parseInt(iniUrl.searchParams.get("bingoLines") || 0, 10) || (fromGen && (teamMax > 1) ? 5 : 3)
        // the seed page hands its bingo settings over so the modal opens on them
        let diffParam = iniUrl.searchParams.get("bingoDiff")
        let difficulty = ["easy", "normal", "hard"].includes(diffParam) ? diffParam : "normal"
        let goalMode = iniUrl.searchParams.get("bingoGoal") === "squares" ? "squares" : "bingos"
        let squareCount = parseInt(iniUrl.searchParams.get("bingoSquares") || 0, 10) || 13
        this.state = {
                      cards: [], haveGame: false, creatingGame: false, createModalOpen: true, offset: 0, mpWait: false, mpWaiting: false, ready: [],
                      discovery: iniUrl.searchParams.has("disc"), discCount: parseInt(iniUrl.searchParams.get("disc") || 2, 10), discSquares: [], lockout: false,
                      fog: false, fogCount: 5, fogSquares: [],
                      activePlayer: 1, showInfo: false, user: user, loadingText: "Loading...", paramId: -1, squareCount: squareCount, seed: seed,
                      dark: dark, specLink: spectateLink(gameId), testIters: 0,
                      fails: 0, gameId: gameId, startSkills: 3, startCells: 4, startMisc: "MU|TP/Swamp/TP/Valley", goalMode: goalMode,
                      difficulty: difficulty, isRandoBingo: false, randoGameId: -1, viewOnly: viewOnly, buildingPlayer: false, meta: iniUrl.searchParams.has("bingoMeta"),
                      events: [], startTime: (new Date()), isOwner: false, targetCount: targetCount, userBoard: userBoard,
                      teamsDisabled: perWorldSeed || (teamMax === -1), fromGen: fromGen, teamMax: teamMax, ticksSinceLastSquare: 0, userBoardParams: userBoardParams,
                      ticking: false, netFails: 0, netRetryAt: 0, rerollingBoard: false, seedsTaken: gameId > 0 && !viewOnly ? loadSeedsTaken(gameId) : [],
                      marks: {}, lineMarks: {}, pendingMarks: {}, noMarks: []
                    };
        if(gameId > 0) {
            if(fromGen) {
                this.state.isRandoBingo = true
                this.state.randoGameId = gameId
            }
            doNetRequest(this.initialUrl(), this.initialCallback)
            this.state.creatingGame = true
            this.state.createModalOpen = false
            this.state.loader = get_random_loader()
        } else if(userBoard)
        {
            this.initialUrl = () => `/bingo/userboard/${encodeURIComponent(user)}/fetch/${gameId}?time=${(new Date()).getTime()}`
            doNetRequest(this.initialUrl(), this.initialCallback)
            this.state.creatingGame = true
            this.state.createModalOpen = false
            this.state.loader = get_random_loader()
        }

    }

    // reads state: a reroll can change gameId after construction
    initialUrl = () => `/bingo/game/${this.state.gameId}/fetch?first=1&time=${(new Date()).getTime()}`

    componentWillMount() {
        this.tick()
        // small per-client jitter so viewers don't poll in lockstep
        this.interval = setInterval(() => this.tick(), 1000 + Math.floor(Math.random() * 250));
        this.timerInterval = setInterval(() => this.updateTimer(), 10);
        document.addEventListener("visibilitychange", () => {
            if(!document.hidden) this.tick(true)
        });
  };
    updateUrl = () => {
        let {gameId, fromGen, viewOnly, userBoard} = this.state;
        if(userBoard)
            return
        let url = new URL(window.document.URL);
        let title = "OriDE Bingo"
        if(gameId && gameId > 0 && !viewOnly)
        {
            url.searchParams.set("game_id", gameId)
            title += `: Game ${gameId}`
        }
        else
            url.searchParams.delete("game_id")
        
        if(!fromGen)
            ["fromGen", "teamMax", "seed", "bingoLines", "bingoGoal", "bingoSquares", "bingoDiff", "bingoMeta", "disc", "blindRace"].forEach(p => {
                if(url.searchParams.has(p))
                    url.searchParams.delete(p)
            })
        else if(!url.searchParams.has("fromGen") && fromGen)
            url.searchParams.set("fromGen", 1)

        window.history.replaceState('', title, url.href);
        document.title = title
        this.setState({specLink: spectateLink(gameId)})
    }
    joinGame = (joinTeam) => {
        joinTeam = joinTeam || false
        let {gameId, activePlayer, haveGame} = this.state;
        if(!haveGame) return;
        let nextPlayer = activePlayer;
        let players = []
        Object.keys(this.state.teams).forEach(cap => {
            let team = this.state.teams[cap];
            players.push(team.cap.pid);
            players = players.concat(team.teammates.map(t => t.pid));
        })
        // on an AP board the player number is the AP world: take the lowest free one
        let apWorlds = this.state.apWorlds || 0
        if(apWorlds) {
            let free = [...Array(apWorlds).keys()].map(i => i+1).filter(p => !players.includes(p));
            if(free.length === 0) {
                this.setState({loadingText: apWorlds === 1 ? "This Archipelago board has one world, and it's taken."
                                                          : "This Archipelago board is full."})
                return
            }
            nextPlayer = free[0];
        } else {
            while(players.includes(nextPlayer))
                nextPlayer++;
        }
        // a seat taken before is fresh again, so its Play button comes back
        this.setSeedsTaken(taken => taken.filter(p => p !== nextPlayer))
        this.setState({activePlayer: nextPlayer})
        let url = `/bingo/game/${gameId}/add/${nextPlayer}`
        if(joinTeam)
            url += `?joinTeam=${joinTeam}`
        this.setState({buildingPlayer: true, loadingText: "Joining game..."}, () => doNetRequest(url, this.tickCallback))
    }
    tick = (force = false) => {
        let {gameId, haveGame, ticksSinceLastSquare, user, userBoard, ticking, netRetryAt} = this.state;
        // ticking is the fetch start time; stale after 10s so a lost callback can't stall polling
        if(ticking && Date.now() - ticking < 10000)
            return
        if(netRetryAt && Date.now() < netRetryAt)
            return
        // hidden tabs poll every ~30s (OBS sources report visible); force, the return-to-tab
        // refresh, skips this and the staleness ladder below
        if(document.hidden) {
            this.hiddenTicks = (this.hiddenTicks || 0) + 1
            if(!force && this.hiddenTicks % 30 !== 0)
                return
        } else {
            this.hiddenTicks = 0
        }
        if((gameId && gameId > 0 && haveGame) || userBoard)
        {
            if(!force && (
                (ticksSinceLastSquare > 14400 && ticksSinceLastSquare % 60 !== 0) ||
                (ticksSinceLastSquare > 7200 && ticksSinceLastSquare % 30 !== 0) ||
                (ticksSinceLastSquare > 3600 && ticksSinceLastSquare % 15 !== 0) ||
                (ticksSinceLastSquare > 1200 && ticksSinceLastSquare % 5 !== 0)
            )){
                this.setState({ticksSinceLastSquare: ticksSinceLastSquare+1})
                return
            }
            const url = userBoard ? `/bingo/userboard/${encodeURIComponent(user)}/fetch/${gameId}` : `/bingo/game/${gameId}/fetch`
            this.setState({ticking: Date.now()}, () => doNetRequest(url, this.pollCallback))
        }
    }
    // status 0: back off quietly until it looks like more than a blip
    netFailed = (retry) => {
        let netFails = this.state.netFails + 1
        let backoff = Math.min(NET_BACKOFF_MAX, 1000 * Math.pow(2, netFails - 1))
        if(netFails === NET_FAIL_TOAST)
            NotificationManager.warning("Can't reach the server. Still retrying -- the board will catch up on its own.",
                                        "Connection lost", 8000)
        let update = {netFails: netFails, ticking: false, netRetryAt: Date.now() + backoff,
                      loader: this.state.loader || get_random_loader()}
        if(this.state.creatingGame && netFails >= NET_FAIL_BANNER)
            update.loadingText = "Can't reach the server. Retrying..."
        this.setState(update)
        if(retry)
            setTimeout(retry, backoff)
    }

    // only the poll swallows status 0; Join, Start and Remove share tickCallback and report it
    pollCallback = (res) => {
        if(res.status === 0)
            return this.netFailed()
        let started = this.state.ticking
        this.tickCallback(res)
        if(res.status !== 200)
            this.setState(prev => ({netRetryAt: Date.now() + Math.min(NET_BACKOFF_MAX, 1000 * Math.pow(2, prev.fails - 1))}))
        else if(started)
            this.settleMarks(started)
    }

    // our unconfirmed clicks, else what the server last said
    markBits = (pid) => {
        let pending = this.state.pendingMarks[pid]
        return pending ? pending.bits : (this.state.marks[pid] || 0)
    }

    lineBits = (pid) => {
        let pending = this.state.pendingMarks[pid]
        return pending ? pending.lines : (this.state.lineMarks[pid] || 0)
    }

    // a seated player whose seat isn't claimed by another account
    canMark = (pid) => !this.state.noMarks.includes(pid) &&
        Object.values(this.state.teams || {}).some(t => t.cap.pid === pid || t.teammates.some(tm => tm.pid === pid))

    toggleMark = (square) => this.queueMarks((bits, lines) => [bits ^ (1 << square), lines])

    toggleLine = (line) => this.queueMarks((bits, lines) => [bits, lines ^ (1 << line)])

    queueMarks = (change) => {
        let pid = this.state.activePlayer
        if(!(pid > 0))
            return
        let [bits, lines] = change(this.markBits(pid), this.lineBits(pid))
        this.setState(prev => ({pendingMarks: {...prev.pendingMarks, [pid]: {...prev.pendingMarks[pid], bits: bits, lines: lines}}}))
        clearTimeout(this.markTimer)
        this.markTimer = setTimeout(this.sendMarks, MARK_DEBOUNCE)
    }

    // one write in flight; whatever changed meanwhile goes out when it lands
    sendMarks = () => {
        let {pendingMarks, gameId} = this.state
        let pid = Object.keys(pendingMarks).find(p => pendingMarks[p].sent !== markKey(pendingMarks[p]))
        if(this.markInFlight || pid === undefined)
            return
        let {bits, lines} = pendingMarks[pid]
        this.markInFlight = true
        doNetRequest(`/bingo/game/${gameId}/marks/${pid}?squares=${bits}&lines=${lines}&time=${Date.now()}`, ({status, responseText}) => {
            this.markInFlight = false
            if(status === 0 || status >= 500) {
                this.markFails = (this.markFails || 0) + 1
                if(this.markFails < MARK_RETRIES)
                    return setTimeout(this.sendMarks, MARK_RETRY)
                NotificationManager.warning("Failed to send your marks to the server.", "Marks", 5000)
            } else if(status === 403 || status === 404) {
                // claimed or left since the page loaded: clicks on that board stop doing anything
                let p = parseInt(pid, 10)
                this.setState(prev => ({noMarks: prev.noMarks.concat([p])}))
            } else if(status !== 200)
                NotificationManager.info(responseText, "Marks", 5000)
            this.markFails = 0
            this.setState(prev => {
                let pending = {...prev.pendingMarks}
                if(status !== 200)
                    delete pending[pid]
                else if(pending[pid])
                    pending[pid] = {...pending[pid], sent: markKey({bits, lines}), ackedAt: Date.now()}
                return {pendingMarks: pending}
            }, this.sendMarks)
        })
    }

    // the server's word wins again once a poll that began after our write comes back
    settleMarks = (started) => this.setState(prev => {
        let settled = Object.keys(prev.pendingMarks).filter(p => {
            let m = prev.pendingMarks[p]
            return m.sent === markKey(m) && m.ackedAt < started
        })
        if(!settled.length)
            return null
        let pending = {...prev.pendingMarks}
        settled.forEach(p => delete pending[p])
        return {pendingMarks: pending}
    })

    tickCallback = ({status, responseText}) => {
        if(status !== 200)
        {
            let stateUpdate = {fails: this.state.fails + 1, buildingPlayer: false, ticking: false}
            // only 409 means the slot is taken
            if(status === 409)
                stateUpdate.activePlayer = this.state.activePlayer + 1
            else if(this.state.fails < 5 || (this.state.fails - 1) % 5 === 0)
                NotificationManager.error(status === 0 ? "Lost contact with the server -- that didn't go through."
                                          : `error ${status}: ${responseText}`, "error", 5000)
            this.setState(stateUpdate)
        } else {
            let res = JSON.parse(responseText)
            // cached boards strip the viewer-specific is_owner, so keep the first fetch's
            let newState = {events: res.events, startTime: res.start_time_posix, mpWaiting: !!res.mp_wait, ready: res.ready || [], isOwner: res.hasOwnProperty('is_owner') ? res.is_owner : this.state.isOwner, ticking: false, netFails: 0, netRetryAt: 0}
            if(res.marks)
                newState.marks = res.marks
            if(res.line_marks)
                newState.lineMarks = res.line_marks
            if(res.gameId !== this.state.gameId)
            {
                if(this.state.userBoard && this.state.user)
                    return this.createCallback({status: status, responseText: responseText})
                else {
                    console.log("Got pre-switch response. Ignoring it.")
                    return;
                }
            }
            
            let teams = res.teams
            newState.ticksSinceLastSquare = this.state.ticksSinceLastSquare + 1
            Object.keys(teams).forEach(t => {
                let maybe_old = Object.keys(this.state.teams).filter(old => teams[t].cap.pid === this.state.teams[old].cap.pid)
                if(maybe_old.length > 0)
                {
                    teams[t].hidden = this.state.teams[maybe_old[0]].hidden
                    if(teams[t].score !== this.state.teams[maybe_old[0]].score)
                        newState.ticksSinceLastSquare = 0
                }
            })
            newState.teams = teams
            newState.cards = [...this.state.cards]
            let shown = this.boardFor(res, this.state.activePlayer)
            // res.cards is empty on per-world games, so a boardless world compares against a real board
            let fresh = (shown && shown.cards) || this.firstBoard(res) || res.cards
            if(res.boards)
                newState.boardsByWorld = this.keepBoardText(res.boards)
            // a poll carries no card text, so a board that isn't ours is refetched whole
            if(newState.cards.length !== fresh.length || fresh.some((c, i) => c.name !== newState.cards[i].name)) {
                if(!this.refetching) {
                    this.refetching = true
                    if(!this.state.userBoard && !this.state.viewOnly)
                        NotificationManager.info("The game owner rolled a new one.", "Board rerolled", 5000)
                    doNetRequest(this.initialUrl(), (r) => { this.refetching = false; this.createCallback(r) })
                }
                this.setState({ticking: false})
                return
            }
            for(let i = 0; i < fresh.length; i++) {
                newState.cards[i].progress = {...fresh[i].progress}
                newState.cards[i].completed_by = fresh[i].completed_by
                newState.cards[i].owner = fresh[i].owner
            }
            if(res.offset)
                newState.offset = res.offset
            if(res.player_seed)
            {
                // a Play button in the sidebar replaces the download
                if(!dev && !seedLinkIsPlay(this.state.paramId))
                    download("randomizer.bfr", res.player_seed);
                newState.buildingPlayer = false;
            }
            if(this.state.fails > 0)
                newState.fails = this.state.fails - 1
            this.setState(newState, this.updateUrl)
        }
    }
    createGame = () => {
        let {isRandoBingo, discovery, discCount, fog, fogCount, mpWait, targetCount, goalMode, lockout, squareCount, randoGameId, gameId,
            startSkills, startCells, startMisc, showInfo, difficulty, teamsDisabled, seed, meta, testIters, rerollingBoard,
            activePlayer} = this.state;
        let url
        if(rerollingBoard) {
            // the modal opened on one world's board, so it is that world these settings move
            url = `/bingo/game/${gameId}/reroll_board?difficulty=${difficulty}&world=${activePlayer}`
        } else if(isRandoBingo) {
            url = `/bingo/from_game/${randoGameId}?difficulty=${difficulty}`
        } else {
            url = `/bingo/new?skills=${startSkills}&cells=${startCells}&misc=${encodeURIComponent(startMisc)}&difficulty=${difficulty}`
            if(showInfo)
                url += "&showInfo=1"
        }
        if(goalMode === "bingos")
            url += `&lines=${targetCount}`
        else if(goalMode === "squares")
            url += `&squares=${squareCount}&lockout=${+lockout}`
        if(!teamsDisabled)
            url += "&teams=1"
        if(mpWait && !rerollingBoard)
            url += "&mpWait=1"
        if(discovery && discCount > 0)
            url += `&discCount=${discCount}`
        else if(fog && fogCount > 0)
            url += `&fog=${fogCount}`
        if(meta)
            url += `&meta=1`
        if(testIters)
            url += `&testIters=${testIters}`
        url += `&seed=${encodeURIComponent(seed)}`

        doNetRequest(url+`&time=${(new Date()).getTime()}`, this.createCallback)
        this.setState({creatingGame: true, loadingText: rerollingBoard ? "Rerolling board..." : "Building game...",
                       createModalOpen: false, loader: get_random_loader()})
    }
    // the server rolls the seed and lands us back here with the board modal over it
    rerollSeed = () => this.setState({creatingGame: true, loadingText: "Rolling a new seed...", loader: get_random_loader()},
                                     () => { window.location.href = `/bingo/game/${this.state.gameId}/reroll` })
    openRerollBoard = () => this.setState({rerollingBoard: true, createModalOpen: true, seed: bumpBoardSeed(this.state.seed)})
    // the first fetch retries on a timer; a userboard's tick loop retries it anyway
    initialCallback = (res) => res.status === 0
        ? this.netFailed(this.state.userBoard ? null
                         : () => doNetRequest(this.initialUrl(), this.initialCallback))
        : this.createCallback(res)

    // a world's own board, or the one board when the game has only one
    boardFor = (res, world) => (res.boards || {})[world] || null

    // a world with no board of its own shows a real player's
    firstBoard = (res) => {
        let worlds = Object.keys(res.boards || {}).sort((a, b) => a - b)
        return worlds.length ? res.boards[worlds[0]].cards : null
    }

    // only the first fetch carries card text, so a tick's progress lands over what we hold
    keepBoardText = (fresh) => {
        let was = this.state.boardsByWorld || {}
        let out = {}
        Object.keys(fresh || {}).forEach(w => {
            let old = was[w]
            out[w] = !old ? fresh[w] : {...fresh[w], cards: (fresh[w].cards || []).map((c, i) => {
                let had = (old.cards || [])[i]
                return had && had.name === c.name ? {...had, ...c} : c
            })}
        })
        return out
    }

    // swap the displayed board and the rules it finishes by
    showBoard = (world) => this.setState(prev => {
        let wb = (prev.boardsByWorld || {})[world]
        if(!wb)
            return {activePlayer: world}
        return {activePlayer: world, cards: wb.cards, targetCount: wb.bingo_count,
                squareCount: wb.square_count, goalMode: wb.goal,
                dispDiff: wb.difficulty || prev.dispDiff, meta: !!wb.meta,
                discCount: wb.disc_count || 0, discovery: !!wb.disc_count,
                discSquares: wb.discovery || [],
                fog: !!wb.fog_count, fogCount: wb.fog_count || prev.fogCount, fogSquares: wb.fog || []}
    })

    createCallback = ({status, responseText}) => {
        if(status === 0)
        {
            // building a board can't be replayed blind: hand the form back
            NotificationManager.error("Lost contact with the server before the board was made. Try again.",
                                      "Connection lost", 5000)
            this.setState({createModalOpen: true, creatingGame: false})
            return
        }
        if(status !== 200)
        {
            if(this.state.fromGen && (status === 404 || responseText.includes("test retry"))) {
                this.setState({createModalOpen: true, creatingGame: false})
                return;
            }
                NotificationManager.error(`error ${status}: ${responseText}`, "error creating bingo game", 5000);
                this.setState({createModalOpen: false, haveGame: false, creatingGame: false}, this.updateUrl);
            return
        } else {
            try {
                let res = JSON.parse(responseText)
                let {activePlayer, dispDiff, offset, user} = this.state
                if(user)
                    Object.keys(res.teams).some(t => {
                        let team = res.teams[t]
                        if(team.cap.name === user)
                        {
                            activePlayer = team.cap.pid
                            return true
                        }
                        return team.teammates.some(tm => {
                           if(tm.name === user) {
                               activePlayer = tm.pid
                               return true
                           }
                           return false
                        })
                    })
                let mine = this.boardFor(res, activePlayer)
                this.setState({boardsByWorld: this.keepBoardText(res.boards),
                              subtitle: res.subtitle, gameId: res.gameId, createModalOpen: false, creatingGame: false, haveGame: true, offset: res.offset || offset,
                              fails: 0, netFails: 0, netRetryAt: 0, dispDiff: res.difficulty || dispDiff, teams: res.teams, paramId: res.paramId || this.state.paramId, activePlayer: activePlayer, ticksSinceLastSquare: 0,
                              cards: (mine && mine.cards) || this.firstBoard(res) || res.cards, events: res.events,
                              targetCount: (mine && mine.bingo_count) || res.bingo_count, fromGen: false, teamMax: res.teamMax || -1,
                              discSquares: (mine && mine.discovery) || res.discovery || [],
                              fogSquares: (mine && mine.fog) || res.fog || [],
                              lockout: res.lockout || false, startTime: res.start_time_posix, isOwner: res.is_owner, mpWaiting: !!res.mp_wait, ready: res.ready || [], teamsDisabled: !res.teams_allowed,
                              apWorlds: res.ap_worlds || 0, rerollingBoard: false, marks: res.marks || {}, lineMarks: res.line_marks || {}, pendingMarks: {}, noMarks: res.no_marks || [],
                              // the settings the modal reopens on, so a reroll only changes what was asked for
                              difficulty: res.difficulty || this.state.difficulty, seed: res.board_seed || this.state.seed,
                              meta: (mine ? mine.meta : res.meta) || false,
                              goalMode: mine ? mine.goal : (res.square_count > 0 ? "squares" : "bingos"),
                              squareCount: (mine && mine.square_count) || res.square_count || this.state.squareCount,
                              discovery: !!(mine ? mine.disc_count : res.disc_count),
                              discCount: (mine ? mine.disc_count : res.disc_count) || this.state.discCount,
                              fog: !!(mine ? mine.fog_count : res.fog_count),
                              fogCount: (mine ? mine.fog_count : res.fog_count) || this.state.fogCount}, this.updateUrl);
            } catch (e) {
                NotificationManager.error(`error encountered when attempting to initiate response`, "error", 5000);
                console.log("failed to handle callback properly: ", e, status, responseText);
                this.setState({createModalOpen: true, haveGame: false, creatingGame: false});
            }
        }
    }
    // a player only needs their seed once; the dropdown keeps a way back to it
    onSeedTaken = (pid) => this.setSeedsTaken(taken => taken.includes(pid) ? taken : taken.concat([pid]))

    setSeedsTaken = (update) => this.setState(prev => {
        let seedsTaken = update(prev.seedsTaken)
        if(prev.gameId > 0)
            saveSeedsTaken(prev.gameId, seedsTaken)
        return {seedsTaken}
    })

    onPlayerListAction = (action, player, name) => () => {
        let cpid = this.getCap(player)
        if(cpid === player)
            name = this.state.teams[cpid].name
        switch(action) {
            case "hidePlayer":
                this.setState(prev => {
                    prev.teams[cpid].hidden = true
                    return {teams: prev.teams}
                })
                break;
            case "selectPlayer":
                this.showBoard(player)
                break;
            case "showHidden":
                this.setState(prev => {
                    Object.keys(prev.teams).forEach(p => prev.teams[p].hidden = false)
                    return {teams: prev.teams}
                })
                break;
            case "joinTeam":
                if(!this.state.teamsDisabled)
                    this.joinGame(player)
                break;
            // the board kept its goals; the squares it had marked did not
            case "reseatWorld":
                doNetRequest(`/bingo/game/${this.state.gameId}/add/${player}`, this.tickCallback)
                break;
            case "deleteTeam":
                if(this.state.startTime)
                    confirmAlert({
                        title: 'Are you sure?',
                        message: `Really remove ${name}?`,
                        buttons: [
                            {
                            label: 'Yeah',
                            onClick: () => { doNetRequest(`/bingo/game/${this.state.gameId}/remove/${player}`, this.tickCallback); }
                            },
                            {
                            label: 'Just kidding',
                            onClick: () => { return; }
                            }
                        ]
                    })
                else
                     doNetRequest(`/bingo/game/${this.state.gameId}/remove/${cpid}`, this.tickCallback)
                break;
            default:
                console.log("Unknown action: " + action)
                break
        }
    }

    toggleCreate = () => this.setState({createModalOpen: !this.state.createModalOpen, fromGen: false, teamMax: -1, rerollingBoard: false}, this.updateUrl)
    getCap = (pid) => {
        if(!this.state.teams)
        {
            console.log("no teams found?")
            return pid
        }
        if(this.state.teams.hasOwnProperty(pid))
            return pid
        let teams = Object.keys(this.state.teams).filter(cpid => this.state.teams[cpid].teammates.some(t => t['pid'] === pid))
        if(teams.length > 1)
            console.log(`Multiple teams found for player ${pid}! ${teams}`)
        return parseInt(teams[0], 10)
    }
    getSquareName = (sq) => {
        let col = {0: "A", 1: "B", 2: "C", 3: "D", 4: "E"}[(sq % 5)]
        let row = Math.floor(sq / 5) + 1
        if(this.state.discSquares.length > 0 || this.state.fogSquares.includes(sq))
           return  `${col}${row}`
        return `${this.state.cards[sq].disp_name} (${col}${row})`
    }
    render = () => {
        let {specLink, viewOnly, isOwner, dark, activePlayer, startTime, paramId, teamsDisabled, userBoardParams,
            subtitle, cards, haveGame, gameId, user, dispDiff, teams, loadingText, userBoard, discSquares, fogSquares, lockout, apWorlds} = this.state
        let s = getComputedStyle(document.body);
        let inputStyle = {'borderColor': s.getPropertyValue('--dark'), 'backgroundColor': s.getPropertyValue("background-color"), 'color': s.getPropertyValue("color")}
        // a player marks from their own board page; spectators and userboards just show them
        let canMark = haveGame && !viewOnly && !userBoard && this.canMark(activePlayer)
        let markProps = {marks: this.markBits(activePlayer), onMark: canMark ? this.toggleMark : null,
                         lineMarks: this.lineBits(activePlayer), onMarkLine: canMark ? this.toggleLine : null}

        let noPlayers = Object.keys(teams || {}).length === 0
        // a synced start waits for every player; this is the owner's way past a no-show
        let startButton = isOwner && !startTime && this.state.mpWaiting ? (
            <Col xs="auto">
                <Button block onClick={() => doNetRequest(`/bingo/game/${gameId}/start?time=${(new Date()).getTime()}`, this.tickCallback)} color="success" disabled={noPlayers}>Start now</Button>
            </Col>
        ) : null
        // a joined player is holding a seed file with this board's goals in it
        let rerollBoardButton = isOwner && noPlayers ? (
            <Col xs="auto">
                <Button block onClick={this.openRerollBoard} color="info">Reroll Board</Button>
            </Col>
        ) : null
        let creatorControls = (startButton || rerollBoardButton) ? (
            <Row className="align-items-center justify-content-center p-2">
                {startButton}
                {rerollBoardButton}
            </Row>
        ) : null
        let fmt = ({square, first, loss, time, type, player, bingo}) => {
            if(type.startsWith("misc"))
                return `${time}: ${type.substr(4)}`
            let cpid = this.getCap(player)
            if (!cpid) 
            {
                return ""
            }
            let {name} = this.state.teams[cpid]
            switch(type) {
                case "square":
                    return  loss ? `${time}: ${name} lost square ${this.getSquareName(square)}!` : `${time}: ${name} completed square ${this.getSquareName(square)}`
                case "owner":
                    return loss ? `${time}: ${name} released square ${this.getSquareName(square)}!` : `${time}: ${name} claimed square ${this.getSquareName(square)}`
                case "bingo":
                    let txt =  loss ? `${time}: ${name} lost bingo ${bingo}!` : `${time}: ${name} got bingo ${bingo}!`
                    if(!loss && first)
                    {
                        txt += ` (first to ${square} bingo${square === 1 ? '' : 's'}!)`
                    }
                    return txt
                case "win":
                    return `${time}: ${name} finished in ${ordinal_suffix(this.state.teams[cpid].place)} place!!!`
                default:
                    return ""
            }
        }
        let eventlog = (haveGame && !blindRace)  ? (
            <Row className="justify-content-center py-2">
            <Col style={{maxWidth: '1074px'}}>
                <textarea style={inputStyle} className="w-100" rows={15} disabled value={this.state.events.map(ev => fmt(ev)).reverse().filter(l => l !== "").join("\n")}/>
            </Col>
            </Row>
        ) : null
        let headerText = haveGame && dispDiff ? `Bingo Game ${gameId} (${dispDiff})` : "Bingo!"
        let subheader = (haveGame && subtitle !== "") ? (
            <Row>
                <Col>
                    <Cent><h6>{subtitle}</h6></Cent>
                </Col>
            </Row>
        ) : null

        let hiddenPlayers = []
        let bingos = []
        if(teams)
        {
            Object.keys(teams).forEach(t => {
                if(teams[t].hidden)
                    hiddenPlayers.push(t)
                hiddenPlayers = hiddenPlayers.concat(teams[t].teammates.map(t => t.pid))
            })
            // lines belong to the team, which is keyed by its captain
            let cap = this.getCap(activePlayer)
            if(teams[cap])
                bingos = teams[cap].bingos || []
        }

        let bingoContent = haveGame ? (
            <Row className="justify-content-center align-items-center">
                <Col xs="auto">
                    <BingoBoard {...markProps} discovery={discSquares} fog={fogSquares} lockout={lockout} dark={dark} cards={cards} activePlayer={activePlayer} activeTeam={this.getCap(activePlayer)} bingos={bingos} hiddenPlayers={hiddenPlayers}/>
                </Col>
                    <PlayerList {...this.state} onPlayerListAction={this.onPlayerListAction} onSeedTaken={this.onSeedTaken}/>
            </Row>
            ) : null

        if(userBoard) {
            if(headerText === "Bingo!")
                headerText = "Waiting for game data"
            let {showLog, showList, logWidth, logHeight} = userBoardParams
            let rows = []
            if(showList) {
                rows.push((
                    <Row className="p-1 m-0">
                        <PlayerList {...this.state} onPlayerListAction={this.onPlayerListAction} onSeedTaken={this.onSeedTaken}/>
                    </Row>
                ))
            }
            if(showLog) {
                rows.push((
                    <Row className="p-1 m-0">
                        <Col style={{maxWidth: `${logWidth}px`, maxHeight: `${logHeight}px`}} className="w-100 p-0 m-0" xs="12">
                        <textarea style={{width: `${logWidth}px`, height: `${logHeight}px`, ...inputStyle}} disabled value={this.state.events.map(ev => fmt(ev)).reverse().filter(l => l !== "").join("\n")}/>
                        </Col>
                    </Row>
                ))
            }

            return (
                <Container className="p-0 m-0 w-100">
                    <NotificationContainer/>
                    <SiteBar hidden/>

                    <Row className="flex-nowrap p-0 m-0">
                        <Col className="p-0 m-0">
                            <BingoBoard {...markProps} discovery={discSquares} fog={fogSquares} lockout={lockout} dark={dark} cards={cards} activePlayer={activePlayer} activeTeam={this.getCap(activePlayer)} bingos={bingos} hiddenPlayers={hiddenPlayers}/>
                        </Col>
                        <Col>
                            {rows}
                        </Col>
                    </Row>

                </Container>
            )
        }
        if(viewOnly) {
            if(headerText === "Bingo!")
                headerText = "Game not found"
            return (
                <Container className="px-4 pb-4 pt-2 mt-2 w-100">
                    <NotificationContainer/>
                    <Row className="p-1">
                        <Col>
                            <Cent><h3>{headerText}</h3></Cent>
                        </Col>
                    </Row>
                    {subheader}
                    {bingoContent}
                    {eventlog}
                </Container>
            )
        }
        let links = haveGame ? [
            (<Row className="justify-content-center pt-3" key="specLink"><Col xs="auto"><small> spectator link: {specLink}</small></Col></Row>),
            (<Row className="justify-content-center" key="userboardLink"><Col xs="auto"><small>streaming? <a target="_blank" rel="noopener noreferrer" href="/faq?g=bingo_userboard">set up a userboard</a></small></Col></Row>)
         ] : null
         if(paramId > 0 && gameId > 0 && haveGame)
            links.push((<Row className="justify-content-center" key="gameLink"><Col xs="auto"><small><a href={`/?param_id=${paramId}&game_id=${gameId}`}>base seed</a></small></Col></Row>))
        let newGameButton = (haveGame && paramId > 0 && !apWorlds) ? (
            <Col xs="auto">
                <Button block onClick={this.rerollSeed}>Reroll Seed</Button>
            </Col>
        ) : null
        // a per-world board's seats come from its seeds; all held = nothing to join
        let bbw = this.state.boardsByWorld || {}
        let allSeated = false
        if(Object.keys(bbw).length && teams) {
            let seated = new Set()
            Object.keys(teams).forEach(t => {
                seated.add(teams[t].cap.pid)
                teams[t].teammates.forEach(tm => seated.add(tm.pid))
            })
            allSeated = Object.keys(bbw).every(w => seated.has(parseInt(w, 10)))
        }
        // a one-world AP board has nobody to team with
        let joinGameButton = allSeated ? null : (teamsDisabled || apWorlds === 1) ? (
            <Button block color="primary" onClick={() => this.joinGame()} disabled={!haveGame}>Join Game</Button>
        ) : (
            <Button block color="warning" onClick={() => this.joinGame()} disabled={!haveGame}>Create Team</Button>
        )
        return (
            <Container fluid="true" className="pb-4 pt-2 mt-5">
                <NotificationContainer/>
                <Container className="">
                    <SiteBar dark={dark} user={user}/>
                </Container>
                {this.createModal(inputStyle) }
                {this.loadingModal(inputStyle, loadingText)}
                <Row className="p-1">
                    <Col xs={{size: 8, offset: 2}}>
                        <Cent><h3>{headerText}</h3></Cent>
                    </Col>
                </Row>
                {this.reconnectBanner()}
                {subheader}
                {creatorControls}
                <Row className="flex-nowrap justify-content-center align-items-center px-1">
                    {newGameButton}
                    <Col xs="auto">
                        {joinGameButton}
                    </Col><Col xs="auto">
                        <Row className="flex-nowrap align-items-left pt-0 pb-2 px-1 m-0">
                            <Col xs="auto"><Cent>
                                Player:
                            </Cent></Col>
                            <Col xs="4"><Cent>
                                {/* showBoard, not bare state: on a per-world game the cards must follow */}
                                <Input style={inputStyle} type="number" disabled={!haveGame} min="1" max={apWorlds || undefined} value={activePlayer} onChange={e => {
                                    let v = parseInt(e.target.value, 10)
                                    isNaN(v) ? this.setState({activePlayer: v}) : this.showBoard(v)
                                }}/>
                            </Cent></Col>
                            <Col xs="auto"><Cent>
                                {activePlayer > 0 ? make_icons([activePlayer]) : null}
                            </Cent></Col>
                        </Row>
                    </Col>
                </Row>
                {bingoContent}
                {eventlog}
                {links}
                <Container>
                    <SiteFooter/>
                </Container>
            </Container>
        )
    }
    reconnectBanner = () => {
        if(this.state.netFails < NET_FAIL_BANNER)
            return null
        return (
            <Row className="p-1 justify-content-center align-items-center">
                <Col xs="auto" className="p-1">{this.state.loader}</Col>
                <Col xs="auto" className="p-1"><Cent>Reconnecting...</Cent></Col>
            </Row>
        )
    }

    loadingModal = (style, text) => { return (
        <Modal size="sm" isOpen={this.state.creatingGame || this.state.buildingPlayer} backdrop={"static"} className={"modal-dialog-centered"}>
            <ModalHeader style={style}><Cent>{text}</Cent></ModalHeader>
            <ModalBody style={style}>
                <Container fluid>
                    <Row className="p-2 justify-content-center align-items-center">
                        <Col xs="auto" className="align-items-center justify-content-center p-2">{this.state.loader}</Col>
                    </Row>
                </Container>
            </ModalBody>
        </Modal>
    )}

    updateTimer= () => {
        let {haveGame, creatingGame, startTime, offset, timerTime} = this.state
        if(creatingGame || !haveGame || !startTime || !offset)
        {
            if(timerTime)
                this.setState({timerTime: null})
            return
        }
        let s = (new Date()).getTime() + offset - startTime*1000;
        let prfx = `Time Elapsed: `
        if(s < 0)
        {
            prfx = `Starting in: `
            s = -s
        }
        let pad = (n, z = 2) => ('00' + n).slice(-z);
        this.setState({timerTime: prfx + pad(s/3.6e6|0) + ':' + pad((s%3.6e6)/6e4 | 0) + ':' + pad((s%6e4)/1000|0) + '.' + pad((s%1000)/10|0)});
    }

    createModal = (style) => {
        let {discovery, difficulty, isRandoBingo, seed, fromGen, teamMax, randoGameId, targetCount, startSkills, meta, testIters,
            discCount, fog, fogCount, startCells, startMisc, showInfo, teamsDisabled, mpWait, squareCount, goalMode, lockout, user, rerollingBoard} = this.state
        // a reroll keeps the seed it handed out, so seed-changing rows are off the table
        let seedRows = !rerollingBoard
        let randoInput = fromGen ? (
            <Row className="p-1">
                <Col xs="4" className="text-center p-1 border">
                    <Cent>Rando Game ID</Cent>
                </Col><Col xs="4">
                    <Input disabled style={style} type="number" value={randoGameId}  onChange={(e) => this.setState({randoGameId: parseInt(e.target.value, 10)})}/>
                </Col>
            </Row>
        ) : (
            <Row className="p-1">
                <Col xs="6" className="text-center p-1">
                    <Button block color="primary" href="/?fromBingo=1">Create New Bingo Seed</Button>
                </Col>
            </Row>
        )
        // a seed rolled with Synced Start keeps it, whatever this row says
        let timerrow = (seedRows && !perWorldSeed) ? (
            <Row className="p-1">
                <Col xs="4" className="p-1 border">
                    <Cent>Synced Start</Cent>
                </Col>
                <Col xs="6">
                    <ButtonGroup>
                        <Button active={mpWait} outline={!mpWait} onClick={() => this.setState({mpWait: true})}>Enabled</Button>
                        <Button active={!mpWait} outline={mpWait} onClick={() => this.setState({mpWait: false})}>Disabled</Button>
                    </ButtonGroup>
                </Col>
            </Row>
        ) : null
        // a board each: there are no teams to be in
        let teamrow = perWorldSeed ? null : teamMax > 0 ? (
            <Row className="p-1">
                <Col xs="4" className="p-1 border">
                    <Cent><i>Teams of {teamMax} required</i></Cent>
                </Col>
                <Col xs="6">
                    <ButtonGroup>
                        <Button active={false} outline disabled>Solo</Button>
                        <Button active disabled>Teams</Button>
                    </ButtonGroup>
                </Col>
            </Row>
            ) : (
            <Row className="p-1">
                <Col xs="4" className="p-1 border">
                    <Cent>Teams?</Cent>
                </Col>
                <Col xs="6">
                    <ButtonGroup>
                        <Button active={teamsDisabled}  outline={!teamsDisabled} onClick={() => this.setState({teamsDisabled: true})}>Solo</Button>
                        <Button active={!teamsDisabled} outline={teamsDisabled} onClick={() => this.setState({teamsDisabled: false})}>Teams</Button>
                    </ButtonGroup>
                </Col>
            </Row>
        )
        let metaRow = (
            <Row className="p-1">
            <Col xs="4" className="p-1 border">
                <Cent>Meta Bingo</Cent>
            </Col>
            <Col xs="6">
                <ButtonGroup>
                    <Button active={meta} outline={!meta} onClick={() => this.setState({meta: true, lockout: false})}>Enabled</Button>
                    <Button active={!meta} outline={meta} onClick={() => this.setState({meta: false})}>Disabled</Button>
                </ButtonGroup>
            </Col>
        </Row>);
        let testItersRow = (dev && seedRows) ? (
            <Row className="p-1">
                <Col xs="4" className="p-1 border">
                    <Cent>Run {testIters} tests</Cent>
                </Col>
                <Col xs="6">
                <ButtonGroup>
                    {[0, 250, 500, 1000].map(i => (
                    <Button active={testIters !== i} outline={testIters === i} onClick={() => this.setState({testIters: i})}>{i}</Button>
                    ))}
                </ButtonGroup>
                </Col>
            </Row>
        ) : null;
        return (
        <Modal size="lg" isOpen={this.state.createModalOpen} backdrop={"static"} className={"modal-dialog-centered"} toggle={this.toggleCreate}>
            <ModalHeader style={style} toggle={this.toggleCreate}><Cent>{rerollingBoard ? "Reroll board" : "Bingo options"}</Cent></ModalHeader>
            <ModalBody style={style}>
                <Container fluid>
                    {testItersRow}
                    <Row className="p-1">
                        <Col xs="4" className="p1 border">
                            <Cent>Difficulty</Cent>
                        </Col><Col xs="6">
                            <ButtonGroup>
                                <Button active={difficulty === "easy"} outline={difficulty !== "easy"} onClick={() => this.setState({difficulty: "easy"})}>Easy</Button>
                                <Button active={difficulty === "normal"} outline={difficulty !== "normal"} onClick={() =>this.setState({difficulty: "normal"})}>Normal</Button>
                                <Button active={difficulty === "hard"} outline={difficulty !== "hard"} onClick={() => this.setState({difficulty: "hard"})}>Hard</Button>
                            </ButtonGroup>
                        </Col>
                    </Row>
                    {teamrow}
                    {metaRow}
                    <Row className="p-1">
                        <Col xs="4" className="p-1 border">
                            <Cent>Discovery Mode</Cent>
                        </Col>
                        <Col xs="6">
                            <ButtonGroup>
                                <Button active={discovery} outline={!discovery} onClick={() => this.setState({discovery: true})}>Enabled</Button>
                                <Button active={!discovery} outline={discovery} onClick={() => this.setState({discovery: false})}>Disabled</Button>
                            </ButtonGroup>
                        </Col>
                    </Row>
                    <Collapse isOpen={discovery}>
                        <Row className="p-1">
                            <Col xs="4" className="p1 border">
                                <Cent>Initial Revealed Squares</Cent>
                            </Col><Col xs="4">
                                <Input style={style} type="number" value={discCount} onChange={(e) => this.setState({discCount: parseInt(e.target.value, 10)})}/>
                            </Col>
                        </Row>
                    </Collapse>
                    <Collapse isOpen={!discovery}>
                        <Row className="p-1">
                            <Col xs="4" className="p-1 border">
                                <Cent>Fog</Cent>
                            </Col>
                            <Col xs="6">
                                <ButtonGroup>
                                    <Button active={fog} outline={!fog} onClick={() => this.setState({fog: true})}>Enabled</Button>
                                    <Button active={!fog} outline={fog} onClick={() => this.setState({fog: false})}>Disabled</Button>
                                </ButtonGroup>
                            </Col>
                        </Row>
                        <Collapse isOpen={fog}>
                            <Row className="p-1">
                                <Col xs="4" className="p1 border">
                                    <Cent>Fogged Squares</Cent>
                                </Col><Col xs="4">
                                    <Input style={style} type="number" min="1" max="24" value={fogCount} onChange={(e) => this.setState({fogCount: parseInt(e.target.value, 10)})}/>
                                </Col>
                            </Row>
                        </Collapse>
                    </Collapse>
                    {timerrow}
                    <Row className="p-1">
                        <Col xs="4" className="p-1 border">
                            <Cent>Goal Modes</Cent>
                        </Col>
                        <Col xs="6">
                            <ButtonGroup>
                                <Button active={goalMode === "bingos"} outline={goalMode !== "bingos"} onClick={() => this.setState({goalMode: "bingos"})}>Lines</Button>
                                <Button active={goalMode === "squares"} outline={goalMode !== "squares"} onClick={() => this.setState({goalMode: "squares"})}>Squares</Button>
                            </ButtonGroup>
                        </Col>
                    </Row>
                    <Row className="p-1">
                        <Col xs="4" className="p1 border">
                            <Cent>Seed</Cent>
                        </Col><Col xs="4">
                            <Input style={style} type="text" value={seed} onChange={(e) => this.setState({seed: e.target.value})}/>
                        </Col>
                    </Row>
                    <Collapse isOpen={goalMode === "squares"}>
                        <Row className="p-1">
                            <Col xs="4" className="p1 border">
                                <Cent>Squares to win</Cent>
                            </Col><Col xs="4">
                                <Input style={style} type="number" value={squareCount}  onChange={(e) => this.setState({squareCount: parseInt(e.target.value, 10)})}/>
                            </Col>
                        </Row>
                        {perWorldSeed ? null : (
                        <Row className="p-1">
                            <Col xs="4" className="p1 border">
                                <Cent>Lockout</Cent>
                            </Col>
                            <Col xs="6">
                                <ButtonGroup>
                                    <Button active={lockout} outline={!lockout} onClick={() => this.setState({lockout: true, meta: false})}>Enabled</Button>
                                    <Button active={!lockout} outline={lockout} onClick={() => this.setState({lockout: false})}>Disabled</Button>
                                </ButtonGroup>
                            </Col>
                        </Row>)}
                    </Collapse>
                    <Collapse isOpen={goalMode === "bingos"}>
                        <Row className="p-1">
                            <Col xs="4" className="p1 border">
                                <Cent>Bingos to win</Cent>
                            </Col><Col xs="4">
                                <Input style={style} type="number" value={targetCount}  onChange={(e) => this.setState({targetCount: parseInt(e.target.value, 10)})}/>
                            </Col>
                        </Row>
                    </Collapse>
                    <Row className="p-1" hidden={!seedRows}>
                        <Col xs="4" className="p-1 border">
                            <Cent>Bingo Type</Cent>
                        </Col>
                        <Col xs="6">
                            <ButtonGroup>
                                <Button active={!isRandoBingo} outline={isRandoBingo} onClick={() => this.setState({isRandoBingo: false})}>Vanilla+</Button>
                                <Button active={isRandoBingo} outline={!isRandoBingo} onClick={() => this.setState({isRandoBingo: true})}>Rando</Button>
                            </ButtonGroup>
                        </Col>
                    </Row>
                    <Collapse isOpen={isRandoBingo && seedRows}>
                        {randoInput}
                    </Collapse>
                    <Collapse isOpen={!isRandoBingo && seedRows}>
                        <Row className="p-1">
                            <Col xs="4" className="text-center p-1 border">
                                <Cent>Random Free Skill Count</Cent>
                            </Col><Col xs="4">
                                <Input style={style} type="number" value={startSkills}  onChange={(e) => this.setState({startSkills: parseInt(e.target.value, 10)})}/>
                            </Col>
                        </Row>
                        <Row className="p-1">
                            <Col xs="4" className="p-1 border">
                                <Cent>Random Free Cell Count</Cent>
                            </Col><Col xs="4">
                                <Input style={style} type="number" value={startCells} onChange={(e) => this.setState({startCells: parseInt(e.target.value, 10)})}/>
                            </Col>
                        </Row>
                        <Row className="p-1">
                            <Col xs="4" className="text-center p-1 border">
                                <Cent>Additional Pickups</Cent>
                            </Col><Col xs="8">
                                <PickupSelect style={style} value={startMisc} updater={(code, _) => this.setState({startMisc: code})}/>
                            </Col>
                        </Row>
                        <Row className="p-1">
                            <Col xs="4" className="text-center pt-1 border">
                                <Cent>Random Starting Items</Cent>
                            </Col><Col xs="4">
                                <ButtonGroup>
                                    <Button active={showInfo} outline={!showInfo} onClick={() => this.setState({showInfo: true})}>Show</Button>
                                    <Button active={!showInfo} outline={showInfo} onClick={() => this.setState({showInfo: false})}>Hide</Button>
                                </ButtonGroup>
                            </Col>
                        </Row>
                    </Collapse>
                </Container>
            </ModalBody>
            <ModalFooter style={style}>
                <Button color="primary" onClick={this.createGame} disabled={!rerollingBoard && !fromGen && isRandoBingo}>{rerollingBoard ? "Reroll Board" : "Create Game"}</Button>
                <Button color="secondary" onClick={this.toggleCreate}>Cancel</Button>
            </ModalFooter>
        </Modal>
    )}
};
