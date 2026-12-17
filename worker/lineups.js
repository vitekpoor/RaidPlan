// Boss lineups (Boss sestavy) – table lineups (0005): one row per boss with the raid date and 20 player slots.
//   GET /api/lineups        { bosses: [{ no, name, planView, guideUrl, date, slots: [20 names], updatedAt }], size }
//                           a slot is the player name, or "Player (Class)" when they bring a character of another
//                           class than their main (lineups.html dropdown lists dual-class players once per class;
//                           raidplan.py swaps icon/role to that alt, attendance.py strips the suffix)
//                           "Kupec 1", "Kupec 2" … = a boosted buyer taking the slot (not in the roster; raidplan.py
//                           hands them the marker + assignments of the player they replace)
//   every endpoint takes ?raid=va|mf (default va = Venomous Abyss; mf = Midnight Falls, its own bosses 01, 02) – see RAIDS
//   PUT /api/lineups        (admin) { set?, raid?, bosses: [{ no, date, slots, planView? }] } – bosses not sent are left as they are
// Two lineup SETS: "main" (default) and "alt" (the alt raid) – every endpoint takes ?set=alt (PUT: body.set). The alt set
// has its own slots, dates and its own RaidPlan.io plans (clones of the main ones, 5th column of BOSSES), so trying new
// players on the alt raid and syncing its plans never touches the main lineup. Alt rows live in the same table under
// boss_no "alt-01" …; until an alt boss is saved for the first time it shows the main boss's slots/date (inherited: true).
//   GET /api/lineups.csv    the old sheet layout (Boss / Odkazy / Datum / Hráčů / blank / 1..20) read by
//                           tools/raidplan/raidplan.py --boss and tools/attendance/attendance.py
// Absence colouring for the page comes from /api/absence; nothing else depends on the sheet tab any more.

import { json, nowIso, csvLine, CORS } from "./lib.js";

export const LINEUP_SIZE = 20;
export const GUIDE_URL = "https://eternal-shadows.vitek-poor.workers.dev/raid";
export const BOSSES = [
  // no, name, main plan, guide anchor, alt plan (clone made by raidplan.py --make-alt, 2026-12-07)
  ["01", "Nek'zali", "https://raidplan.io/plan/egs7gyaq69pg7xhs", "boss-1", "https://raidplan.io/plan/rsqqzksakse79tr7"],
  ["02", "Sentinels", "https://raidplan.io/plan/xtxvjvkrhxhh2bfs", "boss-2", "https://raidplan.io/plan/u6bkc5vpvbsdy9gs"],
  ["03", "Vashnik", "https://raidplan.io/plan/q8pqzrw3vf5p3q6c", "boss-3", "https://raidplan.io/plan/222frqrjta5839t2"],
  ["04", "Explorers", "https://raidplan.io/plan/w22burzhsdzwbhf4", "boss-4", "https://raidplan.io/plan/q7ss7k6t8y56tddr"],
  ["05", "Sszorak", "https://raidplan.io/plan/uaqafdx6g3bp6g79", "boss-5", "https://raidplan.io/plan/yykfv8chaf5u9sxw"],
  ["06", "Twin Fangs", "https://raidplan.io/plan/u7tdr98jetxpk3sd", "boss-6", "https://raidplan.io/plan/7xdquws5x7q76q4b"],
  ["07", "Coiled Altar", "https://raidplan.io/plan/v2p7xuwgtbauzh3k", "boss-7", "https://raidplan.io/plan/xhuyyjq8kcqgfrfx"],
  ["08", "Ula'tek", "https://raidplan.io/plan/v3u4qp9jugsdyzys", "boss-8", "https://raidplan.io/plan/xvey59udajcfk63x"],
  ["09", "Nymrissa", "https://raidplan.io/plan/g4skqtr53vrsx467", "boss-9", "https://raidplan.io/plan/4taddwjp3k53e2gp"],
];
// Midnight Falls = a SEPARATE raid (2026-12-13) with its own boss numbers 01, 02. Belo'ren has no plan yet (empty links →
// no "Plán ↗", the RaidPlan sync skips it).
const BOSSES_MF = [
  ["01", "Belo'ren", "", "mf-1", ""],
  ["02", "L'ura", "https://raidplan.io/plan/aj8sh59asrr6kc6k", "mf-2", "https://raidplan.io/plan/c36kcqg77hb6zwck"],
];
// Raids: every lineup endpoint takes ?raid=<id> (PUT / sync: body.raid), default "va". Rows of the first raid keep their
// old keys ("02", "alt-02"); other raids are prefixed with the raid id ("mf-02", "alt-mf-02").
export const RAIDS = [
  { id: "va", name: "Venomous Abyss", bosses: BOSSES },
  { id: "mf", name: "Midnight Falls", bosses: BOSSES_MF },
];
/** raid object for ?raid= / body.raid (unknown or missing → the first raid) */
export function lineupRaid(v) { const id = String(v || "").trim().toLowerCase(); return RAIDS.find((r) => r.id === id) || RAIDS[0]; }
const raidList = () => RAIDS.map((r) => ({ id: r.id, name: r.name }));
export const SETS = ["main", "alt"];
/** "alt" for ?set=alt / body.set "alt", otherwise "main" */
export function lineupSet(v) { return String(v || "").trim().toLowerCase() === "alt" ? "alt" : "main"; }
const rowKey = (set, no, raid) => (set === "alt" ? "alt-" : "") + (raid && raid !== RAIDS[0] ? raid.id + "-" : "") + no;
const CZ_DAYS = ["ne", "po", "út", "st", "čt", "pá", "so"];

