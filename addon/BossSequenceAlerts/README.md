# Boss Sequence Alerts

WoW addon (retail, Midnight 12.1.x): shows a different text on every cast of a boss ability,
a few seconds before the cast. Typical use: a defensive / external cooldown rotation
("cast 1: personals, cast 2: Zephyr + Conduit, cast 3: AMZ …").

The addon has no boss data of its own. It listens to the timer bars of **BigWigs / LittleWigs**
and counts them per encounter, so it needs BigWigs (raids) or LittleWigs (dungeons) installed.

## Install

```bat
addon\install_bsa.bat
```

copies `addon\BossSequenceAlerts` into `_retail_\Interface\AddOns\BossSequenceAlerts`, then
`/reload` in game. Settings live in `WTF\Account\<acc>\SavedVariables\BossSequenceAlerts.lua`
and are kept across updates.

## In game

`/bsa` opens the editor (also `/bossseq`), as does the pocket-watch button on the minimap rim:
left click = editor, right click = show / hide the alert preview, drag = move it along the rim,
`/bsa minimap` hides / shows it.

- **Left panel** – the dungeons of the current Mythic+ rotation. Click a dungeon to unfold its
  bosses with the sequences configured for each; the green number is how many a dungeon has.
  Click a sequence to edit it. Click a boss (or its `+`) to add one: pick an ability from the
  Encounter Journal or a blank sequence. A sequence added this way only listens during that boss.
  **Other** holds sequences without a boss of the rotation (older dungeons, raids); *New blank*
  adds one there, *Delete* removes the selected sequence. Sequences saved by older versions are
  sorted under a boss by spell ID or by the "Boss - Ability" name.
- **Name / Ability text match / Spell ID** – how a BigWigs bar is recognized, see *Matching*.
- **Warn (s)** – how many seconds before the cast the alert appears. **Display sec** – how long
  it stays after the cast starts. **Enabled**, **Party msg** (see *Limits*).
- **Text style** – font size, face, outline, color; *Preview* shows the alert of the selected sequence (first configured cast, with a sample countdown) where it will appear; drag it to move the alert, press the button again to hide it.
- **Cast rows 1–20** – per cast up to 8 abilities picked from the `+` menu (defensives and
  externals of all classes, shown as icon + name) and a free custom text.
- **Test next** previews the next cast of the selected sequence, **Reset** clears the counters.

The alert is a list (one ability per line) with a live countdown line on top.

Commands: `/bsa`, `/bsa test`, `/bsa reset`, `/bsa hide`, `/bsa anchor`, `/bsa lock`, `/bsa minimap`.

## Presets from Warcraft Logs

`tools/bsa/wcl_defs.py` reads a Warcraft Logs report and shows, for every boss ability BigWigs has
a bar for, which defensives the group pressed on each cast (8 s before to 3 s after the cast
start, `--before` / `--after`):

```bat
python tools\bsa\wcl_defs.py BV19wgKxrnZ2dFj8
python tools\bsa\wcl_defs.py BV19wgKxrnZ2dFj8 --ability 1242860 --export
addon\install_bsa.bat
```

The spell id is enough (`--boss` only narrows the listing); with several pulls of a boss in one
report the pull with the most casts is used. `--export` stores the chosen ability as a preset (`tools/bsa/presets.json` →
`BossSequenceAlerts/Presets.lua`). On the next login the addon imports it as a sequence under
that boss, limited to that encounter. A re-export replaces the imported copy (your edits to it
are lost), a sequence you delete in game stays deleted, `--remove 3209:1242860` drops a preset.
Only spells of the addon's ability menu are recognized. Works for Mythic+ runs and raid fights;
needs the WCL API keys in `tools/flopik/flopik.config.json`.

## Matching

A bar belongs to a sequence when

- its BigWigs option key equals **Spell ID**, or
- its text contains **Ability text match** (case-insensitive substring).

BigWigs renames many abilities on the bar ("Mephitic Thrash" is shown as "Sweep"), so the
spell ID is the reliable one; the text match has to be what the bar actually says in your
client language. Cast-duration bars (`<Cast: …>`) are ignored.

Counting:

- Counters start at 1 on every pull (`ENCOUNTER_START`) and are cleared on wipe/kill and when a
  keystone starts. Bars outside an encounter (M+ trash) are ignored.
- BigWigs queues several casts at once (cast 1 in 20 s and cast 2 in 90 s are both announced on
  pull). Each bar is tracked by its text; cast numbers follow the expected cast time, not the
  order the bars arrive in.
- A bar restarted with the same text before its alert showed is the same cast, re-timed.
- A bar removed before its alert showed (phase change, cancelled timer) gives its number back.
- Paused / resumed bars pause and resume the alert.

