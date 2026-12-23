local ADDON = ...
local floor = math.floor
local VERSION = C_AddOns and C_AddOns.GetAddOnMetadata and C_AddOns.GetAddOnMetadata(ADDON, "Version") or "?"

-- Midnight (12.x) hands addons "secret" values during encounters (e.g. the
-- spell name of a Blizzard timeline event). Any string/compare operation on
-- one is an error, so everything coming from outside is checked first.
local issecret = issecretvalue or function() return false end

-- Set in InitDB() once ADDON_LOADED fires; SavedVariables are not available
-- yet while this file is executing, so caching the global here would capture
-- a throwaway table that WoW later replaces with the data loaded from disk.
local DB

local function Print(msg)
    DEFAULT_CHAT_FRAME:AddMessage("|cff00ff98Boss Sequence Alerts|r: " .. tostring(msg))
end

local function DefaultSequence()
    return {
        name = "Vexamus - Arcane Orb",
        match = "Arcane Orb",
        spellID = 385981,
        lead = 5,
        duration = 2.5,
        enabled = true,
        texts = {
            "Personals",
            "Personals + Litany",
            "Zephyr Conduit",
            "Personals + Cocoon + Litany",
            "AMZ",
            "Personals + Litany",
            "Personals",
            "Zephyr Conduit + Litany",
            "Personals + Cocoon",
            "Personals + Darkness + Litany",
            "Kill before - w/e we have",
        },
    }
end

local function InitDB()
    if DB then return end
    BossSequenceAlertsDB = BossSequenceAlertsDB or {}
    DB = BossSequenceAlertsDB
    DB.sequences = DB.sequences or {}
    if #DB.sequences == 0 then
        DB.sequences[1] = DefaultSequence()
    end

    DB.display = DB.display or {}
    local d = DB.display
    d.point = d.point or "CENTER"
    d.relPoint = d.relPoint or "CENTER"
    if d.x == nil then d.x = 0 end
    if d.y == nil then d.y = 180 end
    d.fontSize = d.fontSize or 32
    d.font = d.font or "Fonts\\FRIZQT__.TTF"
    if d.outline == nil then d.outline = "OUTLINE" end
    d.r = d.r or 1
    d.g = d.g or 0.82
    d.b = d.b or 0
end

-- ---------- Ability database (externals / defensives per class) ----------

local ABILITY_MENU = {
    -- Items first so they are not lost among the classes.
    { name = "Trinkets", color = "FFFFFF", abilities = {
        { id = -270162, name = "Soulcoiler Ritual Vessel", icon = "Interface\\Icons\\inv_121_trinket_raid_ulatek_ritualvessel" },
    }},
    { name = "Death Knight", color = "C41E3A", abilities = {
        { id = 51052,  name = "Anti-Magic Zone" },
        { id = 48707,  name = "Anti-Magic Shell" },
        { id = 48792,  name = "Icebound Fortitude" },
        { id = 55233,  name = "Vampiric Blood" },
        { id = 49039,  name = "Lichborne" },
    }},
    { name = "Demon Hunter", color = "A330C9", abilities = {
        { id = 196718, name = "Darkness" },
        { id = 198589, name = "Blur" },
        { id = 196555, name = "Netherwalk" },
    }},
    { name = "Druid", color = "FF7C0A", abilities = {
        { id = 102342, name = "Ironbark" },
        { id = 740,    name = "Tranquility" },
        { id = 197721, name = "Flourish" },
        { id = 22812,  name = "Barkskin" },
        { id = 61336,  name = "Survival Instincts" },
    }},
    { name = "Evoker", color = "33937F", abilities = {
        { id = 374227, name = "Zephyr" },
        { id = 357170, name = "Time Dilation" },
        { id = 363534, name = "Rewind" },
        { id = 359816, name = "Dream Flight" },
        { id = 370960, name = "Emerald Communion" },
        { id = 363916, name = "Obsidian Scales" },
        { id = 374348, name = "Renewing Blaze" },
    }},
    { name = "Hunter", color = "AAD372", abilities = {
        { id = 186265, name = "Aspect of the Turtle" },
        { id = 264735, name = "Survival of the Fittest" },
        { id = 109304, name = "Exhilaration" },
    }},
    { name = "Mage", color = "3FC7EB", abilities = {
        { id = 45438,  name = "Ice Block" },
        { id = 110959, name = "Greater Invisibility" },
        { id = 342245, name = "Alter Time" },
        { id = 414660, name = "Mass Barrier" },
        { id = 55342,  name = "Mirror Image" },
    }},
    { name = "Monk", color = "00FF98", abilities = {
        { id = 116849, name = "Life Cocoon" },
        { id = 443028, name = "Celestial Conduit" },
        { id = 325197, name = "Invoke Chi-Ji, the Red Crane" },
        { id = 115310, name = "Revival" },
        { id = 388615, name = "Restoral" },
        { id = 115203, name = "Fortifying Brew" },
        { id = 122783, name = "Diffuse Magic" },
        { id = 122278, name = "Dampen Harm" },
    }},
    { name = "Paladin", color = "F48CBA", abilities = {
        { id = 31821,  name = "Aura Mastery" },
        { id = 6940,   name = "Blessing of Sacrifice" },
        { id = 1022,   name = "Blessing of Protection" },
        { id = 633,    name = "Lay on Hands" },
        { id = 642,    name = "Divine Shield" },
        { id = 498,    name = "Divine Protection" },
        { id = 31850,  name = "Ardent Defender" },
        { id = 86659,  name = "Guardian of Ancient Kings" },
        { id = 31884,  name = "Avenging Wrath" },
    }},
    { name = "Priest", color = "FFFFFF", abilities = {
        { id = 33206,  name = "Pain Suppression" },
        { id = 47788,  name = "Guardian Spirit" },
        { id = 62618,  name = "Power Word: Barrier" },
        { id = 64843,  name = "Divine Hymn" },
        { id = 265202, name = "Holy Word: Salvation" },
        { id = 64901,  name = "Symbol of Hope" },
        { id = 19236,  name = "Desperate Prayer" },
        { id = 47585,  name = "Dispersion" },
        { id = 15286,  name = "Vampiric Embrace" },
    }},
    { name = "Rogue", color = "FFF468", abilities = {
        { id = 31224,  name = "Cloak of Shadows" },
        { id = 5277,   name = "Evasion" },
        { id = 1966,   name = "Feint" },
    }},
    { name = "Shaman", color = "0070DD", abilities = {
        { id = 98008,  name = "Spirit Link Totem" },
        { id = 207399, name = "Ancestral Protection Totem" },
        { id = 108280, name = "Healing Tide Totem" },
        { id = 114052, name = "Ascendance (Restoration)" },
        { id = 198838, name = "Earthen Wall Totem" },
        { id = 108271, name = "Astral Shift" },
        { id = 198103, name = "Earth Elemental" },
    }},
    { name = "Warlock", color = "8788EE", abilities = {
        { id = 104773, name = "Unending Resolve" },
        { id = 108416, name = "Dark Pact" },
    }},
    { name = "Warrior", color = "C69B6D", abilities = {
        { id = 97462,  name = "Rallying Cry" },
        { id = 871,    name = "Shield Wall" },
        { id = 23920,  name = "Spell Reflection" },
        { id = 118038, name = "Die by the Sword" },
        { id = 12975,  name = "Last Stand" },
        { id = 190456, name = "Ignore Pain" },
    }},
}

local ABILITY_NAMES, ABILITY_ICONS = {}, {}
for _, class in ipairs(ABILITY_MENU) do
    for _, ab in ipairs(class.abilities) do
        ABILITY_NAMES[ab.id] = ab.name
        ABILITY_ICONS[ab.id] = ab.icon
        -- Items (negative ids): ask the client to cache name and icon.
        if ab.id < 0 and C_Item and C_Item.RequestLoadItemDataByID then
            C_Item.RequestLoadItemDataByID(-ab.id)
        end
    end
end

-- An entry of a cast row is a spell id, or a negative number for an item
-- (-itemID), e.g. an on-use trinket.
local function SpellName(id)
    local n
    if id < 0 then
        n = C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(-id)
        return n or ABILITY_NAMES[id] or ("Item " .. -id)
    end
    n = C_Spell and C_Spell.GetSpellName and C_Spell.GetSpellName(id)
    return n or ABILITY_NAMES[id] or ("Spell " .. id)
end

local function SpellIcon(id)
    local t
    if id < 0 then
        t = C_Item and C_Item.GetItemIconByID and C_Item.GetItemIconByID(-id)
    else
        t = C_Spell and C_Spell.GetSpellTexture and C_Spell.GetSpellTexture(id)
    end
    return t or ABILITY_ICONS[id] or 134400 -- question mark
