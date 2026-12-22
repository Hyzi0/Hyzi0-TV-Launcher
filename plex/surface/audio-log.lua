-- Diagnostyka krótkich przycięć dźwięku (~0,5 s co ~10 min, TrueHD przez hub).
-- Zapisuje do ~/.cache/audio-log.txt: ostrzeżenia mpv (ao, spdif, cache),
-- co 10 s stan odtwarzania i licznik błędów (ERR) węzła PipeWire.
-- Lekkie: nic nie robi, gdy nic nie gra. Do usunięcia po diagnozie.
local mp = require "mp"
local utils = require "mp.utils"

local path = os.getenv("HOME") .. "/.cache/audio-log.txt"
local last_err = nil

local function log(s)
    local f = io.open(path, "a")
    if f then
        f:write(os.date("%Y-%m-%d %H:%M:%S ") .. s .. "\n")
        f:close()
    end
end

mp.enable_messages("warn")
mp.register_event("log-message", function(e)
    if e.prefix == "osd/libass" or e.prefix == "ffmpeg/video" then return end
    log(string.format("[%s] %s: %s", e.level, e.prefix, (e.text or ""):gsub("%s+$", "")))
end)

for _, p in ipairs({"paused-for-cache", "audio-codec-name", "current-ao", "audio-params/format"}) do
    mp.observe_property(p, "string", function(name, v)
        if mp.get_property_bool("idle-active") then return end
        log("prop " .. name .. " = " .. tostring(v))
    end)
end

local function pw_err()
    local r = mp.command_native({name = "subprocess", args = {"pw-top", "-b", "-n", "2"},
                                capture_stdout = true, playback_only = false})
    if not r or r.status ~= 0 then return nil end
    local out, n = r.stdout or "", nil
    -- druga próbka; węzeł wyjścia HDMI
    for line in out:gmatch("[^\n]+") do
        if line:find("alsa_output") then
            n = line:match("^%S+%s+%d+%s+%S+%s+%S+%s+%S+%s+%S+%s+%S+%s+%S+%s+(%d+)")
        end
    end
    return tonumber(n)
end

mp.add_periodic_timer(10, function()
    if mp.get_property_bool("idle-active") or mp.get_property_bool("pause") then return end
    local err = pw_err()
    local line = string.format("pos=%.0f cache=%.1fs drop=%s avsync=%s pwERR=%s",
        mp.get_property_number("time-pos", -1), mp.get_property_number("demuxer-cache-duration", -1),
        mp.get_property("frame-drop-count", "?"), mp.get_property("avsync", "?"), tostring(err))
    if err and last_err and err > last_err then line = line .. "  <<< PW ERR +" .. (err - last_err) end
    last_err = err or last_err
    log(line)
end)

-- bufor ostatnich 90 s (co sekundę) - zrzucany na znacznik z pilota (pilot-akcja mark),
-- bo przycisk wciska się zwykle kilkanaście-kilkadziesiąt sekund po przycięciu
local ring, RING = {}, 90
local last_apts = nil
mp.add_periodic_timer(1, function()
    if mp.get_property_bool("idle-active") then return end
    local apts = mp.get_property_number("audio-pts")
    local pos = mp.get_property_number("time-pos", -1)
    local jump = (last_apts and apts) and (apts - last_apts) or 0
    last_apts = apts
    ring[#ring + 1] = string.format("%s pos=%.2f apts=%s d=%.2f avsync=%s cache=%.1f pause=%s",
        os.date("%H:%M:%S"), pos, apts and string.format("%.2f", apts) or "nil", jump,
        mp.get_property("avsync", "?"), mp.get_property_number("demuxer-cache-duration", -1),
        mp.get_property("pause", "?"))
    if #ring > RING then table.remove(ring, 1) end
end)
mp.register_script_message("audio-mark", function()
    log("--- ostatnie " .. #ring .. " s przed znacznikiem:")
    for _, l in ipairs(ring) do log("   " .. l) end
end)

mp.register_event("file-loaded", function()
    log("=== " .. (mp.get_property("media-title") or "?"))
    last_err = nil
end)

-- przycinanie pliku do ~2 MB
local f = io.open(path, "r")
if f then
    local size = f:seek("end")
    f:close()
    if size > 2000000 then os.rename(path, path .. ".old") end
end
