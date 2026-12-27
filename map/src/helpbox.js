import React from 'react';
import {CardText, CardTitle, Card, CardBody, CardSubtitle} from 'reactstrap';
import {dev, stuff_by_type} from './common.js'
import {BOXES_TXT} from './boxes.js'

const UntestedWarning = (<CardText className="border m-2 p-2 border-danger"><i>
NOTE: this variation is rarely used and thus is less tested than most.
In rare cases you may recieve an unfinishable seed. Leaving Web Tracking on is recommended for troubleshooting purposes.
If you believe you have recieved an unfinishable seed, please inform Eiko in the <a target="_blank"  rel="noopener noreferrer" href="/discord">Ori discord</a>.</i>
</CardText>)

const noneTitle = "Confused?";
const noneSub = "Mouse over anything to learn more!";
const noneLines = ["Additional context-specific information will appear here as you interact with the UI."];
const vars = ["Starved", "Hard", "0XP", "Entrance", "BonusPickups", "DoubleSkills", "StrictMapstones", "ClosedDungeons", "OpenWorld", "StompTriggers", "TPStarved", "WallStarved", "GrenadeStarved", "Race", "InLogicWarps", "Keysanity", "EnemyRando", "GoalModeFinish", "OHKO", "Enhanced"];
const presets = ["Casual", "Standard", "Expert", "Master", "Glitched", "Custom"];
const goalModes = ["ForceTrees", "ForceMaps", "Bingo"];
const keyModes = ["Shards", "Clues", "Limitkeys", "Free"];
// a CustomN flag's bits, in util.get_preset_from_paths's order
const PATH_BITS = ["casual-core", "casual-dboost", "standard-core", "standard-dboost", "standard-lure", "standard-abilities",
    "expert-core", "expert-dboost", "expert-lure", "expert-abilities", "dbash", "master-core", "master-dboost", "master-lure",
    "master-abilities", "gjump", "glitched", "timed-level", "insane"];

const bonuses = {}
stuff_by_type["Upgrades"].forEach(({label, value, desc}) => bonuses[value]={name: label, desc: [desc]})
bonuses["RP|RB/0"] = {name: "Repeatable Mega Health", desc: [
    "Restores health to full, then grants 5 additional temporary health.", 
    (<span><i><b>Repeatable</b> pickups are not consumed, and can be collected any number of times.</i></span>)
]}
bonuses["RP|RB/1"] = {name: "Repeatable Mega Energy", desc: [
    "Restores energy to full, then grants 5 additional temporary energy.", 
    (<span><i><b>Repeatable</b> pickups are not consumed, and can be collected any number of times.</i></span>)
]}
bonuses["WP|*"] = {name: "Warp", desc: [
    "A Warp pickup lets you teleport to a specific location on the map.",
    (<span><i>Once collected, you can use a warp by opening your teleport menu and selecting it.</i></span>)
 ]}
bonuses["BS|*"] = {name: "Random Bonus Skill", desc: [(<span>A random bonus skill. Check out the <a target="_blank" rel="noopener noreferrer"  href="/faq?g=bonus_pickups">bonus item glossary</a> for more info on these.</span>)]}
bonuses["ES|*"] = {name: "Random Enhanced Skill", desc: [
    "One of your skills starts out Enhanced, weighted toward the ones that change how a skill plays. Wall Jump is never picked.",
    (<span><i>Each one also adds a 20% chance of Enhanced Sein on top, up to a certainty at five of them.</i></span>)
]}
bonuses["ES|**"] = {name: "Random Enhanced Skill (any)", desc: [
    "One of your skills starts out Enhanced, any of the twelve equally likely.",
    (<span><i>Unlike the weighted one, this can roll Wall Jump or Sein, and gives no extra chance of Sein.</i></span>)
]}

// the Early and Buried lines, shared by the Preplacements help and the seed tab's chips
const EARLY_DESC = (<span><code>Early (N)</code> guarantees items will be placed within the first N logically reachable locations</span>)
const BURIED_DESC = (<span><code>Buried (N)</code> restricts items from being placed until N locations are logically reachable (useful for avoiding specific undesirable early game setups)</span>)

// whose: the seed a flag belongs to, for a multiworld row ("Lapis's seed")
const getHelpContent = (category, option, whose) => {
    let {lines, title, subtitle, extras} = getHelpHelper(category, option, whose);
    return {lines: lines.map((l,i) => (<CardText key={`card-line-${i}`}>{l}</CardText>)), title: title, subtitle: subtitle, extras: extras};
}

