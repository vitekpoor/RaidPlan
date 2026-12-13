#!/usr/bin/env python3
"""
raidplan.py — keep RaidPlan.io plans in sync with the guild roster sheet.

Two modes (full help: python raidplan.py --help):

1) Boss lineup sync (--boss, what update_plans.bat runs): reads the
   "Boss sestavy" tab of the wishlist spreadsheet (built by buildBossLineups
   in Roster/class_loot_dropdowns.gs; column headers "NN Boss"), compares the
   lineup with the player names in the plan (edit keys come from
   venomabyss_plans.txt next to this script), and renames players who dropped
   out of the lineup to their replacements (paired by roster role
   tank/heal/dps). Name spelling, class icons, SPEC icons and border colors
   are synced to the Roster tab for every marker. Saves the plan IN PLACE.
   Players it cannot pair are listed for manual placement/removal.

     python raidplan.py --boss 02                    # one boss
     python raidplan.py --boss 02 05                 # several
     python raidplan.py --boss all                   # every plan
     python raidplan.py --boss 02 --dry-run          # preview only
     python raidplan.py --boss 02 Gina-Houdy         # + swap two players'
                                                     #   places/assignments
     python raidplan.py --boss 02 Miky=Hase          # + explicit rename

2) Manual renames: takes a plan URL and a set of renames (Old=New),
   replaces the names in every marker and text label on every slide, syncs
   class icons/colors from the guild roster Google Sheet (cell fill color =
   WoW class color), and saves a clone (or the same plan in place when an
   edit link / --in-place is used).

     python raidplan.py <plan-url-or-code> "Old=New" ["Old2=New2" ...]
         [--sheet URL] [--gid N] [--name "Plan name"] [--dry-run] [--check]

3) Restore a backup (--restore): every in-place save first writes the
   untouched document to backup_<code>_rev<N>.json next to this script.
   --restore pushes such a file back to its plan (the current document is
   backed up first, so a restore can itself be undone).

     python raidplan.py --restore backup_<code>_rev37.json   # this file
     python raidplan.py --boss 02 --restore                  # newest backup
     python raidplan.py --boss 02 --restore rev35            # that revision
     python raidplan.py --restore <plan-url-or-code>         # newest backup
     python raidplan.py --list-backups                       # what is there

Swap separators:   A-B, A~B, A+B, A:B, "A x B", "A<->B"   (both directions)
Rename separators: Old=New, Old->New
Swaps/renames touch markers (incl. names inside assignment markers like
"T1 Gina"), text labels and all notes. Quote arguments with spaces or <>.

Names in notes: markers, notes, text labels and assignment markers all
carry the PLAYER name (Gina) — timeline.html turns them into the in-game
character names at NSRT export time, per the lineup ("Gina" -> Ejakulátorka,
"Houdy (Druid)" -> Tragicomix). Boss mode therefore rewrites every spelling
of a lineup player found in notes/texts (a character name, a typo like
"Ahaferos") to the Roster player name, and a renamed/swapped player's
mentions to the replacement's name; --chars-in-notes writes the boss's
character names into the plan instead. Only capitalised mentions are
touched, so prose words that double as names ("were", "global") stay.
Character names in plans are recognised as their player everywhere.

Spec icons: tank/heal roles map to their spec; "dps" maps to the class's DPS
spec (SPEC_BY_ROLE — guild default where a class has several, overridable per
player via an optional "Main spec" column in the Roster tab). Spec icons the
plan already uses for a player are kept/reused.
Mode 1 requires: openpyxl (pip install openpyxl); mode 2 has no extra deps.
"""

import argparse
import copy
import csv
import difflib
import io
import json
import os
import re
import sys
import textwrap
import unicodedata
import urllib.parse
import urllib.request

DEFAULT_SHEET = "https://docs.google.com/spreadsheets/d/1XwIuLB7o0kHDiViG9tVXF1Sk7ZBgvYqh3icINuNqFbE"
DEFAULT_GID = "384829141"

# Wishlist spreadsheet: holds the Roster tab (source of truth for players,
# classes, roles) and the Boss sestavy tab (who goes to which boss).
WISHLIST_ID = "1CUG3oyufoNs5CrY68WMJVVHLJz-52uFQMuOtv5q3ECI"
ROSTER_TAB = "Roster"
LINEUP_TAB = "Boss sestavy"
LINEUP_SIZE = 20
# Boss sestavy layout (must match class_loot_dropdowns.gs): headers "NN Boss"
# in row 1, slot rows labeled 1..20 in column A (rows are located by those
# labels — gviz drops empty rows, so absolute row numbers can't be trusted).
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# One plans file per RAID (boss numbers + view/edit links, gitignored): --raid picks it.
DEFAULT_RAID = "va"
PLANS_FILES = {"va": "venomabyss_plans.txt", "mf": "midnightfalls_plans.txt"}


def plans_file_for(raid):
    return os.path.join(SCRIPT_DIR, PLANS_FILES.get(raid, f"{raid}_plans.txt"))


DEFAULT_PLANS_FILE = plans_file_for(DEFAULT_RAID)
# Where in-place saves park the untouched document (and where --restore looks).
BACKUP_DIR = SCRIPT_DIR
BACKUP_RE = re.compile(r"^backup_([a-z0-9]+)_rev(\d+)\.json$")
# Document keys that make up a plan's content (what a save sends and what a
# restore compares).
DOC_KEYS = ("nodes", "steps", "header_notes_raw", "footer_notes_raw",
            "step_notes_raw", "single_note")

# Standard WoW class colors as used by the roster sheet cell fills.
CLASS_COLORS = {
    "warrior":     (0xC7, 0x9C, 0x6E),
    "paladin":     (0xF5, 0x8C, 0xBA),
    "hunter":      (0xAB, 0xD4, 0x73),
    "rogue":       (0xFF, 0xF5, 0x69),
    "priest":      (0xFF, 0xFF, 0xFF),
    "deathknight": (0xC4, 0x1F, 0x3B),
    "shaman":      (0x00, 0x70, 0xDE),
    "mage":        (0x69, 0xCC, 0xF0),
    "warlock":     (0x94, 0x82, 0xC9),
    "monk":        (0x00, 0xFF, 0x96),
    "druid":       (0xFF, 0x7D, 0x0A),
    "demonhunter": (0xA3, 0x30, 0xC9),
    "evoker":      (0x33, 0x93, 0x7F),
}
# Hex border colors RaidPlan puts on class markers (same palette).
CLASS_HEX = {cls: "#%02X%02X%02X" % rgb for cls, rgb in CLASS_COLORS.items()}

# Spec icon implied by (class, roster role). Roles are tank / heal / dps
# (the Roster tab), plus ranged / melee for the older roster sheet. Where a
# class has several DPS specs the "dps" entry is the guild's usual one —
# edit it here, or put the exact spec into the Roster tab's optional
# "Main spec" column (e.g. "fury", "frost") to override per player.
# Asset names are RaidPlan's (note their "marksmenship" spelling).
SPEC_BY_ROLE = {
    "deathknight": {"tank": "blood", "dps": "unholy"},
    "demonhunter": {"tank": "vengeance", "dps": "havoc"},
    "druid":       {"tank": "guardian", "heal": "restoration",
                    "dps": "balance", "ranged": "balance", "melee": "feral"},
    "evoker":      {"heal": "preservation", "dps": "devastation"},
    "hunter":      {"dps": "marksmenship", "melee": "survival"},
    "mage":        {"dps": "arcane"},
    "monk":        {"tank": "brewmaster", "heal": "mistweaver", "dps": "windwalker"},
    "paladin":     {"tank": "protection", "heal": "holy", "dps": "retribution"},
    "priest":      {"heal": "holy", "dps": "shadow"},
    "rogue":       {"dps": "subtlety"},
    "shaman":      {"heal": "restoration", "dps": "elemental",
                    "ranged": "elemental", "melee": "enhancement"},
    "warlock":     {"dps": "destruction"},
    "warrior":     {"tank": "protection", "dps": "arms"},
}
# Every spec icon RaidPlan hosts (game/wow/class/<class>_<spec>.png).
KNOWN_SPECS = {
    "deathknight": {"blood", "frost", "unholy"},
    "demonhunter": {"devourer", "havoc", "vengeance"},
    "druid":       {"balance", "feral", "guardian", "restoration"},
    "evoker":      {"augmentation", "devastation", "preservation"},
    "hunter":      {"beastmastery", "marksmenship", "survival"},
    "mage":        {"arcane", "fire", "frost"},
    "monk":        {"brewmaster", "mistweaver", "windwalker"},
    "paladin":     {"holy", "protection", "retribution"},
    "priest":      {"discipline", "holy", "shadow"},
    "rogue":       {"assassination", "outlaw", "subtlety"},
    "shaman":      {"elemental", "enhancement", "restoration"},
    "warlock":     {"affliction", "demonology", "destruction"},
    "warrior":     {"arms", "fury", "protection"},
}
SPEC_ALIASES = {"marksmanship": "marksmenship", "mm": "marksmenship",
                "bm": "beastmastery", "beast": "beastmastery",
                "beast_mastery": "beastmastery", "beast mastery": "beastmastery",
                "ww": "windwalker",
                "mw": "mistweaver", "bdk": "blood", "disc": "discipline",
                "resto": "restoration", "ret": "retribution", "prot": "protection",
                "veng": "vengeance", "aug": "augmentation", "dev": "devastation",
                "pres": "preservation", "destro": "destruction", "demo": "demonology",
                "aff": "affliction", "sub": "subtlety", "sin": "assassination",
                "enh": "enhancement", "ele": "elemental", "guard": "guardian"}

# (class, role) pairs where the role alone pins the DPS spec — everything
# else with a DPS role is a guild-default guess (reported after the run).
UNAMBIGUOUS_DPS = {("monk", "dps"), ("paladin", "dps"), ("priest", "dps"),
                   ("druid", "ranged"), ("druid", "melee"), ("shaman", "ranged"),
                   ("shaman", "melee"), ("hunter", "melee")}
ASSET_RE = re.compile(r"game/wow/class/([a-z]+)(?:_([a-z]+))?\.png")

