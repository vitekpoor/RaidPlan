#!/usr/bin/env python3
"""Defensive usage per boss ability cast from a Warcraft Logs report -> Boss Sequence Alerts presets.

    python tools/bsa/wcl_defs.py REPORT                      # list bosses, abilities, defensives per cast
    python tools/bsa/wcl_defs.py REPORT --boss nalorakk      # only that boss (name part or encounter id)
    python tools/bsa/wcl_defs.py REPORT --ability 1243011 --export   # --boss is optional
    python tools/bsa/wcl_defs.py --remove 3209:1243011       # drop a preset again

A defensive (any spell of the addon's ability menu, read from BossSequenceAlerts.lua) counts for a
boss cast when the player pressed it between --before seconds ahead of the cast start and --after
seconds past it. --export stores the result in presets.json and regenerates
addon/BossSequenceAlerts/Presets.lua; the addon imports new or changed presets on the next login
(run addon\\install_bsa.bat first).

The addon matches BigWigs bars by their option key, which is not always the spell id seen in the
log. Keys are read from the installed BigWigs / LittleWigs module of the encounter and paired with
the log ability by id, else by spell name; --key forces one (e.g. a debuff that always follows
another bar: Galvanized after Lightning Spire -> --ability 266923 --key 1291618 --gap 12).

WCL API credentials: tools/flopik/flopik.config.json (wcl_client_id / wcl_client_secret).
"""
import argparse
import base64
import collections
import glob
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
ADDON_LUA = os.path.join(ROOT, "addon", "BossSequenceAlerts", "BossSequenceAlerts.lua")
PRESETS_LUA = os.path.join(ROOT, "addon", "BossSequenceAlerts", "Presets.lua")
PRESETS_JSON = os.path.join(HERE, "presets.json")
WCL_CONFIG = os.path.join(ROOT, "tools", "flopik", "flopik.config.json")
MAX_PER_CAST = 8  # the addon shows at most 8 abilities per cast


# ---------------------------------------------------------------- WCL API

_token = None


def token():
    global _token
    if _token is None:
        c = json.load(open(WCL_CONFIG, encoding="utf-8"))
        auth = base64.b64encode(f"{c['wcl_client_id']}:{c['wcl_client_secret']}".encode()).decode()
        req = urllib.request.Request("https://www.warcraftlogs.com/oauth/token",
                                     data=b"grant_type=client_credentials",
                                     headers={"Authorization": "Basic " + auth})
        _token = json.load(urllib.request.urlopen(req))["access_token"]
    return _token