## Limits of the 12.x client

- **Secret values.** During encounters the game hides most combat data from addons. BigWigs
  modules with *custom timers* (current raids and dungeons) send bars with a plain spell ID and
  text, and those work. For a boss without custom timers, or with BigWigs → Timeline timers set
  to anything other than the enhanced mode, BigWigs only forwards the Blizzard timeline event
  whose name is secret: such a bar cannot be matched and the addon says so once per session.
- **Party msg.** Addons cannot post real chat without a key press, and since 12.0 addon messages
  are locked down during boss encounters and Mythic+ runs. The announce therefore prints in your
  own chat frame; the broadcast to other BSA users only gets through outside of that lockdown.

## Changelog

- **2.10.2** – "Icon" box in the style row: size of the alert icons in pixels (empty = as tall as the text).
- **2.10.1** – "Test next" walks through what is actually planned (timeline: everything of the shown
  boss in fight order, row editor: the configured casts of the sequence), says in chat what it
  shows, and closes the preview first; before it silently showed nothing on empty casts.
- **2.10.0** – alert layout: "Icon + name" / "Icons only" and "Vertical" / "Horizontal" buttons in
  the text style row (the preview shows the result; a custom text keeps its own line).
- **2.9.2** – the minimap button is a standard LibDBIcon button when that library is loaded (BigWigs
  ships it), so MBB and other button collectors can take it; the own button is only a fallback.
- **2.9.1** – the window can be dragged wider (grip in the bottom right corner; the time axis
  stretches over the extra width), planned abilities of a cast are stacked under each other instead
  of one icon with a count; lanes grow with them, mouse wheel scrolls up/down (Shift: sideways).
- **2.9.0** – timeline view (default; "Row editor" button switches back): click a boss in the list
  to see all its abilities on one time axis, click a cast to assign abilities / text / another time
  (a sequence is created when needed). Top lane "By time": click anywhere to put abilities or text at
  that time after the pull, fired by a plain timer 5 s ahead. Red = planned again within its base
  cooldown, checked across all lanes. The boss `+` still adds a sequence from the journal.
- **2.8.0** – `Timers.lua`: cast times of every BigWigs-bar ability of the season's dungeon bosses,
  generated by `tools/bsa/wcl_timers.py REPORT...` from Warcraft Logs; any sequence of that boss and
  ability shows them. The time field of a cast row is editable (m:ss or seconds, yellow = typed by
  you, empty it to restore the pre-filled time).
- **2.7.0** – cast rows show when the cast happens after the pull (white = from the Warcraft Logs
  preset, blue = seen in your own last pull); an ability planned again before its base cooldown is
  over gets a red overlay, the tooltip says which earlier cast blocks it.
- **2.6.0** – presets: `tools/bsa/wcl_defs.py` turns defensive usage from a Warcraft Logs report into
  sequences the addon imports (`Presets.lua`).
- **2.5.1** – countdown line without the stopwatch icon.
- **2.5.0** – *Preview* button instead of *Unlock anchor*: shows the selected sequence's alert in place, draggable.
- **2.4.0** – left panel with icons: dungeon icons, boss portraits, ability icons, counts, tooltips.
- **2.3.2** – Earth Elemental in the shaman ability menu.
- **2.3.1** – *Trinkets* moved to the top of the ability menu; version shown in the window title.
- **2.3.0** – items in the ability menu (group *Trinkets*: Soulcoiler Ritual Vessel).
- **2.2.1** – Avenging Wrath in the paladin ability menu.
- **2.2.0** – left panel is a tree: Mythic+ season dungeons → bosses → their sequences; sequences
  created for a boss are limited to that encounter.
- **2.1.0** – minimap button (`/bsa minimap`).
- **2.0.1** – toc: `LittleWigs` removed from `OptionalDeps`. It is load-on-demand, and an optional
  dependency made the client load it at login before BigWigs_Core, which broke LittleWigs.
- **2.0.0** – moved into the RaidPlan repo; client 12.1.7: secret-value safe bar handling,
  per-bar tracking for timeline-driven BigWigs bars (queued casts, stop / pause / resume),
  color picker cancel restores the color, toc for 12.1.5 / 12.1.7 / 12.2.0.
- **1.9.x** – *New* from the Encounter Journal; party announce over the addon channel.
- **1.7.0** – live countdown line. **1.6.0** – pre-warning from BigWigs bars (*Warn (s)*).
- **1.5.0** – ability dropdowns per cast. **1.4.0** – ability list panel.
- **1.3.0** – movable anchor and text style. **1.2.0** – Mythic+ support via BigWigsLoader.