# Where a spec stands in the raid — the lineup sync replaces a dropped player
# with a new one of the same position first (melee for melee, ranged for
# ranged ...), so the plan's positions and assignments change as little as
# possible. Every spec not listed here is a ranged DPS.
TANK_SPECS = {"blood", "vengeance", "guardian", "brewmaster", "protection"}
HEAL_SPECS = {"restoration", "preservation", "mistweaver", "holy", "discipline"}
MELEE_SPECS = {("deathknight", "frost"), ("deathknight", "unholy"), ("demonhunter", "havoc"),
               ("druid", "feral"), ("hunter", "survival"), ("monk", "windwalker"),
               ("paladin", "retribution"), ("rogue", "assassination"), ("rogue", "outlaw"),
               ("rogue", "subtlety"), ("shaman", "enhancement"), ("warrior", "arms"),
               ("warrior", "fury")}


def position_of(cls, role="", spec=""):
    """'tank' / 'heal' / 'melee' / 'ranged' for a character ('' = unknown).
    A known spec decides; otherwise the role, with a plain 'dps' resolved
    through the class's default DPS spec (SPEC_BY_ROLE)."""
    spec = SPEC_ALIASES.get(norm(spec), norm(spec))
    if spec not in KNOWN_SPECS.get(cls, ()):
        r = norm(role)
        rk = ("heal" if "heal" in r else "tank" if r == "tank"
              else "ranged" if "range" in r or r in ("rdps", "caster")
              else "melee" if "melee" in r or r == "mdps"
              else "dps" if r in ("dps", "dd", "damage") else "")
        if rk != "dps":
            return rk
        spec = SPEC_BY_ROLE.get(cls, {}).get("dps", "")
        if not spec:
            return ""
    if spec in TANK_SPECS and not (cls == "paladin" and norm(role) == "heal"):
        return "tank"
    if spec in HEAL_SPECS:
        return "heal"
    return "melee" if (cls, spec) in MELEE_SPECS else "ranged"

ASSUMED_TANK_ROLES = set()
ASSUMED_DPS_SPECS = {}   # player -> "warrior_arms" where the DPS spec was guessed

# Character names from the Roster (filled by load_roster_tab). Markers keep
# the PLAYER name; notes, text labels and assignment markers get the in-game
# CHARACTER name of the character the player brings to that boss (the
# lineup's "(Class / spec)" choice picks which one), so they can be pasted
# into the game as they are.
PLAYER_CHARS = {}   # norm(player) -> [character display names, main first]
CHAR_ALIASES = {}   # norm(character) -> norm(player)


def role_key(role):
    """Map a roster role label to tank/heal/dps/ranged/melee. Unrecognized
    non-empty labels (guild slang like 'Firer', 'Kúň') are assumed tanks."""
    r = norm(role)
    if not r:
        return None
    if "heal" in r:
        return "heal"
    if "range" in r or r in ("rdps", "caster"):
        return "ranged"
    if "melee" in r or r == "mdps":
        return "melee"
    if r in ("dps", "dd", "damage"):
        return "dps"
    if r != "tank":
        ASSUMED_TANK_ROLES.add(role)
    return "tank"


def spec_for(cls, role, spec_hint="", player=""):
    """Spec name for (class, role). spec_hint (Roster 'Main spec' column, or
    a spec the plan already draws for this player) wins when it is a real
    spec of that class. Returns None only for unknown classes/roles."""
    hint = SPEC_ALIASES.get(norm(spec_hint), norm(spec_hint))
    if hint in KNOWN_SPECS.get(cls, ()):
        return hint
    rk = role_key(role)
    if not rk:
        return None
    table = SPEC_BY_ROLE.get(cls, {})
    spec = table.get(rk)
    if spec is None and rk in ("ranged", "melee"):
        spec = table.get("dps")
    if spec and rk in ("dps", "ranged", "melee") and (cls, rk) not in UNAMBIGUOUS_DPS:
        ASSUMED_DPS_SPECS[player or cls] = f"{cls}_{spec}"
    return spec


def spec_asset(cls, role, spec_hint="", player=""):
    """Asset path with the role-implied spec, or None when nothing applies."""
    spec = spec_for(cls, role, spec_hint, player)
    return f"game/wow/class/{cls}_{spec}.png" if spec else None


def class_asset(cls, role, spec_hint="", player=""):
    """Best asset for a player: spec icon when known, base class icon otherwise."""
    return spec_asset(cls, role, spec_hint, player) or f"game/wow/class/{cls}.png"


def sync_marker_icon(attr, cls, role, sheet_spec, player, plan_specs):
    """Point a player marker's icon (and border color) at the roster class
    and spec. Priority: Roster 'Main spec' > spec icon the plan already uses
    for that player > spec implied by class+role > base class icon.
    A hand-picked spec icon of the right class is kept unless the sheet
    names a different spec. Returns (old_asset, new_asset) or None."""
    old = attr.get("asset") or ""
    m = ASSET_RE.match(old)
    hint = sheet_spec or plan_specs.get(norm(player), "")
    if m and m.group(1) == cls:
        if m.group(2) and not (sheet_spec and m.group(2) != sheet_spec):
            return None
    elif attr.get("border"):
        attr["border"] = CLASS_HEX[cls]
    new = class_asset(cls, role, hint, player)
    if new == old:
        return None
    attr["asset"] = new
    return old, new


def plan_spec_hints(doc, roster):
    """{norm(player): spec} for players the plan already draws with a spec
    icon of their roster class — reused for their other markers."""
    hints = {}
    for node in doc["nodes"]:
        if node["type"] != "marker":
            continue
        txt = (node["attr"].get("text") or "").strip()
        m = ASSET_RE.match(node["attr"].get("asset") or "")
        if not (txt and m and m.group(2)):
            continue
        hit = roster_lookup(roster, txt)
        if hit and hit[1] == m.group(1):
            hints.setdefault(norm(hit[0]), m.group(2))
    return hints


def http_json(url, payload=None, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method="POST" if data else "GET",
        headers={"Content-Type": "application/json", "User-Agent": "raidplan-rename/1.0",
                 **(headers or {})},
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read().decode())


def http_bytes(url):
    req = urllib.request.Request(url, headers={"User-Agent": "raidplan-rename/1.0"})
    with urllib.request.urlopen(req) as r:
        return r.read()


def fetch_plan(code, indent="  "):
    """Download plan metadata + document; returns (plan, doc)."""
    meta = http_json(f"https://raidplan.io/api/plan/{code}")
    plan = meta["plan"]
    doc = http_json(plan["doc_url"])
    print(f"{indent}'{plan['name']}' — {plan['title']}, {plan['steps']} steps, "
          f"{len(doc['nodes'])} nodes, revision {plan_revision(plan, doc)}")
    return plan, doc


def plan_revision(plan, doc=None):
    return plan.get("revision", (doc or {}).get("revision", 0))


def backup_path(code, revision):
    return os.path.join(BACKUP_DIR, f"backup_{code}_rev{revision}.json")


def write_backup(code, revision, doc):
    """Park the untouched document as backup_<code>_rev<N>.json (never
    overwrites — the same revision is the same document). Returns the path."""
    path = backup_path(code, revision)
    if os.path.exists(path):
        print(f"  (revision {revision} is already backed up: {path})")
        return path
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    print(f"  Original document backed up to {path}")
    return path


def find_backups(code=None):
    """Backup files in BACKUP_DIR and the cwd -> [(code, revision, path)],
    grouped by code, newest revision first."""
    seen, found = set(), []
    for d in dict.fromkeys([BACKUP_DIR, os.getcwd()]):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            m = BACKUP_RE.match(n)
            if m and (code is None or m.group(1) == code) and n not in seen:
                seen.add(n)
                found.append((m.group(1), int(m.group(2)), os.path.join(d, n)))
    return sorted(found, key=lambda t: (t[0], -t[1]))


def save_plan(target, key, doc, name, headers=None, in_place=True):
    """POST a document to raidplan.io. Exits with key help when the key /
    cookie does not grant edit access to an in-place target."""
    notes = doc.get("step_notes_raw") or []
    payload = {
        "access_key": key,
        "steps": doc["steps"],
        "name": name,
        "nodes": doc["nodes"],
        "header_notes": doc.get("header_notes_raw") or "",
        "footer_notes": doc.get("footer_notes_raw") or "",
        "step_notes": [n or "" for n in notes] or [""] * doc["steps"],
        "single_note": doc.get("single_note", False),
    }
    try:
        http_json(f"https://raidplan.io/api/plans/{target}", payload=payload, headers=headers)
    except urllib.error.HTTPError as e:
        if in_place and e.code in (401, 403):
            print(f"\nSave rejected (HTTP {e.code}) — the key/cookie does not grant edit access "
                  f"to plan '{target}'.\n")
            sys.exit(key_help(target))
        raise


def marker_names(doc):
    """Sorted multiset of non-empty marker texts -> {text: count}."""
    from collections import Counter
    return Counter((n["attr"].get("text") or "").strip() for n in doc["nodes"]
                   if n["type"] == "marker" and (n["attr"].get("text") or "").strip())


def norm(name):
    """Lowercase and strip diacritics so 'Anál'/'Drästic' match 'Anal'/'Drastic'."""
    s = unicodedata.normalize("NFKD", name or "")
    return "".join(c for c in s if not unicodedata.combining(c)).strip().lower()


def plan_code(url_or_code):
    """Return (code, key). key is set when a private edit link
    raidplan.io/plan/<code>/<key> was pasted, else None."""
    m = re.search(r"raidplan\.io/plan/([a-z0-9]+)(?:/([A-Za-z0-9_-]{16,}))?", url_or_code)
    if m:
        return m.group(1), m.group(2)
    return url_or_code.strip().strip("/"), None


def nearest_class(rgb_hex):
    """Map an ARGB/RGB hex fill to the closest WoW class color, or None."""
    h = (rgb_hex or "").lstrip("#")
    if len(h) == 8:
        h = h[2:]
    if len(h) != 6:
        return None
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    best, dist = None, None
    for cls, (cr, cg, cb) in CLASS_COLORS.items():
        d = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
        if dist is None or d < dist:
            best, dist = cls, d
    return best if dist is not None and dist < 3600 else None  # ~60 per channel