export async function loadLineups(env, set = "main", raid = RAIDS[0]) {
  const rows = (await env.DB.prepare("SELECT * FROM lineups").all()).results;
  const byNo = new Map(rows.map((r) => [r.boss_no, r]));
  return raid.bosses.map(([no, name, plan, anchor, altPlan]) => {
    const own = byNo.get(rowKey(set, no, raid));
    const inherited = set === "alt" && !own;                 // alt boss never saved → shows the main boss
    const r = own || (inherited ? byNo.get(rowKey("main", no, raid)) : null) || {};
    let slots = [];
    try { slots = JSON.parse(r.slots || "[]"); } catch (e) { slots = []; }
    slots = slots.slice(0, LINEUP_SIZE).map((s) => String(s || ""));
    while (slots.length < LINEUP_SIZE) slots.push("");
    // the plan links in BOSSES win: lineups.plan_view is only the copy written by the first save of the row, so a plan
    // replaced in the code (alt plans moved to the account, 2026-12-17) must not stay shadowed by it
    const planView = set === "alt" ? altPlan || (own && own.plan_view) || "" : plan || r.plan_view || "";
    return { no, name, planView, guideUrl: `${GUIDE_URL}#${anchor}`, date: r.date || "", slots, updatedAt: (own && own.updated_at) || (inherited ? null : r.updated_at) || null, ...(inherited ? { inherited: true } : {}) };
  });
}

export async function getLineups(env, url) {
  const set = lineupSet(url && url.searchParams.get("set"));
  const raid = lineupRaid(url && url.searchParams.get("raid"));
  const bosses = await loadLineups(env, set, raid);
  let updated = null;
  bosses.forEach((b) => { if (b.updatedAt && (!updated || b.updatedAt > updated)) updated = b.updatedAt; });
  return json({ ok: true, set, raid: raid.id, raidName: raid.name, raids: raidList(), size: LINEUP_SIZE, updated, bosses }, 200, { "cache-control": "public, max-age=0, s-maxage=30" });
}

export async function putLineups(request, env) {
  let body;
  try { body = await request.json(); } catch (e) { return json({ ok: false, error: "body must be JSON" }, 400); }
  const list = Array.isArray(body.bosses) ? body.bosses : [];
  const set = lineupSet(body.set);
  const raid = lineupRaid(body.raid);
  const known = new Map(raid.bosses.map((b) => [b[0], b]));
  const stmts = [], now = nowIso();
  for (const b of list) {
    const no = String(b.no || "").padStart(2, "0");
    if (!known.has(no)) return json({ ok: false, error: `unknown boss ${b.no}` }, 400);
    const date = String(b.date || "").trim();
    if (date && !/^\d{4}-\d{2}-\d{2}$/.test(date)) return json({ ok: false, error: `${no}: date must be yyyy-mm-dd` }, 400);
    const slots = (Array.isArray(b.slots) ? b.slots : []).slice(0, LINEUP_SIZE).map((s) => String(s || "").trim());
    while (slots.length < LINEUP_SIZE) slots.push("");
    const plan = b.planView != null ? String(b.planView).trim() : known.get(no)[set === "alt" ? 4 : 2];
    stmts.push(env.DB.prepare(
      `INSERT INTO lineups (boss_no, boss, plan_view, date, slots, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6)
       ON CONFLICT(boss_no) DO UPDATE SET boss = excluded.boss, plan_view = excluded.plan_view, date = excluded.date, slots = excluded.slots, updated_at = excluded.updated_at`
    ).bind(rowKey(set, no, raid), known.get(no)[1], plan, date, JSON.stringify(slots), now));
  }
  if (stmts.length) await env.DB.batch(stmts);
  return json({ ok: true, set, raid: raid.id, bosses: stmts.length });
}

function czDate(iso) {
  if (!iso) return "";
  const d = new Date(iso + "T00:00:00Z");
  const [y, m, dd] = iso.split("-").map(Number);
  return `${CZ_DAYS[d.getUTCDay()]} ${dd}.${m}.${y}`;
}

export async function getLineupsCsv(env, url) {
  const bosses = await loadLineups(env, lineupSet(url && url.searchParams.get("set")), lineupRaid(url && url.searchParams.get("raid")));
  const lines = [
    csvLine(["Boss", ...bosses.map((b) => `${b.no} ${b.name}`)]),
    csvLine(["Odkazy", ...bosses.map((b) => `Plán ${b.planView}  Taktika ${b.guideUrl}`)]),
    csvLine(["Datum", ...bosses.map((b) => czDate(b.date))]),
    csvLine(["Hráčů", ...bosses.map((b) => `${b.slots.filter(Boolean).length} / ${LINEUP_SIZE}`)]),
    csvLine(["", ...bosses.map(() => "")]),
  ];
  for (let i = 0; i < LINEUP_SIZE; i++) lines.push(csvLine([String(i + 1), ...bosses.map((b) => b.slots[i] || "")]));
  return new Response(lines.join("\r\n") + "\r\n", { headers: { "content-type": "text/csv; charset=utf-8", "cache-control": "no-store", ...CORS } });
}
