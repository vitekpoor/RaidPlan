Boss Sequence Alerts 1.9.0

NEW FROM JOURNAL (1.9.0)
- The "New" button now opens a Dungeon -> Boss -> Ability dropdown built
  from the game's Encounter Journal (current expansion dungeons), with
  ability icons. Picking an ability creates a sequence pre-filled with
  name ("Boss - Ability"), text match and spell ID.
- "Blank sequence" at the top of the menu keeps the old behavior for
  anything not in the journal (e.g. older-expansion M+ dungeons).

PARTY ANNOUNCE (1.8.0, reworked in 1.9.1)
- Per-sequence "Party msg" checkbox: when the alert appears, each ability
  is announced on its own line after a header line with the countdown.
- IMPORTANT (1.9.1): Blizzard blocks automated public chat from addons
  (ADDON_ACTION_BLOCKED) - real party chat can only be sent from a
  hardware click. The announce therefore prints in YOUR chat frame and is
  broadcast over the addon channel: party members who also run
  BossSequenceAlerts see it in their chat as "BSA <sender>: ...".
  Group members without the addon cannot receive it - no addon can do
  that anymore.
- The /bsa window itself is draggable since 1.7.x.

COUNTDOWN LINE (1.7.0)
- The first line of every alert is now a live countdown (stopwatch icon +
  seconds, updated 10x per second) until the ability's cast starts.
- When the countdown hits zero the timer line disappears and the ability
  list stays on screen for "Display sec" counted from the cast start
  (previously it counted from when the alert appeared).
- "Test next" simulates a cast landing "Warn (s)" from now, so the
  countdown can be previewed outside dungeons.

PRE-WARNING (1.6.0)
- Alerts now hook the BigWigs countdown BARS instead of the cast messages,
  so the text appears BEFORE the ability happens, not when the cast starts.
- New "Warn (s)" field (replaces Delay): how many seconds before the
  ability the alert should appear. Default 5.
- The alert text is left-aligned now, listing entries top to bottom from
  the anchor's left edge.
- Note: this relies on the LittleWigs module having a timer bar for the
  ability. If BigWigs itself shows a bar for it, the alert will work.
  If the boss delays a cast, BigWigs restarts the bar and the alert
  follows the new timer only if the restart happens before the warn
  window; timings within the window stay as scheduled.

ABILITY DROPDOWNS (1.5.0)
- Each cast row now has a "+" dropdown with externals/defensives from all
  13 classes (grouped by class, with spell icons). Pick up to 8 per cast.
- Selected abilities show as icon chips on the row; hover for the spell
  tooltip, click a chip to remove it.
- The alert shows the ability icons + names as a vertical list, one entry
  per line (custom text on the last line if any).
- The custom text field is still there (narrower) for notes like "use w/e
  we have"; old text-only sequences keep working unchanged.

ABILITY LIST PANEL (1.4.0)
- The /bsa window now has a left panel listing all saved boss encounter
  abilities. Click one to edit it; the selected entry is highlighted and
  disabled entries are grayed out with "(off)".
- New / Delete buttons sit under the list. Switching entries auto-saves
  the one you were editing.

ANCHOR & TEXT STYLE (1.3.0)
- Movable anchor: use "/bsa anchor" (or the "Unlock anchor" button in /bsa)
  to show a draggable placeholder. Drag it where you want, then "/bsa lock"
  or the "Lock anchor" button. The position is saved between sessions.
- Text style row in /bsa: font size (8-128), font face (Friz Quadrata,
  Arial Narrow, Skurri, Morpheus), outline (none/outline/thick) and text
  color via the standard color picker. Changes apply immediately.

This version adds an in-game editor and keeps the sequence counter per encounter.

MYTHIC+ SUPPORT (1.2.0)
- Hooks BigWigs through BigWigsLoader, so it works even though BigWigs core
  only loads on demand when you enter a dungeon.
- Alerts only trigger while a boss encounter is in progress, so LittleWigs
  trash warnings in Mythic+ no longer advance the cast counters.
- Counters reset on every boss pull (ENCOUNTER_START), after wipes/kills
  (ENCOUNTER_END), and when a new keystone begins (CHALLENGE_MODE_START).

REQUIREMENTS
- Retail WoW / Midnight
- BigWigs + the relevant LittleWigs module

INSTALL
Extract BossSequenceAlerts into:
World of Warcraft/_retail_/Interface/AddOns/

CONFIG
Type:
/bsa

The included Vexamus sequence is preloaded with:

1  Personals
2  Personals + Litany
3  Zephyr Conduit
4  Personals + Cocoon + Litany
5  AMZ
6  Personals + Litany
7  Personals
8  Zephyr Conduit + Litany
9  Personals + Cocoon
10 Personals + Darkness + Litany
11 Kill before - w/e we have

The editor has:
- Name
- Ability text match
- Spell ID
- Delay
- Display duration
- Up to 20 cast-specific texts
- Multiple sequences

IMPORTANT BIGWIGS MATCHING
The addon listens to the public BigWigs_Message callback. It can match by spell ID
when BigWigs supplies a numeric key, and it can also match by text using the
"Ability text match" field.

For Vexamus, both Spell ID 385981 and "Arcane Orb" are preconfigured.

TESTING
Use the "Test next" button in /bsa to cycle through your texts without entering a dungeon.

If the test works but the real ability does not trigger, open /bsa and make sure the
Ability text match exactly/partially matches the message BigWigs emits in your
language. The text matcher is case-insensitive and substring-based.

Commands:
/bsa        open editor
/bsa reset  reset all counters
/bsa hide   hide current alert
/bsa anchor unlock the alert text and drag it
/bsa lock   lock the alert text in place
/bsa test   show the next configured text

This addon deliberately does not use WeakAuras or combat-log scanning.