def load_roster(sheet_url, gid):
    """Return {normalized_name: (display_name, class, role)} from the Google Sheet.

    Downloads the whole workbook as xlsx (for cell fill colors) plus the target
    tab as CSV (xlsx export loses gids), then picks the xlsx tab whose names
    overlap the CSV the most.
    """
    import openpyxl

    doc_id = re.search(r"/d/([\w-]+)", sheet_url).group(1)
    base = f"https://docs.google.com/spreadsheets/d/{doc_id}/export"
    csv_text = http_bytes(f"{base}?format=csv&gid={gid}").decode("utf-8", "replace")
    csv_names = {norm(line.split(",")[1]) for line in csv_text.splitlines()[1:]
                 if line.count(",") and line.split(",")[1].strip()}

    wb = openpyxl.load_workbook(io.BytesIO(http_bytes(f"{base}?format=xlsx")))
    ws = max(wb.worksheets, key=lambda w: sum(
        1 for row in w.iter_rows(min_col=2, max_col=2) if norm(str(row[0].value or "")) in csv_names))

    roster = {}
    for row in ws.iter_rows(min_col=1, max_col=2):
        role_cell, name_cell = row
        name = name_cell.value
        if not isinstance(name, str) or not name.strip() or name.startswith("="):
            continue
        fill = name_cell.fill
        rgb = None
        if fill and fill.patternType and fill.fgColor and fill.fgColor.type == "rgb":
            rgb = fill.fgColor.rgb
        cls = nearest_class(rgb) if rgb else "priest"  # uncolored/white cell = priest
        roster[norm(name)] = (name.strip(), cls, str(role_cell.value or "").strip(), "", "")
    return roster, ws.title


def roster_lookup_exact(roster, name):
    """Roster entry whose player name OR character name equals `name`
    (case/diacritics-insensitive), else None. 'Ejakulátorka' -> Gina."""
    n = norm(name)
    if n in roster:
        return roster[n]
    owner = CHAR_ALIASES.get(n)
    return roster[owner] if owner in roster else None


def roster_lookup(roster, name):
    """Exact normalized match first (player or character name), then prefix
    match (Nesfe ~ Nesferit)."""
    hit = roster_lookup_exact(roster, name)
    if hit:
        return hit
    n = norm(name)
    if len(n) >= 4:
        hits = [v for k, v in roster.items() if k.startswith(n) or n.startswith(k)]
        if len(hits) == 1:
            return hits[0]
    return None


def gviz_rows(doc_id, sheet_name):
    """Download a sheet tab as CSV rows via the gviz endpoint (by tab NAME,
    no gid needed). headers=1 pins row 1 as the header row."""
    url = ("https://docs.google.com/spreadsheets/d/%s/gviz/tq"
           "?tqx=out:csv&headers=1&sheet=%s"
           % (doc_id, urllib.parse.quote(sheet_name)))
    text = http_bytes(url).decode("utf-8", "replace")
    return list(csv.reader(io.StringIO(text)))


def load_roster_tab(with_alts=False):
    """Roster tab -> {norm(player): (Player, class_key, role, spec, character)}.
    class_key matches CLASS_COLORS keys ('Death Knight' -> 'deathknight').
    spec comes from the OPTIONAL 'Main spec' column ('' when absent),
    character from 'Main char' (the in-game name, '' when absent).
    with_alts=True returns (roster, alts) where alts = {norm(player):
    [(Player, class_key, role, spec, character), ...]} for the 'Alt char'
    columns — used when a lineup slot says "Player (Class)" (play the alt).
    Also fills PLAYER_CHARS / CHAR_ALIASES so character names
    in plans are recognised and notes can be rewritten to them."""
    # roster lives in the guild database now (Worker API, same CSV layout the sheet tab had; edited on roster.html)
    roster_url = os.environ.get("ES_ROSTER_URL", "https://eternal-shadows.vitek-poor.workers.dev/api/roster.csv")
    rows = list(csv.reader(io.StringIO(http_bytes(roster_url).decode("utf-8", "replace"))))
    if not rows or len(rows) < 2:
        sys.exit(f"Roster is empty or unreachable ({roster_url}).")
    header = [norm(h) for h in rows[0]]

    def col(name, required=True):
        if norm(name) not in header:
            if not required:
                return None
            sys.exit(f"Tab '{ROSTER_TAB}' has no column '{name}' "
                     f"(found: {', '.join(rows[0])}).")
        return header.index(norm(name))

    ip, ic, ir = col("Hráč"), col("Main classa"), col("Main role")
    isp = col("Main spec", required=False)
    ia, iac, iar = (col("Alt char", required=False), col("Alt classa", required=False),
                    col("Alt role", required=False))
    ias = col("Alt spec", required=False)
    imc, iach = col("Main char", required=False), col("Alt char", required=False)

    def entry(player, cls, role, spec, char=""):
        cls_key = cls.lower().replace(" ", "")
        if cls_key not in CLASS_COLORS:
            print(f"  WARNING: {player} has unknown class '{cls}' in the Roster")
        spec_key = SPEC_ALIASES.get(norm(spec), norm(spec)) if spec else ""
        if spec_key and spec_key not in KNOWN_SPECS.get(cls_key, ()):
            print(f"  WARNING: {player}: '{spec}' is not a {cls} spec in RaidPlan "
                  f"(known: {', '.join(sorted(KNOWN_SPECS.get(cls_key, ())))}) — ignored")
            spec_key = ""
        return (player, cls_key, role.lower(), spec_key, char.strip())

    roster, alts = {}, {}
    for r in rows[1:]:
        cell = lambda i: r[i].strip() if i is not None and i < len(r) else ""
        player, cls, role, spec = cell(ip), cell(ic), cell(ir), cell(isp)
        if not player or not cls:
            continue
        roster[norm(player)] = entry(player, cls, role, spec, cell(imc))
        if cell(ia) and cell(iac):
            alts.setdefault(norm(player), []).append(
                entry(player, cell(iac), cell(iar) or role, cell(ias), cell(iach)))
    if not roster:
        sys.exit(f"Tab '{ROSTER_TAB}' contains no players.")
    # The CSV keeps the old sheet layout = ONE alt per player. Players with
    # more alts (Schizoid: DH main, DH alt, druid alt) have the rest only in
    # the JSON roster — take every non-main character from there.
    if roster_url.endswith("/roster.csv"):
        try:
            data = json.loads(http_bytes(roster_url[:-4]).decode("utf-8", "replace"))
            for p in data.get("players", []):
                key = norm(p.get("name", ""))
                if key not in roster:
                    continue
                chars = p.get("characters", [])
                main = next((c for c in chars if c.get("main")), chars[0] if chars else None)
                extra = [entry(roster[key][0], c["class"], c.get("role") or roster[key][2],
                               c.get("spec", ""), c.get("label") or c.get("name", ""))
                         for c in chars if c is not main and c.get("class")]
                if extra:
                    alts[key] = extra
        except Exception as e:  # the CSV alone still works for single-alt players
            print(f"  WARNING: could not load all alts from the JSON roster ({e}) — "
                  f"only the first alt of each player is known")
    # character name -> player, so "Ejakulátorka" in a marker or a note is
    # recognised as Gina. A character spelled like ANOTHER player's name is
    # not an alias (the player wins); one spelled like its own player is fine.
    PLAYER_CHARS.clear(); CHAR_ALIASES.clear()
    for key, main in roster.items():
        chars = [e[4] for e in [main] + alts.get(key, []) if e[4]]
        PLAYER_CHARS[key] = chars
        for c in chars:
            ck = norm(c)
            if ck == key or ck not in roster:
                if ck != key:
                    CHAR_ALIASES.setdefault(ck, key)
    return (roster, alts) if with_alts else roster


def load_plans_file(path, lineup_set="main"):
    """Parse a plans file (venomabyss_plans.txt, midnightfalls_plans.txt —
    one per raid) -> {'01': {name, code, key}, ...}.
    Each boss has its MAIN plan (view:/edit: lines) and, once --make-alt has
    cloned it, an ALT plan (alt-view:/alt-edit: lines) for the alt-raid
    lineup. lineup_set picks which pair ends up in code/key; a boss without
    a plan for that set has neither."""
    plans, cur = {}, None
    try:
        f = open(path, encoding="utf-8-sig")
    except OSError as e:
        sys.exit(f"Cannot read plans file {path}: {e}")
    with f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"^(\d{2})(?:\s+(.+))?$", line)
            if m:
                cur = m.group(1)
                plans[cur] = {"name": (m.group(2) or "").strip()}
                continue
            m = re.match(r"^(alt-)?(view|edit):\s*(\S+)", line)
            if m and cur and ("alt" if m.group(1) else "main") == lineup_set:
                code, key = plan_code(m.group(3))
                plans[cur]["code"] = code
                if m.group(2) == "edit" and key:
                    plans[cur]["key"] = key
    return plans