def gql(query, variables):
    req = urllib.request.Request("https://www.warcraftlogs.com/api/v2/client",
                                 data=json.dumps({"query": query, "variables": variables}).encode(),
                                 headers={"Authorization": "Bearer " + token(),
                                          "Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req))
    if "errors" in r:
        sys.exit("WCL API: " + json.dumps(r["errors"])[:600])
    return r["data"]


def events(code, fight, flt, start, end):
    out = []
    while start is not None:
        d = gql("""query($c:String!,$f:[Int],$s:Float,$e:Float,$x:String){reportData{report(code:$c){
          events(fightIDs:$f,startTime:$s,endTime:$e,filterExpression:$x,limit:10000){data nextPageTimestamp}}}}""",
                {"c": code, "f": [fight], "s": start, "e": end, "x": flt})
        ev = d["reportData"]["report"]["events"]
        out += ev["data"]
        start = ev["nextPageTimestamp"]
    return out


def load_report(code):
    d = gql("""query($c:String!){reportData{report(code:$c){title
      fights{id name encounterID difficulty kill startTime endTime keystoneLevel
        dungeonPulls{name startTime endTime encounterID kill}}
      masterData{actors(type:"Player"){id name subType} abilities{gameID name}}}}}""", {"c": code})
    return d["reportData"]["report"]


def boss_pulls(report):
    """Every boss attempt: raid fights and the boss pulls inside Mythic+ runs."""
    out = []
    for f in report["fights"]:
        if f.get("dungeonPulls"):
            for p in f["dungeonPulls"]:
                if p.get("encounterID"):
                    out.append({"fight": f["id"], "name": p["name"], "encounterID": p["encounterID"],
                                "start": p["startTime"], "end": p["endTime"], "kill": p.get("kill"),
                                "where": f"{f['name']} +{f.get('keystoneLevel') or '?'}"})
        elif f.get("encounterID"):
            out.append({"fight": f["id"], "name": f["name"], "encounterID": f["encounterID"],
                        "start": f["startTime"], "end": f["endTime"], "kill": f.get("kill"),
                        "where": f"fight {f['id']}"})
    return out


# ---------------------------------------------------------------- local data

def menu_abilities():
    """Spell ids of the addon's ability menu, in menu order: {id: name}."""
    src = open(ADDON_LUA, encoding="utf-8").read()
    block = src[src.index("local ABILITY_MENU = {"):src.index("local ABILITY_NAMES")]
    return {int(i): n for i, n in re.findall(r'\{ id = (\d+),\s*name = "([^"]+)"', block)}


def addons_dir():
    for c in (os.environ.get("WOW_ADDONS"),
              os.path.join(ROOT, "..", "_retail_", "Interface", "AddOns")):
        if c and os.path.isdir(c):
            return os.path.abspath(c)
    return None


def bigwigs_keys(encounter_id):
    """Bar option keys of the installed BigWigs / LittleWigs module: {key: spell name from its comment}."""
    root = addons_dir()
    if not root:
        return {}
    for path in glob.glob(os.path.join(root, "*Wigs*", "**", "*.lua"), recursive=True):
        try:
            src = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if not re.search(r"SetEncounterID\(\s*%d\s*\)" % encounter_id, src):
            continue
        keys = {}
        used = set(int(k) for k in re.findall(r":(?:CD)?Bar\(\s*(\d{4,})", src))
        for k, name in re.findall(r"^\s*\{?\s*(\d{4,})\s*[,}][^\n]*?--\s*([^\n(]+)", src, re.M):
            if int(k) in used:
                keys.setdefault(int(k), name.strip())
        for k in used:
            keys.setdefault(k, "")
        return keys
    return {}


# ---------------------------------------------------------------- analysis

def analyse(code, report, pull, defensives, before, after, wanted=(), gap=3):
    names = {a["gameID"]: a["name"] for a in report["masterData"]["abilities"]}
    players = {a["id"]: a for a in report["masterData"]["actors"]}
    enemy = events(code, pull["fight"], "source.disposition = 'enemy' and type in ('begincast','cast')",
                   pull["start"], pull["end"])
    ids = ",".join(str(i) for i in defensives)
    used = events(code, pull["fight"], f"type = 'cast' and source.type = 'player' and ability.id in ({ids})",
                  pull["start"], pull["end"])

    # One time per boss cast: the cast start when the log has it, else the cast itself.
    casts = collections.defaultdict(list)
    via = {}  # ability -> event type used when it has no cast events
    for kind in ("begincast", "cast"):
        for e in enemy:
            if e["type"] != kind or e.get("sourceID") in players:
                continue
            t = e["timestamp"]
            times = casts[e["abilityGameID"]]
            # Several mobs casting at once are one cast, and so is the 'cast'
            # event that completes a 'begincast' seen up to 12 s earlier.
            lo, hi = (-1500, 1500) if kind == "begincast" else (-1500, 12000)
            if not any(lo <= t - x <= hi for x in times):
                times.append(t)
    # A requested ability the boss never "casts" (a debuff such as Infernocore):
    # time it by when the debuff lands on players, or else by its damage.
    missing = [i for i in wanted if i not in casts]
    if missing:
        extra = events(code, pull["fight"],
                       "type in ('applydebuff','damage') and target.type = 'player' and ability.id in (%s)"
                       % ",".join(str(i) for i in missing), pull["start"], pull["end"])
        for kind in ("applydebuff", "damage"):
            for e in extra:
                times = casts.get(e["abilityGameID"], [])
                if e["type"] != kind or (kind == "damage" and e["abilityGameID"] in via and via[e["abilityGameID"]] != kind):
                    continue
                if not any(abs(e["timestamp"] - x) <= gap * 1000 for x in times):
                    casts[e["abilityGameID"]].append(e["timestamp"])
                    via[e["abilityGameID"]] = kind

    out = []
    for ability, times in casts.items():
        times.sort()
        rows = []
        for t in times:
            hits = [e for e in used if t - before * 1000 <= e["timestamp"] <= t + after * 1000]
            hits.sort(key=lambda e: e["timestamp"])
            rows.append({"t": (t - pull["start"]) / 1000,
                         "defs": [{"id": e["abilityGameID"], "dt": (e["timestamp"] - t) / 1000,
                                   "player": players.get(e["sourceID"], {}).get("name", "?"),
                                   "class": players.get(e["sourceID"], {}).get("subType", "")} for e in hits]})
        out.append({"id": ability, "name": names.get(ability, f"Spell {ability}"), "casts": rows,
                    "via": via.get(ability),
                    "total": sum(len(r["defs"]) for r in rows)})
    out.sort(key=lambda a: (-a["total"], a["id"]))
    return out


def pick_key(ability, keys, forced):
    if forced:
        return forced
    if ability["id"] in keys:
        return ability["id"]
    for k, name in keys.items():
        if name and name.lower() == ability["name"].lower():
            return k
    return None


# ---------------------------------------------------------------- presets

def lua_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_presets_lua(presets):
    lines = ["-- Generated by tools/bsa/wcl_defs.py - do not edit, re-run the tool instead.",
             "-- Sequences built from Warcraft Logs: which defensives a group pressed on each cast.",
             "-- The addon imports an entry once per `version`; a re-export replaces the imported copy.",
             "BossSequenceAlertsPresets = {"]
    for pid in sorted(presets):
        p = presets[pid]
        lines.append("    {")
        lines.append(f"        id = {lua_str(pid)}, version = {lua_str(p['version'])},")
        lines.append(f"        name = {lua_str(p['name'])}, match = {lua_str(p['match'])}, spellID = {p['spellID']},")
        lines.append(f"        encounterID = {p['encounterID']}, source = {lua_str(p['source'])},")
        lines.append("        abilities = {")
        for n in sorted(p["abilities"], key=int):
            lines.append(f"            [{n}] = {{ {', '.join(str(i) for i in p['abilities'][n])} }},")
        lines.append("        },")
        if p.get("times"):
            lines.append("        times = { " + ", ".join(f"[{n}] = {p['times'][n]}" for n in sorted(p["times"], key=int)) + " },")
        lines.append("    },")
    lines.append("}")
    with open(PRESETS_LUA, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def load_presets():
    if os.path.exists(PRESETS_JSON):
        return json.load(open(PRESETS_JSON, encoding="utf-8"))
    return {}


def save_presets(presets):
    with open(PRESETS_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(presets, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    write_presets_lua(presets)


# ---------------------------------------------------------------- main

def main():
    # Player names can hold characters the console code page lacks.
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("report", nargs="?", help="Warcraft Logs report code or URL")
    ap.add_argument("--boss", help="boss name part or encounter id")
    ap.add_argument("--ability", action="append", type=int, help="boss spell id from the log (repeatable)")
    ap.add_argument("--key", type=int, help="BigWigs option key to match in game (with one --ability)")
    ap.add_argument("--before", type=float, default=8, help="seconds before the cast start (default 8)")
    ap.add_argument("--after", type=float, default=3, help="seconds after the cast start (default 3)")
    ap.add_argument("--gap", type=float, default=3,
                    help="for an ability timed by debuff/damage: hits closer than this many seconds are one cast (default 3)")
    ap.add_argument("--export", action="store_true", help="store the selected abilities as addon presets")
    ap.add_argument("--remove", action="append", help="preset id (encounterID:key) to delete")
    ap.add_argument("--all", action="store_true", help="also list abilities without a BigWigs bar or without any defensive")
    a = ap.parse_args()

    if a.remove:
        presets = load_presets()
        for pid in a.remove:
            print(("removed " if presets.pop(pid, None) else "not found ") + pid)
        save_presets(presets)
        if not a.report:
            return
    if not a.report:
        ap.error("report code needed")

    code = re.sub(r".*/reports/", "", a.report).split("?")[0].split("#")[0].strip("/")
    report = load_report(code)
    defensives = menu_abilities()
    pulls = boss_pulls(report)
    if a.boss:
        pulls = [p for p in pulls if a.boss.lower() in p["name"].lower() or a.boss == str(p["encounterID"])]
    if not pulls:
        sys.exit("no boss pull matches")
    if a.export and not a.ability:
        sys.exit("--export needs at least one --ability (spell id from the listing)")

    presets = load_presets()
    exported = 0
    best = {}
    done = set()
    found = set()
    failed = []
    for pull in pulls:
        keys = bigwigs_keys(pull["encounterID"])
        dur = (pull["end"] - pull["start"]) / 1000
        print(f"\n=== {pull['name']}  (encounter {pull['encounterID']}, {pull['where']}, "
              f"{'kill' if pull['kill'] else 'wipe'}, {dur:.0f}s)")
        if keys:
            print("    BigWigs bars: " + ", ".join(f"{k} {n}".strip() for k, n in sorted(keys.items())))
        else:
            print("    BigWigs bars: module not found - pass --key when exporting")
        for ab in analyse(code, report, pull, defensives, a.before, a.after, a.ability or (), a.gap):
            if a.ability and ab["id"] not in a.ability:
                continue
            key = pick_key(ab, keys, a.key if a.ability and len(a.ability) == 1 else None)
            # Without --all only abilities BigWigs has a bar for: the rest cannot trigger an alert.
            if not a.ability and not a.all and (ab["total"] == 0 or not key):
                continue
            found.add(ab["id"])
            if ab.get("via"):
                print(f"\n  (no cast events for {ab['id']}: timed by '{ab['via']}' events on players)", end="")
            print(f"\n  {ab['name']}  [{ab['id']}]  {len(ab['casts'])} casts, {ab['total']} defensives"
                  + (f"  -> BigWigs key {key}" if key else "  -> no BigWigs bar"))
            for n, row in enumerate(ab["casts"], 1):
                defs = ", ".join(f"{defensives[d['id']]} ({d['player']} {d['dt']:+.1f}s)" for d in row["defs"])
                print(f"    {n:>2}. {int(row['t'] // 60)}:{row['t'] % 60:04.1f}  {defs or '-'}")
            if a.export:
                if not key:
                    print("    NOT exported: BigWigs has no bar for it. If it always follows one of the bars below,"
                          " tie it to that bar with --key.")
                    failed.append(f"{ab['id']} {ab['name']}: no BigWigs bar (bars of {pull['name']}: "
                                  + (", ".join(f"{k} {n}".strip() for k, n in sorted(keys.items())) or "none") + ")")
                    continue
                per_cast = {}
                for n, row in enumerate(ab["casts"], 1):
                    seen = []
                    for d in row["defs"]:
                        if d["id"] not in seen:
                            seen.append(d["id"])
                    if seen and n <= 20:
                        per_cast[str(n)] = seen[:MAX_PER_CAST]
                pid = f"{pull['encounterID']}:{key}"
                # Several pulls of one boss (wipes): keep the pull with the most casts.
                if best.get(pid, -1) >= len(ab["casts"]):
                    print(f"    skipped: another pull of this report has more casts for {pid}")
                    continue
                best[pid] = len(ab["casts"])
                presets[pid] = {
                    "version": f"{code}-{int(time.time())}",
                    "name": f"{pull['name']} - {keys.get(key) or ab['name']}",
                    "match": keys.get(key) or ab["name"],
                    "spellID": key,
                    "encounterID": pull["encounterID"],
                    "source": f"WCL {code} ({pull['where']})",
                    "abilities": per_cast,
                    "times": {str(n): round(row["t"], 1) for n, row in enumerate(ab["casts"], 1) if n <= 20},
                }
                exported += 0 if pid in done else 1
                done.add(pid)
                print(f"    exported as preset {pid}")
    for i in a.ability or ():
        if i not in found:
            failed.append(f"{i}: not found in this report (no enemy cast, debuff or damage with that id) - "
                          "run without --ability to list what the log has")
    if failed:
        print("\n!!! NOT EXPORTED / NOT FOUND:")
        for line in failed:
            print("    " + line)
    if a.export:
        save_presets(presets)
        print(f"\n{exported} preset(s) written to {os.path.relpath(PRESETS_LUA, ROOT)} "
              f"({len(presets)} in total). Run addon\\install_bsa.bat, then /reload.")


if __name__ == "__main__":
    main()