end

-- Builds the alert line for cast n: selected ability icons + names, followed
-- by the row's custom text (also the fallback for pre-1.5 text-only data).
local function BuildCastText(seq, n)
    local parts = {}
    local list = seq.abilities and seq.abilities[n]
    if list then
        for _, id in ipairs(list) do
            parts[#parts + 1] = ("|T%s:0|t %s"):format(SpellIcon(id), SpellName(id))
        end
    end
    local custom = seq.texts and seq.texts[n]
    if custom and custom ~= "" then
        parts[#parts + 1] = custom
    end
    if #parts == 0 then return nil end
    -- One entry per line, listed top to bottom.
    return table.concat(parts, "\n")
end

-- Plain-text lines for chat (texture escapes are not allowed in messages):
-- one entry per ability, plus the row's custom text if any.
local function BuildPlainLines(seq, n)
    local lines = {}
    local list = seq.abilities and seq.abilities[n]
    if list then
        for _, id in ipairs(list) do
            lines[#lines + 1] = SpellName(id)
        end
    end
    local custom = seq.texts and seq.texts[n]
    if custom and custom ~= "" then
        lines[#lines + 1] = custom
    end
    return lines
end

-- Automated SendChatMessage to party/raid is a protected action on modern
-- clients (ADDON_ACTION_BLOCKED) - addons may only post real chat from a
-- hardware event. So the announce prints locally and broadcasts over the
-- addon message channel; party members running BSA see it in their chat.
-- Since 12.0 addon messages are also locked down during boss encounters and
-- Mythic+ runs (SendAddonMessage returns AddOnMessageLockdown and sends
-- nothing), so in practice only the local print is left there.
local CHAT_PREFIX = "BSAlerts"

local function AnnounceChannel()
    if IsInGroup(LE_PARTY_CATEGORY_INSTANCE) then return "INSTANCE_CHAT" end
    if IsInRaid() then return "RAID" end
    if IsInGroup() then return "PARTY" end
end

local function Announce(seq, n, castTime)
    if not seq.announce then return end
    local lines = BuildPlainLines(seq, n)
    if #lines == 0 then return end

    local label = (seq.name and seq.name ~= "" and seq.name) or "Ability"
    local remaining = castTime and (castTime - GetTime()) or 0
    local header
    if remaining > 0.5 then
        header = ("%s in %ds:"):format(label, math.floor(remaining + 0.5))
    else
        header = ("%s:"):format(label)
    end

    local channel = AnnounceChannel()
    local function send(msg)
        Print(msg)
        if channel and C_ChatInfo and C_ChatInfo.SendAddonMessage then
            C_ChatInfo.SendAddonMessage(CHAT_PREFIX, msg, channel)
        end
    end

    send(header)
    for _, line in ipairs(lines) do
        send(line)
    end
end

local counts = {}      -- per-sequence number of casts counted so far
local shownCount = {}  -- per-sequence highest cast number whose alert already fired
local timers = {}
local lastMatch = {}   -- per-sequence { id, t } of the last counted bar
-- Alerts scheduled but not shown yet: pending[sequenceIndex][barText] =
-- { n = cast number, seq = sequence, castTime = expected cast (GetTime),
--   timer = C_Timer handle, paused = seconds left while the bar is paused }.
-- Keyed by the bar text because BigWigs queues several casts of one ability
-- at once ("Tail (1)" in 20s and "Tail (2)" in 90s are both added on pull).
local pending = {}
local inEncounter = false
local currentEncounterID -- id from ENCOUNTER_START while a boss is engaged
local anchorMode = false

local display = CreateFrame("Frame", ADDON .. "Display", UIParent)
display:SetSize(900, 180)
display:SetPoint("CENTER", UIParent, "CENTER", 0, 180)
display:SetFrameStrata("HIGH")
display:Hide()

local fs = display:CreateFontString(nil, "OVERLAY", "GameFontNormalHuge")
fs:SetPoint("LEFT", 10, 0)
fs:SetWidth(880)
fs:SetJustifyH("LEFT")
fs:SetSpacing(6)
fs:SetShadowOffset(0, 0)
fs:SetShadowColor(0, 0, 0, 0)

display:SetMovable(true)
display:SetClampedToScreen(true)

local anchorBg = display:CreateTexture(nil, "BACKGROUND")
anchorBg:SetAllPoints()
anchorBg:SetColorTexture(0, 0, 0, 0.4)
anchorBg:Hide()

local UpdatePreview -- assigned below; refreshes the preview text while it is shown

local function ApplyDisplaySettings()
    if not DB then return end
    local d = DB.display
    display:ClearAllPoints()
    display:SetPoint(d.point, UIParent, d.relPoint, d.x, d.y)
    fs:SetFont(d.font, d.fontSize, d.outline)
    fs:SetTextColor(d.r, d.g, d.b, 1)
    UpdatePreview() -- the preview grows with the font
end

local baseMsg          -- ability list currently shown (without countdown line)
local countdownTarget  -- GetTime() of the expected cast start, nil once reached

local function SetAlertText()
    if not baseMsg then return end
    local remaining = countdownTarget and (countdownTarget - GetTime())
    if remaining and remaining > 0 then
        fs:SetText(("|T134376:0|t %.1fs\n%s"):format(remaining, baseMsg))
    else
        countdownTarget = nil
        fs:SetText(baseMsg)
    end
    -- Grow the frame with the list so multi-line alerts stay inside it.
    display:SetHeight(math.max(60, fs:GetStringHeight() + 24))
end

local function Hide()
    if anchorMode then return end
    baseMsg = nil
    countdownTarget = nil
    display:Hide()
    if timers.hide then
        timers.hide:Cancel()
        timers.hide = nil
    end
end

local function Show(msg, duration, castTime)
    if anchorMode then return end
    if not msg or msg == "" then return end
    duration = tonumber(duration) or 2.5
    if duration <= 0 then duration = 2.5 end
    if timers.hide then timers.hide:Cancel() end

    baseMsg = msg
    countdownTarget = castTime
    SetAlertText()
    display:Show()

    -- Display time counts from the ability's cast start: stay up for the
    -- remaining countdown, then `duration` seconds after the cast begins.
    local hideAfter = duration
    if castTime then
        local untilCast = castTime - GetTime()
        if untilCast > 0 then hideAfter = untilCast + duration end
    end
    timers.hide = C_Timer.NewTimer(hideAfter, function()
        baseMsg = nil
        countdownTarget = nil
        display:Hide()
        timers.hide = nil
    end)
end

local countdownAcc = 0
display:SetScript("OnUpdate", function(_, elapsed)
    -- Only ticks while the frame is shown and a countdown is active.
    if not countdownTarget or anchorMode then return end
    countdownAcc = countdownAcc + elapsed
    if countdownAcc < 0.1 then return end
    countdownAcc = 0
    SetAlertText()
end)

-- Preview / anchor mode: the alert of the selected sequence is shown at its
-- place (as it will look in a fight) and can be dragged to move the anchor.
local PreviewText -- assigned once the editor state exists

function UpdatePreview()
    if not anchorMode then return end
    fs:SetText(PreviewText and PreviewText() or "Boss Sequence Alerts - drag to move")
    display:SetHeight(math.max(60, fs:GetStringHeight() + 24))
end

local function SetAnchorMode(on)
    if on then
        if timers.hide then
            timers.hide:Cancel()
            timers.hide = nil
        end
        anchorMode = true
        baseMsg = nil
        countdownTarget = nil
        UpdatePreview()
        anchorBg:Show()
        display:EnableMouse(true)
        display:RegisterForDrag("LeftButton")
        display:Show()
        Print("Preview shown. Drag it to move the alert; press Preview again (or /bsa lock) to hide it.")
    else
        anchorMode = false
        anchorBg:Hide()
        display:EnableMouse(false)
        display:Hide()
    end
end

display:SetScript("OnDragStart", function(self)
    if anchorMode then self:StartMoving() end
end)

display:SetScript("OnDragStop", function(self)
    self:StopMovingOrSizing()
    local point, _, relPoint, x, y = self:GetPoint(1)
    if DB and point then
        local d = DB.display
        d.point, d.relPoint = point, relPoint
        d.x, d.y = floor(x + 0.5), floor(y + 0.5)
    end
end)

local function Reset()
    -- Cancel pending alerts so a queued text can't pop up after a wipe/kill.
    for _, list in pairs(pending) do
        for _, entry in pairs(list) do
            if entry.timer then entry.timer:Cancel() end
        end
    end
    wipe(pending)
    wipe(counts)
    wipe(shownCount)
    wipe(lastMatch)
    Hide()
end

local function Number(x)
    if type(x) == "number" then return x end
    if type(x) == "string" then
        return tonumber(x:match("%d+"))
    end
end

local function Matches(seq, key, message)
    if seq.spellID and seq.spellID ~= 0 then
        local k = Number(key)
        if k and k == tonumber(seq.spellID) then return true end
    end

    local wanted = seq.match
    if wanted and wanted ~= "" then
        local w = string.lower(tostring(wanted))
        if key and string.find(string.lower(tostring(key)), w, 1, true) then return true end
        if message and string.find(string.lower(tostring(message)), w, 1, true) then return true end
    end
    return false
end

-- ---------- BigWigs bar tracking ----------
--
-- BigWigs starts a countdown bar for each upcoming boss ability; hooking the
-- bar (instead of the cast message) lets us alert BEFORE the ability happens:
-- the alert fires seq.lead seconds before the bar expires.
--
-- On 12.x the bars are driven by Blizzard's encounter timeline. A module with
-- custom timers (BigWigs "enhanced" timers mode) sends
--   BigWigs_StartBar(module, spellId, "Name (count)", seconds, ...)
-- with plain values we can match. Without custom timers BigWigs forwards the
-- raw timeline event: key is nil and the spell name is a secret value, so
-- such a bar cannot be matched to a sequence at all.

local function FireAlert(index, seq, n, castTime)
    if (shownCount[index] or 0) < n then shownCount[index] = n end
    local msg = BuildCastText(seq, n)
    if msg and msg ~= "" then
        Show(msg, tonumber(seq.duration) or 2.5, castTime)
        Announce(seq, n, castTime)
    end
end

-- (Re)schedules the alert of a tracked bar that ends in `remaining` seconds.
local function Arm(index, id, entry, remaining)
    local lead = tonumber(entry.seq.lead) or 5
    if entry.timer then
        entry.timer:Cancel()
        entry.timer = nil
    end
    entry.paused = nil
    entry.castTime = GetTime() + remaining
    local wait = remaining - lead
    if wait > 0 then
        -- Tracked even when this cast has no text configured, so a bar
        -- restart is still recognized as the same cast.
        pending[index] = pending[index] or {}
        pending[index][id] = entry
        entry.timer = C_Timer.NewTimer(wait, function()
            entry.timer = nil
            if pending[index] and pending[index][id] == entry then
                pending[index][id] = nil
            end
            FireAlert(index, entry.seq, entry.n, entry.castTime)
        end)
    else
        -- Bar is already inside the warn window; show now.
        if pending[index] then pending[index][id] = nil end
        FireAlert(index, entry.seq, entry.n, remaining > 0 and entry.castTime or nil)
    end
end

local function ExpectedCast(entry, now)
    if entry.paused then return now + entry.paused end
    return entry.castTime or now
end

-- Cast numbers follow the order the casts are expected in, not the order
-- the bars arrive in: when a later cast was announced first, the queued
-- alerts of the sequence swap numbers.
local function NumberEntry(index, entry, now)
    counts[index] = (counts[index] or 0) + 1
    entry.n = counts[index]
    local list = pending[index]
    if not list or not next(list) then return end
    local entries, numbers = { entry }, { entry.n }
    for _, other in pairs(list) do
        entries[#entries + 1] = other
        numbers[#numbers + 1] = other.n
    end
    table.sort(entries, function(a, b) return ExpectedCast(a, now) < ExpectedCast(b, now) end)
    table.sort(numbers)
    for i, e in ipairs(entries) do
        e.n = numbers[i]
    end
end

local secretHintShown = false

local function OnBigWigsStartBar(_, module, key, text, barDuration)
    -- In Mythic+ LittleWigs also runs bars for trash packs; only count
    -- bars while a boss encounter is actually in progress.
    if not DB or not inEncounter then return end
    if issecret(barDuration) or type(barDuration) ~= "number" then return end
    if issecret(key) then key = nil end
    if issecret(text) or type(text) ~= "string" then text = nil end

    -- The bar text identifies the bar in later stop/pause/resume messages.
    local id = text or (key ~= nil and tostring(key)) or nil
    if not id then
        if not secretHintShown then
            secretHintShown = true
            Print("BigWigs sent a timer with a hidden (secret) ability name, which cannot be matched to a sequence. Alerts only work for bosses with BigWigs custom timers: keep BigWigs > Timeline timers on the enhanced mode.")
        end
        return
    end
    -- Ignore cast-time bars ("<Cast: Ability>") that start when the cast
    -- begins; we only want the countdown-to-next-cast bars.
    if text and text:find("^<") then return end

    local now = GetTime()
    for index, seq in ipairs(DB.sequences) do
        -- A sequence created for a boss only listens during that encounter.
        local otherBoss = seq.encounterID and currentEncounterID and seq.encounterID ~= currentEncounterID
        if seq.enabled ~= false and not otherBoss and Matches(seq, key, text) then
            local entry = pending[index] and pending[index][id]
            if not entry then
                -- Guard against the same bar being announced twice at the
                -- same moment so the sequence doesn't skip ahead.
                local last = lastMatch[index]
                if not (last and last.id == id and (now - last.t) <= 1) then
                    entry = { seq = seq, castTime = now + barDuration }
                    NumberEntry(index, entry, now)
                end
            end
            -- An entry that was already pending means the boss delayed the
            -- ability and BigWigs restarted the bar: re-time the SAME cast.
            if entry then
                local last = lastMatch[index] or {}
                last.id, last.t = id, now
                lastMatch[index] = last
                Arm(index, id, entry, barDuration)
            end
        end
    end
end

-- A bar removed while its alert is still waiting belongs to a cast that will
-- not happen (phase change, cancelled timeline event): drop the alert and
-- give the cast number back.
local function OnBigWigsStopBar(_, module, text)
    if issecret(text) or type(text) ~= "string" then return end
    local now = GetTime()
    for index, list in pairs(pending) do
        local entry = list[text]
        -- With "Warn (s)" 0 the bar's natural end and our timer are due in
        -- the same instant; let the timer win in that case.
        if entry and (entry.paused or (entry.castTime - now) > 0.5) then
            if entry.timer then entry.timer:Cancel() end
            list[text] = nil
            local highest = shownCount[index] or 0
            for _, other in pairs(list) do
                if other.n > highest then highest = other.n end
            end
            counts[index] = highest
            lastMatch[index] = nil
        end
    end
end

local function OnBigWigsPauseBar(_, module, text)
    if issecret(text) or type(text) ~= "string" then return end
    local now = GetTime()
    for _, list in pairs(pending) do
        local entry = list[text]
        if entry and not entry.paused then
            if entry.timer then
                entry.timer:Cancel()
                entry.timer = nil
            end
            entry.paused = math.max(0, entry.castTime - now)
        end
    end
end

local function OnBigWigsResumeBar(_, module, text)
    if issecret(text) or type(text) ~= "string" then return end
    for index, list in pairs(pending) do
        local entry = list[text]
        if entry and entry.paused then
            Arm(index, text, entry, entry.paused)
        end
    end
end

local registered = false
local handler = {} -- callback owner table for the BigWigs message registration

local function RegisterBigWigs()
    if registered then return true end

    -- BigWigs core is load-on-demand (it loads when you enter an instance),
    -- so the BigWigs global does not exist at login. BigWigsLoader is always
    -- loaded and relays every BigWigs message, making it the reliable hook.
    if BigWigsLoader and type(BigWigsLoader.RegisterMessage) == "function" then
        BigWigsLoader.RegisterMessage(handler, "BigWigs_StartBar", OnBigWigsStartBar)
        BigWigsLoader.RegisterMessage(handler, "BigWigs_StopBar", OnBigWigsStopBar)
        BigWigsLoader.RegisterMessage(handler, "BigWigs_PauseBar", OnBigWigsPauseBar)
        BigWigsLoader.RegisterMessage(handler, "BigWigs_ResumeBar", OnBigWigsResumeBar)
        registered = true
        return true
    end

    return false
end

-- ---------- Config UI ----------

local panel = CreateFrame("Frame", ADDON .. "Config", UIParent, "BackdropTemplate")
panel:SetSize(1000, 620)
panel:SetPoint("CENTER")
panel:SetFrameStrata("DIALOG")
panel:SetBackdrop({
    bgFile = "Interface/DialogFrame/UI-DialogBox-Background",
    edgeFile = "Interface/DialogFrame/UI-DialogBox-Border",
    tile = true, tileSize = 32, edgeSize = 32,
    insets = {left=8, right=8, top=8, bottom=8}
})
panel:Hide()

panel:SetMovable(true)
panel:SetClampedToScreen(true)
panel:EnableMouse(true)
panel:RegisterForDrag("LeftButton")
panel:SetScript("OnDragStart", panel.StartMoving)
panel:SetScript("OnDragStop", panel.StopMovingOrSizing)

local title = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlightLarge")
title:SetPoint("TOP", 0, -18)
title:SetText("Boss Sequence Alerts  |cff888888v" .. VERSION .. "|r")

local sub = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
sub:SetPoint("TOP", 0, -48)
sub:SetText("Configure the same ability to show different text on each cast.")

local rows = {}
local selected = 1
local Save, Refresh -- assigned further down; list button handlers need them in scope

local function Current()
    return DB and DB.sequences[selected]
end

-- What the preview shows: the first configured cast of the selected
-- sequence with a sample countdown line, exactly as the alert renders it.
function PreviewText()
    local seq = Current()
    local body
    if seq then
        for n = 1, 20 do
            body = BuildCastText(seq, n)
            if body then break end
        end
    end
    if not body then
        body = "|T134400:0|t Ability name\nCustom text\n|cff888888(nothing configured for this sequence yet)|r"
    end
    local lead = seq and tonumber(seq.lead) or 5
    return ("|T134376:0|t %.1fs\n%s"):format(lead, body)
end

local function MakeEdit(parent, width, height)
    local e = CreateFrame("EditBox", nil, parent, "InputBoxTemplate")
    e:SetSize(width, height)
    e:SetAutoFocus(false)
    e:SetFontObject(GameFontHighlight)
    e:SetTextInsets(5,5,0,0)
    return e
end

-- ---------- Season data: Mythic+ rotation -> bosses -> journal abilities ----------

local season            -- cached list of dungeons once the rotation is known
local bossByJournalID = {}

local function ReadBosses(dungeon, instanceID)
    if EJ_SelectInstance then pcall(EJ_SelectInstance, instanceID) end
    local j = 1
    while true do
        local bossName, _, journalEncounterID, rootSectionID, _, _, dungeonEncounterID = EJ_GetEncounterInfoByIndex(j, instanceID)
        if not bossName then break end
        local boss = {
            name = bossName,
            journalID = journalEncounterID,   -- Encounter Journal id, groups the sequences
            encounterID = dungeonEncounterID, -- id carried by ENCOUNTER_START
            root = rootSectionID,
            dungeon = dungeon.name,
        }
        if EJ_GetCreatureInfo and journalEncounterID then
            boss.icon = select(5, EJ_GetCreatureInfo(1, journalEncounterID)) -- portrait
        end
        dungeon.bosses[#dungeon.bosses + 1] = boss
        if journalEncounterID then bossByJournalID[journalEncounterID] = boss end
        j = j + 1
    end
end

-- Dungeons of the current Mythic+ rotation with their bosses. Falls back to
-- the dungeons of the latest Encounter Journal tier while the season data is
-- not available yet (it arrives a moment after login).
local function BuildSeason()
    if season then return season end
    local list, fromSeason = {}, false
    wipe(bossByJournalID)

    local maps = C_ChallengeMode and C_ChallengeMode.GetMapTable and C_ChallengeMode.GetMapTable()
    if maps and EJ_GetEncounterInfoByIndex then
        for _, challengeMapID in ipairs(maps) do
            local name, _, _, texture, _, mapID = C_ChallengeMode.GetMapUIInfo(challengeMapID)
            if name then
                local dungeon = { name = name, icon = texture, bosses = {} }
                local instanceID = mapID and C_EncounterJournal and C_EncounterJournal.GetInstanceForGameMap
                    and C_EncounterJournal.GetInstanceForGameMap(mapID)
                if instanceID and instanceID > 0 then ReadBosses(dungeon, instanceID) end
                list[#list + 1] = dungeon
                fromSeason = true
            end
        end
    end

    if not fromSeason and EJ_GetNumTiers and EJ_GetNumTiers() > 0 then
        EJ_SelectTier(EJ_GetNumTiers())
        local i = 1
        while true do
            local instanceID, instanceName = EJ_GetInstanceByIndex(i, false)
            if not instanceID then break end
            local dungeon = { name = instanceName, bosses = {} }
            if EJ_GetInstanceInfo then dungeon.icon = select(6, EJ_GetInstanceInfo(instanceID)) end
            ReadBosses(dungeon, instanceID)
            list[#list + 1] = dungeon
            i = i + 1
        end
    end

    table.sort(list, function(a, b) return a.name < b.name end)
    if fromSeason then season = list end
    return list
end

-- Walk a boss's journal section tree and collect everything with a spellID.
local function CollectBossAbilities(boss)
    if boss.abilities then return boss.abilities end
    local out, seen = {}, {}
    local queue = { boss.root }
    while #queue > 0 do
        local sectionID = table.remove(queue, 1)
        local info = sectionID and C_EncounterJournal.GetSectionInfo(sectionID)
        if info then
            if info.spellID and info.spellID > 0 and not seen[info.spellID] then
                seen[info.spellID] = true
                out[#out + 1] = { spellID = info.spellID, name = info.title, icon = info.abilityIcon }
            end
            if info.firstChildSectionID then queue[#queue + 1] = info.firstChildSectionID end
            if info.siblingSectionID then queue[#queue + 1] = info.siblingSectionID end
        end
    end
    boss.abilities = out
    return out
end

-- Sequences saved before 2.2 carry no boss. Attach them to a boss of the
-- rotation by spell ID, else by the "Boss - Ability" name prefix. This only
-- groups them in the list; such a guess never restricts when they fire.
local bindTried = {}

local function BindSequences(dungeons)
    for _, seq in ipairs(DB.sequences) do
        if not seq.journalID and not bindTried[seq] then
            bindTried[seq] = true
            local id = tonumber(seq.spellID)
            local prefix = seq.name and seq.name:match("^(.-)%s+%-%s+")
            prefix = prefix and #prefix >= 4 and prefix:lower() or nil
            local found, byName
            for _, dungeon in ipairs(dungeons) do
                for _, boss in ipairs(dungeon.bosses) do
                    if id and id ~= 0 and not found then
                        for _, ab in ipairs(CollectBossAbilities(boss)) do
                            if ab.spellID == id then found = boss break end
                        end
                    end
                    if not byName and prefix and boss.name:lower():find(prefix, 1, true) then
                        byName = boss
                    end
                end
            end
            found = found or byName
            if found then seq.journalID = found.journalID end
        end
    end
end

-- ---------- Left panel: dungeon -> boss -> configured sequences ----------

local listLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
listLabel:SetPoint("TOPLEFT", 24, -70)
listLabel:SetText("Mythic+ season")

local listBg = CreateFrame("Frame", nil, panel, "BackdropTemplate")
listBg:SetPoint("TOPLEFT", 18, -88)
listBg:SetSize(226, 444)
listBg:SetBackdrop({
    bgFile = "Interface/ChatFrame/ChatFrameBackground",
    edgeFile = "Interface/Tooltips/UI-Tooltip-Border",
    tile = true, tileSize = 16, edgeSize = 12,
    insets = {left=3, right=3, top=3, bottom=3}
})
listBg:SetBackdropColor(0, 0, 0, 0.4)

local listScroll = CreateFrame("ScrollFrame", nil, listBg, "UIPanelScrollFrameTemplate")
listScroll:SetPoint("TOPLEFT", 6, -6)
listScroll:SetPoint("BOTTOMRIGHT", -26, 6)

local listContent = CreateFrame("Frame", nil, listScroll)
listContent:SetSize(190, 10)
listScroll:SetScrollChild(listContent)

local ROW_HEIGHTS = { dungeon = 30, boss = 26, seq = 22, note = 20 }
local LIST_WIDTH = 190
local OTHER = "\1other" -- key of the group for sequences without a boss of the rotation
local QUESTION_ICON = 134400
local OTHER_ICON = "Interface\\Icons\\INV_Misc_Book_09"

local listButtons = {}
local expanded = {}          -- dungeon name (or OTHER) -> true while unfolded
local expandSelected = true  -- unfold the group of the selected sequence on the next refresh
local UpdateList, OpenBossMenu, CreateBlank -- assigned further down

local function GroupOf(seq)
    local boss = seq and seq.journalID and bossByJournalID[seq.journalID]
    return boss and boss.dungeon or OTHER, boss
end

-- Number of cast rows of a sequence that have something configured.
local function ConfiguredCasts(seq)
    local n = 0
    for i = 1, 20 do
        local list = seq.abilities and seq.abilities[i]
        local text = seq.texts and seq.texts[i]
        if (list and #list > 0) or (text and text ~= "") then n = n + 1 end
    end
    return n
end

local function SequenceIcon(seq)
    local id = tonumber(seq.spellID)
    local icon = id and id > 0 and C_Spell and C_Spell.GetSpellTexture and C_Spell.GetSpellTexture(id)
    return icon or QUESTION_ICON
end

local function OnListRowClick(self)
    local row = self.row
    if not row then return end
    if row.kind == "dungeon" then
        expanded[row.key] = not expanded[row.key] or nil
        UpdateList()
    elseif row.kind == "boss" then
        OpenBossMenu(self, row.boss)
    elseif row.kind == "seq" then
        Save()
        selected = row.index
        Refresh()
    end
end

local function OnListRowEnter(self)
    local row = self.row
    if not row or row.kind == "note" then return end
    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
    if row.kind == "dungeon" then
        GameTooltip:AddLine(row.name)
        if row.count > 0 then
            GameTooltip:AddLine(("%d configured"):format(row.count), 0, 1, 0.6)
        end
        GameTooltip:AddLine(expanded[row.key] and "Click to fold" or "Click to show the bosses", 0.7, 0.7, 0.7)
    elseif row.kind == "boss" then
        GameTooltip:AddLine(row.boss.name)
        GameTooltip:AddLine("Click to add a boss ability", 0.7, 0.7, 0.7)
    else
        local seq = DB.sequences[row.index]
        GameTooltip:AddLine(seq.name ~= "" and seq.name or ("Sequence " .. row.index))
        GameTooltip:AddLine(("%d casts configured, warn %ss before"):format(ConfiguredCasts(seq), tostring(seq.lead or 5)), 1, 1, 1)
        if seq.enabled == false then GameTooltip:AddLine("Disabled", 1, 0.3, 0.3) end
        GameTooltip:AddLine("Click to edit", 0.7, 0.7, 0.7)
    end
    GameTooltip:Show()
end

local function GetListButton(i)
    local b = listButtons[i]
    if not b then
        b = CreateFrame("Button", nil, listContent)
        b:SetWidth(LIST_WIDTH)

        -- Header strip behind dungeon rows.
        b.bg = b:CreateTexture(nil, "BACKGROUND")
        b.bg:SetPoint("TOPLEFT", 0, -1)
        b.bg:SetPoint("BOTTOMRIGHT", 0, 1)

        b.sel = b:CreateTexture(nil, "BORDER")
        b.sel:SetAllPoints()
        b.sel:SetColorTexture(1, 0.82, 0, 0.28)

        local hl = b:CreateTexture(nil, "HIGHLIGHT")
        hl:SetAllPoints()
        hl:SetColorTexture(1, 1, 1, 0.08)

        b.icon = b:CreateTexture(nil, "ARTWORK")

        b.text = b:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
        b.text:SetJustifyH("LEFT")
        b.text:SetWordWrap(false)

        -- Right edge: configured count (dungeon / sequence rows).
        b.badge = b:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
        b.badge:SetPoint("RIGHT", -6, 0)
        b.badge:SetJustifyH("RIGHT")

        -- "+" on boss rows (new sequence for that boss) and on the Other header.
        b.plus = CreateFrame("Button", nil, b)
        b.plus:SetSize(16, 16)
        b.plus:SetPoint("RIGHT", -4, 0)
        b.plus:SetNormalTexture("Interface\\Buttons\\UI-PlusButton-Up")
        b.plus:SetPushedTexture("Interface\\Buttons\\UI-PlusButton-Down")
        b.plus:SetHighlightTexture("Interface\\Buttons\\UI-PlusButton-Hilight", "ADD")
        b.plus:SetScript("OnClick", function(self)
            local row = self:GetParent().row
            if not row then return end
            if row.kind == "boss" then
                OpenBossMenu(self, row.boss)
            else
                CreateBlank()
            end
        end)

        b:SetScript("OnClick", OnListRowClick)
        b:SetScript("OnEnter", OnListRowEnter)
        b:SetScript("OnLeave", function() GameTooltip:Hide() end)
        listButtons[i] = b
    end
    return b
end

local function BuildTree()
    local dungeons = BuildSeason()
    BindSequences(dungeons)

    local byBoss, other = {}, {}
    for i, seq in ipairs(DB.sequences) do
        local _, boss = GroupOf(seq)
        if boss then
            byBoss[boss] = byBoss[boss] or {}
            table.insert(byBoss[boss], i)
        else
            other[#other + 1] = i
        end
    end

    if expandSelected then
        expandSelected = false
        expanded[GroupOf(DB.sequences[selected])] = true
    end

    local out = {}
    for _, dungeon in ipairs(dungeons) do
        local count = 0
        for _, boss in ipairs(dungeon.bosses) do
            count = count + (byBoss[boss] and #byBoss[boss] or 0)
        end
        out[#out + 1] = { kind = "dungeon", key = dungeon.name, name = dungeon.name, count = count, icon = dungeon.icon }
        if expanded[dungeon.name] then
            for _, boss in ipairs(dungeon.bosses) do
                local list = byBoss[boss]
                out[#out + 1] = { kind = "boss", boss = boss, count = list and #list or 0 }
                for _, index in ipairs(list or {}) do
                    out[#out + 1] = { kind = "seq", index = index, boss = boss }
                end
            end
            if #dungeon.bosses == 0 then
                out[#out + 1] = { kind = "note", name = "No Encounter Journal data" }
            end
        end
    end
    out[#out + 1] = { kind = "dungeon", key = OTHER, name = "Other", count = #other, icon = OTHER_ICON }
    if expanded[OTHER] then
        for _, index in ipairs(other) do
            out[#out + 1] = { kind = "seq", index = index }
        end
        if #other == 0 then
            out[#out + 1] = { kind = "note", name = "Nothing here yet" }
        end
    end
    return out
end

function UpdateList()
    if not DB then return end
    local tree = BuildTree()
    local y = 0
    for i, row in ipairs(tree) do
        local b = GetListButton(i)
        b.row = row
        local height = ROW_HEIGHTS[row.kind]
        b:SetHeight(height)
        b:ClearAllPoints()
        b:SetPoint("TOPLEFT", 0, -y)
        y = y + height

        local isOpen = row.kind == "dungeon" and expanded[row.key]
        local hasPlus = row.kind == "boss" or (row.key == OTHER and isOpen)
        local textLeft, label, badge = 6, "", ""
        b.icon:ClearAllPoints()
        b.icon:SetTexCoord(0, 1, 0, 1)
        b.icon:SetDesaturated(false)
        b.icon:SetAlpha(1)
        b.icon:Show()
        b.bg:Hide()

        if row.kind == "dungeon" then
            b.bg:Show()
            if isOpen then
                b.bg:SetColorTexture(0.30, 0.24, 0.05, 0.85)
            else
                b.bg:SetColorTexture(0.16, 0.16, 0.19, 0.85)
            end
            b.icon:SetSize(24, 24)
            b.icon:SetPoint("LEFT", 3, 0)
            b.icon:SetTexture(row.icon or QUESTION_ICON)
            if row.key == OTHER then b.icon:SetTexCoord(0.08, 0.92, 0.08, 0.92) end
            textLeft = 32
            b.text:SetFontObject(GameFontNormal)
            label = row.name
            if row.count > 0 then badge = "|cff00ff98" .. row.count .. "|r" end
        elseif row.kind == "boss" then
            -- Journal boss portraits are 2:1 images.
            b.icon:SetSize(36, 18)
            b.icon:SetPoint("LEFT", 10, 0)
            b.icon:SetTexture(row.boss.icon or QUESTION_ICON)
            textLeft = 50
            b.text:SetFontObject(GameFontHighlightSmall)
            if row.count > 0 then
                label = row.boss.name
            else
                -- Bosses with nothing configured step back.
                label = "|cff999999" .. row.boss.name .. "|r"
                b.icon:SetDesaturated(true)
                b.icon:SetAlpha(0.7)
            end
        elseif row.kind == "seq" then
            local seq = DB.sequences[row.index]
            local indent = row.boss and 30 or 12
            b.icon:SetSize(16, 16)
            b.icon:SetPoint("LEFT", indent, 0)
            b.icon:SetTexture(SequenceIcon(seq))
            b.icon:SetTexCoord(0.08, 0.92, 0.08, 0.92)
            textLeft = indent + 20
            b.text:SetFontObject(GameFontHighlightSmall)
            local name = seq.name
            if not name or name == "" then name = "Sequence " .. row.index end
            -- Under its boss the "Boss - " prefix of the name is noise.
            if row.boss then name = name:gsub("^.-%s+%-%s+", "", 1) end
            local casts = ConfiguredCasts(seq)
            if seq.enabled == false then
                label = "|cff888888" .. name .. "|r"
                badge = "|cff888888off|r"
                b.icon:SetDesaturated(true)
            else
                label = name
                badge = casts > 0 and ("|cffaaaaaa" .. casts .. "x|r") or "|cffff6060empty|r"
            end
        else
            b.icon:Hide()
            textLeft = 30
            b.text:SetFontObject(GameFontDisableSmall)
            label = row.name
        end

        b.badge:SetText(badge)
        b.badge:SetShown(not hasPlus and badge ~= "")
        b.text:ClearAllPoints()
        b.text:SetPoint("LEFT", textLeft, 0)
        b.text:SetPoint("RIGHT", (hasPlus and -22) or (badge ~= "" and -34) or -4, 0)
        b.text:SetText(label)
        b.plus:SetShown(hasPlus)
        b.sel:SetShown(row.kind == "seq" and row.index == selected)
        b:SetEnabled(row.kind ~= "note")
        b:Show()
    end
    for i = #tree + 1, #listButtons do
        listButtons[i]:Hide()
    end
    listContent:SetHeight(math.max(y, 10))
end

local addBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
addBtn:SetSize(108, 26)
addBtn:SetPoint("TOPLEFT", listBg, "BOTTOMLEFT", 0, -8)
addBtn:SetText("New blank")

local delBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
delBtn:SetSize(108, 26)
delBtn:SetPoint("LEFT", addBtn, "RIGHT", 10, 0)
delBtn:SetText("Delete")

-- ---------- Editor (right side) ----------

local nameLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
nameLabel:SetPoint("TOPLEFT", 260, -82)
nameLabel:SetText("Name")

local nameEdit = MakeEdit(panel, 250, 28)
nameEdit:SetPoint("TOPLEFT", 330, -76)

local matchLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
matchLabel:SetPoint("TOPLEFT", 595, -82)
matchLabel:SetText("Ability text match")

local matchEdit = MakeEdit(panel, 250, 28)
matchEdit:SetPoint("TOPLEFT", 710, -76)

local idLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
idLabel:SetPoint("TOPLEFT", 260, -122)
idLabel:SetText("Spell ID")

local idEdit = MakeEdit(panel, 100, 28)
idEdit:SetPoint("TOPLEFT", 330, -116)

local delayLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
delayLabel:SetPoint("TOPLEFT", 445, -122)
delayLabel:SetText("Warn (s)")

local delayEdit = MakeEdit(panel, 60, 28)
delayEdit:SetPoint("TOPLEFT", 495, -116)

local durLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
durLabel:SetPoint("TOPLEFT", 570, -122)
durLabel:SetText("Display sec")

local durEdit = MakeEdit(panel, 60, 28)
durEdit:SetPoint("TOPLEFT", 650, -116)

local enabled = CreateFrame("CheckButton", nil, panel, "UICheckButtonTemplate")
enabled:SetPoint("TOPLEFT", 725, -117)
local enabledText = enabled:CreateFontString(nil, "OVERLAY", "GameFontNormal")
enabledText:SetPoint("LEFT", enabled, "RIGHT", 2, 0)
enabledText:SetText("Enabled")

local announce = CreateFrame("CheckButton", nil, panel, "UICheckButtonTemplate")
announce:SetPoint("TOPLEFT", 835, -117)
local announceText = announce:CreateFontString(nil, "OVERLAY", "GameFontNormal")
announceText:SetPoint("LEFT", announce, "RIGHT", 2, 0)
announceText:SetText("Party msg")

-- Apply immediately so it works even if the user never presses Save.
announce:SetScript("OnClick", function(self)
    local seq = Current()
    if seq then
        seq.announce = self:GetChecked() and true or nil
    end
end)

-- ---------- Text style / anchor controls ----------

local FONTS = {
    { name = "Friz Quadrata", path = "Fonts\\FRIZQT__.TTF" },
    { name = "Arial Narrow",  path = "Fonts\\ARIALN.TTF" },
    { name = "Skurri",        path = "Fonts\\SKURRI.TTF" },
    { name = "Morpheus",      path = "Fonts\\MORPHEUS.TTF" },
}

local OUTLINES = {
    { name = "No outline", flags = "" },
    { name = "Outline",    flags = "OUTLINE" },
    { name = "Thick",      flags = "THICKOUTLINE" },
}

local styleLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontNormal")
styleLabel:SetPoint("TOPLEFT", 260, -162)
styleLabel:SetText("Text style")

local sizeEdit = MakeEdit(panel, 50, 28)
sizeEdit:SetPoint("TOPLEFT", 330, -156)
sizeEdit:SetNumeric(true)

local fontBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
fontBtn:SetSize(150, 26)
fontBtn:SetPoint("TOPLEFT", 390, -156)

local outlineBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
outlineBtn:SetSize(110, 26)
outlineBtn:SetPoint("TOPLEFT", 548, -156)

local colorBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
colorBtn:SetSize(90, 26)
colorBtn:SetPoint("TOPLEFT", 666, -156)
colorBtn:SetText("Color")

local swatch = colorBtn:CreateTexture(nil, "OVERLAY")
swatch:SetSize(14, 14)
swatch:SetPoint("LEFT", 8, 0)
swatch:SetColorTexture(1, 0.82, 0)

local anchorBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
anchorBtn:SetSize(130, 26)
anchorBtn:SetPoint("TOPLEFT", 764, -156)
anchorBtn:SetText("Preview")

local function FontIndex()
    local d = DB and DB.display
    if d then
        for i, f in ipairs(FONTS) do
            if f.path == d.font then return i end
        end
    end
    return 1
end

local function OutlineIndex()
    local d = DB and DB.display
    if d then
        for i, o in ipairs(OUTLINES) do
            if o.flags == d.outline then return i end
        end
    end
    return 2
end

local function RefreshStyleControls()
    local d = DB and DB.display
    if not d then return end
    sizeEdit:SetText(tostring(d.fontSize))
    fontBtn:SetText(FONTS[FontIndex()].name)
    outlineBtn:SetText(OUTLINES[OutlineIndex()].name)
    swatch:SetColorTexture(d.r, d.g, d.b)
    anchorBtn:SetText(anchorMode and "Hide preview" or "Preview")
end

local function SaveFontSize()
    local d = DB and DB.display
    if not d then return end
    local n = tonumber(sizeEdit:GetText())
    if n then
        d.fontSize = math.max(8, math.min(128, floor(n)))
    end
    sizeEdit:SetText(tostring(d.fontSize))
    ApplyDisplaySettings()
end

sizeEdit:SetScript("OnEnterPressed", function(self)
    SaveFontSize()
    self:ClearFocus()
end)
sizeEdit:SetScript("OnEditFocusLost", SaveFontSize)

fontBtn:SetScript("OnClick", function()
    local i = FontIndex() + 1
    if i > #FONTS then i = 1 end
    DB.display.font = FONTS[i].path
    ApplyDisplaySettings()
    RefreshStyleControls()
end)

outlineBtn:SetScript("OnClick", function()
    local i = OutlineIndex() + 1
    if i > #OUTLINES then i = 1 end
    DB.display.outline = OUTLINES[i].flags
    ApplyDisplaySettings()
    RefreshStyleControls()
end)

colorBtn:SetScript("OnClick", function()
    local d = DB.display
    local function apply(r, g, b)
        d.r, d.g, d.b = r, g, b
        ApplyDisplaySettings()
        RefreshStyleControls()
    end
    local info = {
        r = d.r, g = d.g, b = d.b,
        swatchFunc = function()
            apply(ColorPickerFrame:GetColorRGB())
        end,
        cancelFunc = function(prev)
            if ColorPickerFrame.GetPreviousValues then
                -- 10.2.5+ passes nothing; the frame keeps the old color.
                apply(ColorPickerFrame:GetPreviousValues())
            elseif prev then
                apply(prev.r, prev.g, prev.b)
            end
        end,
    }
    if ColorPickerFrame.SetupColorPickerAndShow then
        ColorPickerFrame:SetupColorPickerAndShow(info)
    else
        -- Pre-10.2.5 color picker API.
        ColorPickerFrame.func = info.swatchFunc
        ColorPickerFrame.cancelFunc = info.cancelFunc
        ColorPickerFrame.previousValues = { r = d.r, g = d.g, b = d.b }
        ColorPickerFrame:SetColorRGB(d.r, d.g, d.b)
        ColorPickerFrame:Show()
    end
end)

anchorBtn:SetScript("OnClick", function()
    SetAnchorMode(not anchorMode)
    RefreshStyleControls()
end)

-- ---------- Per-cast text rows ----------

local rowsLabel = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
rowsLabel:SetPoint("TOPLEFT", 260, -196)
rowsLabel:SetText("Cast #   Abilities (click an icon to remove)                                              Custom text")

local scroll = CreateFrame("ScrollFrame", nil, panel, "UIPanelScrollFrameTemplate")
scroll:SetPoint("TOPLEFT", 258, -218)
scroll:SetSize(690, 310)

local content = CreateFrame("Frame", nil, scroll)
content:SetSize(660, 600)
scroll:SetScrollChild(content)

local MAX_ABILITIES_PER_CAST = 8

local function RefreshRowIcons(i)
    local row = rows[i]
    if not row then return end
    local seq = Current()
    local list = seq and seq.abilities and seq.abilities[i]
    local shown = list and #list or 0

    for s = 1, math.max(shown, #row.icons) do
        local btn = row.icons[s]
        if s <= shown then
            if not btn then
                btn = CreateFrame("Button", nil, content)
                btn:SetSize(24, 24)
                btn:SetPoint("TOPLEFT", 92 + (s-1)*28, -(i-1)*30 - 2)
                btn.icon = btn:CreateTexture(nil, "ARTWORK")
                btn.icon:SetAllPoints()
                btn:SetScript("OnEnter", function(self)
                    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
                    if self.spellID < 0 then
                        GameTooltip:SetItemByID(-self.spellID)
                    else
                        GameTooltip:SetSpellByID(self.spellID)
                    end
                    GameTooltip:AddLine("Click to remove", 1, 0.3, 0.3)
                    GameTooltip:Show()
                end)
                btn:SetScript("OnLeave", function() GameTooltip:Hide() end)
                btn:SetScript("OnClick", function(self)
                    local sq = Current()
                    local l = sq and sq.abilities and sq.abilities[self.cast]
                    if l then
                        table.remove(l, self.slot)
                        if #l == 0 then sq.abilities[self.cast] = nil end
                    end
                    RefreshRowIcons(self.cast)
                    UpdatePreview()
                end)
                row.icons[s] = btn
            end
            btn.cast = i
            btn.slot = s
            btn.spellID = list[s]
            btn.icon:SetTexture(SpellIcon(list[s]))
            btn:Show()
        elseif btn then
            btn:Hide()
        end
    end
end

local function OpenAbilityMenu(anchorBtn)
    if not (MenuUtil and MenuUtil.CreateContextMenu) then
        Print("This WoW client is missing the modern menu API; use the custom text field instead.")
        return
    end
    local cast = anchorBtn.cast
    MenuUtil.CreateContextMenu(anchorBtn, function(_, rootDescription)
        rootDescription:CreateTitle("Add ability for cast " .. cast)
        for _, class in ipairs(ABILITY_MENU) do
            local sub = rootDescription:CreateButton(("|cff%s%s|r"):format(class.color, class.name))
            for _, ab in ipairs(class.abilities) do
                sub:CreateButton(("|T%s:16|t %s"):format(SpellIcon(ab.id), SpellName(ab.id)), function()
                    local seq = Current()
                    if not seq then return end
                    seq.abilities = seq.abilities or {}
                    seq.abilities[cast] = seq.abilities[cast] or {}
                    local list = seq.abilities[cast]
                    if #list >= MAX_ABILITIES_PER_CAST then
                        Print("Max " .. MAX_ABILITIES_PER_CAST .. " abilities per cast.")
                        return
                    end
                    list[#list + 1] = ab.id
                    RefreshRowIcons(cast)
                    UpdatePreview()
                end)
            end
        end
    end)
end

for i=1, 20 do
    local num = content:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    num:SetSize(30, 28)
    num:SetPoint("TOPLEFT", 10, -(i-1)*30)
    num:SetText(i .. ".")

    local add = CreateFrame("Button", nil, content, "UIPanelButtonTemplate")
    add:SetSize(45, 24)
    add:SetPoint("TOPLEFT", 40, -(i-1)*30 - 2)
    add:SetText("+")
    add.cast = i
    add:SetScript("OnClick", OpenAbilityMenu)

    local edit = MakeEdit(content, 300, 26)
    edit:SetPoint("TOPLEFT", 330, -(i-1)*30)

    rows[i] = { edit = edit, add = add, icons = {} }
end

local saveBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
saveBtn:SetSize(100, 30)
saveBtn:SetPoint("BOTTOMLEFT", 260, 20)
saveBtn:SetText("Save")

local testBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
testBtn:SetSize(120, 30)
testBtn:SetPoint("LEFT", saveBtn, "RIGHT", 10, 0)
testBtn:SetText("Test next")

local resetBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
resetBtn:SetSize(100, 30)
resetBtn:SetPoint("LEFT", testBtn, "RIGHT", 10, 0)
resetBtn:SetText("Reset")

local closeBtn = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
closeBtn:SetSize(100, 30)
closeBtn:SetPoint("BOTTOMRIGHT", -28, 20)
closeBtn:SetText("Close")

function Refresh()
    UpdateList()

    local seq = Current()
    if not seq then return end

    local group, boss = GroupOf(seq)
    if boss then
        sub:SetText(("%s  -  |cffffd100%s|r"):format(group, boss.name))
    else
        sub:SetText("Not assigned to a boss of the current Mythic+ season.")
    end

    nameEdit:SetText(seq.name or "")
    matchEdit:SetText(seq.match or "")
    idEdit:SetText(tostring(seq.spellID or ""))
    delayEdit:SetText(tostring(seq.lead or 5))
    durEdit:SetText(tostring(seq.duration or 2.5))
    enabled:SetChecked(seq.enabled ~= false)
    announce:SetChecked(seq.announce == true)

    for i=1,20 do
        rows[i].edit:SetText((seq.texts and seq.texts[i]) or "")
        RefreshRowIcons(i)
    end

    RefreshStyleControls()
    UpdatePreview()
end

function Save()
    local seq = Current()
    if not seq then return end

    seq.name = nameEdit:GetText()
    seq.match = matchEdit:GetText()
    seq.spellID = tonumber(idEdit:GetText()) or 0
    seq.lead = tonumber(delayEdit:GetText()) or 5
    seq.duration = tonumber(durEdit:GetText()) or 2.5
    seq.enabled = enabled:GetChecked()
    seq.announce = announce:GetChecked() and true or nil

    seq.texts = {}
    for i=1,20 do
        local t = rows[i].edit:GetText()
        if t and t ~= "" then seq.texts[i] = t end
    end

    SaveFontSize()
    UpdateList()
    UpdatePreview()

    Print("Saved " .. ((seq.name ~= "" and seq.name) or "sequence"))
end

-- ---------- New sequence: blank, or for a boss from its journal abilities ----------

local function AddSequence(seq)
    Save()
    local n = #DB.sequences + 1
    DB.sequences[n] = seq
    selected = n
    expandSelected = true
    Refresh()
end

-- boss and ab are optional: without a boss the sequence lands in "Other",
-- without an ability it starts with empty matching fields.
local function NewSequence(boss, ab)
    local seq = {
        name = "New Sequence " .. (#DB.sequences + 1),
        match = ab and ab.name or "",
        spellID = ab and ab.spellID or 0,
        lead = 5,
        duration = 2.5,
        enabled = true,
        texts = {},
    }
    if boss then
        seq.name = boss.name .. " - " .. (ab and ab.name or "new ability")
        seq.journalID = boss.journalID
        -- Chosen by the user, so the sequence may be limited to this encounter.
        if type(boss.encounterID) == "number" and boss.encounterID > 0 then
            seq.encounterID = boss.encounterID
        end
    end
    AddSequence(seq)
end

function CreateBlank()
    NewSequence()
end

function OpenBossMenu(anchor, boss)
    if not (MenuUtil and MenuUtil.CreateContextMenu) then
        NewSequence(boss)
        return
    end
    MenuUtil.CreateContextMenu(anchor, function(_, root)
        if root.SetScrollMode then root:SetScrollMode(480) end
        root:CreateTitle(boss.name)
        root:CreateButton("Blank sequence", function() NewSequence(boss) end)
        local abilities = CollectBossAbilities(boss)
        if #abilities == 0 then
            root:CreateTitle("No journal abilities")
        end
        for _, ab in ipairs(abilities) do
            root:CreateButton(("|T%d:16|t %s"):format(ab.icon or 134400, ab.name), function()
                NewSequence(boss, ab)
            end)
        end
    end)
end

addBtn:SetScript("OnClick", CreateBlank)

delBtn:SetScript("OnClick", function()
    if #DB.sequences <= 1 then
        Print("Keep at least one sequence.")
        return
    end
    table.remove(DB.sequences, selected)
    if selected > #DB.sequences then selected = #DB.sequences end
    expandSelected = true
    -- Counters and queued alerts are indexed by sequence position.
    Reset()
    Refresh()
end)

-- Shows the next cast of the selected sequence as if it landed "Warn (s)"
-- from now, so the countdown can be previewed outside an encounter.
local function TestNext()
    local seq = Current()
    if not seq then return end
    counts[selected] = (counts[selected] or 0) + 1
    local castTime = GetTime() + (tonumber(seq.lead) or 5)
    FireAlert(selected, seq, counts[selected], castTime)
end

saveBtn:SetScript("OnClick", Save)
closeBtn:SetScript("OnClick", function() Save(); panel:Hide() end)

testBtn:SetScript("OnClick", function()
    Save()
    TestNext()
end)

resetBtn:SetScript("OnClick", Reset)

local function OpenConfig()
    Refresh()
    panel:Show()
end

local function ToggleConfig()
    if panel:IsShown() then
        Save()
        panel:Hide()
    else
        OpenConfig()
    end
end

-- ---------- Minimap button ----------
-- Left click = editor, right click = unlock/lock the alert anchor,
-- drag = move the button around the minimap rim.

local MINIMAP_ICON = "Interface\\Icons\\INV_Misc_PocketWatch_01"
local MINIMAP_GAP = 7 -- px between the minimap rim and the button centre
local minimapBtn

local function PlaceMinimapButton()
    local a = math.rad(DB.minimapAngle or 200)
    local x, y = math.cos(a), math.sin(a)
    local rx = (Minimap:GetWidth() or 140) / 2 + MINIMAP_GAP
    local ry = (Minimap:GetHeight() or 140) / 2 + MINIMAP_GAP
    local shape = GetMinimapShape and GetMinimapShape() or "ROUND"
    if shape == "ROUND" then
        x, y = x * rx, y * ry
    else
        local q = math.max(math.abs(x), math.abs(y)) -- project onto the square edge
        x, y = x / q * rx, y / q * ry
    end
    minimapBtn:ClearAllPoints()
    minimapBtn:SetPoint("CENTER", Minimap, "CENTER", x, y)
end

local function CreateMinimapButton()
    minimapBtn = CreateFrame("Button", ADDON .. "MinimapButton", Minimap)
    minimapBtn:SetSize(31, 31)
    minimapBtn:SetFrameStrata("MEDIUM")
    minimapBtn:SetFrameLevel(8)
    minimapBtn:RegisterForClicks("LeftButtonUp", "RightButtonUp")
    minimapBtn:RegisterForDrag("LeftButton")
    minimapBtn:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")

    -- The ring in MiniMap-TrackingBorder is off-centre inside its 53x53
    -- image; these offsets (same as LibDBIcon) put the icon inside the ring.
    local icon = minimapBtn:CreateTexture(nil, "BACKGROUND")
    icon:SetSize(18, 18)
    icon:SetPoint("TOPLEFT", 6.5, -5.5)
    icon:SetTexture(MINIMAP_ICON)
    icon:SetTexCoord(0.08, 0.92, 0.08, 0.92)

    local border = minimapBtn:CreateTexture(nil, "OVERLAY")
    border:SetSize(53, 53)
    border:SetPoint("TOPLEFT")
    border:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")

    minimapBtn:SetScript("OnClick", function(_, button)
        if button == "RightButton" then
            SetAnchorMode(not anchorMode)
            
            if panel:IsShown() then RefreshStyleControls() end
        else
            ToggleConfig()
        end
    end)
    minimapBtn:SetScript("OnDragStart", function(self)
        self:SetScript("OnUpdate", function()
            local mx, my = Minimap:GetCenter()
            local cx, cy = GetCursorPosition()
            local s = Minimap:GetEffectiveScale()
            DB.minimapAngle = math.deg(math.atan2(cy / s - my, cx / s - mx))
            PlaceMinimapButton()
        end)
    end)
    minimapBtn:SetScript("OnDragStop", function(self) self:SetScript("OnUpdate", nil) end)
    minimapBtn:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_LEFT")
        GameTooltip:AddLine("Boss Sequence Alerts")
        GameTooltip:AddLine("Left click: open the editor", 0.7, 0.7, 0.7)
        GameTooltip:AddLine("Right click: show / hide the alert preview", 0.7, 0.7, 0.7)
        GameTooltip:AddLine("Drag: move around the minimap", 0.7, 0.7, 0.7)
        GameTooltip:Show()
    end)
    minimapBtn:SetScript("OnLeave", function() GameTooltip:Hide() end)
end

-- Shows/hides the button according to DB.minimapHidden (created on first use).
local function UpdateMinimapButton()
    if not DB or not Minimap then return end
    if not minimapBtn then CreateMinimapButton() end
    PlaceMinimapButton() -- the minimap size may have changed (edit mode)
    minimapBtn:SetShown(not DB.minimapHidden)
end

SLASH_BOSSSEQUENCEALERTS1 = "/bsa"
SLASH_BOSSSEQUENCEALERTS2 = "/bossseq"
SlashCmdList.BOSSSEQUENCEALERTS = function(msg)
    msg = (msg or ""):lower():match("^%s*(.-)%s*$")
    if msg == "config" or msg == "" then
        OpenConfig()
    elseif msg == "reset" then
        Reset()
        Print("Counters reset.")
    elseif msg == "hide" then
        Hide()
    elseif msg == "minimap" then
        DB.minimapHidden = not DB.minimapHidden or nil
        UpdateMinimapButton()
        Print(DB.minimapHidden and "Minimap button hidden (/bsa minimap shows it again)." or "Minimap button shown.")
    elseif msg == "anchor" or msg == "move" or msg == "unlock" then
        SetAnchorMode(true)
    elseif msg == "lock" then
        SetAnchorMode(false)
        Print("Preview hidden, alert position locked.")
    elseif msg == "test" then
        TestNext()
    else
        Print("/bsa - open config")
        Print("/bsa reset - reset sequence counters")
        Print("/bsa hide - hide alert")
        Print("/bsa anchor - show the alert preview and drag it")
        Print("/bsa lock - hide the preview")
        Print("/bsa test - test next text")
        Print("/bsa minimap - show/hide the minimap button")
    end
end

local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_LOGIN")
f:RegisterEvent("ADDON_LOADED")
f:RegisterEvent("PLAYER_ENTERING_WORLD")
f:RegisterEvent("CHALLENGE_MODE_START")
f:RegisterEvent("ENCOUNTER_START")
f:RegisterEvent("ENCOUNTER_END")
f:RegisterEvent("CHAT_MSG_ADDON")
f:SetScript("OnEvent", function(_, event, arg1, arg2, arg3, arg4)
    if event == "CHAT_MSG_ADDON" then
        -- Show announces broadcast by other BSA users in the group.
        if issecret(arg1) or issecret(arg2) or issecret(arg4) then return end
        if arg1 == CHAT_PREFIX and arg4 then
            local sender = Ambiguate and Ambiguate(arg4, "short") or arg4
            if sender ~= UnitName("player") then
                DEFAULT_CHAT_FRAME:AddMessage(("|cff00ff98BSA|r %s: %s"):format(sender, arg2 or ""))
            end
        end
    elseif event == "PLAYER_LOGIN" then
        InitDB()
        ApplyDisplaySettings()
        UpdateMinimapButton()
        -- Ask for the Mythic+ rotation early so the editor has it when opened.
        if C_MythicPlus and C_MythicPlus.RequestMapInfo then C_MythicPlus.RequestMapInfo() end
        if C_ChatInfo and C_ChatInfo.RegisterAddonMessagePrefix then
            C_ChatInfo.RegisterAddonMessagePrefix(CHAT_PREFIX)
        end
        if RegisterBigWigs() then
            Print(("v%s loaded. Type /bsa to configure."):format(VERSION))
        else
            Print("BigWigs not detected yet. Will hook it when it loads (it loads on entering an instance).")
        end
    elseif event == "ADDON_LOADED" then
        if arg1 == ADDON then
            -- SavedVariables are available from this point on.
            InitDB()
            ApplyDisplaySettings()
        elseif arg1 == "BigWigs" or arg1 == "BigWigs_Core" then
            -- BigWigs core loads on demand when entering a dungeon; hook it then.
            RegisterBigWigs()
        end
    elseif event == "PLAYER_ENTERING_WORLD" then
        RegisterBigWigs()
        UpdateMinimapButton() -- the minimap has its final size now
        inEncounter = false
        Reset()
    elseif event == "CHALLENGE_MODE_START" then
        -- Fresh keystone run: start every boss sequence from cast #1.
        inEncounter = false
        Reset()
    elseif event == "ENCOUNTER_START" then
        inEncounter = true
        currentEncounterID = (not issecret(arg1) and type(arg1) == "number") and arg1 or nil
        Reset()
    elseif event == "ENCOUNTER_END" then
        inEncounter = false
        currentEncounterID = nil
        Reset()
    end
end)