def make_alt_plans(args):
    """--make-alt: clone every boss's MAIN plan into an ALT plan (named
    "<name> (ALT)") and write its alt-view:/alt-edit: links into the plans
    file. Bosses that already have an alt plan are left alone."""
    main = load_plans_file(args.plans_file, "main")
    alt = load_plans_file(args.plans_file, "alt")
    with open(args.plans_file, encoding="utf-8-sig") as f:
        lines = f.read().split("\n")
    made = 0
    for num in sorted(main):
        info = main[num]
        if "code" not in info:
            continue
        if "code" in alt.get(num, {}):
            print(f"{num} {info['name']}: alt plan exists (https://raidplan.io/plan/{alt[num]['code']})")
            continue
        print(f"{num} {info['name']}: cloning {info['code']} ...")
        if args.dry_run:
            continue
        clone = http_json(f"https://raidplan.io/api/plans/{info['code']}/clone", payload={})
        code, key = clone["plan"]["code"], clone["access_key"]
        # the links go into the file BEFORE the rename, so a failed rename
        # never loses the key of a plan that already exists
        at = next(i for i, l in enumerate(lines) if re.match(rf"^{num}(\s|$)", l.strip()))
        end = at + 1
        while end < len(lines) and re.match(r"^\s*(alt-)?(view|edit):", lines[end]):
            end += 1
        lines[end:end] = [f"  alt-view: https://raidplan.io/plan/{code}",
                          f"  alt-edit: https://raidplan.io/plan/{code}/{key}"]
        with open(args.plans_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        try:
            plan, doc = fetch_plan(code)
            save_plan(code, key, doc, f"{plan['name']} (ALT)")
            print(f"  -> https://raidplan.io/plan/{code}  '{plan['name']} (ALT)'")
        except Exception as e:  # noqa: BLE001 — the clone exists and is recorded
            print(f"  -> https://raidplan.io/plan/{code}  (WARNING: rename failed: {e})")
        made += 1
    print(f"\n{made} alt plan(s) created." if not args.dry_run else "\nDry run — nothing cloned.")


# Boost buyers: a lineup slot "Kupec 1", "Kupec 2" … is a paying guest who
# takes a raid spot (dies at the pull, we kill the boss for them). They are
# not in the Roster; the sync hands them the marker and every assignment of
# the player they replace, and gives the spot back when a raider returns.
BUYER_RE = re.compile(r"^kupec(?:\s*\d+)?$")
BUYER_ASSET = "game/wow/raid/skull.png"
BUYER_BORDER = "#888888"


def is_buyer(name):
    return bool(BUYER_RE.match(norm(name)))


SLOT_CLASS_RE = re.compile(r"^(.*?)\s*\(([^()]+)\)\s*$")


def split_slot(cell):
    """'Glasolo (Paladin)' -> ('Glasolo', 'paladin', ''); 'Glasolo' -> ('Glasolo', '', '');
    'Global (Priest / holy)' -> ('Global', 'priest', 'holy').
    The class suffix means the player plays their character of that class
    (lineups.html offers dual-class players once per class); the spec after
    the slash is the spec picked for that boss (lineups.html shows the
    chooser only where class + role leave more than one spec)."""
    m = SLOT_CLASS_RE.match(cell.strip())
    if not m:
        return cell.strip(), "", ""
    cls, *rest = [x.strip() for x in m.group(2).split("/")]
    # "Player (Class / @Character)" names the exact character (an alt of the
    # main's class) — see slot_char(); the spec is the part without the "@"
    spec = next((x for x in rest if x and not x.startswith("@")), "")
    return (m.group(1).strip(), cls.lower().replace(" ", ""),
            spec.lower().replace("_", "").replace(" ", ""))


def slot_char(cell):
    """'Hase (Rogue / @Hasee)' -> 'Hasee' (the character picked in the lineup), else ''."""
    m = SLOT_CLASS_RE.match(cell.strip())
    return next((x.strip()[1:].strip() for x in m.group(2).split("/")[1:]
                 if x.strip().startswith("@")), "") if m else ""


def load_lineups(lineup_set="main", raid=DEFAULT_RAID):
    """Boss sestavy tab -> {'01': {'header': ..., 'date': ..., 'players': [...],
    'classes': {norm(player): class_key}, 'specs': {norm(player): spec}}}
    (classes only for slots written as "Player (Class)", specs only for
    "Player (Class / spec)")."""
    # lineups live in the guild database (Worker API, same layout the sheet tab had; edited on lineups.html)
    lineups_url = os.environ.get("ES_LINEUPS_URL", "https://eternal-shadows.vitek-poor.workers.dev/api/lineups.csv")
    if lineup_set != "main":   # the alt raid has its own lineups (lineups.html switch Main / Alt)
        lineups_url += ("&" if "?" in lineups_url else "?") + "set=" + lineup_set
    if raid != DEFAULT_RAID:   # another raid = its own bosses (numbered from 01 again) and lineups
        lineups_url += ("&" if "?" in lineups_url else "?") + "raid=" + raid
    rows = list(csv.reader(io.StringIO(http_bytes(lineups_url).decode("utf-8", "replace"))))
    if not rows:
        sys.exit(f"Lineups are empty or unreachable ({lineups_url}).")
    lineups = {}
    # Fixed row offsets are UNRELIABLE here: gviz drops fully-empty rows
    # (the spacer row vanishes) and coerces the mixed label column A to its
    # majority type (the text labels come back empty). Anchor on what does
    # survive instead: slot labels 1..20 in column A mark the player rows,
    # and the date row is found by its d.M.yyyy pattern above the slots.
    date_re = re.compile(r"\d{1,2}\.\d{1,2}\.\d{4}")

    def slot_no(r):
        v = r[0].strip() if r else ""
        return int(v) if v.isdigit() else 0

    first_slot = next((i for i, r in enumerate(rows)
                       if i > 0 and 1 <= slot_no(r) <= LINEUP_SIZE), len(rows))
    slot_rows = [r for r in rows[first_slot:] if 1 <= slot_no(r) <= LINEUP_SIZE]
    for ci, head in enumerate(rows[0]):
        m = re.match(r"^(\d{2})\s", head.strip())
        if not m:
            continue
        date_str = next((r[ci].strip() for r in rows[1:first_slot]
                         if ci < len(r) and date_re.search(r[ci])), "")
        players, classes, specs, chars = [], {}, {}, {}
        for r in slot_rows:
            if ci < len(r) and r[ci].strip():
                name, cls, spec = split_slot(r[ci])
                players.append(name)
                if cls:
                    classes[norm(name)] = cls
                if spec:
                    specs[norm(name)] = spec
                if slot_char(r[ci]):
                    chars[norm(name)] = slot_char(r[ci])
        lineups[m.group(1)] = {"header": head.strip(), "date": date_str,
                               "players": players, "classes": classes, "specs": specs, "chars": chars}
    if not lineups:
        # gviz silently serves the DEFAULT tab when the name doesn't exist,
        # so this usually means the tab was never created (or was renamed).
        sys.exit(f"Tab '{LINEUP_TAB}' not found (or has no '01 ...'-style "
                 f"boss headers) — run buildBossLineups in the wishlist "
                 f"sheet's Apps Script (class_loot_dropdowns.gs) first.")
    return lineups


def lineup_renames(doc, lineup, roster, extra_renames):
    """Compare plan markers with the boss lineup; return (renames, leftovers).

    Plan players missing from the lineup are renamed to lineup players not
    yet in the plan, paired by roster role (tank/heal/dps). extra_renames
    (from the command line) always win. leftovers = (to_add, to_remove) that
    could not be paired and need manual editing in RaidPlan."""
    known, unknown, buyers = [], [], {}   # buyers: norm -> lineup spelling
    for p in lineup["players"]:
        if is_buyer(p):
            buyers.setdefault(norm(p), p.strip())
            continue
        hit = roster_lookup(roster, p)
        (known if hit else unknown).append(hit[0] if hit else p)
    if buyers:
        print(f"  buyers in the lineup: {', '.join(buyers.values())}")
    if unknown:
        print(f"  WARNING: lineup names not in the Roster (ignored): "
              f"{', '.join(unknown)}")
    dupes = {n for n in known if known.count(n) > 1}
    if dupes:
        print(f"  WARNING: duplicated in the lineup: {', '.join(sorted(dupes))}")
    lineup_norm = {norm(p) for p in known} | set(buyers)

    plan_display = {}  # norm(roster name) -> marker text as spelled in the plan
    plan_icon = {}     # norm(roster name) -> (class, spec) the plan draws them with
    for node in doc["nodes"]:
        if node["type"] == "marker":
            txt = (node["attr"].get("text") or "").strip()
            if txt and is_buyer(txt):
                plan_display.setdefault(norm(txt), txt)
                continue
            hit = roster_lookup(roster, txt) if txt else None
            if hit:
                plan_display.setdefault(norm(hit[0]), txt)
                m = ASSET_RE.match(node["attr"].get("asset") or "")
                if m and m.group(2):
                    plan_icon.setdefault(norm(hit[0]), (m.group(1), m.group(2)))

    # Players the plan only NAMES IN ITS NOTES (plan 01: no player markers,
    # the note lists the soak groups) count as "in the plan" too, so a lineup
    # change replaces them there. Capitalised mentions of a roster player or
    # of one of their characters only.
    has_markers = bool(plan_display)
    note_only = set()
    note_keys = set(roster) | {c for c, owner in CHAR_ALIASES.items() if owner in roster}
    for text in ([doc.get("header_notes_raw"), doc.get("footer_notes_raw")]
                 + list(doc.get("step_notes_raw") or [])):
        for key in text_mentions(text, note_keys):
            owner = key if key in roster else CHAR_ALIASES[key]
            if owner not in plan_display:
                plan_display[owner] = roster[owner][0]
                note_only.add(owner)

    extra_norm = {norm(o) for o in extra_renames}
    removed = [n for n in plan_display
               if n not in lineup_norm and n not in extra_norm]
    # raiders first, buyers last: a buyer only takes a spot no raider wants
    added = ([norm(p) for p in known if norm(p) not in plan_display]
             + [b for b in buyers if b not in plan_display])

    renames = dict(extra_renames)
    used, pair = set(), {}
    name_of = lambda n: buyers[n] if n in buyers else roster[n][0]

    def char_of(n, in_plan):
        """(class, position) — a dropped player as the PLAN draws them (they
        may have been there on an alt), a new one as the lineup brings them."""
        if is_buyer(n):
            return "", "buyer"
        cls, role, spec = roster[n][1:4] if n in roster else ("", "", "")
        if in_plan and n in plan_icon:
            icls, ispec = plan_icon[n]
            # same class: the plan's spec icon only wins when the roster names none
            if icls != cls or not spec:
                return icls, position_of(icls, "" if icls != cls else role, ispec)
        return cls, position_of(cls, role, spec)

    old = {n: char_of(n, True) for n in removed}
    new = {a: char_of(a, False) for a in added}
    broad = lambda pos: "dps" if pos in ("melee", "ranged") else pos
    # Least change first, each tier tried for EVERY dropped player before
    # anyone settles for less: same class in the same position (icon stays),
    # same position (melee for melee, ranged for ranged, tank, heal), same
    # role (any DPS for a DPS), then whoever is free — buyers come last.
    tiers = [
        lambda o, n: o[1] and o == n,
        lambda o, n: o[1] and o[1] == n[1],
        lambda o, n: o[1] and broad(o[1]) == broad(n[1]),
        lambda o, n: True,
    ]
    for ti, fits in enumerate(tiers):
        for rn in removed:
            if rn in pair:
                continue
            cand = next((a for a in added if a not in used
                         and (ti == len(tiers) - 1 or
                              ("buyer" not in (old[rn][1], new[a][1]) and fits(old[rn], new[a])))), None)
            if cand is not None:
                used.add(cand); pair[rn] = cand
    for rn in removed:
        if rn not in pair:
            continue
        cand = pair[rn]
        renames[plan_display[rn]] = name_of(cand)
        note = "" if old[rn][1] == new[cand][1] or "buyer" in (old[rn][1], new[cand][1]) else "  <- different position"
        print(f"  swap{' (named in the note only)' if rn in note_only else ''}: "
              f"{plan_display[rn]} ({old[rn][1] or '?'}) -> "
              f"{name_of(cand)} ({new[cand][1] or '?'}){note}")
    to_remove = [plan_display[n] for n in removed if plan_display[n] not in renames]
    to_add = [name_of(a) for a in added if a not in used]
    if not has_markers:
        # nothing to place: the plan draws no players, only its note names some
        print("  plan has no player markers — only the names in its notes are synced")
        to_add = []
    return renames, (to_add, to_remove)


def roster_for_lineup(roster, alts, lineup):
    """Roster with the class/role/spec swapped to the alt for every slot
    written as "Player (Class)" — so pairing by role, marker icons and
    border colors follow the character the player actually brings — and the
    spec replaced by the one picked in the lineup ("Player (Class / spec)"),
    which then wins over the Roster spec for the marker icon."""
    out = dict(roster)
    specs = lineup.get("specs", {})
    for pn, cls in lineup.get("classes", {}).items():
        hit = roster_lookup(roster, pn)
        if not hit:
            continue  # reported as "not in the Roster" by lineup_renames
        key = norm(hit[0])
        chars = [c for c in [hit] + alts.get(key, []) if c[1] == cls]
        if not chars:
            print(f"  WARNING: {hit[0]} has no {cls} character in the Roster — "
                  f"using the main ({hit[1]}{', ' + hit[4] if hit[4] else ''})")
            continue
        # two characters of one class (Global: Globalcd holy / Globlin
        # discipline): the lineup spec picks the character
        want = SPEC_ALIASES.get(specs.get(pn, ""), specs.get(pn, ""))
        pick = next((c for c in chars if want and c[3] == want), chars[0])
        # the lineup names the character ("Player (Class / @Character)"):
        # that one, the alt first when it is spelled like the main
        named = norm(lineup.get("chars", {}).get(pn, ""))
        if named:
            pick = next((c for c in sorted(chars, key=lambda c: c is hit)
                         if norm(c[4]) == named), pick)
        if pick is hit:
            continue  # main character spelled out — nothing to swap
        out[key] = pick
        print(f"  {hit[0]} plays the {cls} character "
              f"{pick[4] + ' ' if pick[4] else ''}({pick[2]}"
              f"{', spec ' + pick[3] if pick[3] else ''})")
    for pn, spec in specs.items():
        hit = roster_lookup(roster, pn)
        if not hit:
            continue
        key = norm(hit[0])
        cur = out[key]
        spec_key = SPEC_ALIASES.get(spec, spec)
        if spec_key not in KNOWN_SPECS.get(cur[1], ()):
            print(f"  WARNING: {hit[0]}: lineup spec '{spec}' is not a {cur[1]} spec "
                  f"in RaidPlan — keeping {cur[3] or 'the role default'}")
            continue
        if spec_key != cur[3]:
            out[key] = (cur[0], cur[1], cur[2], spec_key, cur[4])
            print(f"  {hit[0]} plays {spec_key} on this boss (lineup)")
    return out


def char_text_map(lineup_players, renames, roster, chars=False):
    """What notes, text labels and assignment markers should call everyone:
    {norm(any spelling that means a player): name to write}. The name is the
    Roster PLAYER name (default — timeline.html converts to characters at
    NSRT export) or, with chars=True, the character they bring to this boss
    (roster = roster_for_lineup(), so the lineup's "(Class / spec)" choice is
    already in). Every lineup player is covered by player name and by any of
    their characters; a renamed or swapped player maps to the replacement.
    Returns (mapping, groups); groups[old] = the keys standing for a
    rename's old name (so the 'does not appear anywhere' warning sees
    mentions by character name)."""
    def char_of(key):
        e = roster[key]
        return (e[4] or e[0]) if chars else e[0]

    def keys_of(key):
        return {key} | {norm(c) for c in PLAYER_CHARS.get(key, [])
                        if norm(c) == key or norm(c) not in roster}

    mapping, groups = {}, {}
    for p in lineup_players:
        hit = roster_lookup(roster, p)
        if hit:
            key = norm(hit[0])
            for k in keys_of(key):
                mapping[k] = char_of(key)
    for old, new in renames.items():   # command-line + lineup pairing; win
        ohit, nhit = roster_lookup(roster, old), roster_lookup(roster, new)
        target = char_of(norm(nhit[0])) if nhit else new
        keys = keys_of(norm(ohit[0])) if ohit else set()
        keys.add(norm(old))
        for k in keys:
            mapping[k] = target
        groups[old] = keys
    return mapping, groups


def boss_mode(args, cli_renames):
    """--boss NN [NN ...] | all — sync plans with the Boss sestavy tab."""
    plans = load_plans_file(args.plans_file, args.set)
    print(f"Raid: {args.raid}")
    print(f"Lineup set: {args.set.upper()}" + (" (alt raid — its own lineups and its own plans)"
                                             if args.set == "alt" else ""))
    print(f"Loading '{LINEUP_TAB}' and '{ROSTER_TAB}' tabs ...")
    lineups = load_lineups(args.set, args.raid)
    roster, alts = load_roster_tab(with_alts=True)
    print(f"  {len(lineups)} boss lineups, {len(roster)} roster players")

    if any(b.lower() == "all" for b in args.boss):
        nums = sorted(n for n in plans if n in lineups)
    else:
        nums = [b.zfill(2) for b in args.boss]
    for num in nums:
        if num not in plans:
            sys.exit(f"Plans file has no boss '{num}' (known: {', '.join(sorted(plans))}).")

    for num in nums:
        info = plans[num]
        lu = lineups.get(num)
        print(f"\n===== {num} {info['name']} =====")
        if lu is None:
            print(f"  no '{num} ...' column in {LINEUP_TAB} — skipped")
            continue
        if "key" not in info:
            print(f"  no {'alt-' if args.set == 'alt' else ''}edit link in "
                  f"{os.path.basename(args.plans_file)} — skipped"
                  + (" (create the alt plans with: raidplan.py --make-alt)" if args.set == "alt" else ""))
            continue
        n = len(lu["players"])
        print(f"  lineup: {n} players" +
              (f" (NOT {LINEUP_SIZE}!)" if n != LINEUP_SIZE else "") +
              (f", raid date {lu['date']}" if lu["date"] else ", no date set") +
              "  (absence colors live in the sheet)")

        boss_roster = roster_for_lineup(roster, alts, lu)
        print(f"  Fetching plan {info['code']} ...")
        plan, doc = fetch_plan(info["code"])

        renames, (to_add, to_remove) = lineup_renames(doc, lu, boss_roster, cli_renames)
        text_map, groups = char_text_map(lu["players"], renames, boss_roster, args.chars_in_notes)
        a = copy.copy(args)
        a.in_place, a.key, a.sync_icons = True, info["key"], True
        process_plan(info["code"], a, doc, plan, renames, boss_roster, text_map, groups)
        if to_add:
            print(f"  PLACE MANUALLY (in the lineup, nowhere in the plan): "
                  f"{', '.join(sorted(to_add))}")
        if to_remove:
            print(f"  REMOVE MANUALLY (in the plan, not in the lineup, no free "
                  f"replacement): {', '.join(sorted(to_remove))}")


def list_backups(plans):
    """--list-backups: every backup file grouped by plan, newest first."""
    by_code = {p["code"]: (num, p["name"]) for num, p in plans.items() if "code" in p}
    found = find_backups()
    if not found:
        print(f"No backup_<code>_rev<N>.json files in {BACKUP_DIR} or {os.getcwd()}.")
        return
    last = None
    for code, rev, path in found:
        if code != last:
            num, name = by_code.get(code, ("??", "(not in the plans file)"))
            print(f"\n{num} {name}  —  https://raidplan.io/plan/{code}")
            last = code
        size = os.path.getsize(path)
        print(f"    rev{rev:<5} {size // 1024:>4} KB  {path}")
    print("\nRestore one with:  raidplan.py --restore <file>   or   "
          "raidplan.py --boss NN --restore [revN]")


def restore_mode(args):
    """--restore [FILE|latest|revN]: push a backup document back to its plan."""
    plans = load_plans_file(args.plans_file, args.set) if os.path.isfile(args.plans_file) else {}
    if args.list_backups:
        list_backups(plans)
        return
    by_code = {p["code"]: (num, p) for num, p in plans.items() if "code" in p}

    # 1) Which plan? From the plan argument, --boss NN, or the file itself.
    code, url_key = None, None
    spec = (args.restore or "latest").strip()
    if args.plan:
        code, url_key = plan_code(args.plan)
    elif args.boss:
        if len(args.boss) != 1 or args.boss[0].lower() == "all":
            sys.exit("--restore works on ONE plan at a time: --boss NN --restore [revN]")
        num = args.boss[0].zfill(2)
        if num not in plans:
            sys.exit(f"Plans file has no boss '{num}' (known: {', '.join(sorted(plans))}).")
        code = plans[num]["code"]
    elif not os.path.isfile(spec) and re.fullmatch(r"(?:https?://\S+|[a-z0-9]{10,})", spec) \
            and not re.fullmatch(r"(?i)latest|rev\d+", spec):
        code, url_key = plan_code(spec)   # "--restore <plan-url-or-code>"
        spec = "latest"

    # 2) Which file?
    if os.path.isfile(spec):
        path = spec
    else:
        m = re.fullmatch(r"(?i)latest|rev(\d+)|(\d+)", spec)
        if not m:
            sys.exit(f"Backup file {spec!r} not found (and it is not 'latest' / 'revN'). "
                     f"Use --list-backups to see what is available.")
        if not code:
            sys.exit("Tell me which plan to restore: --boss NN, a plan URL/code, or the "
                     "path of the backup file. Use --list-backups to see what is available.")
        cands = find_backups(code)
        if not cands:
            sys.exit(f"No backups for plan {code} in {BACKUP_DIR} or {os.getcwd()}.")
        want = m.group(1) or m.group(2)
        if want:
            hit = [c for c in cands if c[1] == int(want)]
            if not hit:
                sys.exit(f"No backup of plan {code} at revision {want} — available: "
                         f"{', '.join('rev%d' % c[1] for c in cands)}")
            path = hit[0][2]
        else:
            path = cands[0][2]

    with open(path, encoding="utf-8") as f:
        backup = json.load(f)
    if not isinstance(backup, dict) or "nodes" not in backup or "steps" not in backup:
        sys.exit(f"{path} is not a RaidPlan document backup (no nodes/steps).")
    fm = BACKUP_RE.match(os.path.basename(path))
    file_code = backup.get("code") or (fm.group(1) if fm else None)
    file_rev = backup.get("revision", int(fm.group(2)) if fm else "?")
    if code and file_code and code != file_code:
        sys.exit(f"{os.path.basename(path)} belongs to plan {file_code}, not {code}.")
    code = code or file_code
    if not code:
        sys.exit(f"Cannot tell which plan {path} belongs to — pass the plan URL/code "
                 f"or --boss NN as well.")

    # 3) Edit key: --key, edit link, plans file.
    key = args.key or url_key or ""
    if not key and code in by_code:
        key = by_code[code][1].get("key", "")
    label = f"{by_code[code][0]} {by_code[code][1]['name']}" if code in by_code else code

    print(f"===== restore {label} =====")
    print(f"  backup: {path}")
    print(f"          revision {file_rev}, {backup['steps']} steps, {len(backup['nodes'])} nodes")
    print(f"  Fetching plan {code} ...")
    plan, doc = fetch_plan(code)

    if all(doc.get(k) == backup.get(k) for k in DOC_KEYS):
        print("\nThe live plan already equals this backup — nothing to do.")
        return
    cur, old = marker_names(doc), marker_names(backup)
    back = sorted(n for n in old if old[n] > cur.get(n, 0))
    gone = sorted(n for n in cur if cur[n] > old.get(n, 0))
    if back:
        print(f"  markers coming back: {', '.join(back)}")
    if gone:
        print(f"  markers going away:  {', '.join(gone)}")
    if not back and not gone:
        print("  same marker names — differences are in positions, icons, texts or notes")
    if args.dry_run:
        print("\nDry run — nothing restored.")
        return
    if not (key or args.cookie):
        print(f"\nNo edit key for plan '{code}' (not in {os.path.basename(args.plans_file)}, "
              f"no --key, no edit link).\n")
        sys.exit(key_help(code))

    print("\nBacking up the current document first ...")
    write_backup(code, plan_revision(plan, doc), doc)
    print(f"Restoring revision {file_rev} ...")
    headers = {"Cookie": args.cookie} if args.cookie else None
    save_plan(code, key, backup, args.name or plan["name"], headers)
    print(f"Done. Plan restored to revision {file_rev}:  https://raidplan.io/plan/{code}")


def text_mentions(text, keys):
    """norm(key) of every name from `keys` (normalised names) that `text`
    mentions as a whole, capitalised word — same matching as
    replace_in_text(cap=True)."""
    if not text or not keys:
        return []
    shadow = "".join(c for c in unicodedata.normalize("NFKD", text)
                     if not unicodedata.combining(c))
    alts = "|".join(re.escape(o) for o in sorted(keys, key=len, reverse=True))
    pattern = re.compile(rf"(?:(?<!\w)|(?<=\|c[0-9a-fA-F]{{8}}))({alts})(?!\w)",
                         re.IGNORECASE)
    out = []
    for m in pattern.finditer(shadow):
        k = norm(m.group(1))
        if not m.group(1)[:1].islower() and k in keys and k not in out:
            out.append(k)
    return out


def replace_in_text(text, mapping, hits=None, cap=False):
    """Word-boundary, case/diacritics-insensitive replacement in free text.
    mapping = {norm(name): replacement}; hits counts replacements per key.

    All names are replaced in ONE pass so swaps (A->B while B->A) don't
    chase each other's output. A name glued to a WoW colour code
    ("|cffff7d0aGina|r") still counts as a whole word. cap=True replaces
    only mentions written with a capital first letter, so prose words that
    double as player names ("were", "global", "swipe") are left alone."""
    if not text or not mapping:
        return text, 0
    # match against the diacritics-stripped shadow so 'Zirael' finds 'Zîrael'
    shadow = "".join(c for c in unicodedata.normalize("NFKD", text)
                     if not unicodedata.combining(c))
    alts = "|".join(re.escape(o) for o in sorted(mapping, key=len, reverse=True))
    pattern = re.compile(rf"(?:(?<!\w)|(?<=\|c[0-9a-fA-F]{{8}}))({alts})(?!\w)",
                         re.IGNORECASE)
    out, pos, count = [], 0, 0
    for m in pattern.finditer(shadow):
        if cap and m.group(1)[:1].islower():
            continue
        old = norm(m.group(1))
        new = mapping[old]
        if text[m.start():m.end()] == new:
            continue  # already spelled exactly right
        if hits is not None:   # counted by the spelling found in the text
            found = text[m.start():m.end()]
            hits[found] = hits.get(found, 0) + 1
        out.append(text[pos:m.start()]); out.append(new); pos = m.end(); count += 1
    out.append(text[pos:])
    return "".join(out), count


def key_help(code):
    return f"""\
How to get the access key for plan '{code}' (needed for --in-place):

  The key was saved in the browser where the plan was created/cloned.

  1. Browser console (fastest):
     - open any raidplan.io page, press F12 -> Console tab
     - paste this and press Enter (if Chrome refuses, type 'allow pasting' first):
         JSON.parse(localStorage.getItem('rp:planKeys')).state.keys.find(k => k[0] === '{code}')
     - the second string in the result is the key.

  2. Manually: F12 -> Application tab -> Storage -> Local Storage ->
     https://raidplan.io -> row 'rp:planKeys' -> find "{code}"
     in the value; the 32-character string next to it is the key.

  3. Browser history: Ctrl+H, search for '{code}' - a URL like
     raidplan.io/plan/{code}/<key> has the key as its last part.

  Then run:
    python raidplan_rename.py {code} "Old=New" --in-place --key <the-key>

  Shortcut: paste the full edit link as the plan argument and skip both
  --in-place and --key:
    python raidplan_rename.py https://raidplan.io/plan/{code}/<the-key> "Old=New"

  If the plan belongs to a logged-in RaidPlan account instead, pass the
  site's Cookie header via --cookie (F12 -> Network -> any raidplan.io
  request -> Request Headers -> Cookie).

  Treat the key like a password: anyone who has it can edit the plan."""


HELP_DESCRIPTION = f"""\
raidplan.py — keep RaidPlan.io plans in sync with the guild roster sheet.

MODES
  1) Boss lineup sync  (what update_plans.bat runs)
       raidplan.py --boss 02 [05 ...] | all  [swaps/renames]  [--dry-run]
     Reads the "{LINEUP_TAB}" tab of the wishlist sheet (20 players per boss,
     column header "NN Boss") and the "{ROSTER_TAB}" tab (class, role, optional
     spec). Players in the plan who are not in that boss's lineup are renamed
     to lineup players missing from the plan (paired tank/heal/dps, then
     anyone free). Names, class icons, spec icons and border colors are
     synced to the Roster tab. Notes, text labels and assignment markers
     ("T1 Gina") are kept in PLAYER names too (character names and typos
     found there become the Roster player name; timeline.html converts them
     to characters at NSRT export) — or, with --chars-in-notes, in the
     CHARACTER name the player brings to that boss (Roster Main/Alt char per
     the lineup's "(Class / spec)": Gina -> Ejakulátorka, "Houdy (Druid)" ->
     Tragicomix). Plans are saved IN PLACE with the edit keys
     from venomabyss_plans.txt; the original document is kept as
     backup_<code>_rev<N>.json. Whoever cannot be paired is listed as
     PLACE MANUALLY / REMOVE MANUALLY.

  2) Manual renames on any plan
       raidplan.py <plan-url-or-code> "Old=New" ["Old2=New2" ...]
     Pasting the EDIT link (…/plan/<code>/<key>) saves in place; a view
     link or bare code creates a clone "<name> v2" instead. Class colors
     come from the roster Google Sheet (--sheet/--gid, needs openpyxl).

  3) Restore a backup  (undo an in-place save)
       raidplan.py --restore FILE
       raidplan.py --boss NN --restore [latest | revN]
       raidplan.py --restore <plan-url-or-code>          (newest backup)
       raidplan.py --list-backups
     Every in-place save first writes the untouched document to
     backup_<code>_rev<N>.json in the script folder. --restore pushes such a
     file back to its plan (edit key from venomabyss_plans.txt, the pasted
     edit link or --key). The current document is backed up first, so a
     restore can itself be undone. --dry-run shows what would change.

SWAPS AND RENAMES (positional; quote anything containing spaces or < >)
  A-B   A~B   A+B   A:B   "A x B"   "A<->B"
        swap two players: their positions, every assignment text ("T1 A",
        "Soak: A + B") and all notes are exchanged in one pass.
  Old=New   Old->New
        rename one player (New takes Old's icon slot; the class/spec icon
        and border color switch to New's roster entry).
  In --boss mode notes/texts/assignments are written with PLAYER names
  (or, with --chars-in-notes, the CHARACTER names — Roster Main char / Alt
  char per the lineup's class choice); "A" / "Old" may be typed as either
  (Gina or Ejakulátorka).
  Names are matched case- and diacritics-insensitively ("Zirael" finds
  "Zîreael"); an unambiguous prefix works too ("Nesfe" -> "Nesferity").

CLASS AND SPEC ICONS
  Icon = Roster "Main classa" + "Main role":  tank/heal -> that spec,
  dps -> the class's DPS spec (monk -> windwalker, paladin -> retribution,
  priest -> shadow; classes with several DPS specs use the guild default:
{textwrap.fill(', '.join(f"{c} {t['dps']}" for c, t in sorted(SPEC_BY_ROLE.items())
               if 'dps' in t and (c, 'dps') not in UNAMBIGUOUS_DPS),
               width=72, initial_indent='  ', subsequent_indent='  ')}).
  Overrides, strongest first: the optional Roster column "Main spec"
  (e.g. fury, frost, bm, aff), then a spec icon the plan already uses for
  that player, then the default. A hand-picked spec icon of the right class
  is never touched unless "Main spec" says otherwise. Guessed DPS specs are
  listed at the end of every run.

EXAMPLES
  raidplan.py --boss all                     sync every plan with the sheet
  raidplan.py --boss 02 05 --dry-run         preview two plans, save nothing
  raidplan.py --boss 02 Gina-Houdy           sync + swap Gina and Houdy
  raidplan.py --boss 02 Miky=Hase            sync + explicit rename
  raidplan.py --boss all --check             also list roster/plan mismatches
  raidplan.py https://raidplan.io/plan/<code>/<key> "Miky=Hase" --sync-names
  raidplan.py <code> --check                 report only (no roster changes)
  raidplan.py --list-backups                 backups on disk, per plan
  raidplan.py --boss 02 --restore            undo the last save of plan 02
  raidplan.py --boss 02 --restore rev35 --dry-run   what going back would change
  raidplan.py --restore backup_<code>_rev37.json    restore exactly this file
"""


SWAP_RE = re.compile(r"\s*(?:<->|<>|~|\+|:|(?<=\S)\s+[xX]\s+(?=\S)|-)\s*")
RENAME_RE = re.compile(r"\s*(?:=>|->|=|—)\s*")


def parse_pair(pair):
    """'A<->B' / 'A-B' / 'A~B' / 'A x B' -> (a, b, True) swap;
    'Old=New' / 'Old->New' -> (old, new, False) rename."""
    pair = pair.strip().strip("[](){}\"'")
    if re.search(r"<->|<>", pair):
        parts, swap = re.split(r"\s*(?:<->|<>)\s*", pair, maxsplit=1), True
    elif RENAME_RE.search(pair):
        parts, swap = RENAME_RE.split(pair, maxsplit=1), False
    else:
        parts, swap = SWAP_RE.split(pair, maxsplit=1), True
    parts = [p.strip().strip("[](){}\"'") for p in parts]
    if len(parts) != 2 or not all(parts):
        sys.exit(f"Cannot parse {pair!r} — use A-B (swap) or Old=New (rename). "
                 f"See --help.")
    return parts[0], parts[1], swap


def main():
    ap = argparse.ArgumentParser(
        description=HELP_DESCRIPTION,
        epilog=key_help("<plan-code>"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", nargs="?", default=None,
                    help="plan URL, edit link or code (omit when using --boss)")
    ap.add_argument("renames", nargs="*",
                    help='swaps like "A-B" / "A~B" / "A<->B", renames like "Old=New" / "Old->New"')

    g = ap.add_argument_group("boss lineup sync")
    g.add_argument("--boss", nargs="+", metavar="NN", action="extend",
                   help="sync plan(s) with the '" + LINEUP_TAB + "' sheet tab: plan numbers "
                        "like 02 (several allowed), or 'all'. Edit keys come from the plans "
                        "file; saves IN PLACE. Swaps/renames typed after it are applied on top.")
    g.add_argument("--set", choices=("main", "alt"), default="main",
                   help="which lineups + plans: 'main' (default) or 'alt' = the alt raid's own "
                        "lineups (lineups.html switch) and its own cloned plans (alt-view:/alt-edit: "
                        "lines of the plans file) — syncing one never touches the other")
    g.add_argument("--raid", default=DEFAULT_RAID, metavar="ID",
                   help="which raid: 'va' (default, Venomous Abyss) or 'mf' (Midnight Falls) – the raid "
                        "switch of lineups.html. Every raid has its own plans file and its own boss "
                        "numbers from 01: --raid mf --boss 02")
    g.add_argument("--make-alt", action="store_true",
                   help="one-off: clone every boss's main plan into an alt plan and record its "
                        "links in the plans file (bosses that already have one are skipped)")
    g.add_argument("--chars-in-notes", action="store_true",
                   help="write notes/texts/assignment markers with the CHARACTER names the players bring "
                        "to that boss (Roster Main/Alt char per the lineup) instead of player names "
                        "(default: player names; timeline.html converts them at NSRT export)")
    g.add_argument("--plans-file", default=None,
                   help="boss list with view/edit links (default: the --raid's file — "
                        "venomabyss_plans.txt, midnightfalls_plans.txt for --raid mf — "
                        "next to this script)")

    g = ap.add_argument_group("what to change")
    g.add_argument("--dry-run", action="store_true",
                   help="show every change but save nothing (no clone, no in-place write)")
    g.add_argument("--check", action="store_true",
                   help="report markers not in the roster, spelling/class mismatches and "
                        "roster players missing from the plan (changes nothing by itself)")
    g.add_argument("--sync-names", action="store_true",
                   help="rename every marker to the exact roster spelling and sync all "
                        "class/spec icons + border colors (implies --sync-icons)")
    g.add_argument("--sync-icons", action="store_true",
                   help="sync class/spec icons + border colors of all markers to the roster "
                        "without touching spellings (always on in --boss mode)")
    g.add_argument("--normalize", action="store_true",
                   help="make all player-name markers uniform: icon scale 0.28, name font 12, "
                        "most common label background (see --marker-scale/--marker-font)")
    g.add_argument("--marker-scale", type=float, default=None, metavar="S",
                   help="with --normalize: icon scale for player markers (default 0.28)")
    g.add_argument("--marker-font", type=int, default=None, metavar="PX",
                   help="with --normalize: name font size for player markers (default 12)")
    g.add_argument("--file", default=None, metavar="TXT",
                   help="read swaps/renames from a text file, one per line (same syntax as "
                        "on the command line); blank lines and # comments are ignored")

    g = ap.add_argument_group("manual mode: roster source and saving")
    g.add_argument("--sheet", default=DEFAULT_SHEET, metavar="URL",
                   help="roster Google Sheet URL (class = cell fill color; needs openpyxl)")
    g.add_argument("--gid", default=DEFAULT_GID, help="roster tab gid in that sheet")
    g.add_argument("--name", default=None,
                   help="name for the cloned plan (default: '<old name> v2')")
    g.add_argument("--in-place", action="store_true",
                   help="save back to the SAME plan instead of cloning (needs --key or "
                        "--cookie; automatic when an edit link is pasted)")
    g.add_argument("--key", default="",
                   help="plan access key (tail of the /plan/<code>/<key> edit link, or "
                        "browser DevTools -> Local Storage -> raidplan.io -> rp:planKeys)")
    g.add_argument("--cookie", default="",
                   help="raidplan.io Cookie header value, for plans owned by a logged-in account")

    g = ap.add_argument_group("restore a backup")
    g.add_argument("--restore", nargs="?", const="latest", default=None,
                   metavar="FILE|latest|revN",
                   help="push a backup_<code>_rev<N>.json (written before every in-place save "
                        "into the script folder) back to its plan. FILE = path of the backup; "
                        "'latest' (default) or 'rev37' picks a backup of the plan named by "
                        "--boss NN or the plan argument. The current document is backed up "
                        "first. Edit key: plans file, edit link or --key. Works with --dry-run.")
    g.add_argument("--list-backups", action="store_true",
                   help="list the backup files per plan (newest first) and exit")

    # A doubled "--boss --boss 02" (update_plans.bat used to prepend --boss
    # even when the user typed it) would make argparse abort; collapse it.
    argv = sys.argv[1:]
    while any(argv[i] == "--boss" and argv[i + 1] == "--boss"
              for i in range(len(argv) - 1)):
        i = next(i for i in range(len(argv) - 1)
                 if argv[i] == "--boss" and argv[i + 1] == "--boss")
        del argv[i]
    args = ap.parse_args(argv)
    if not args.plans_file:
        args.plans_file = plans_file_for(args.raid)

    # --boss is greedy (nargs=+), so swaps/renames typed after it land in its
    # list ("--boss 02 Miky-Hase"); ones typed before it land in the plan
    # slot. In boss mode anything that isn't a plan number (or 'all') is a
    # swap/rename.
    if args.boss:
        keep = []
        for b in args.boss:
            (keep if re.fullmatch(r"(?i)all|\d{1,2}", b.strip())
             else args.renames).append(b)
        if not keep:
            sys.exit("--boss needs plan numbers (or 'all'), e.g. --boss 02 "
                     "Miky-Hase — got only swaps/renames.")
        args.boss = keep
        if args.plan:
            args.renames = [args.plan] + args.renames
            args.plan = None

    pairs = list(args.renames)
    if args.file:
        with open(args.file, encoding="utf-8-sig") as f:
            pairs += [line.strip() for line in f
                      if line.strip() and not line.lstrip().startswith("#")]

    renames = {}
    for pair in pairs:
        a, b, swap = parse_pair(pair)
        renames[a] = b
        if swap:
            renames[b] = a

    if args.make_alt:
        make_alt_plans(args)
        return

    if args.restore is not None or args.list_backups:
        if renames:
            sys.exit("--restore replaces the whole document — swaps/renames cannot be "
                     "combined with it (restore first, then run them separately).")
        restore_mode(args)
        return

    if args.boss:
        boss_mode(args, renames)
        return

    if not args.plan:
        sys.exit("Give a plan URL/code, or use --boss NN / --boss all.")
    if not renames and not args.check and not args.normalize and not args.sync_names:
        sys.exit("No renames given (and no --check/--normalize/--sync-names) — nothing to do.")

    code, url_key = plan_code(args.plan)
    if url_key and not args.key:
        args.key = url_key
        if not args.in_place:
            args.in_place = True
            print("Edit link detected — will save changes back to this plan (in place).")
    print(f"Fetching plan {code} ...")
    plan, doc = fetch_plan(code)

    print("Loading roster sheet ...")
    roster, tab = load_roster(args.sheet, args.gid)
    print(f"  tab '{tab}': {len(roster)} raiders")
    process_plan(code, args, doc, plan, renames, roster)


def process_plan(code, args, doc, plan, renames, roster, text_map=None, groups=None):
    """Apply renames/--sync-names/--check/--normalize to a fetched plan
    document and save it (clone, or in place per args).

    text_map (boss mode, from char_text_map) says what notes, text labels and
    assignment markers should call each player — their CHARACTER name on this
    boss; without it they just get the renames. Markers that are exactly a
    player (or character) name keep their text unless renamed."""
    original_doc = json.loads(json.dumps(doc))  # pristine copy for --in-place backup
    cap = text_map is not None   # boss mode: only capitalised mentions
    text_map = dict(text_map or {})
    groups = {o: set(g) for o, g in (groups or {}).items()}

    # Warn early about unknown replacement names, and resolve their classes.
    new_class = {}
    sync_icons = args.sync_names or getattr(args, "sync_icons", False)
    plan_specs = plan_spec_hints(doc, roster)
    for old, new in renames.items():
        hit = None if is_buyer(new) else roster_lookup(roster, new)
        if is_buyer(new):
            print(f"  {old} -> {new}: boost buyer — takes the marker and assignments, "
                  f"class icon becomes a skull")
        elif hit:
            new_class[old] = hit
            print(f"  {old} -> {new}: {new} is {hit[1]} ({hit[2]}"
                  f"{', spec ' + hit[3] if hit[3] else ''}"
                  f"{', character ' + hit[4] if hit[4] else ''}) in the roster")
        else:
            close = difflib.get_close_matches(new, list(roster), n=1, cutoff=0.6)
            hint = f" — did you mean '{roster[close[0]][0]}'?" if close else ""
            print(f"  WARNING: '{new}' not found in roster — icon/color will be "
                  f"kept from '{old}'{hint}")

    if args.sync_names:
        plan_names = {}
        for node in doc["nodes"]:
            if node["type"] == "marker":
                txt = (node["attr"].get("text") or "").strip()
                if txt:
                    plan_names.setdefault(norm(txt), set()).add(txt)
        print("Syncing marker names to roster spelling:")
        n_sync = 0
        for variants in sorted(plan_names.values(), key=lambda v: min(v).lower()):
            if any(norm(o) == norm(min(variants)) for o in renames):
                continue  # explicit Old=New from the command line wins
            hit = roster_lookup(roster, min(variants))
            if hit is None:
                print(f"  ?  '{min(variants)}' has no roster match - left as is")
                continue
            wrong = sorted(v for v in variants if v != hit[0])
            if wrong:
                renames[wrong[0]] = hit[0]
                new_class.setdefault(wrong[0], hit)
                print(f"  ~  {' / '.join(wrong)} -> {hit[0]}  ({hit[1]}, {hit[2]})")
                n_sync += 1
        if not n_sync:
            print("  all marker names already match the sheet")

    # renames not covered by the text map (manual mode, --sync-names) go
    # into texts as they are
    for old, new in renames.items():
        text_map.setdefault(norm(old), new)
        groups.setdefault(old, set()).add(norm(old))

    marker_hits = text_hits = icon_hits = 0
    hits, thits = {}, {}   # per rename key (markers) / per text-map key (texts)
    unknown = set()
    mismatch = set()
    class_fixed = set()
    class_wrong = set()
    for node in doc["nodes"]:
        attr = node.get("attr", {})
        if node["type"] == "marker":
            txt = attr.get("text") or ""
            if txt:
                hit_key = next((o for o in renames if norm(o) == norm(txt)), None)
                if hit_key:
                    if attr["text"] != renames[hit_key]:
                        attr["text"] = renames[hit_key]
                        marker_hits += 1
                    hits[norm(hit_key)] = hits.get(norm(hit_key), 0) + 1
                    info = new_class.get(hit_key)
                    if is_buyer(renames[hit_key]):
                        # buyer: skull instead of the replaced player's class icon
                        if ASSET_RE.match(attr.get("asset") or ""):
                            attr["asset"] = BUYER_ASSET
                            if attr.get("border"):
                                attr["border"] = BUYER_BORDER
                            icon_hits += 1
                    elif info:
                        disp, cls, role, sheet_spec = info[:4]
                        if sync_marker_icon(attr, cls, role, sheet_spec, disp, plan_specs):
                            icon_hits += 1
                elif not roster_lookup_exact(roster, txt):
                    # assignment markers hold a name inside longer text
                    # ("T1 Ahaaferos", "Soak: Gina + Houdy") — rename/swap
                    # those too, with character names in boss mode (text
                    # only; the icon stays as authored). A marker that IS a
                    # player/character name keeps the player name.
                    new_txt, n = replace_in_text(txt, text_map, thits, cap)
                    if n:
                        attr["text"] = txt = new_txt
                        text_hits += n
                if not hit_key and (args.check or sync_icons):
                    hit = roster_lookup(roster, txt)
                    if not hit:
                        unknown.add(txt)
                    else:
                        if hit[0] != txt:
                            mismatch.add((txt, hit[0]))
                        disp, cls, role, sheet_spec = hit[:4]
                        m = ASSET_RE.match(attr.get("asset") or "")
                        if not m:
                            pass  # not a class icon (raid mark etc.) — leave it
                        elif sync_icons:
                            res = sync_marker_icon(attr, cls, role, sheet_spec, disp, plan_specs)
                            if res:
                                icon_hits += 1
                                short = lambda a: a.rsplit("/", 1)[-1][:-4]
                                class_fixed.add((txt, short(res[0]), short(res[1])))
                        elif m.group(1) != cls:
                            class_wrong.add((txt, m.group(1), cls))
        elif node["type"] == "itext":
            attr["text"], n = replace_in_text(attr.get("text"), text_map, thits, cap)
            text_hits += n

    for key in ("header_notes_raw", "footer_notes_raw"):
        doc[key], n = replace_in_text(doc.get(key) or "", text_map, thits, cap)
        text_hits += n
    step_notes = []
    for note in doc.get("step_notes_raw") or []:
        note, n = replace_in_text(note or "", text_map, thits, cap)
        text_hits += n
        step_notes.append(note)

    fmt_hits = 0
    if args.normalize:
        from collections import Counter
        named = [n for n in doc["nodes"]
                 if n["type"] == "marker" and (n["attr"].get("text") or "").strip()]
        if named:
            t_scale = args.marker_scale or 0.28
            t_font = args.marker_font or 12
            t_bg = Counter(n["attr"].get("labelBackground") for n in named).most_common(1)[0][0]
            print(f"\nNormalizing {len(named)} player markers to scale {t_scale}, "
                  f"font {t_font}, label background {t_bg or 'none'} ...")
            for n in named:
                changed = (round(n["meta"]["scale"]["x"], 2) != t_scale
                           or round(n["meta"]["scale"]["y"], 2) != t_scale
                           or n["attr"].get("fontSize") != t_font
                           or n["attr"].get("labelBackground") != t_bg)
                if changed:
                    n["meta"]["scale"]["x"] = n["meta"]["scale"]["y"] = t_scale
                    n["attr"]["fontSize"] = t_font
                    n["attr"]["labelBackground"] = t_bg
                    fmt_hits += 1
            print(f"  {fmt_hits} markers reformatted, {len(named) - fmt_hits} already matched.")

    print(f"\nChanged {marker_hits} player markers, {text_hits} mentions in texts/notes, "
          f"{icon_hits} class icons updated" +
          (f", {fmt_hits} markers reformatted." if args.normalize else "."))
    if thits:
        print("Names in notes/texts/assignments" + (" -> " + ("character" if getattr(args, "chars_in_notes", False)
                                                              else "player") + " names:" if cap else ":"))
        for k, n in sorted(thits.items(), key=lambda kv: norm(kv[0])):
            print(f"  - {k} -> {text_map[norm(k)]} ({n}x)")
    for old in renames:
        if not hits.get(norm(old)) and not any(norm(k) in groups.get(old, ()) for k in thits):
            print(f"  WARNING: '{old}' does not appear anywhere in the plan — check the spelling")
    if args.check and unknown:
        print("Markers whose name is NOT in the roster sheet:")
        for t in sorted(unknown):
            print(f"  - {t}")
    if args.check and mismatch:
        print("Markers spelled differently than the roster sheet (fix with --sync-names):")
        for t, r in sorted(mismatch):
            print(f"  - {t}  (sheet: {r})")
    if class_fixed:
        print("Class/spec icons synced to the roster sheet:")
        for t, old_cls, cls in sorted(class_fixed):
            print(f"  - {t}: {old_cls} -> {cls}")
    if ASSUMED_TANK_ROLES:
        print(f"  (roles {', '.join(repr(r) for r in sorted(ASSUMED_TANK_ROLES))} "
              f"were treated as tank)")
    if ASSUMED_DPS_SPECS:
        print("  DPS spec guessed (class has several): " +
              ", ".join(f"{p} -> {s}" for p, s in sorted(ASSUMED_DPS_SPECS.items())))
        print("  -> to change: fill 'Main spec' in the Roster tab (e.g. fury, frost, "
              "affliction), or edit SPEC_BY_ROLE in raidplan.py")
        ASSUMED_DPS_SPECS.clear()
    if args.check and class_wrong:
        print("Markers whose class differs from the roster sheet (fix with --sync-names):")
        for t, old_cls, cls in sorted(class_wrong):
            print(f"  - {t}: plan {old_cls}, sheet {cls}")
    if args.check:
        if not unknown and not mismatch and not class_wrong:
            print("All plan names and classes match the roster sheet.")
        matched = set()
        for node in doc["nodes"]:
            if node["type"] == "marker":
                txt = (node["attr"].get("text") or "").strip()
                hit = roster_lookup(roster, txt) if txt else None
                if hit:
                    matched.add(hit[0])
        missing = [v for _, v in sorted(roster.items()) if v[0] not in matched]
        if missing:
            print("Roster raiders not present in the plan:")
            for disp, cls, role, *_ in missing:
                print(f"  - {disp} ({cls}, {role})")

    if args.dry_run:
        print("\nDry run — no plan created.")
        return
    if not (marker_hits or text_hits or icon_hits or fmt_hits):
        print("\nNo changes to make — plan left untouched."
              if (args.check or args.sync_names or args.in_place)
              else "\nNothing matched — no plan created.")
        return

    headers = {"Cookie": args.cookie} if args.cookie else None
    if args.in_place:
        if not (args.key or args.cookie):
            print("\n--in-place needs --key (access key) or --cookie (login session) "
                  "to prove you own the plan.\n")
            sys.exit(key_help(code))
        target, key = code, args.key
        print()
        write_backup(code, plan_revision(plan, original_doc), original_doc)
        print("  (undo with: raidplan.py --restore <that file>)")
        print("Saving to the original plan ...")
    else:
        print("\nCloning plan ...")
        clone = http_json(f"https://raidplan.io/api/plans/{code}/clone", payload={}, headers=headers)
        target, key = clone["plan"]["code"], clone["access_key"]

    doc["step_notes_raw"] = step_notes
    save_plan(target, key, doc,
              args.name or (plan["name"] if args.in_place else f"{plan['name']} v2"),
              headers, in_place=args.in_place)

    if args.in_place:
        print(f"Done. Plan updated in place:  https://raidplan.io/plan/{target}")
    else:
        print(f"Done. New plan:  https://raidplan.io/plan/{target}")
        print(f"Edit link (keep private, grants edit access):")
        print(f"  https://raidplan.io/plan/{target}/{key}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
