-- Wygaszacz: ten sam wygląd co Wygaszacz.java na Androidzie. Animowane tapety na pełnym ekranie
-- (zmiana co 5 min z przenikaniem) i zegar, który co minutę przesuwa się w inne miejsce.
local mp = require "mp"
local utils = require "mp.utils"
local DIR = os.getenv("TAPETY_WIDEO_DIR") or (os.getenv("HOME") .. "/.local/share/tapety-wideo")
local ZMIANA, W, H, M = 300, 1920, 1080, 96
local DNI = {"Niedziela", "Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota"}
local MIES = {"stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
    "października", "listopada", "grudnia"}
math.randomseed(os.time()); math.random(); math.random()

local function warstwa(z)
    local o = mp.create_osd_overlay("ass-events"); o.res_x, o.res_y, o.z = W, H, z; return o
end
local function prostokat(y0, y1, kryc)     -- kryc: 0 = niewidoczny, 1 = pełna czerń
    return string.format("{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H000000&\\1a&H%02X&\\p1}m 0 %d l %d %d l %d %d l 0 %d{\\p0}",
        math.floor(255 * (1 - kryc) + 0.5), y0, W, y0, W, y1, y1)
end
local cien, zegar, czern = warstwa(1), warstwa(2), warstwa(3)
do  -- lekkie przyciemnienie góry i dołu
    local t = {}
    for i = 0, 8 do t[#t + 1] = prostokat(i * 60, (i + 1) * 60, 0.133 * (1 - i / 9)) end
    for i = 0, 17 do t[#t + 1] = prostokat(540 + i * 30, 570 + i * 30, 0.333 * (i + 1) / 18) end
    cien.data = table.concat(t, "\n"); cien:update()
end

-- płynna zmiana 0..1
local function animuj(czas, krok, koniec)
    local t0, tm = mp.get_time(), nil
    tm = mp.add_periodic_timer(0.04, function()
        local p = math.min(1, (mp.get_time() - t0) / czas)
        krok(p * p * (3 - 2 * p))
        if p >= 1 then tm:kill(); if koniec then koniec() end end
    end)
    return tm
end
local function zaslona(k) czern.data = k > 0.003 and prostokat(0, H, k) or ""; czern:update() end
zaslona(1)

-- zegar
local px, py = M, M
local function rysuj(k)
    local d = os.date("*t")
    local a = function(x) return string.format("&H%02X&", math.floor(255 * (1 - x * k) + 0.5)) end
    local cienie = "\\bord0\\shad3\\blur2\\3c&H000000&\\4c&H000000&\\4a" .. a(0.6)
    zegar.data = string.format("{\\an7\\pos(%d,%d)\\fnOpen Sans Semibold\\fs126\\1c&HFFFFFF&\\1a%s%s}%02d:%02d\n" ..
        "{\\an7\\pos(%d,%d)\\fnOpen Sans\\fs46\\1c&HFFFFFF&\\1a%s%s}%s, %d %s",
        px, py, a(0.87), cienie, d.hour, d.min, px + 4, py + 122, a(0.73), cienie, DNI[d.wday], d.day, MIES[d.month])
    zegar:update()
end
local function przesun()
    px, py = math.random(M, W - M - 460), math.random(M, H - M - 180)
    animuj(0.6, rysuj)
end
local function minuta()
    animuj(0.6, function(p) rysuj(1 - p) end, przesun)
    mp.add_timeout(60 - os.time() % 60 + 0.05, minuta)
end
przesun()
mp.add_timeout(60 - os.time() % 60 + 0.05, minuta)

-- tapety
local teraz
local function losuj()
    local l = {}
    for _, f in ipairs(utils.readdir(DIR, "files") or {}) do
        if f:lower():match("%.mp4$") and f ~= teraz then l[#l + 1] = f end
    end
    if #l == 0 then return teraz end
    return l[math.random(#l)]
end
local function graj()
    teraz = losuj()
    if teraz then mp.commandv("loadfile", utils.join_path(DIR, teraz), "replace") end
end
local nowa = false
mp.register_event("file-loaded", function() nowa = true end)
mp.register_event("playback-restart", function()     -- także po każdej pętli, stąd „nowa”
    if nowa then nowa = false; animuj(1.5, function(p) zaslona(1 - p) end) end
end)
mp.add_periodic_timer(ZMIANA, function() animuj(1.2, zaslona, graj) end)
graj()

-- dowolny klawisz albo ruch myszy zamyka; klawisz trafia tylko tutaj, nie do aplikacji pod spodem
local koniec = function() mp.commandv("quit") end
local function klawisz(e)
    if e.event == "up" or (e.key_name or ""):match("^MOUSE_[ELM]") then return end   -- ENTER/LEAVE/MOVE: kursor, nie klawisz
    koniec()
end
mp.add_forced_key_binding("UNMAPPED", "koniec-klawisz", klawisz, {complex = true})
mp.add_forced_key_binding("ANY_UNICODE", "koniec-znak", klawisz, {complex = true})
local mx
mp.observe_property("mouse-pos", "native", function(_, v)
    if not v or not v.hover then return end
    if mx and mp.get_time() > 2 and (math.abs(v.x - mx.x) > 8 or math.abs(v.y - mx.y) > 8) then koniec() end
    mx = mx or v
end)