const getHelpHelper = (category, option, whose = "your seed") => {
    let lines = noneLines;
    let title = noneTitle;
    let subtitle = noneSub;  
    let extras = [];
    let match = true;
    switch(category) {
        case "flags":
            let h = {}
            let advanced = false
            let Whose = whose[0].toUpperCase() + whose.slice(1)
            if(vars.includes(option)) {
                h = getHelpHelper("variations", option)
                h.lines = h.lines.filter(l => typeof l !== "string" || !l.startsWith("Recommended"))
                h.lines.push((<span><i>(This variation has been applied to {whose}.)</i></span>))
            } else if(presets.includes(option.replace('*','')) || option.startsWith("Custom")) {
                h = getHelpHelper("logicModes", option.toLowerCase())
                h.lines.pop()
                h.lines = h.lines.filter(l => l.startsWith && !l.startsWith("Recommended"))
                let mask = /^Custom(\d+)$/.exec(option)
                if(mask)
                    h.lines.push("Logic paths: " + PATH_BITS.filter((_, i) => (parseInt(mask[1], 10) >> i) & 1).join(", "))
                if(option !== "Custom")
                    h.lines.push((<span><i>({Whose} is using this Logic Mode.)</i></span>))
            } else if(keyModes.includes(option)) {
                h = getHelpHelper("keyModes", option)
                h.lines[h.lines.length-1] = (<span><i>({Whose} is using this Key Mode.)</i></span>)
            } else if(goalModes.includes(option)) {
                h = getHelpHelper("goalModes", option)
                h.lines[h.lines.length-1] = (<span><i>({Whose} is using this Goal Mode.)</i></span>)
            } else if(option.startsWith("Frags")) {
                let [, required, total] = option.split("/")
                h.title = "Warmth Fragments"
                h.lines = [
                    "The Warmth Fragments Goal Mode scatters " + total + " warmth fragments across the entire map. You must collect " + required + " of them to access the final escape.",
                    (<span><i>({Whose} is using this Goal Mode.)</i></span>)
                ]
            } else if(option.startsWith("spawn=")) {
                let zone = option.slice(6)
                h.title = "Spawn Location"
                h.lines = [
                    zone === "Random" ? "The game starts in a randomly chosen zone." : `The game starts at the ${zone} teleporter instead of in Glades.`,
                    (<span><i>({Whose} uses this spawn.)</i></span>)
                ]
            } else if(option.startsWith("sense=")) {
                h.title = "Sense Triggers";
                h.lines = ["Sense will detect these kinds of items instead of the default items."]; 
                advanced = true
            } else if(option.startsWith("WorldTour")) {
                let [, relics] = option.split("=")
                h = getHelpHelper("goalModes", "WorldTour")
                h.lines[0] = h.lines[0].replace(/8/g, relics)
                h.lines[2] = (<span><i>({Whose} is using this Goal Mode.)</i></span>)
            } else if(option.startsWith("pool=")) {
                let [, poolName] = option.split("=")
                h = getHelpHelper("itemPool", poolName)
                if(poolName.toLowerCase() !== "custom")
                    h.lines.push((<span><i>({Whose} is using this item pool preset.)</i></span>));
                else
                    h.lines.push((<span><i>({Whose} uses a custom item pool.)</i></span>))

            } else if(option.startsWith("share")) {
                let sharedCats = option.split("=")[1].split("+").join(", ")
                h.title = "Shared Item Categories"
                h.lines = [
                    "Players in this game will share items in these categories: " + sharedCats,
                    "For more info on shared item categories, check out the multiplayer tab."
                ]
            } else if(option.startsWith("mode")) {
                let [, mode] = option.split("=")
                let name = {shared: "Co-op", none: "Race", multiworld: "Multiworld"}[(mode || "").toLowerCase()]
                h = name ? getHelpHelper("multiplayerOptions", name) : {title: "Multiplayer Game Mode", lines: []}
                h.lines = h.lines.filter(l => typeof l !== "string" || !l.startsWith("Recommended"))
                h.lines.push((<span><i>(Your seeds are using this Multiplayer Mode.)</i></span>))
            } else if(option === "LegacyFill") {
                h = getHelpHelper("advanced", "fillAlgClassic")
                h.lines.push((<span><i>({Whose} was generated using this fill algorithm)</i></span>))
                advanced = true
            } else if(option.startsWith("prefer_path_difficulty")) {
                h = getHelpHelper("advanced", "pathDiff")
                h.lines[2] = ((<span><i>({Whose} has path difficulty set to {option.split('=')[1]})</i></span>))
                advanced = true
            } else if(/^(preplaced|early|buried)=/.test(option)) {
                let [kind, value] = option.split("=")
                h.title = {preplaced: "Preplaced Items", early: "Early Items", buried: "Buried Items"}[kind]
                advanced = true
                h.lines = kind === "preplaced" ? [
                    "Preplacements automatically place one or more items at predetermined locations in the seed.",
                    (<span><i>({Whose} has {value} preplacement{value === "1" ? "" : "s"} in it.)</i></span>),
                ] : [
                    kind === "early" ? EARLY_DESC : BURIED_DESC,
                    (<span><i>({Whose} {kind === "early" ? "places these items early" : "buries these items"}: {value.split("+").join(", ")}.)</i></span>),
                ]
            } else {
                match = false;
                break;
            }
            // settings only the Advanced tab edits sit apart from the flags proper
            h.subtitle = advanced ? "Advanced Seed Options" : "Flags"
            return h
        case "logicModes":
            subtitle = "Logic Modes"
            let modifiedMode = option.includes('*');
            option = option.replace('*', '');
            switch(option.toLowerCase()) {
                case "casual":
                    title =  "Casual" 
                    lines = [
                        "Casual is the easiest logic mode, intended and recommended for players who have never done a speedrun of Ori.",
                        "This difficulty mode does not require the use of glitches or creative use of skills.",
                        "Recommended for people who played Ori casually and are looking to try out the randomizer."
                    ]
                    break;
                case "standard":
                    title = "Standard"
                    lines = [ 
                        "Standard is the default randomizer logic mode, intended for users who are familiar with Ori movement and basic speedrunning tech. The community weekly races use this logic mode.", 
                        "Recommended for players who have speedrun Ori before, or have played Casual seeds and want something a bit more complicated."
                    ]
                    break;
                case "expert":                        
                    title = "Expert"
                    lines = [
                        "Expert is far more difficult than Standard. It can require tedious, more difficult, and more annoying techniques, including several pieces of area-specific knowledge.", 
                        "Recommended for experienced Ori Randomizer players."
                    ]
                    break;
                case "master":
                    title = "Master"
                    lines = [
                        "Master is even more difficult than Expert, and is only recommended for players looking to push the game (and their sanity) to the limit.",
                        (<span>Master seeds frequently require several extremely difficult and obscure tricks, including iceless, some very long double bash chains, and some <i>truly awful</i> lures. <b>Not for the feint of heart.</b></span>), 
                        "Selecting this logic mode via the dropdown will set the path difficulty to Hard and enable the Starved variation; the \"Randomize!\" button will not necessarily do this."
                    ]
                    break;
                case "glitched":
                    title = "Glitched"
                    lines = [ 
                        "Glitched is a logic mode designed for those familiar with Ori's numerous glitches. It includes every logic path that Expert does, and adds new ones requiring knowledge of the game's various out-of-bounds tricks and other unsafe paths.",
                        "This logic mode also contains paths that require timed level-ups, farming for ability points, and various tricks that potentially softlock your save file (or the game) if done incorrectly. Back up your saves!",
                        "Recommended only for those familiar with (at minimium) one of Ori's OOB-heavy categories, such as Reverse Event Order or All Dungeons.",
                        "Selecting this logic mode will set the path difficulty to Hard; the \"Randomize!\" button will not necessarily do this.",
                    ]
                    break;
                case "custom":
                    title = "Custom"
                    lines = [ 
                        "Custom is the Logic Mode for any user-specified set of logic paths.",
                    ]
                    break;
                default:
                    if(option.toLowerCase().startsWith("custom")) {
                        title = "Custom"
                        lines = [ 
                            "Custom is the Logic Mode for any user-specified set of logic paths.",
                        ]
                        break;                            
                    } 
                    match = false;
                    break;
            }
            if(modifiedMode)
                lines.push("Note: Some some logic paths have been removed from this preset because they conflict with 1 or more variations.")
            if(match) 
                lines.push("For more detailed info about Logic Modes, check out the help sections inside the Logic Paths tab")
            break;
        case "goalModes":
            subtitle = "Goal Modes"
            switch(option) {
                case "None":
                    title = "None"
                    lines = [
                        "Selecting this option creates a seed with no Goal Mode, allowing the game to be completed once enough skills (and the Sunstone) are acquired.",
                        "Playing with no goal mode is not recommended."
                    ]
                    break;
                case "Multiple":
                    title = "Multiple"
                    lines = [
                        "You have multiple goal modes selected. Check out the Advanced Tab for more info."
                    ]
                    break;
                case "ForceTrees":
                    title = "Force Trees"
                    lines = [
                        "The Force Trees Goal Mode requires players to visit all ten skill trees before completing the game. As a side-effect, it makes Ginso Tree access mandatory, as the Bash tree cannot be reached without it.", 
                        "Force Trees is the default Goal Mode, and is a good starting point for new players.",
                    ]
                    break;
                case "ForceMaps":
                    title = "Force Maps"
                    lines = [
                        "The Force Maps Goal Mode requires that you turn in all 9 mapstones before finishing the game. As a side-effect, it makes Forlorn Ruins access mandatory.",
                        "Force Maps is recommended for players looking for something new to try, and for cartographers everywhere."
                    ]
                    break;
                case "WorldTour":
                    title = "World Tour"
                    lines = [
                        "The World Tour Goal Mode selects 8 zones at random, and places a Relic in a random location in each of those zones. Relics are special pickups with unique flavor text, and collecting all 8 of them is required to access the final escape.",
                        "You can learn which zones contain Relics and check what Relics you have already collected by pressing alt+4, configurable via RandomizerKeybindings.txt.",
                        "World Tour is intended for players who wish to see more of the game world, including less-visited zones like Forlorn and Horu, and can be played with any Key Mode, through Shards is recommended. You can configure the number of Relics (1-11, default 8) in the Advanced Tab of the seed generator."
                    ]
                    break;
                case "WarmthFrags":
                    title = "Warmth Fragments"
                    lines = [
                        "The Warmth Fragments Goal Mode scatters a large number of warmth fragments (default 30) across the entire map. Players must collect a certain number of those fragments (default 20) to access the final escape.",
                        "The total number of fragments, as well as the number of 'extra' (non-required) fragments, can be configured in the Advanced Tab of the seed generator.",
                        "Warmth Fragments is recommended for players who like exploring and efficiently checking large numbers of pickups in an unstructured manner, and plays well with most Key Modes, including Free."
                    ]
                    break;
                case "Bingo":
                    title = "Bingo"
                    lines = [
                        "The Bingo Goal mode is a completely different way of playing the Ori Randomizer. Instead of trying to beat the game, players must complete objectives on a randomly-generated bingo card",
                        "This goal mode is not recommended for newer players due to the game knowledge that tends to be required, and is much easier with 2 monitors. If you're interested in trying it but unsure how it works, please join the discord and ask about it there!"
                    ]
                    break;
                default:
                    match = false;
                    break;
            }
            break;
        case "variations":
            subtitle = "Variations"
            switch(option) {
                case "Enhanced":
                    title = "Enhanced";
                    lines = [
                        "Enhanced Mode gives you enhanced versions of all of the skills, and Clean Water, when you collect them. Enhanced skills have powerful and fun new behaviors that might drastically change how you play! In addition, Sein is back and she has things to say, some of which may actually be useful!",
                        "Enhanced Mode was originally released as an April Fools mode for the 10th Oriversary, but is available for play any time you like.",
                        "Note: Enhanced skills automatically give you a bonus skill which you can use to toggle enhanced effects off/on, just in case!"
                    ];
                    break;
                case "Starved":
                    title = "Starved"
                    lines = [
                        "The Starved variation reduces the probability that players will be given skill pickups, unless one is needed to proceed. This tends to create more linear seeds, where each skill gives access to the area or areas where the next skill or important item will be found.",
                        "Note that the Balanced fill algorithm can interfere with Starved.",
                        "Recommended for everyone at least once, and for players who enjoy more linear pathing or constrained situations. "
                    ]
                    break;
                case "TPStarved":
                    title = "TPStarved"
                    lines = [
                        "The TPStarved variation is a new setting that reduces the probability that players will be given teleporter pickups in the early game. It also reduces the probability that teleporter paths are chosen when the seed generator is picking progression paths. This tends to create seeds that open up more slowly, and reduce the frequency of forced early dungeon-teleporter usage.",
                        "Recommended for players who want teleporters in their item pool but would prefer to avoid finding too many of them early on.",
                        "See also the Buried placements in the Advanced tab: a customizable version of this effect with a hard guarantee instead of lowered probabilities."
                    ]
                    break;
                case "WallStarved":
                    title = "WallStarved"
                    lines = [
                        "The WallStarved variation is a new setting that reduces the probability that players will be given wall interaction skills (Wall Jump and Climb) in the first 40 pickups. It also reduces the probability that these pickups are chosen when the seed generator is picking progression paths. This usually forces the seed generator to place powerful skills more early on.",
                        "Recommended for players who prefer seeds that are very likely to have powerful skills like Bash and Charge Jump very early on.",
                        "See also the Buried placements in the Advanced tab: a customizable version of this effect with a hard guarantee instead of lowered probabilities."
                    ]
                    break;
                case "GrenadeStarved":
                    title = "GrenadeStarved"
                    lines = [
                        "The GrenadeStarved variation is a new setting that dramatically reduces the probability that players will find Grenade in the first 60 pickups. It also reduces the probability that grenade is chosen when the seed generator is picking progression paths.",
                        "Recommended for players looking to reduce the likelihood of seeds where Bash+Grenade is the early-game movement option.",
                        "See also the Buried placements in the Advanced tab: a customizable version of this effect with a hard guarantee instead of lowered probabilities."
                    ]
                    break;
                case "Race":
                    title = "Race"
                    lines = [
                        "Race flag for tourney races."
                    ]
                    break;
                case "GoalModeFinish":
                    title = "Skip Final Escape"
                    lines = [
                        "The Skip Final Escape variation removes the need for players to complete the Mount Horu final escape.", 
                        "Upon finishing their selected goal mode (or goal modes, if more than one is picked), players will recieve a special bonus skill, which can be activated at any time to warp to the credits.",
                        "Note: Bingo already has this functionality built-in."
                    ]
                    break;
                case "Hard":
                    title = "Hard Mode"
                    lines = [
                        "The Hard Mode variation removes all health cells and all but 3 energy cells from the pool of available items, capping your health at 3 and energy at 4 for the entire seed. Additionally, it removes all bonus pickups from the pickup pool.",
                        "Due to these restrictions, it is incompatible with logic paths that require taking 3 or more damage (standard-dboost, expert-dboost, master-dboost), and the Extra Bonus Pickups variation.",
                        "Recommended for people who hate feeling safe and like to live on the edge."
                    ]
                    extras.push(UntestedWarning);
                    break;
                case "OHKO":
                    title = "One-Hit KO"
                    lines = [
                        "The One-Hit KO variation causes any amount of damage Ori takes to be instantly lethal. It is incompatible with all logic paths that require damage boosts.",
                        "Recommended for anyone who really enjoys the sound Ori makes when dying."
                    ]
                    extras.push(UntestedWarning);
                    break;
                case "0XP":
                    title = "0 Experience"
                    lines = [
                        "Inspired by the incredibly unpopular 0 XP speedrunning category, the 0 Experience variation prevents Ori from ever gaining levels or acquiring experience. Experience dropped by enemies will do nothing.",
                        "Recommended for anyone who watched a 0 XP run and thought it seemed fun."
                    ]
                    extras.push(UntestedWarning);
                    break;
                case "InLogicWarps":
                    title = "In-Logic Bonus Warps"
                    lines = [
                        "Using Bonus Warps is considered in-logic, and may be required to beat the seed!",
                        "Selecting this variation will automatically add 4-8 warps to the current item pool, if it doesn't already contain some.",
                        "Recommended for experienced players who want to experience strange and unusual progression paths.",
                    ]
                    break;
                case "Entrance":
                    title = "Entrance Shuffle"
                    lines = [
                        "The Entrance Shuffle variation remaps each door (the dungeon entrances and the 8 Horu side rooms) in the game to go to another door instead.",
                        "Recommended for anyone who likes being confused, or is interested in spending more time in Horu than usually necessary."
                    ]
                    extras.push((<CardText className="border m-2 p-2"><i>
                        NOTE: Dungeon keys only open their own dungeon's front door. Logic may expect you to use a dungeon's teleporter without its key.</i>
                        </CardText>)
                        )
                    break;
                case "BonusPickups":
                    title = "More Bonus Pickups"
                    lines = [
                        "More Bonus Pickups introduces several new bonus pickups not normally found in the randomizer, including some new activateable skills.",
                        "Note: The default bindings for bonus skills are Alt+Q to swap between them, and Alt+Mouse1 to activate them. These bindings can be changed in the RandomizerRebinding.txt file.",
                        'Note: The "ExtremeSpeed" and "Gravity Swap" pickups are toggleable: activating them will turn them on, and cost energy over time. They will automatically turn off if you run out of energy.',
                        "Recommended for people interested in trying out some cool and probably pretty overpowered pickups."
                    ]
                    break;
                case "DoubleSkills":
                    title = "Extra Copies"
                    lines = [
                        "The Extra Copies variation adds an extra copy of most skills and world events (though not the dungeon keys) to the item pool, causing 2 of each of these items to be placed on the map.",
                        "Recommended to reduce the frustration inherent in searching for one specific item. Combos well with Key Mode: Free."
                    ]
                    break;
                case "StrictMapstones":
                    title = "Strict Mapstones"
                    lines = [
                        "The Strict Mapstones variation forces the seed generator to place a mapstone for every reachable mapstone pedestal.",
                        "This variation represents the pre-3.0 default behavior, and is not generally recommended due to how predictable it makes early game mapstone placements."
                    ]
                    break;
                case "ClosedDungeons":
                    title = "Closed Dungeons"
                    lines = [
                        "The Closed Dungeons variation reverts several changes made in version 3.0 that made the dungeons more accessible. These changes were: ",
                        (<ul>
                            <li>Keystone doors can be opened from both sides</li>
                            <li>Horu and Ginso Teleporters have been added to the item pool</li>
                            <li>Horu starts with the lava already drained, allowing TP access to the entire dungeon</li>
                            <li>The second Ginso miniboss room has both lower doors opened by default, allowing TP access to most of the dungeon. (The lowest two pickups are blocked by the first miniboss)</li>
                        </ul>),
                        "Enabling this variation will disable all of the above!",
                        "This variation exists primarily for legacy reasons and is not recommended for normal use."
                    ]
                    break;
                case "OpenWorld":
                    title = "Open World"
                    lines = [
                        "The Open World variation makes a few impactful changes to the state of the world, with the primary intent of making more areas reachable earlier, especially the left side of the map. These changes are:",
                        (<ul>
                            <li>The first Keystone door in the Sunken Glades area starts open</li>
                            <li>The two doors into Valley of the Wind from the "Valley Entry" room (immediately left of the Spirit Tree) start out open</li>
                            <li>The Valley "killplane" has been removed (Kuro will no longer autokill players passing through the main Valley room)</li>
                        </ul>),
                        "Recommended for players who are familiar with the randomizer and looking for more varied and challenging seeds."
                    ]
                    break;
                case "StompTriggers":
                    title = "Legacy Kuro Behavior"
                    lines = [
                        "The Legacy Kuro Behavior variation reverts to the vanilla and pre-3.0 randomizer behavior for the Kuro kill plane in Valley and the Kuro cutscene in Hollow Grove. Both of these will only exist once you've acquired the Stomp skill.",
                        "It also keeps Kuro's hide-and-seek after the Forlorn escape, which other seeds skip.",
                        "This variation will be overridden if you select Open World, which removes the killplane and cutscene completely.",
                        "This variation exists primarily for legacy reasons and is not recommended for normal use."
                    ]
                    break;
                case "EnemyRando":
                    title = "Enemy Rando"
                    lines = [
                        "The Enemy Rando variation swaps most enemies in the game with other enemies, with some minor accommodations made for logic and sanity",
                        "Click the arrow next to the Enemy Rando variation button to select the Standard, Mild, or Chaos presets, or use the Advanced tab to customize further.",
                        "Logic follows the enemies each seed rolls, and lure paths only count when the enemy they need is there. (Enemy Rando logic support is in beta. Please report any suspected logic bugs in one of our discords.)",
                        "Recommended for players who want a much weirder Ori rando experience."
                    ]
                    break;
                case "Keysanity":
                    title = "Keysanity"
                    lines = [
                        "Inspired by the ALTTP setting of the same name, Keysanity removes keystones from the item pool and replaces them with door-specific keystones for each door!",
                        "Interacting with a keystone door will give you a zone hint for each uncollected keystone for that door. Happy hunting!",
                        "In this mode, keyduping is not possible, keystone doors tend to be a pretty big obstacle, and seeds tend to take a lot longer to complete.",
                        "However, it is not possible to even theoretically softlock yourself by spending keystones incorrectly. So there is that.",
                        "Recommended for players who want to spend less time in Spirit Caverns. At any cost."
                    ]
                    break;
                default:
                    match = false;
                    break;
            }
            break;
        case "seedTab":
            subtitle  = "Seed Info"
            let multi = false;
            if(option.endsWith("Multi"))
            {
                multi = true;
                option = option.slice(0, option.length - 5);
            }
            let aux = option.endsWith("Aux")
            if(aux)
                option = option.replace("Aux","")
            
            switch(option) {
                case "playerPanel":
                    title = "Player ID"
                    lines = ["This box indicates the player number and map icon color associated with each seed."]
                    if(multi)
                    {
                        lines = lines.concat("Decide among your fellow players who gets what player number, and make sure each seed is accounted for.",
                                             "Remember to send your fellow players the URL to the current page so they can get their seeds!")
                    } else {
                        lines.push("In single player games, the player number is always 1, and the map icon is always blue.")
                    }
                break;
                case "openBingoBoard":
                    title = "Open Bingo Board"
                    lines = [
                        "Click here to open the bingo board creation page (or the bingo board, if it has already been created)",
                        "Once you create the bingo board, you will be able to download seeds from that page."
                    ]

                break;
                case "downloadButton":
                    title = "Download Seed"
                    lines = [
                        "Click here to download your seed file.",
                        "Once downloaded, move or copy the randomizer.bfr file into your OriDE folder. (It should be named randomizer.bfr and be in the same folder as OriDE.exe)"
                    ]
                    if(multi)
                        lines.push("Remember to send your fellow players the URL to the current page so they can get their seeds!")
                break;
                case "downloadButtonAp":
                    title = "Download Seed"
                    lines = [
                        "Click here to download your seed file.",
                        "Once downloaded, move or copy the randomizer.bfr file into your OriDE folder. (It should be named randomizer.bfr and be in the same folder as OriDE.exe)",
                        "It's best to connect the Archipelago room below BEFORE handing seeds out: a seed downloaded first will call every Archipelago find \"AP Item #N\". (It's safe to redownload the seed file after joining.)",
                    ]
                break;
                case "playButton":
                    title = "Play Seed"
                    lines = [
                        (<span>Click here to play the seed via the <a href="/faq?g=app">Rando App</a>.</span>),
                    ]
                    if(multi)
                        lines.push("Remember to send your fellow players the URL to the current page so they can get their seeds!")
                    break;
                case "apSetup":
                    title = "Archipelago Setup"
                    lines = [
                        "Setup instructions: install the apworld, get the YAMLs, generate and host the session in Archipelago, connect the room here, then download the seeds.",
                        "Only the person running the Archipelago session needs the apworld and the YAMLs. Everyone else just needs their own seed file from the row above.",
                    ]
                break;
                case "apworldDownload":
                    title = "Get apworld"
                    lines = [
                        "Downloads oride.apworld, the Archipelago world for Ori DE. Put it in your Archipelago install's custom_worlds folder (next to ArchipelagoLauncher.exe), and delete any older copy of it first.",
                        "Do not rename oride.apworld: Archipelago takes the world's name from the file name, so a renamed copy will not load.",
                        "Only the session host needs to follow these steps: other players do not run an Archipelago client at all."
                    ]
                break;
                case "apYaml":
                    title = "Get YAMLs"
                    lines = [
                        "Click here to download this game's Archipelago YAML file. It holds every world, so only the session host needs it.",
                        "Put it in Archipelago's Players folder alongside the YAMLs for any other games in the session.",
                        "Players still play from their seed file; the YAML is only used for session generation."
                    ]
                break;
                case "apConnect":
                    title = "Archipelago Room"
                    lines = [
                        "Paste the link to your Archipelago room's page, or enter the host and port it shows (like archipelago.gg:38281), plus the room password if it has one, then hit Connect.",
                        "The rando server joins the room on behalf of every world in this game and stays connected while players play; items flow both ways automatically.",
                        "Disconnect stops the bridge. Progress is remembered: reconnecting picks up where it left off (use Disconnect then Connect to move to a new room address)."
                    ]
                break;
                case "apStatus":
                    title = "Archipelago Status"
                    lines = [
                        "The bridge's view of the Archipelago room: connection status, the room address, and per-world progress.",
                        "Each world row shows its Archipelago slot name, how many items the room has sent it so far, how many of its checks the room has, how many of its Archipelago locations it can name, and whether it has finished its goal.",
                        "If the connection fails, the most recent error shows up here. The display refreshes every few seconds."
                    ]
                break;
                case "apAlerts":
                    title = "Alerts"
                    lines = [
                        "Get a browser notification when items from other players put new checks in logic for this world, while this page is open.",
                        "Needs a connection made with the room page's link."
                    ]
                break;
                case "apNames":
                    title = "Archipelago Item Names"
                    lines = [
                        "When a seed is generated, nobody knows yet what Archipelago's own randomizer put in each of this world's reserved locations, so the seed file calls them \"AP Item #1\", \"AP Item #2\", and so on.",
                        "The moment the bridge joins the room it asks what those locations really hold, and from then on downloaded seeds say things like \"Bash (Ori2)\" or \"Progressive Sword (Zelda)\" instead.",
                        "Seeds are baked when the game loads them, so anyone who downloaded before the room was connected keeps the placeholders: connect the room first, wait for every world to report its item names, then download the seeds again.",
                        "Names are cosmetic. A seed with placeholders plays exactly the same, and no item is ever lost by using one."
                    ]
                break;
                case "spoilerView":
                    title = "Open Spoiler"
                    lines = [
                        "Click here to open your spoiler in a new tab.",
                        "The spoiler contains a detailed report of what items are placed where, and the order in which the randomizer intended you to find them.",
                        "Don't be afraid to check your spoiler if you get stuck!"
                    ]
                break;
                case "noSpoilers":
                    title = "No Spoilers Available"
                    lines = [
                        "This seed has no text spoiler available! Consider loading it into the Logic Helper or using the tracking map's spoiler function."
                    ]
                break;
                case "spoilerMenu":
                    title = "Spoiler Options"
                    lines = [
                        "Switch between the full spoiler and a plain item list, or download it as a text file."
                    ]
                break;
                case "tracking":
                    title = "Web Tracking Features"
                    lines = [
                        "These tools are available because Web Tracking is enabled. Mouse over them for more info."
                    ]
                break;
                case "mapLink":
                    title = "Tracking Map"
                    lines = [
                        "The tracking map is a powerful tool designed to help players learn and get a feel for the logic while playing the game.",
                        "It provides a live-updating map that shows where Ori currently is and what pickups are currently considered in logic.",
                        "The tracking map can also be used as a visual spoiler, or as a coordination tool between multiple players in co-op games.",
                        "Using the tracking map is recommended for players with multiple monitors, especially those learning a new logic mode."
                    ]
                break;
                case "gameId":
                    title = "Game Id"
                    lines = ["Input this into the restreaming script for the player this is for to configure their tracking map"]
                break;
                case "histLink":
                    title = "Game Log"
                    lines = [
                        "The game log provides a list of important pickups found by each player in the game, as well as their location.",
                        "It can provide an easy at-a-glance check of what pickups have been already found, but is in general less useful than the tracking map."
                    ]
                break;
                case "flags":
                    title = "Flags"
                    lines = ["Each flag here represents some setting selected in the seed generation process. Mouse over each one to learn more."]
                break;
                default:
                    match = false;
                break;
            }
            if(aux && match)
            lines.push("Key Item Spoiler Mode: in this mode, the spoiler lists the locations of important items.")
            break;
        case "keyModes":
            subtitle = "Dungeon Key Modes"
            switch(option) {
                case "Shards":
                    title = "Shards"
                    lines = [
                        "In Shards, the dungeon keys are replaced with dungeon key shards. Each key has 5 shards on the map, but only 3 are needed to assemble the full key. Shards cannot generate within the dungeon they unlock.",
                        "To prevent dungeon teleporters from invalidating the shard hunt, the Forlorn, Horu, and Ginso teleporter pickups now require 2 shards of their respective dungeon keys before they activate.",
                        "Recommended for: experienced players, Co-op, and players who enjoy exploring and checking lots of pickups."
                    ]
                    break;
                case "Clues":
                    title = "Clues"
                    lines = [
                        "In Clues, the dungeon keys are placed randomly throughout the map. Every 3 skill trees you visit, the game will tell you which zone you can find one of the keys in. You can check your currently unlocked hints (as well as tree, mapstone, and overall progress) by pressing alt+p.",
                        (<span>Note: A map of the Zones is available <a target="_blank" rel="noopener noreferrer" href="https://i.imgur.com/lHgbqmI.jpg">here</a>.</span>),
                        "Recommended for: newer players, players who like exploring, but don't want to check every pickup"
                    ]
                    break;
                case "Limitkeys":
                    title = "Limitkeys"
                    lines = [
                        "In Limitkeys, the dungeon keys are placed randomly at one of the Skill Trees or World Event locations (the vanilla locations for the Water Vein, Gumon Seal, and Sunstone, Wind Restored at the start of the Forlorn Escape, and Clean Water at the end of the Ginso Escape.)",
                        "Recommended for: newer players, players who dislike hunting for dungeon keys once they have the skills they need."
                    ]
                    break;
                case "Free":
                    title = "Free"
                    lines = [
                        "As the name implies, Key Mode Free gives the player all 3 dungeon keys for free upon picking up the first energy.",
                        "Recommended for use with the Warmth Fragments and World Tour goal modes, or for anyone who would prefer to skip the Dungeon Key hunt."
                    ]
                    break;
                case "None":
                    title = "None"
                    lines = [
                        "In None, the dungeon keys are placed randomly throughout the map. No constraints or info is given to help find them.",
                        "Recommended for: masochists, people with too much free time."
                    ]
                    break;
                default:
                    match = false;
                    break;
            }
            break;
        case "multiplayerOptions":
            subtitle = "Multiplayer Options"
            switch (option) {
                case "playerCount":
                    title = "Player Count"
                    lines = [
                        "The number of players in the multiplayer game.",
                    ]
                    break;
                case "playerNames":
                    title = "Player Names"
                    lines = [
                        "Names each player in the game, instead of Player 1, Player 2, and so on. Leave one blank to keep the default.",
                        "Archipelago seeds use these to name their worlds, so the rest of the session sees them too.",
                        "If a logged-in user downloads a seed, their own name takes over that slot.",
                    ]
                    break;
                case "worldPresets":
                    title = "Each World's Rules"
                    lines = [
                        "Gives this world its own logic, keymode, variations, spawn and item pool.",
                        "Pick one of your presets from the dropdown, or paste a preset link someone sent you — you don't need a copy of their preset.",
                        "World 1 always plays the settings above; the others follow it unless you pick something else.",
                        "The preset is copied in when the seed is rolled, so editing it later won't change a seed you already made.",
                    ]
                    break;
                case "syncSeedType":
                    title = "Co-op Seed Generation Mode"
                    lines = [
                        "These options change how the randomizer builds co-op seeds.",
                        "Since some pickups in multiplayer seeds are shared, the seeds each player gets will be missing some of the shared pickups, to be granted when an ally finds it instead.",
                        "Cloned Seeds are made by generating one seed and then splitting up each shared item between players, while leaving the rest of the item the same for all players.",
                        "Mouse over the modes to learn more about them!"
                    ]
                    break;
                case "multiGameType":
                    title = "Multiplayer Game Type"
                    lines = [
                        "These options specify which kind of multiplayer game is generated.",
                        "A Multiworld game gives every player their own world, with everyone's items shuffled across all of them. Mouse over the mode to learn more!",
                        "A Co-op game creates different seeds for each player in the game (see the help for Seed Generation Modes for more info). Items in the selected Shared Item Categories will be shared between players when found.",
                        "A Race creates 1 copy of the generated seed for each player, each with a different player ID. This creates a map that can be used to watch all the players racing at once!",
                        "One player should generate the game and share the generated link or distribute the seeds to ensure all players are using the same seed.",
                    ]
                    break;
                case "Race":
                    title = "Race"
                    subtitle = "Multiplayer Game Types"
                    lines = [
                        "A Race creates 1 copy of the generated seed for each player, each with a different player ID. This creates a map that can be used to watch all the players racing at once!",
                        "One player should generate the game and share the generated link or distribute the seeds to ensure all players are using the same seed.",
                    ]
                    break;
                case "Co-op":
                    title = "Co-op"
                    subtitle = "Multiplayer Game Types"
                    lines = [
                        "In a Co-op game, every player gets a copy of the same seed, and the item categories selected below are shared: when any player finds a shared item, all players receive it.",
                        "Because the seeds are identical, Co-op works best when players can talk to each other and coordinate checking different areas. Bingo and Clues are great Goal and Dungeon Key Modes for Co-op.",
                        "Note: stacking shared items (Regeneration, Shards, Extra Double Jumps...) can be duplicated if multiple players collect them; enable Dedup Shared if this is not desired.",
                    ]
                    break;
                case "Multiworld":
                    title = "Multiworld"
                    subtitle = "Multiplayer Game Types"
                    lines = [
                        "In a Multiworld game, each player gets their own world with their own logic, but the items hidden in it are shuffled across every player's world: that Energy Cell in Hollow Grove might be yours, or it might belong to Player 3.",
                        "When you find another player's item, it is sent to them instantly (the pickup will tell you whose it was). Everything you need to finish your game exists somewhere, but some of it will be found by your allies in their worlds.",
                        "When a player finishes, every unfound item left in their world is automatically released to its owner, so nobody is stuck waiting on a fully-explored world.",
                        "Shared Item Categories work differently here than in Co-op: a shared category's items are generated once across ALL worlds (one Bash total, one Sunstone total...), and whoever finds one grants it to everyone. This mimics the old Seperate Seeds mode.",
                        "Recommended settings for 3+ players: keep Open World on and avoid Random Spawn. Closed or remote starts multiply across worlds -- with several tiny openings, most players begin the game waiting on someone else's finds. Raising the Balance Bias below helps a lot, but it can't fully rescue that combination.",
                    ]
                    break;
                case "Cloned Seeds":
                    title = "Cloned Seeds"
                    subtitle = "Co-op Seed Generation Modes"
                    lines = [
                        "Cloned Seeds are just single-player seeds that have shared items enabled. All items are in the same place, and stacking shared items (Regeneration, Shards, Extra Double Jumps...) can be duplicated if multiple players collect them.",
                        "Because Cloned Seeds are mostly identical, they are ideal for co-op games where all players can talk to each other, so that they can coordinate checking different areas. Bingo and Clues are great Goal and Dungeon Key Modes for Cloned Seeds.",
                    ]
                    break;
                case "mpWait":
                    title = "Synced Start"
                    lines = [
                        "Holds each player at the save select until everyone has picked Ready Up, then starts them all at once.",
                        "Players on an older randomizer start without waiting.",
                    ]
                    break;
                case "antiBkBias":
                    title = "Multiworld Balance Bias"
                    lines = [
                        "Controls how hard the generator works to keep every player's world supplied with reachable checks.",
                        "At 0.0 (the default), progression is placed with no regard for world balance: it is possible for one player to have very little to do for long stretches while other players hunt down their items.",
                        "At 1.0, the generator heavily biases progression placement towards whichever world currently has the fewest reachable checks, so all worlds tend to open up at a similar pace.",
                        "It also keeps openings local: until a world has around 15 checks in logic, that world's own progression is placed inside it whenever possible. At 1.0 everyone's first few unlocks play like a solo seed, instead of the whole lobby waiting on whoever holds the first key.",
                        "Higher values mean fewer long waits, but also a more predictable, less spiky game. Try 0.5 for a middle ground.",
                    ]
                    break;
                case "apMode":
                    title = "Archipelago"
                    lines = [
                        "Archipelago mode makes this Multiworld game part of an Archipelago session (archipelago.gg), a multi-game multiworld where every player can be playing a different randomized game.",
                        "Items in the selected Export Categories are handed to the Archipelago item pool: they can be found by any game in the session, and the locations that held them will contain other games' items instead. Everything else stays a normal Ori Multiworld.",
                        "The Seed tab will have a YAML download covering every world; the session host needs it to generate the Archipelago session.",
                        "With the Bingo goal, each player's board number is their Archipelago world, and winning the board completes it.",
                        "Note: a category cannot be both Shared and Exported; selecting one will deselect the other.",
                    ]
                    break;
                case "apDeathLink":
                    title = "Death Link"
                    lines = [
                        "With Death Link on, every death in this world kills everyone else in the session who has Death Link on, and every one of their deaths kills you.",
                        "Ori dies a lot. Turn this on knowing what you are asking of the rest of the room.",
                        "A death arriving while you are in a cutscene, a load, or the credits waits until you are back in control.",
                        "This is a property of the seed: it can't be turned on or off once the seed is rolled.",
                    ]
                    break;
                case "apDeathsPerLink":
                    title = "Deaths per Death Link"
                    lines = [
                        "Sends the room one Death Link per this many of your own deaths. At 1, every death goes out.",
                        "Deaths arriving from the room are unaffected and never count toward your next one.",
                    ]
                    break;
                case "Seperate Seeds":
                    title = "Seperate Seeds"
                    subtitle = "Co-op Seed Generation Modes"
                    lines = [
                        "Seperate Seeds are made by simulataneously generating a seed for each player in the game. Each shared item is only assigned to one player; once it becomes accessible for one player, it will be in the logic for both of them.",
                        "Because the seeds for each player are generated seperately, the progression paths of each player will be different, though they will at certain points rely on each other.",
                        "For Seperate Seeds, player communication is not as important, as no information gained by one player will be relevant to the others (besides informing them of shared pickups they have, which the game does already).",
                        "Seperate Seeds work best when individual shared items don't block progression for other players.",
                        "Recommended settings: Do not share skills (or teleporters), do share upgrades, world events, and misc, set the dungeon key mode to either Shards or Free, and set the Goal Mode to either Warmth Fragments or World Tour."
                    ]
                    break;
                default:
                    match = false;
                    break;
            }
        break;

        case "Shared Item Categories":
            subtitle = "Shared Item Categories"
            switch(option) {
                case "Teleporters":
                    title = "Share Teleporters"
                    lines = [
                        "With Share Teleporters enabled, when any player activates a teleporter (either via pickup or by walking over it), the game will unlock those teleporters for all other players.",
                        "Note: shared teleporters will be taken into account by the logic, so it is important to keep in mind what teleporters your allies have found.",
                        "Note: teleporters without associated pickups (Horu Fields, Lost Grove) cannot be shared by manual activation. (This is fine! They are kind of useless teleporters to share.)"
                    ]
                    break;
                case "Skills":
                    title = "Share Skills"
                    lines = [
                        "With Share Skills enabled, skills will be shared between players when found.",
                        "Skill sharing tends to make seeds go much faster, and makes it easier for players to split up and explore separate parts of the map."
                    ]
                    break;
                case "Misc":
                    title = "Share Miscellaneous Items"
                    lines = [
                        "With Share Misc enabled, Tree activation, World Tour Relics, and Keysanity keystones are shared between players.",
                        "Sharing tree / relic progression tends to generally reduce the amount of time an average co-op seed will take to complete."
                    ]
                    break;
                case "World Events":
                    title = "Share World Events"
                    lines = [
                        "With Share World Events enabled, the 3 Dungeon Keys (or shards thereof), Clean Water, Wind Restored, and Warmth Fragments will be shared between players when found.",
                        "Sharing World Events is recommended for every co-op game varient, though it is less interesting in certain Dungeon Key modes (*cough*limitkeys*cough*).",
                        "Note: Shards and Warmth Fragments are always deduped as though Dedup Shared were enabled."
                    ]
                    break;
                case "Upgrades":
                    title = "Share Upgrades"
                    lines = [
                        "With Share Upgrades enabled, all permenant upgrades (or bonuses) will be shared between players when found.",
                        "All upgrades besides Mega Health and Mega Energy are considered permenant upgrades, including everything unlocked by the 'More Bonus Pickups' variation.",
                    ]
                    break;
                case "Saves":
                    title = "Share Saves"
                    lines = [
                        "With Share Saves enabled, you can save at an ally's soul link just like it was yours.",
                    ]
                    break;
                case "Dedup":
                    title = "Dedup Shared"
                    lines= [
                        "With Dedup Shared enabled, stackable bonus pickups (Extra Double Jump, Regens, Skill Velocity, etc) will only grant one stack per item location.",
                        "(By default, players can gain up to 1 stack per player of any of these items, as long as each player collects their copy).",
                        "Dedup Shared has no effect on seeds without Share Upgrades enabled, because Shards, Warmth Fragments, and Keysanity keys are always deduped.",
                        "Note: this is both a very fun and very silly option to leave disabled with the bonus or bonus lite item pools."
                    ]
                    break;
                default:
                    match = false;
                    break;
            }
        break;

        case "AP Export Categories":
            subtitle = "Archipelago Export Categories"
            switch(option) {
                case "skills":
                    title = "Export Skills"
                    lines = [
                        "With Export Skills enabled, skills are put into the Archipelago item pool.",
                        "Exporting skills is enabled by default."
                    ]
                    break;
                case "teleporters":
                    title = "Export Teleporters"
                    lines = [
                        "With Export Teleporters enabled, teleporter and warp pickups are put into the Archipelago item pool.",
                        "Exporting teleporters is enabled by default."
                    ]
                    break;
                case "events":
                    title = "Export World Events"
                    lines = [
                        "With Export World Events enabled, the 3 Dungeon Keys (or shards thereof), Clean Water, Wind Restored, and Warmth Fragments are put into the Archipelago item pool.",
                        "Exporting world events is enabled by default."
                    ]
                    break;
                case "cells":
                    title = "Export Cells"
                    lines = [
                        "With Export Cells enabled, Health, Energy, and Ability Cells are put into Archipelago item pool.",
                        "Note: this is a lot of items."
                    ]
                    break;
                case "stones":
                    title = "Export Stones"
                    lines = [
                        "With Export Stones enabled, Keystones and Mapstones (or Keysanity zone keys, if Keysanity is on) are put into the Archipelago item pool.",
                        "Note: opening a door before its threshold is out-of-logic play and can in rare cases softlock your seed."
                    ]
                    break;
                case "upgrades":
                    title = "Export Upgrades"
                    lines = [
                        "With Export Upgrades enabled, bonus pickups (Attack Upgrade, Health Regeneration, Mega Health, the bonus skills, and friends) are put into the Archipelago item pool.",
                    ]
                    break;
                default:
                    match = false;
                    break;
            }
        break;
        case "advanced":
            subtitle = "Advanced Options"
            switch(option) {
                case "enemyRando":
                    title = "Enemy Rando"
                    lines = ["Settings for the Enemy Rando variation."]
                    break;
                case "enemyPool":
                    title = "Valid Enemy Types"
                    lines = ["Select the kinds of enemies that can replace enemies when randomizing.",
                    "Note that some enemy types have rules limiting when they can spawn - e.g. rhinos and banelings will only spawn on level or gently sloped ground, fliers replace other fliers."]
                    break;
                case "enemyKeep":
                    title = "Exempt Enemy Types"
                    lines = ["Any enemy types selected here will not be randomized."]
                    break;
                case "enemyHp":
                    title = "Health"
                    lines = ["Zone: an enemy's health scales with the zone it is placed in.",
                             "Vanilla: enemies have their vanilla health. (Not recommended).",
                             "Random: Zone, but with a random multiplier within the set range."]
                    break;
                case "enemyDmg":
                    title = "Damage"
                    lines = ["Zone: an enemy's damage scales with the zone it is placed in.",
                             "Vanilla: enemies deal their vanilla damage. (Not recommended).",
                             "Random: Zone, but with a random multiplier within the set range."]
                    break;
                case "enemyRespawn":
                    title = "Respawn"
                    lines = ["Vanilla: enemies respawn on their vanilla timers.",
                             "Random: vanilla timers with a random multiplier within the set range. (Minimum respawn time is 10s)."]
                    break;
                case "enemyArena":
                    title = "Minibosses"
                    lines = ["Whether or not to randomize the minibosses that must be defeated to open purple doors.",
                    "Rolled: randomize purple room enemies, with a few exceptions for sanity.",
                    "Vanilla: do not randomize minibosses."]
                    break;
                case "enemyPools":
                    title = "Pool Enemy Rando"
                    lines = ["Toggle this on to increase the variety of Nibel's aquatic fauna."]
                    break;
                case "enemyFish":
                    title = "Flying Fish"
                    lines = ["Pretty self-explanatory, as options go."]
                    break;
                case "enemyWalkers":
                    title = "Wall Walkers"
                    lines = ["Fronkeys and frogs may replace wall and ceiling slimes. (Don't worry, they've figured out how to climb.)"]
                    break;
                case "enemyCap":
                    title = "Shooter Cap"
                    lines = ["When enabled, limit the number of additional ranged enemies that can appear in a seed."]
                    break;
                case "legacyFlags":
                    title = "Legacy Flags"
                    lines = ["These flags revert various changes made by the randomizer over time.",
                            "None of them are recommended, but if for some reason you want them, they are here."]
                    break;
                case "spawnHCs":
                    title = "Starting Health"
                    lines = ["Change the amount of health you spawn with."]
                    break;
                case "spawnECs":
                title = "Starting Energy"
                lines = ["Change the amount of Energy you spawn with."]
                break;
                case "spawnSkills":
                    title = "Random Starting Skills"
                    lines = ["Spawn with this many random skills."]
                    break;
                case "spawnWeights":
                    title = "Spawn Weights"
                    lines = [
                        "Change the weights used for selecting the spawn in random spawn. Changing a weight to 0 makes it impossible to spawn there.",
                        "Note: Any provided value for Horu or Ginso will be ignored if the Closed Dungeons Variation is selected.",
                        "Note: Any provided value for Valley will be divided by 10 unless the Open Worlds Variation is selected.",
                        "Note: these values only are meaningful relative to each other; doubling all of them would have no effect."
                    ]
                    break;
                case "verbose":
                    title = "Verbose Spoilers"
                    lines = ["Show all pickups in spoilers (by default, Experience and Bonus pickups are filtered out)."]
                    break;    
                case "bingoDiff":
                    title = "Board Difficulty"
                    lines = ["How hard the goals on your board are. Each world can pick its own."]
                    break;
                case "bingoGoal":
                    title = "Win By"
                    lines = ["Lines counts rows, columns and diagonals. Squares counts any squares you finish, wherever they are."]
                    break;
                case "bingoSquares":
                    title = "Squares to Win"
                    lines = ["How many squares finish your board."]
                    break;
                case "bingoMeta":
                    title = "Meta Bingo"
                    lines = ["Adds squares that are about the rest of your board, like completing a symmetric pair."]
                    break;
                case "bingoDisc":
                    title = "Revealed Squares"
                    lines = ["Discovery mode: your board starts hidden except for this many squares, and more reveal as you finish them.",
                             "Zero shows the whole board from the start."]
                    break;
                case "bingoLines":
                    title = "Bingo Lines"
                    lines = ["Set the number of bingo lines to play for. Can also be adjusted on board generation"]
                    break;
                case "sense":
                    title = "Sense Triggers"
                    lines = [
                        "Use this field to trigger what pickups the sense ability can sense. The default value is EV+RB17+RB19+RB21+RB28+SK",
                        "To match an entire class of pickups, use the first 2 characters; to match a specific pickup, use the entire pickup code (no |)"
                    ]
                    break;
                case "pathDiff":
                    title = "Path Difficulty"
                    lines = [
                        "Path difficulty influences the likelihood that higher difficulty logic paths will be selected when the randomizer selects forced progression paths.",
                        "When set to Hard, paths from higher difficulty logic groups are far more likely to be selected. When set to easy, the opposite is true.",
                        "Path difficulty is set to Hard by default in the Master and Glitched logic modes. Leaving it set to normal is recommended otherwise."
                    ]
                    break;
                case "fragCount":
                    title = "Warmth Fragment Count"
                    lines = [
                        "Set the number of Warmth Fragments that appear on the map here. The more fragments there are, the easier they will be to find."
                    ]
                    break;
                case "fragRequired":
                    title = "Required Fragment Count"
                    lines = [
                        "Set the number of Warmth Fragments that are required to finish the game here.",
                        "The closer the required fragment count is to the total fragment count, the longer and more tedious the search for fragments becomes."
                    ]
                    break;
                case "relicCount":
                    title = "Relic Count"
                    lines = [
                        "Set the number of zones that will contain Relics here. There are 11 zones in total.",
                        "Note that numbers lower than 8 are not generally recommended."
                    ]
                    break;
                case "expPool":
                    title = "Experience Pool"
                    lines = [
                        "This number controls the total amount of experience that will be placed in the experience pickups throughout the game.",
                        "Regardless of the number of exp pickups, the total amount of EXP on the map will always be this number.",
                        "Change it only if you are interested in seeing how the game plays with more (or less) total experience available"
                    ]
                    break;
                case "fillAlg":
                    title = "Fill Algorithm"
                    lines = [
                        "Change the algorithm used to place items during seed generation here. At the moment, only two Fill Algorithms are available, Balanced and Legacy Fill"
                    ]
                    break;
                case "goalModes":
                    title = "Extra Goal Modes"
                    lines = [
                        "Use these buttons to add extra goal modes to your seed."
                    ]
                    break;
                case "fillAlgClassic":
                    title = "Legacy Fill Algorithm"
                    lines = [
                        "The Legacy fill algorithm places pickups throughout the world one at a time and mostly at random (though subject to logical constraints).",
                        "It is only recommended for players who are using the Starved flag and don't want to risk the Balanced algorithm interfering with this."
                    ]
                    break;
                case "fillAlgClassicMulti":
                    title = "Legacy Fill Algorithm"
                    lines = [
                        "The Legacy fill algorithm places pickups throughout the world one at a time and mostly at random (though subject to logical constraints).",
                        "It is only recommended for players who are using the Starved flag and don't want to risk the Balanced algorithm interfering with this.",
                        "It often can't finish a multiworld seed, and fails more often the more worlds there are. Generating may take a few tries, or none may work."
                    ]
                    break;
                case "fillAlgBalanced":
                    title = "Balanced Algorithm"
                    lines = [
                        "The Balanced fill algorithm is an improved version of the Legacy algorithm that insures a more balanced placement of progression items.", 
                        "It does this by swapping newly placed progression items with 'useless' (exp, bonus pickups, etc) items that were placed earlier, creating a more even distribution of skills and other progression items throughout the seed",
                        "Balanced is the default algorithm and recommended in most cases. However, the swaps it makes can result in easier or less linear Starved seeds, as skills can be made available earlier than the progression path originally intended."
                    ]
                    break;
                case "bingoSettings":
                    title = "Bingo Settings"
                    lines = [
                        "How your board is built and what finishes it.",
                        "In a multiworld every player who picked Bingo gets their own board, so these are yours: a preset assigned to another world brings theirs.",
                    ]
                    break;
                case "preplacement":
                    title = "Preplacements"
                    lines = [
                        "Preplacements let you put one or more items into your seed at specific locations.",
                        "Select a location using the left box and the item(s) to put there in the right box. (By default, all items go into a location. Add 'one of...' to the item list to instead pick one at random.)",
                        (<span>In addition to all the normal ones, the location selector accepts a few special locations:
                            <ul>
                                <li><code>Spawn With</code> grants items at the start of the seed</li>
                                <li>{EARLY_DESC}</li>
                                <li>{BURIED_DESC}</li>
                                <li><code>Box...</code> adds a box (see <a target="_blank" rel="noopener noreferrer" href={BOXES_TXT}>Boxes.txt</a>); click it to edit it. Logic ignores boxes, so an item a box gives stays in the item pool too.</li>
                            </ul></span>),
                        "Note that some Preplacements can increase the likelihood of seed generation errors and logically impossible ones (a Water Vein in Ginso, the Sunstone on Mapstone 9, Grenade at Valley Long Swim) will always fail to generate.",
                    ]
                    break;
                case "preplacementPaste":
                    title = "Paste Seed Lines"
                    lines = [
                        "Turns lines copied from a .bfr seed file into Preplacements: item lines go to their locations and BX lines become boxes.",
                        "Other lines, like the flag line, are skipped.",
                    ]
                    break;
                // whose: {who, preset} for the row's world
                case "mwPreplaceWorld":
                    title = "Multiworld Preplacements"
                    lines = [
                        "Use this dropdown to edit placements for different players.",
                        whose && whose.preset ? `${whose.who} also has the preset ${whose.preset} loaded: its Preplacements are added to the rows here.` : null,
                    ].filter(Boolean)
                    break;
                // whose: {spawn} for the row
                case "mwRecipient":
                    title = "Multiworld Item Recipient"
                    lines = [
                        "Use this dropdown to change which player gets the specified items.",
                        whose && whose.spawn ? (<i>(Spawn items can't be for other players.)</i>) : null,
                    ].filter(Boolean)
                    break;
                case "buriedPresets":
                    title = "Bury Items"
                    lines = [
                        "These buttons recreate the WallStarved, GrenadeStarved, and TPStarved variations using Buried placements, so you can see how burial works (and then tweak it!):",
                        "Walls buries Wall Jump and Climb until 50 locations are reachable. Grenade buries Grenade until 50. Teleporters buries the Grove, Swamp, Grotto, and Valley teleporters until 50, and the Forlorn, Sorrow, Ginso, and Horu teleporters until 100.",
                        "Each click just edits the placement rows above: you can change the depths, add or remove items, or bury anything else the same way by hand.",
                        "Unlike the old flags (which only lowered probabilities), burial is a hard guarantee: a buried item cannot enter the seed before its depth. The flags still exist and can be combined with burial if you want both.",
                    ]
                    break;
                case "cellFreq":
                    title = "Cell Frequency"
                    lines = [
                        "The Cell Frequency number is the maximum number of pickups that can be placed without adding at least 1 Health and Energy cell. Defaults: 20 for Casual, 40 for Standard, and 256 (disabled) for all other difficulties.",
                        "Lower numbers usually means easier access to health and energy, particularly early game. Numbers below 15 are not recommended.",
                        "The standard setting, 40, has minimal impact on most seeds, but can prevent extremely rare situations where most health and energy cells are unreachable for the majority of the seed."
                    ]
                    break;
                default:
                    match = false;
                    break;
            }
        break;
        case "itemPool":
            subtitle = "Item Pool Editor"
            switch(option) {
                case "deleteRow":
                    title = "Delete"
                    lines = [
                        "Use this button to remove all copies of a pickup from the item pool.",
                        "Note: removing some items from the pool (like health cells) will prevent some logic paths (like damage boost paths) from being chosen."
                    ]
                    break
                case "count":
                    title = "Count"
                    lines = [
                        "This field sets the minimum number of times this row's pickup will be placed in the seed.",
                    ]
                    break
                case "upTo":
                    title = "Maximum"
                    lines = [
                        "This field sets the maximum number of times this row's pickup will be placed in the seed. Leaving it set to the same number as the minimum results in that number always being chosen.",
                    ]
                    break;
                case "pickupSelectorDisabled":
                    title = "Pickup Selector (locked)"
                    lines = [
                        "This item cannot be modified or removed from the pool; at least some number of copies of this item are required for seed generation.",
                    ]
                    break;
                case "Standard":
                    title = "Standard"
                    subtitle = "Item Pool Presets"
                    lines = [
                        "The Standard item pool preset is the default and recommend item pool preset for most players, especially newer players.",
                        "It contains every teleporter, a decent selection of bonus pickups, and the default amount of Cells (Health, Energy, and Ability)",
                    ]
                    break;
                case "Hard":
                    title = "Hard"
                    subtitle = "Item Pool Presets"
                    lines = [
                        "The Hard item pool preset is a preset pool for people who like tedium and getting a lot of pickups with small amounts of Exp.",
                        "It contains no bonus pickups, no Health cells, and only 4 Energy Cells.",
                    ]
                    break;
                case "Extra Bonus":
                    title = "Extra Bonus"
                    subtitle = "Item Pool Presets"
                    lines = [
                        "The Extra Bonus item pool preset introduces several new bonus pickups not normally found in the randomizer, including some new activateable skills.",
                        "It also contains more copies of existing pickups; 2 more Attack Upgrades for a total of 5, and 1 more Extra Double Jump for a total of 2. Mega Health and Mega Energy pickups are not consumed on pickup.",
                        "Extra Double Jump, Skill Velocity Upgrade and Jump Upgrade get 3 more copies split randomly between them.",
                        "Lastly, it adds 4-8 warps, which are pickups that let you teleport to specific locations on the map. Once collected, you can use a warp by opening your teleport menu and selecting it.",
                        "Note: The default bindings for bonus skills are Alt+Q to swap between them, and Alt+Mouse1 to activate them. These bindings can be changed in the RandomizerRebinding.txt file.",
                        "Mouse over the individual rows to learn more about the bonus pickups!",
                        (<span>Check out the <a target="_blank" rel="noopener noreferrer"  href="/faq?g=bonus_pickups">bonus item glossary</a> for more info about the extra bonus items.</span>),
                    ]
                    break;
                case "Bonus Lite":
                    title = "Bonus Lite"
                    subtitle = "Item Pool Presets"
                    lines = [
                        "The Bonus Lite item pool preset contains a few new passive bonus pickups (2 Skill Velocity Upgrades, 2 Jump Upgrades, and 1 each of Health Drain, Energy Drain, and Underwater Skill Usage)",
                        "It also contains more copies of existing pickups; 2 more Attack Upgrades for a total of 5, and 1 more Extra Double Jump for a total of 2.",
                        "Extra Double Jump, Skill Velocity Upgrade and Jump Upgrade get 3 more copies split randomly between them.",
                        "Lastly, it adds 4-8 Warps, which are pickups that let you teleport to specific locations on the map. Once collected, you can use a warp by opening your teleport menu and selecting it.",
                        (<span>Check out the <a target="_blank" rel="noopener noreferrer"  href="/faq?g=bonus_pickups">bonus item glossary</a> for more info about the extra bonus items.</span>),
                    ]
                    break;
                case "Competitive":
                    title = "Competitive"
                    subtitle = "Item Pool Presets"
                    lines = [
                        "The Competitive item pool preset is a minor variant on the default item pool that was requested by players who dislike the variance that the Horu and Ginso teleporters at to Clues/ForceTrees seeds, especially in a race setting.",
                        "It contains almost all of the items in the Standard item pool, but removes the Horu and Ginso teleporters",
                        "This pool is only really recommended for people who are racing Clues/Forcetrees seeds and want to reduce seed variance."
                    ]
                    break;
                case "Custom":
                    title = "Custom"
                    subtitle = "Item Pool Presets"
                    lines = [
                        "Custom item pools are user-defined and can contain basically anything. However, they do need to have at least 4 energy cells for seeds to generate successfully",
                    ];
                    break;
                default:
                    if(bonuses[option]) {
                        let {name, desc} = bonuses[option]
                        title = `${name}`
                        subtitle = "Item Descriptions"
                        lines = desc
                    } else {
                        title = "Pickup Selector"
                        lines = [
                            "Use this box to select or modify an item being placed in the pickup pool. If you place multiple pickups into this box, all of them will be placed in the same location (or locations).",
                            "For example, if you add '10 experience' to the default 'Ability Cell' row, every Ability Cell pickup will also give 10 experience.",
                        ]
                        break;
                    }
                    break;
            }

        break;
        case "general":
            subtitle = "General Options"
            switch(option) {
                case "randomize":
                    title = "Randomizer Randomizer";
                    lines = [
                        "Tired of deciding what options to play with? Click this button to randomize the randomizer!",
                        "Randomizer randomization will give you a random logic preset, random keymode, random goal mode(s), random item pool, random variations, a random spawn setting (which could itself be Random Spawn), and will also randomize some behaviors in the advanced tab.",
                        "Note: the randomizer randomizer is seeded based your input seed string (the value in the bottom left textbox), if provided. Putting the same text in that box will result in the same settings.",
                        (<span><i>Some settings are more likely than others. The rando devs are not responsible for any bad times that may result from clicking this button. Please randomize responsibly.</i></span>)
                    ];
                    break;
                    case "randomizeDisabled":
                        title = "Randomizer Randomizer (Disabled)";
                        lines = [
                            "You have already randomized the randomizer with the current input seed string, and so this button is disabled because the result would be the same.",
                            "To re-randomize, delete or change the value in your seed input (bottom left textbox), then click this button."
                        ];
                        break;

                case "undoRedo":
                    title = "Undo and Redo";
                    lines = [
                        "Step back and forth through your settings changes. Whichever tab you were on comes back with them.",
                        "Typing in a box counts as one change, once you click away from it.",
                        "Ctrl+Z and Ctrl+Shift+Z also work."
                    ];
                    break;

                case "savedSettings":
                    subtitle = "Seedgen Presets"
                    title = "Presets"
                    lines = [
                        "Picking a preset fills the form in with its options, replacing what's there now.",
                        "\"Default\" is the settings the page starts with, and \"Last Seed\" is the ones you played most recently.",
                        "A preset leaves the multiplayer tab alone, so the same one works solo, in co-op, or as one world of a multiworld.",
                        "Italics mean you've changed something since loading. The pencil beside a preset describes, renames, shares or deletes it."
                    ]
                    break;
                case "savedSettingsDisabled":
                    subtitle = "Seedgen Presets"
                    title = "Presets"
                    lines = [
                        "Picking a preset fills the form in with its options.",
                        "\"Default\" is the settings the page starts with. Log in to save your own."
                    ]
                    break;
                case "updatePreset":
                    subtitle = "Seedgen Presets"
                    title = "Update Preset"
                    lines = ["Saves your current options over the preset you have loaded, keeping its name."]
                    break;
                case "updatePresetDisabled":
                    subtitle = "Seedgen Presets"
                    title = "Update Preset"
                    lines = ["Nothing has changed since you loaded this preset."]
                    break;
                case "copyPreset":
                    subtitle = "Seedgen Presets"
                    title = "Save As Preset"
                    lines = [
                        "Keeps the options you have now as a preset of your own, under a name you choose.",
                        "A preset gets a link you can hand to anyone, and opening it fills in their form to match."
                    ]
                    break;
                case "copyPresetDisabled":
                    subtitle = "Seedgen Presets"
                    title = "Save As Preset"
                    lines = ["Change something first, or log in, and you can keep it as a preset."]
                    break;
                case "logicModes":
                title = "Logic Modes"
                lines = [
                    "Logic modes are sets of logic paths tailored for specific play experiences. Changing the logic mode will have a major impact on seed difficulty.", 
                    "New players should start out with the Casual logic mode unless they are already familiar with the basics of Ori speedrunning.",
                    "Mouse over a logic mode in the dropdown to learn more about it."
                ]
                break;
                case "goalModes":
                    title = "Goal Modes"
                    lines = [
                        "Goal Modes are a special kind of Variation that limit access to the final escape until a secondary objective has been completed.",
                        "Goal Modes have a major impact on how the game is played. The most popular Goal Modes are Force Trees and World Tour.", 
                        "Mouse over a goal mode in the dropdown to learn more about it."
                    ]
                    break;
                case "spawnLoc":
                    title = "Spawn Location"
                    lines = [
                        "NEW: You can change where you start the game using the Spawn Location dropdown!",
                        "Select a Zone to start at the teleporter for that Zone.", 
                        "Select Random to spawn in a randomly chosen Zone.",
                        "Note: Some spawn locations are not compatible with some settings and will cause generator errors."
                    ]
                    break;
                    case "advanced":
                    title = "Advanced Options"
                    lines = [
                        "The Advanced Options tab contains a variety of settings for power users, including the ability to modify parameters for the World Tour and Warmth Fragments modes, and force seeds to start with specific pickups.",
                        "Mouse over the various options within to learn more.", 
                    ]
                    break;
                case "keyModes":
                    title = "Dungeon Key Modes"
                    lines = [
                        "Dungeon key modes change how the 3 dungeon keys (the Watervein, Gumon Seal, and Sunstone) are acquired. Since the Sunstone is always required, and the Water Vein is required by default (see Forcetrees under Goal Modes for more info), placement of the Dungeon Keys matters a fair bit.",
                        "New players should start with Clues or Free."
                    ]
                    break;
                case "seedTab":
                    title = "Seed Tab"
                    lines = [
                        "View and download your generated seed here!"
                    ]
                break;
                case "seedTabStale":
                    title = "Seed Tab"
                    lines = [
                        "View and download your generated seed here!",
                        "The settings have moved since this one was rolled. Generate again to match them."
                    ]
                break;
                case "itemPoolPreset":
                    title = "Item Pool Presets";
                    lines = [
                        "This option lets you select an Item Pool preset for your seed to use.",
                        "These presets change what items are placed in your seed, and can have a pretty big impact on your seed experience.",
                        "Hover over the individual options to learn more about each preset!",
                        "If you want more precise control over your item pool, check out the Customize Items tab below."
                    ];
                    break;
                case "customPool":
                    title = "Customize Items Tab"
                    lines = [
                        "The Customize Items tab allows users to further customize the contents of their item pool (the set of items placed by the randomizer) by manually adding / removing items.",
                        "Add 'one of...' to a row to add one of the items you add to it at random instead of all of them at once.",
                        "Note: selecting item pool presets has been moved to the main options above; you can find it below the Logic Mode selector, on the left."
                    ]
                    break;
                case "variations":
                    title = "Variations"
                    lines = [
                        "Variations introduce additional restrictions on how the game is played or how the seed is generated.",
                        "Note: Some variations are not compatible with certain logic paths."
                    ]
                    break;
                case "multiplayer":
                    title = "Multiplayer Options"
                    lines = [
                        "Enable Multiplayer and configure Multiplayer options with this tab."
                    ]
                    break;
                case "logicPaths":
                    title = "Logic Paths"
                    lines = [
                        "Logic paths are groups of rules that specify what areas and pickups Ori is expected to be able to get to under different circumstances.",
                        "By default, the enabled logic paths are set by selecting a logic mode. Adding or removing logic paths after that changes the mode to 'Custom'",
                        "Mouse over the logic path groups for more info."
                    ]
                    break;
                case "seed":
                    title = "Seed"
                    lines = [
                        "The Seed field is used as a starting point for the seed generator's pRNG. If left blank, a value will be auto-generated",
                        "If you use the same seed value and leave all the other options the same, you will get end up with the same randomizer.bfr file (though only for the same seed generator release)."
                    ]
                break;
                case "webTracking":
                    title = "Web Tracking"
                    lines = [
                        "With Web Tracking enabled, the randomizer will send updates to the server as you play the game. Seeds downloaded with Web Tracking enabled have a special Sync flag, which is used by the server to identify and track that game.",
                        "Web tracking does not collect or store any personal info. The only information the game sends to the server is Ori's current position, and the location and ID of collected pickups.",
                        "Web tracking is required for the Bingo Goal Mode, for the Map tracker to function properly, and for all multiplayer modes."
                    ]
                break;
                case "webTracking-locked":
                    title = "Web Tracking"
                    lines = [
                        "With Web Tracking enabled, the randomizer will send updates to the server as you play the game. Seeds downloaded with Web Tracking enabled have a special Sync flag, which is used by the server to identify and track that game.",
                        "Web tracking does not collect or store any personal info. The only information the game sends to the server is Ori's current position, and the location and ID of collected pickups.",
                        "Web tracking is required for the Bingo Goal Mode, for the Map tracker to function properly, and for all multiplayer modes.",
                        (<i>(Because you have selected one or more options that requires Web Tracking, it cannot currently be disabled)</i>)
                    ]
                break;
                case "generate":
                    title = "Generate Seed"
                    subtitle = ""
                    lines = [
                        "Click here to start building your seed! This may take several seconds."
                    ]
                break;
                case "generateMulti":
                    title = "Generate Seed"
                    subtitle = ""
                    lines = [
                        "Click here to start building your seeds! This may take several seconds."
                    ]
                break;
                case "seedBuilding":
                    title = "Generating..."
                    subtitle = ""
                    lines = [
                        "The server is building your seed now. This may take several seconds."
                    ]
                break;
                case "seedBuildingMulti":
                    title = "Generating..."
                    subtitle = ""
                    lines = [
                        "The server is building your seed now. This may take several seconds."
                    ]
                break;
                case "seedBuilt":
                    title = "Seed Generation Complete!"
                    subtitle = ""
                    lines = [
                        "Your seed is ready to download.",
                        "Tip: You can share your seed with anyone by sending them this page's current URL."
                    ]
                    break;
                case "seedBuiltBingo":
                    title = "Bingo Seed Generation Complete!"
                    subtitle = ""
                    lines = [
                        "The bingo board creation page should open in a new window. If it does not, click the buttons to the left to open it.",
                        "Once you create the bingo board, you will be able to download seeds from that page."
                    ]
                break;
                case "seedBuiltMulti":
                    title = "Multiplayer Seed Generation Complete!"
                    subtitle = ""
                    lines = [
                        "Your seeds are ready to download.",
                        "Send your fellow players this page's current URL so they can download their seeds.",
                        "Make sure everyone is using a different player number!"
                    ]
                break;
                default:
                    match = false;
                break;
            }
            break;
        case "logicPaths":
            subtitle = "Logic Paths"
            switch(option) {
                case "casual-core":
                    title = "Casual Core"
                    lines = [
                        (<span><b>Casual Core</b> logic paths are the basis of the casual preset and the randomizer logic as a whole. All of the intended mechanics taught by a casual playthrough are included, including bashing off of your thrown grenades and performing wall charge jumps.</span>),
                        "A small number of non-casual behaviors are also included, such as using Stomp to break some vertical barriers.",
                        (<span><b>Casual Core</b> paths are enabled by default in all logic presets, and cannot be disabled.</span>)
                    ]
                    break;
                case "casual-dboost":
                    title = "Casual Damage Boost"
                    lines = [
                        (<span><b>Casual Damage Boost</b> paths are the simplest type of damage boost. These paths may require you to take up to 2 damage. You won't be required to collect any underwater pickups, but you may be required to briefly swim through dirty water or cross a spike pit.</span>),
                        "Examples: boosting once on the spike wall near the Grenade tree to get the XP orb with only Charge Jump; using Climb instead of Wall Jump to reach the Double Jump tree; collecting the top-left keystone in Spirit Caverns without wall interaction.",
                        (<span><b>Casual Damage Boost</b> paths are generally very straightforward to perform, though they can be a little tricky if you're still at 3 HP.</span>),
                        "These paths are enabled by default in all logic presets, and are incompatible with the OHKO variation."
                    ]
                    break;
                case "standard-core":
                    title = "Standard Core"
                    lines = [
                        (<span><b>Standard Core</b> logic paths are the basis of the standard preset. These paths represent the tricks, tech, and knowledge that one might learn from doing speedruns of Ori DE.</span>),
                        "Tech that might be required includes bash glides, dash glides, and using wall charge jumps to break floors/ceilings. Some slightly precise jumps may also be required, such as reaching the Spirit Caverns ability cell using Double Jump and Wall Jump.",
                        (<span><b>Standard Core</b> paths don't require a high level of execution, nor do they require a high degree of area-specific knowledge, but they do require a higher degree of overall game knowledge than Casual paths.</span>),
                        "These paths are enabled by default in all logic presets except Casual."
                    ]
                    break;
                case "standard-lure":
                    title = "Standard Lure"
                    lines = [
                        (<span><b>Standard Lure</b> logic paths represent manipulating enemies to cross distances or drawing their projectiles in a particular way to help you reach pickups or locations that would otherwise not be accessible.</span>),
                        (<span>Examples: performing the all skills "fronkey walk" to bash up to the XP orb right of the start; using the baneling near the Horu Fields entrance to break the floor to get the health cell.</span>),
                        (<span><b>Standard Lure</b> paths may require some minor area-specific knowledge, but are generally not difficult to perform.</span>),
                        "These paths are enabled by default in all logic presets except Casual."
                    ]
                    break;
                case "standard-dboost":
                    title = "Standard Damage Boost"
                    lines = [
                        (<span><b>Standard Damage Boost</b> logic paths incorporate damage boosts of up to 3 damage, plus a few more difficult 1-2 damage boost paths. Underwater pickups are still not required, nor is any damage boosting in Misty Woods.</span>),
                        "Examples: collecting Ginso Tree keystones without Double Jump or Bash; collecting the health cell behind the 2-energy door in Moon Grotto with only Wall Jump; crossing the moat in death gauntlet with only Wall Jump or Climb.",
                        (<span><b>Standard Damage Boost</b> paths usually are not especially tricky to do, but may require some confidence jumping onto spikes that deal a lot of damage.</span>),
                        "These paths are enabled by default in all logic presets except Casual, and are incompatible with the OHKO variation."
                    ]
                    break;
                case "standard-abilities":
                    title = "Standard Abilities"
                    lines = [
                        (<span><b>Standard Abilities</b> logic paths incorporate use of the Air Dash ability. At least three ability cells will be provided before you're expected to make use of Air Dash.</span>),
                        "Examples: collecting Ginso Tree keystones without taking damage; accessing the area below the Moon Grotto teleporter.",
                        "These paths are enabled by default in all logic presets except Casual, and are incompatible with the 0 XP variation."
                    ]
                    break;
                case "expert-core":
                    title = "Expert Core"
                    lines = [
                        (<span><b>Expert Core</b> logic paths are the basis of the expert preset. These paths either require a notable amount of area-specific knowledge or a higher degree of execution than standard paths.</span>),
                        "Examples: juggling a frog up Sorrow Pass to get access to the Sunstone; passing through the crushing blocks in Blackroot without Dash; reaching the plant in Valley entry with only Wall Jump and Charge Flame.",
                        "These paths are enabled by default in the Expert, Master, and Glitched presets."
                    ]
                    break;
                case "expert-lure":
                    title = "Expert Lure"
                    lines = [
                        (<span><b>Expert Lure</b> logic paths represent more difficult enemy lures possibly involving multiple enemies or complex combinations of bash angles and other movement techniques.</span>),
                        (<span>Examples: performing the "Sorrow Bash" trick to enter Sorrow Pass using chained bashes on the birds at the top of Valley; bashing the frog near the upper Swamp entrance to use his projectiles to break your way in.</span>),
                        (<span><b>Expert Lure</b> paths require a fair bit of practice for most runners. Don't be afraid to ask for help on the Ori discord!</span>),
                        "These paths are enabled by default in the Expert, Master, and Glitched presets."
                    ]
                    break;
                case "expert-dboost":
                    title = "Expert Damage Boost"
                    lines = [
                        (<span><b>Expert Damage Boost</b> logic paths incorporate damage boosts of up to 6 damage. These could include swimming sequences with underwater pickups or damaging yourself repeatedly across spikes.</span>),
                        "Examples: getting to the Energy Cell in the main pool of Sunken Glades with 7 health; reaching the lower Swamp access in Moon Grotto using only Dash and 4 health; getting the underwater ability cell in Death Gauntlet with 4 health.",
                        "These paths are enabled by default in the Expert, Master, and Glitched presets."
                    ]
                    break;
                case "expert-abilities":
                    title = "Expert Abilities"
                    lines = [
                        (<span><b>Expert Abilities</b> logic paths incorporate use of the Charge Dash ability. These paths may also implicitly assume use of Air Dash. Six ability cells will be provided for these paths.</span>),
                        "Charge Dash can be expected to be used to break plants or cross long distances without losing height. You may also be expected to perform Rocket Jumps by quickly canceling an upwards Charge Dash with a jump input.",
                        "These paths are enabled by default in the Expert, Master, and Glitched presets."
                    ]
                    break;
                case "dbash":
                    title = "Double Bash"
                    lines = [
                        (<span><b>Double Bash</b> logic paths require performing one or more double bashes. Incredibly long sequences of double bashes are not included, but you may be expected to do up to five or six in a row.</span>),
                        "Examples: reaching the pickups above the water in the Spider Coves area with only Bash; navigating Horu Fields with only Bash; you get the idea.",
                        (<span>The randomizer has support for "free double bashes", which you can configure in RandomizerKeybindings.txt. This allows you to hold a specified button while releasing one Bash to get an automatic double bash.</span>),
                        (<span><b>Double Bash</b> paths are enabled by default in the Expert, Master, and Glitched presets.</span>)
                    ]
                    break;
                case "master-core":
                    title = "Master Core"
                    lines = [
                        (<span><b>Master Core</b> logic paths are the basis of the master preset. These paths require deep, thorough knowledge of the intricacies of each area of the game, as well as the ability to execute difficult strategies.</span>),
                        (<span>Examples: double bashing a spider shot from the bottom of Blackroot Burrows to break the floor to enter lower Blackroot; performing the "iceless" jump to reach the experience orb above the Hollow Grove map.</span>),
                        (<span><b>Master Core</b> paths may also require you to perform "double jump wall climbing", repeatedly jumping into and then turning away from a single wall to refresh your jumps to continue scaling it.</span>),
                        "These paths are only enabled by default in the Master preset."
                    ]
                    break;
                case "master-lure":
                    title = "Master Lure"
                    lines = [
                        (<span><b>Master Lure</b> logic paths represent the most difficult enemy lures, involving avoiding damaging environmental obstacles or maneuvering enemies through tight quarters.</span>),
                        "Examples: kiting a fronkey down to the Wall Jump tree area to Bash off of him to reach the pickups there; using a fronkey to break both barriers to reach the underwater cell in the main area of Hollow Grove.",
                        "These paths are only enabled by default in the Master preset."
                    ]
                    break;
                case "master-dboost":
                    title = "Master Damage Boost"
                    lines = [
                        (<span><b>Master Damage Boost</b> logic paths incorporate damage boosts of any amount. In addition, these paths may require the Ultra Defense ability. Twelve ability cells will be provided before Ultra Defense is expected.</span>),
                        "Examples: collecting all of the underwater pickups in Swamp with 7 health and Ultra Defense; getting from the Swamp keystone door to the Stomp tree with only Wall Jump and 12 health.",
                        "These paths are only enabled by default in the Master preset."
                    ]
                    break;
                case "master-abilities":
                    title = "Master Abilities"
                    lines = [
                        (<span><b>Master Abilities</b> logic paths incorporate use of the Triple Jump ability. These paths may also implicitly assume use of Air Dash and Charge Dash. Twelve ability cells will be provided for these paths.</span>),
                        "Examples: crossing Horu Fields with only Wall Jump, Double Jump, Dash, and the Triple Jump ability; reaching the ability cell in the outer Swamp mortar area with only Wall Jump, Double Jump, and the Triple Jump ability.",
                        "These paths are only enabled by default in the Master preset."
                    ]
                    break;
                case "gjump":
                    title = "Grenade Jump"
                    lines = [
                        (<span><b>Grenade Jump</b> logic paths incorporate use of grenade jumps, a trick in which you press Grenade one frame before performing a wall Charge Jump. These paths all require Climb, Charge Jump, and Grenade.</span>),
                        "Examples: crossing Horu Fields with grenade jumps; navigating the right side of Lost Grove without Bash; ascending from the Valley entrance to the main area of Valley (with some combination of Double Jump and damage boosts).",
                        "These paths are only enabled by default in the Master preset."
                    ]
                    break;
                case "glitched":
                    title = "Glitched"
                    lines = [
                        (<span><b>Glitched</b> logic paths incorporate the tricks which are disallowed by the common randomizer ruleset: clips, out of bounds, teleport anywhere, and warp displacement.</span>),
                        "Examples: Terra clipping from the Ginso Tree to Horu; warp displacing using the Swamp teleporter to reach the outer Swamp mortar ability cell; using the Blackroot boulder to clip into Moon Grotto.",
                        (<span>WARNING: many <b>Glitched</b> paths require spending ability points or other one-time tricks. Backing up your save early and often is heavily recommended.</span>),
                        "These paths are only enabled by default in the Glitched preset."
                    ]
                    break;
                case "timed-level":
                    title = "Timed Level"
                    lines = [
                        (<span><b>Timed Level</b> logic paths represent leveling up at specific places to obtain health and energy refills or damage otherwise unreachable enemies. These can require luck, careful planning, or a lot of farming.</span>),
                        (<span>Examples: the all skills "fronkey walk", using a timed level on a fronkey to enter death gauntlet with only 2 energy; leveling on the frog at the grenade basketball puzzle in Blackroot to kill the other frog to reach an ability cell.</span>),
                        "These paths are only enabled by default in the Glitched preset."
                    ]
                    break;
                case "insane":
                    title = "Insane"
                    lines = [
                        (<span><b>Insane</b> logic paths should not exist. They are a sign of the depths of depravity to which the randomizer developers have sunk.</span>),
                        (<span>Examples: completing the Ginso escape with nothing but Double Jump and Triple Jump; accessing the right Valley "bird stomp cell" by double bashing a baneling from lower Valley.</span>),
                        "WARNING: seriously, if you turn these on, you will regret it. Some of these might take you an hour just to execute once. They're HARD.",
                        "These paths are not enabled by default in any mode. We don't hate you that much."
                    ]
                    break;
                default:
                    match = false
                    break;
            }
            break;
        default:
            match = false;
            break;
    }
    if(!match && dev)
        console.log(`No help text for ${category}, ${option}`)
    return {lines: lines, title: title, subtitle: subtitle, extras: extras}
}

// The box's height only grows: a shrink reflows the page under the cursor and
// moves the hover target mid-hover.
class HelpBox extends React.Component {
    measure = (el) => {
        this.el = el
        this.applyRatchet()
    }
    componentDidUpdate() {
        this.applyRatchet()
    }
    applyRatchet = () => {
        if(!this.el) return
        HelpBox.minHeight = Math.max(HelpBox.minHeight, this.el.offsetHeight)
        this.el.style.minHeight = HelpBox.minHeight + "px"
    }
    render() {
        const {title, subtitle, lines, extras, preset, padding, style} = this.props
        return (
        <div ref={this.measure} style={{transition: "min-height 0.15s ease-out",
                                        maxHeight: "calc(100vh - 2rem)", overflowY: "auto"}}>
            <Card className={padding} style={style}><CardBody className={padding}>
                <CardTitle className="text-center">{title}</CardTitle>
                    <CardSubtitle className="p-1 text-center">{subtitle}</CardSubtitle>
                {lines}
                {extras}
                {preset ? (
                    <div>
                        <hr className="mt-2 mb-2" style={{opacity: 0.25}}/>
                        <CardText className="text-center mb-0"><small>Selected preset: <b>{preset.name}</b></small></CardText>
                        {preset.desc ? <CardText className="text-center font-italic mb-0"><small>{preset.desc}</small></CardText> : null}
                        {preset.flags ? <CardText className="text-center text-muted mb-0"><small>{preset.flags}</small></CardText> : null}
                    </div>
                ) : null}
            </CardBody></Card>
        </div>
        )
    }
}
HelpBox.minHeight = 0

export {getHelpContent, HelpBox};
