-- plex-osd.lua — OSD w stylu Pleksa dla mpv uruchamianego przez Plex MPV Shim.
-- Działa tylko dla plików z serwera Plex. Dane (tytuł, znaczniki czołówki, ścieżki,
-- miniatury BIF) bierze z lokalnej aplikacji Plex TV (http://127.0.0.1:8765).
--
-- Pilot / pad:
--   ukryte OSD:  ←/→ przewijanie z podglądem · OK pauza (albo „Pomiń czołówkę”)
--                ↑/↓ pokaż przyciski · Menu (c) ścieżki · Wstecz zakończ
--   widoczne:    ←/→ wybór przycisku · ↑ pasek przewijania · ↓/Wstecz schowaj
local mp = require "mp"
local utils = require "mp.utils"
local msg = require "mp.msg"

local API = os.getenv("PLEXOSD_API") or "http://127.0.0.1:8765"
local W, H = 1920, 1080
local L, R = 110, 1810            -- krawędzie paska
local BAR_Y = 918
local ACC = "0DA0E5"              -- #e5a00d w zapisie BGR
local FONT = "Open Sans"

local ov = mp.create_osd_overlay("ass-events")
ov.res_x, ov.res_y = W, H
ov.z = 10

local S = {
  active = false, now = nil, visible = false, focus = "buttons", btn = 0,
  scrub = nil, scrub_count = 0, scrub_last = 0, panel = nil,
  thumb_shown = false, thumb_req = nil, thumb_want = nil, skip_done = {},
}
local hide_timer, scrub_timer, tick_timer

-- ---------- pomocnicze ----------
local function now_s() return mp.get_time() end
local function esc(t)
  t = tostring(t or "")
  return t:gsub("\\", "\\\226\129\160"):gsub("{", "\\{"):gsub("}", "\\}"):gsub("\n", " ")
end
local function fmt(t)
  t = math.max(0, math.floor((t or 0) + 0.5))
  local h, m, s = math.floor(t / 3600), math.floor(t % 3600 / 60), t % 60
  if h > 0 then return string.format("%d:%02d:%02d", h, m, s) end
  return string.format("%d:%02d", m, s)
end
local function api(path, body, cb)
  local args = { "curl", "-s", "-m", "10", API .. path }
  if body then
    for _, a in ipairs({ "-H", "Content-Type: application/json", "-d", utils.format_json(body) }) do args[#args + 1] = a end
  end
  mp.command_native_async({ name = "subprocess", args = args, capture_stdout = true, playback_only = false },
    function(ok, res)
      if not cb then return end
      if not ok or not res or res.status ~= 0 then return cb(nil) end
      cb(utils.parse_json(res.stdout or ""))
    end)
end

-- ---------- rysowanie (ASS) ----------
local buf = {}
local function add(s) buf[#buf + 1] = s end
local function style(c, a) return string.format("{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H%s&\\1a&H%s&\\p1}", c or "FFFFFF", a or "00") end
local function rrect_path(x, y, w, h, r)
  r = math.min(r or 0, w / 2, h / 2)
  if r <= 0 then return string.format("m %d %d l %d %d l %d %d l %d %d", x, y, x + w, y, x + w, y + h, x, y + h) end
  local k = r * 0.4477
  return string.format(
    "m %f %f l %f %f b %f %f %f %f %f %f l %f %f b %f %f %f %f %f %f l %f %f b %f %f %f %f %f %f l %f %f b %f %f %f %f %f %f",
    x + r, y, x + w - r, y, x + w - k, y, x + w, y + k, x + w, y + r,
    x + w, y + h - r, x + w, y + h - k, x + w - k, y + h, x + w - r, y + h,
    x + r, y + h, x + k, y + h, x, y + h - k, x, y + h - r,
    x, y + r, x, y + k, x + k, y, x + r, y)
end
local function rect(x, y, w, h, c, a, r) add(style(c, a) .. rrect_path(x, y, w, h, r) .. "{\\p0}") end
local function circle(cx, cy, r, c, a) rect(cx - r, cy - r, 2 * r, 2 * r, c, a, r) end
local function poly(c, a, pts)
  local s = string.format("m %d %d", pts[1], pts[2])
  for i = 3, #pts, 2 do s = s .. string.format(" l %d %d", pts[i], pts[i + 1]) end
  add(style(c, a) .. s .. "{\\p0}")
end
local function text(x, y, s, size, c, a, an, bold)
  add(string.format("{\\an%d\\pos(%d,%d)\\fn%s\\fs%d\\b%d\\bord0\\shad0\\1c&H%s&\\1a&H%s&\\q2}%s",
    an or 7, x, y, FONT, size, bold and 1 or 0, c or "FFFFFF", a or "00", esc(s)))
end
local function gradient(y0, y1, a0, a1)
  local n = 24
  for i = 0, n - 1 do
    local a = math.floor(a0 + (a1 - a0) * (i + 0.5) / n)
    local ya, yb = y0 + (y1 - y0) * i / n, y0 + (y1 - y0) * (i + 1) / n
    rect(0, math.floor(ya), W, math.ceil(yb - ya) + 1, "000000", string.format("%02X", a))
  end
end

-- ikony (środek cx,cy; kolor c)
local ICON = {}
function ICON.play(cx, cy, c) poly(c, "00", { cx - 10, cy - 16, cx + 16, cy, cx - 10, cy + 16 }) end
function ICON.pause(cx, cy, c) rect(cx - 13, cy - 15, 9, 30, c, "00", 2); rect(cx + 4, cy - 15, 9, 30, c, "00", 2) end
function ICON.prev(cx, cy, c) rect(cx - 15, cy - 14, 5, 28, c, "00"); poly(c, "00", { cx + 14, cy - 14, cx + 14, cy + 14, cx - 9, cy }) end
function ICON.next(cx, cy, c) rect(cx + 10, cy - 14, 5, 28, c, "00"); poly(c, "00", { cx - 14, cy - 14, cx - 14, cy + 14, cx + 9, cy }) end
function ICON.stop(cx, cy, c) rect(cx - 12, cy - 12, 24, 24, c, "00", 3) end
function ICON.back(cx, cy, c) text(cx + 2, cy, "10", 24, c, "00", 5, true); poly(c, "00", { cx - 22, cy - 2, cx - 14, cy - 12, cx - 14, cy + 8 }) end
function ICON.fwd(cx, cy, c) text(cx - 2, cy, "30", 24, c, "00", 5, true); poly(c, "00", { cx + 22, cy - 2, cx + 14, cy - 12, cx + 14, cy + 8 }) end
function ICON.tracks(cx, cy, c)
  rect(cx - 17, cy - 12, 34, 24, c, "00", 4)
  local bg = (c == "000000") and "FFFFFF" or "303030"
  rect(cx - 11, cy - 2, 12, 4, bg, "00"); rect(cx + 4, cy - 2, 7, 4, bg, "00")
  rect(cx - 11, cy + 5, 7, 3, bg, "00"); rect(cx - 1, cy + 5, 12, 3, bg, "00")
end

-- ---------- stan odtwarzania ----------
local function pos() return mp.get_property_number("time-pos", 0) or 0 end
local function dur()
  local d = mp.get_property_number("duration")
  if (not d or d <= 0) and S.now then d = (S.now.duration or 0) / 1000 end
  return d or 0
end
local function paused() return mp.get_property_bool("pause", false) end
local function marker_at(t)
  if not S.now or not S.now.markers then return nil end
  for _, m in ipairs(S.now.markers) do
    if t >= m.start and t < m["end"] - 1 then return m end
  end
end
local function skip_button()
  local m = marker_at(pos())
  if not m then return nil end
  if m.type == "intro" then return { label = "Pomiń czołówkę", act = "skip", to = m["end"], m = m } end
  if m.type == "commercial" then return { label = "Pomiń reklamę", act = "skip", to = m["end"], m = m } end
  if m.type == "credits" then
    if S.now.type == "episode" and S.now.hasNext then
      local n = S.now.next
      return { label = n and ("Następny odcinek · " .. n.se) or "Następny odcinek", act = "next", m = m }
    elseif not m.final then
      return { label = "Pomiń napisy", act = "skip", to = m["end"], m = m }
    end
  end
end

local function buttons()
  local b = {}
  if S.now and S.now.hasPrev then b[#b + 1] = { id = "prev", icon = "prev", tip = "Poprzedni" } end
  b[#b + 1] = { id = "back", icon = "back", tip = "Cofnij 10 s" }
  b[#b + 1] = { id = "pp", icon = paused() and "play" or "pause", tip = paused() and "Odtwórz" or "Pauza", main = true }
  b[#b + 1] = { id = "fwd", icon = "fwd", tip = "Do przodu 30 s" }
  if S.now and S.now.hasNext then b[#b + 1] = { id = "next", icon = "next", tip = "Następny" } end
  b[#b + 1] = { id = "tracks", icon = "tracks", tip = "Dźwięk i napisy", right = true }
  b[#b + 1] = { id = "stop", icon = "stop", tip = "Zakończ", right = true }
  return b
end
local function pp_index(b) for i, x in ipairs(b) do if x.id == "pp" then return i end end return 1 end

-- ---------- miniatury przewijania (BIF -> overlay-add) ----------
local function thumb_hide()
  if S.thumb_shown then mp.commandv("overlay-remove", "7"); S.thumb_shown = false end
  S.thumb_want = nil
end
local function thumb_place(info, t)
  local ow, oh = mp.get_osd_size()
  if not ow or ow <= 0 then return end
  local sx, sy = ow / W, oh / H
  local px = L + (R - L) * (t / math.max(1, dur()))
  local x = math.max(L, math.min(R - info.w, px - info.w / 2))
  local y = BAR_Y - info.h - 70
  mp.commandv("overlay-add", "7", tostring(math.floor(x * sx)), tostring(math.floor(y * sy)), info.path, "0", "bgra",
    tostring(info.w), tostring(info.h), tostring(info.w * 4))
  S.thumb_shown = true
  S.thumb_box = { x = x, y = y, w = info.w, h = info.h }
end
local function thumb_request(t)
  if not (S.now and S.now.bif and S.now.part) then return end
  S.thumb_want = t
  if S.thumb_req then return end
  S.thumb_req = t
  api("/api/thumb?part=" .. S.now.part .. "&t=" .. math.floor(t * 1000), nil, function(info)
    local req = S.thumb_req
    S.thumb_req = nil
    if info and info.path and S.scrub and S.thumb_want then thumb_place(info, S.scrub) end
    if S.scrub and S.thumb_want and math.abs(S.thumb_want - req) > 1 then thumb_request(S.thumb_want) end
  end)
end

-- ---------- rysowanie całości ----------
local function draw_panel()
  local p = S.panel
  local x0 = W - 700
  rect(x0, 0, 700, H, "141414", "08")
  local lines = {}
  if p.title then lines[#lines + 1] = { header = p.title } end
  for _, it in ipairs(p.items) do
    if it.hdr then lines[#lines + 1] = { header = it.hdr } end
    lines[#lines + 1] = it
  end
  if p.note then lines[#lines + 1] = { note = p.note } end
  -- przewijanie listy, żeby zaznaczenie było widoczne
  local LH, top, maxv = 66, 60, math.floor((H - 120) / 66)
  local fidx = 0
  for i, ln in ipairs(lines) do if ln == p.items[p.i] then fidx = i end end
  local first = math.max(1, math.min(fidx - math.floor(maxv / 2), #lines - maxv + 1))
  local y = top
  for i = first, math.min(#lines, first + maxv - 1) do
    local ln = lines[i]
    if ln.header then
      text(x0 + 50, y + 18, ln.header, 30, "FFFFFF", "00", 7, true)
    elseif ln.note then
      text(x0 + 50, y + 18, ln.note, 26, "AAAAAA", "00", 7, false)
    else
      local f = (ln == p.items[p.i])
      if f then rect(x0 + 24, y + 4, 652, LH - 8, "FFFFFF", "00", 10) end
      local fg = f and "000000" or (ln.dim and "CCCCCC" or "FFFFFF")
      if ln.selected then
        text(x0 + 50, y + LH / 2, "✓", 30, f and "006EB3" or ACC, "00", 4, true)
      elseif ln.star then
        text(x0 + 50, y + LH / 2, "★", 26, f and "006EB3" or ACC, "00", 4, true)
      end
      local label = ln.title or ""
      if ln.detail and ln.detail ~= "" then label = label .. "  ·  " .. ln.detail end
      if #label > 46 then label = label:sub(1, 44):gsub("[\128-\191]*$", ""):gsub("[\192-\255]$", "") .. "…" end
      text(x0 + 92, y + LH / 2, label, 26, fg, "00", 4, ln.selected)
    end
    y = y + LH
  end
end

local function render()
  buf = {}
  if not S.active then ov.data = ""; ov:update(); return end
  local skip = skip_button()
  if S.visible then
    local d, t = dur(), pos()
    gradient(0, 230, 0x50, 0xFF)
    gradient(690, H, 0xFF, 0x28)
    -- tytuł
    local n = S.now or {}
    text(L, 64, n.title or mp.get_property("media-title", ""), 44, "FFFFFF", "00", 7, true)
    local sub = n.se and n.se ~= "" and (n.se .. (n.sub ~= "" and ("  —  " .. n.sub) or "")) or (n.sub or "")
    if sub ~= "" then text(L, 124, sub, 28, "DDDDDD", "00", 7, false) end
    text(R, 70, os.date("%H:%M"), 34, "FFFFFF", "00", 9, true)
    -- plakietki jakości
    if n.badges and #n.badges > 0 then text(L, 812, table.concat(n.badges, "  ·  "), 22, "BBBBBB", "00", 7, true) end
    -- pasek
    local barf = (S.focus == "bar") or S.scrub
    local bh = barf and 10 or 6
    rect(L, BAR_Y - bh / 2, R - L, bh, "FFFFFF", "B0", bh / 2)
    local cache = mp.get_property_number("demuxer-cache-time")
    if cache and d > 0 then
      local cw = (R - L) * math.min(1, cache / d)
      if cw > 0 then rect(L, BAR_Y - bh / 2, cw, bh, "FFFFFF", "70", bh / 2) end
    end
    if d > 0 then
      local pw = (R - L) * math.min(1, t / d)
      rect(L, BAR_Y - bh / 2, math.max(bh, pw), bh, ACC, "00", bh / 2)
      if n.chapters then
        for _, c in ipairs(n.chapters) do
          if c > 1 then rect(L + (R - L) * c / d - 1, BAR_Y - bh / 2, 3, bh, "000000", "60") end
        end
      end
      if barf and not S.scrub then circle(L + pw, BAR_Y, 15, "FFFFFF", "00") end
      if S.scrub then
        local sx = L + (R - L) * math.min(1, S.scrub / d)
        circle(sx, BAR_Y, 15, "FFFFFF", "00")
        -- podgląd: ramka miniatury + czas
        local bx = S.thumb_box
        if S.thumb_shown and bx then
          rect(bx.x - 4, bx.y - 4, bx.w + 8, bx.h + 8, "FFFFFF", "00", 6)
          text(sx, bx.y + bx.h + 12, fmt(S.scrub), 30, "FFFFFF", "00", 8, true)
        else
          rect(sx - 70, BAR_Y - 84, 140, 52, "000000", "40", 8)
          text(sx, BAR_Y - 58, fmt(S.scrub), 32, "FFFFFF", "00", 5, true)
        end
      end
    end
    text(L, BAR_Y + 26, fmt(S.scrub or t), 28, "FFFFFF", "00", 7, true)
    if d > 0 then
      local left = d - (S.scrub or t)
      local speed = mp.get_property_number("speed", 1)
      add(string.format("{\\an9\\pos(%d,%d)\\fn%s\\bord0\\shad0\\q2\\fs24\\b0\\1c&HBBBBBB&}Koniec o %s     {\\fs28\\b1\\1c&HFFFFFF&}-%s",
        R, BAR_Y + 26, FONT, os.date("%H:%M", os.time() + math.floor(left / speed)), fmt(left)))
    end
    -- przyciski
    local b = buttons()
    local main, right = {}, {}
    for i, x in ipairs(b) do x.i = i; if x.right then right[#right + 1] = x else main[#main + 1] = x end end
    local by, gap = 1012, 96
    local x0 = W / 2 - (#main - 1) * gap / 2
    for k, x in ipairs(main) do x.cx = x0 + (k - 1) * gap end
    for k, x in ipairs(right) do x.cx = R - 36 - (#right - k) * 90 end
    for _, x in ipairs(b) do
      local f = (S.focus == "buttons" and S.btn == x.i and not S.scrub)
      local r = x.main and 40 or 34
      if f then circle(x.cx, by, r + 2, "FFFFFF", "00")
      else circle(x.cx, by, r, "FFFFFF", "D8") end
      ICON[x.icon](x.cx, by, f and "000000" or "FFFFFF")
      if f then text(x.cx, by - 58, x.tip, 22, "FFFFFF", "00", 2, true) end
    end
  end
  -- „Pomiń czołówkę" / „Następny odcinek"
  if skip and not S.panel then
    local tw = 30 + #skip.label * 15
    local x, y = R - tw, S.visible and 780 or 900
    rect(x, y, tw, 66, "FFFFFF", "00", 33)
    text(x + tw / 2, y + 33, skip.label, 26, "000000", "00", 5, true)
  end
  if S.panel then draw_panel() end
  ov.data = table.concat(buf, "\n")
  ov:update()
end

-- ---------- pokazywanie / chowanie ----------
local function arm_hide()
  if hide_timer then hide_timer:kill() end
  if S.scrub or S.panel or paused() then return end
  hide_timer = mp.add_timeout(5, function()
    if not paused() and not S.scrub and not S.panel then S.visible = false; render() end
  end)
end
local function show(focus)
  S.visible = true
  if focus then S.focus = focus end
  if S.focus == "buttons" and (S.btn < 1 or S.btn > #buttons()) then S.btn = pp_index(buttons()) end
  arm_hide()
  render()
end
local function hide()
  S.visible = false
  if hide_timer then hide_timer:kill() end
  render()
end

-- ---------- przewijanie ----------
local function scrub_commit()
  if scrub_timer then scrub_timer:kill() end
  if S.scrub then
    mp.commandv("seek", tostring(S.scrub), "absolute")
    S.scrub = nil
  end
  thumb_hide()
  S.scrub_count = 0
  S.focus = "bar"
  arm_hide()
  render()
end
local function scrub_cancel()
  if scrub_timer then scrub_timer:kill() end
  S.scrub = nil; S.scrub_count = 0
  thumb_hide()
  arm_hide(); render()
end
local function scrub_step(dir)
  local t = now_s()
  if t - S.scrub_last < 0.45 then S.scrub_count = S.scrub_count + 1 else S.scrub_count = 0 end
  S.scrub_last = t
  local c = S.scrub_count
  local step = c < 4 and 10 or c < 10 and 30 or c < 20 and 60 or 120
  S.scrub = math.max(0, math.min(dur() - 2, (S.scrub or pos()) + dir * step))
  S.visible = true
  S.focus = "bar"
  if hide_timer then hide_timer:kill() end
  if scrub_timer then scrub_timer:kill() end
  scrub_timer = mp.add_timeout(1.6, scrub_commit)   -- puszczenie przycisku = skok
  thumb_request(S.scrub)
  render()
end

-- ---------- panel ścieżek ----------
local function mpv_tracks()
  local out = { audio = {}, sub = {} }
  for _, tr in ipairs(mp.get_property_native("track-list", {})) do
    if tr.type == "audio" or tr.type == "sub" then out[tr.type][#out[tr.type] + 1] = tr end
  end
  return out
end
local function track_items()
  local tr = mpv_tracks()
  local aid, sid = mp.get_property("aid"), mp.get_property("sid")
  local items = {}
  local cur_a, cur_s
  for _, t in ipairs(tr.audio) do if tostring(t.id) == aid then cur_a = t end end
  for _, t in ipairs(tr.sub) do if tostring(t.id) == sid then cur_s = t end end
  for k, a in ipairs(S.now.audio or {}) do
    items[#items + 1] = { kind = "audio", hdr = (k == 1) and "Dźwięk" or nil, id = a.id, index = a.index, title = a.title,
      detail = a.detail, selected = cur_a and cur_a["ff-index"] == a.index }
  end
  items[#items + 1] = { kind = "sub", hdr = "Napisy", id = 0, title = "Brak", selected = (sid == "no" or sid == nil) }
  local ext_marked = false
  for _, s in ipairs(S.now.subs or {}) do
    local sel = false
    if cur_s then
      if cur_s.external then
        if s.file then sel = (cur_s["external-filename"] == s.file)
        else sel = s.external and not ext_marked end
        ext_marked = ext_marked or sel
      else sel = (not s.external) and cur_s["ff-index"] == s.index end
    end
    items[#items + 1] = { kind = "sub", id = s.id, index = s.index, external = s.external, file = s.file,
      path = s.path, title = s.title, detail = s.detail, selected = sel }
  end
  if not S.now.offline then
    items[#items + 1] = { kind = "search", title = "Szukaj napisów online…", dim = true }
  end
  return items
end
local function open_panel()
  if not S.now then return end
  local items = track_items()
  local i = 1
  for k, it in ipairs(items) do if it.selected and it.kind == "audio" then i = k end end
  S.panel = { mode = "tracks", items = items, i = i }
  if hide_timer then hide_timer:kill() end
  render()
end
local LANGS = { { "pl", "Polski" }, { "en", "Angielski" }, { "de", "Niemiecki" }, { "fr", "Francuski" },
  { "es", "Hiszpański" }, { "it", "Włoski" }, { "cs", "Czeski" }, { "uk", "Ukraiński" }, { "ru", "Rosyjski" } }
local function panel_langs()
  local items = {}
  for _, l in ipairs(LANGS) do items[#items + 1] = { kind = "lang", code = l[1], title = l[2] } end
  S.panel = { mode = "langs", title = "Szukaj napisów — język", items = items, i = 1, back = "tracks" }
  render()
end
local function panel_search(code, name)
  S.panel = { mode = "results", title = "Napisy: " .. name, items = {}, i = 1, note = "Szukam w OpenSubtitles…", back = "langs" }
  render()
  local want = S.panel
  api("/api/subsearch?id=" .. S.now.id .. "&lang=" .. code, nil, function(r)
    if S.panel ~= want then return end
    if not r or not r.results then want.note = "Błąd wyszukiwania"; return render() end
    if #r.results == 0 then want.note = "Brak napisów w tym języku"; return render() end
    want.note = nil
    for _, x in ipairs(r.results) do
      local d = x.provider .. (x.score > 0 and (" · " .. x.score) or "") .. (x.good and " · pasuje do pliku" or "")
      want.items[#want.items + 1] = { kind = "result", key = x.key, title = x.title, detail = d, star = x.good }
    end
    render()
  end)
end
local function panel_fetch(it)
  local want = S.panel
  want.items, want.i, want.note = {}, 1, "Pobieram napisy…"
  render()
  api("/api/subdownload", { id = S.now.id, key = it.key, fetch = true }, function(r)
    if not r or not r.path then
      if S.panel == want then want.note = "Nie udało się pobrać — spróbuj innych"; render() end
      return
    end
    mp.commandv("sub-add", r.path, "select", r.title ~= "" and r.title or "OpenSubtitles")
    S.now.subs = S.now.subs or {}
    table.insert(S.now.subs, { id = r.id, title = r.title, detail = r.detail, external = true, file = r.path })
    mp.osd_message("")
    S.panel = nil
    arm_hide(); render()
    mp.commandv("show-text", "Dodano napisy: " .. (r.title or ""), "2500")
  end)
end
local function panel_select()
  local p = S.panel
  local it = p.items[p.i]
  if not it then return end
  if it.kind == "search" then return panel_langs() end
  if it.kind == "lang" then return panel_search(it.code, it.title) end
  if it.kind == "result" then return panel_fetch(it) end
  for _, x in ipairs(p.items) do if x.kind == it.kind then x.selected = (x == it) end end
  local off = S.now.offline
  if it.kind == "audio" then
    local target
    for _, t in ipairs(mpv_tracks().audio) do if t["ff-index"] == it.index then target = t.id end end
    if target and tostring(target) ~= mp.get_property("aid") then
      -- passthrough (TrueHD/AC-3): zmiana na żywo wymaga aid=no → aid=N
      mp.set_property("aid", "no")
      mp.add_timeout(0.15, function() mp.set_property("aid", tostring(target)) end)
    end
    if not off then api("/api/ctl", { cmd = "audio", id = it.id, part = S.now.part }) end
  else
    if it.id == 0 then mp.set_property("sid", "no")
    elseif it.file then
      local found
      for _, t in ipairs(mpv_tracks().sub) do if t["external-filename"] == it.file then found = t.id end end
      if found then mp.set_property("sid", tostring(found)) else mp.commandv("sub-add", it.file, "select") end
    elseif not it.external then
      for _, t in ipairs(mpv_tracks().sub) do if t["ff-index"] == it.index and not t.external then mp.set_property("sid", tostring(t.id)) end end
    end
    if not off and not (it.file and it.file:find("^/dev/shm")) then
      api("/api/ctl", { cmd = "subs", id = it.id, part = S.now.part })
    end
  end
  render()
end
local function close_panel()
  local p = S.panel
  if p and p.back == "tracks" then return open_panel() end
  if p and p.back == "langs" then return panel_langs() end
  S.panel = nil; arm_hide(); render()
end

-- ---------- akcje ----------
local function toggle_pause()
  mp.set_property_bool("pause", not paused())
end
local function do_skip(sb)
  if sb.act == "skip" then
    S.skip_done[sb.m.start] = true
    mp.commandv("seek", tostring(sb.to), "absolute")
  else api("/api/ctl", { cmd = "next" }) end
end
local OFF = mp.get_opt("plexosd-offline")   -- odtwarzanie pobranego pliku (bez shima)
local last_report = 0
local function report(sync)
  if not OFF then return end
  local t = mp.get_property_number("time-pos")
  if not t then return end
  last_report = now_s()
  local body = utils.format_json({ id = OFF, t = math.floor(t * 1000), dur = math.floor(dur() * 1000) })
  local args = { "curl", "-s", "-m", "3", "-H", "Content-Type: application/json", "-d", body, API .. "/api/offline/progress" }
  if sync then mp.command_native({ name = "subprocess", args = args, playback_only = false })
  else mp.command_native_async({ name = "subprocess", args = args, playback_only = false }, function() end) end
end
local function stop()
  hide()
  if OFF then report(true); return mp.command("quit") end
  api("/api/ctl", { cmd = "stop" }, function(r) if not r then mp.command("stop") end end)
end
local function press_button()
  local b = buttons()[S.btn]
  if not b then return end
  if b.id == "pp" then toggle_pause()
  elseif b.id == "back" then mp.commandv("seek", "-10", "relative")
  elseif b.id == "fwd" then mp.commandv("seek", "30", "relative")
  elseif b.id == "prev" then api("/api/ctl", { cmd = "prev" })
  elseif b.id == "next" then api("/api/ctl", { cmd = "next" })
  elseif b.id == "tracks" then return open_panel()
  elseif b.id == "stop" then return stop() end
  show()
end

local K = {}
function K.left()
  if S.panel then return close_panel() end
  if S.visible and S.focus == "buttons" and not S.scrub then S.btn = math.max(1, S.btn - 1); return show() end
  scrub_step(-1)
end
function K.right()
  if S.panel then return end
  if S.visible and S.focus == "buttons" and not S.scrub then S.btn = math.min(#buttons(), S.btn + 1); return show() end
  scrub_step(1)
end
function K.up()
  if S.panel then S.panel.i = math.max(1, S.panel.i - 1); return render() end
  if S.scrub then return end
  if not S.visible then return show("buttons") end
  if S.focus == "buttons" then return show("bar") end
  show()
end
function K.down()
  if S.panel then S.panel.i = math.min(#S.panel.items, S.panel.i + 1); return render() end
  if S.scrub then return end
  if not S.visible then return show("buttons") end
  if S.focus == "bar" then return show("buttons") end
  hide()
end
function K.ok()
  if S.panel then return panel_select() end
  if S.scrub then return scrub_commit() end
  if not S.visible then
    local sb = skip_button()
    if sb then return do_skip(sb) end
    toggle_pause(); return show("buttons")
  end
  if S.focus == "bar" then toggle_pause(); return show() end
  press_button()
end
function K.back()
  if S.panel then return close_panel() end
  if S.scrub then return scrub_cancel() end
  if S.visible then return hide() end
  stop()
end
function K.menu()
  if S.panel then S.panel = nil; arm_hide(); return render() end
  open_panel()
end
function K.play() toggle_pause(); show() end
function K.ff() mp.commandv("seek", "30", "relative"); show() end
function K.rew() mp.commandv("seek", "-10", "relative"); show() end
function K.next() api("/api/ctl", { cmd = "next" }) end
function K.prev() api("/api/ctl", { cmd = "prev" }) end
function K.chap_next() mp.commandv("no-osd", "add", "chapter", "1"); show("bar") end
function K.chap_prev() mp.commandv("no-osd", "add", "chapter", "-1"); show("bar") end

local BINDS = {
  { "LEFT", K.left, true }, { "RIGHT", K.right, true }, { "UP", K.up, true }, { "DOWN", K.down, true },
  { "ENTER", K.ok }, { "KP_ENTER", K.ok }, { "ESC", K.back }, { "BS", K.back }, { "GO_BACK", K.back },
  { "c", K.menu }, { "MENU", K.menu }, { "SPACE", K.play }, { "PLAYPAUSE", K.play }, { "PLAY", K.play }, { "PAUSE", K.play },
  { "FORWARD", K.ff, true }, { "REWIND", K.rew, true }, { "NEXT", K.next }, { "PREV", K.prev },
  { "PGDWN", K.chap_next }, { "PGUP", K.chap_prev },
}
local bound = false
local function bind(on)
  if on == bound then return end
  bound = on
  for _, b in ipairs(BINDS) do
    local name = "plexosd-" .. b[1]
    if on then mp.add_forced_key_binding(b[1], name, b[2], { repeatable = b[3] or false })
    else mp.remove_key_binding(name) end
  end
end

-- ---------- cykl życia ----------
local TEST = os.getenv("PLEXOSD_TEST")   -- test na desktopie: klucz pozycji z serwera
local function is_plex(path) return TEST or OFF or (path and (path:find("X%-Plex%-Token") or path:find("/library/parts/"))) end

local function fetch_now(tries)
  api("/api/now" .. (OFF and ("?offline=" .. OFF) or TEST and ("?key=" .. TEST) or ""), nil, function(n)
    if not S.active then return end
    local d = mp.get_property_number("duration", 0)
    local okdur = n and n.ok and (TEST or d <= 0 or math.abs((n.duration or 0) / 1000 - d) < 8)
    if okdur then
      S.now = n; render()
    elseif (tries or 0) < 8 then
      mp.add_timeout(1.5, function() fetch_now((tries or 0) + 1) end)
    else
      if n and n.ok then S.now = n; render() end
    end
  end)
end

mp.register_event("file-loaded", function()
  local p = mp.get_property("path", "")
  S.active = is_plex(p) and true or false
  S.now, S.panel, S.scrub, S.skip_done = nil, nil, nil, {}
  thumb_hide()
  bind(S.active)
  if not S.active then return render() end
  mp.set_property("osd-bar", "no")
  fetch_now(0)
  show("buttons")
end)
mp.observe_property("idle-active", "bool", function(_, idle)
  if idle then S.active = false; S.visible = false; S.panel = nil; S.scrub = nil; thumb_hide(); bind(false); render() end
end)
mp.observe_property("pause", "bool", function(_, p)
  if not S.active then return end
  if p then report() end
  if p then show() else arm_hide(); render() end
end)
mp.register_event("seek", function() if S.visible then render() end end)

-- odświeżanie czasu na pasku i pojawianie się „Pomiń czołówkę"
local last_skip
mp.register_event("shutdown", function() report(true) end)
mp.register_event("end-file", function(ev)
  if OFF and ev.reason == "eof" then
    mp.command_native({ name = "subprocess", playback_only = false, args = { "curl", "-s", "-m", "3", "-H",
      "Content-Type: application/json", "-d", utils.format_json({ id = OFF, t = math.floor(dur() * 1000), dur = math.floor(dur() * 1000) }),
      API .. "/api/offline/progress" } })
    mp.command("quit")
  end
end)
tick_timer = mp.add_periodic_timer(0.5, function()
  if not S.active then return end
  if OFF and not paused() and now_s() - last_report > 15 then report() end
  local sb = skip_button()
  local key = sb and sb.label or nil
  if S.visible or key ~= last_skip then render() end
  last_skip = key
end)
