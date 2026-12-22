-- 4K -> 1080p sprzętowym skalerem VA-API (scale_vaapi), zanim obraz trafi do libplacebo
-- (Surface Go: remux 4K DV 24 -> 51 kl./s). Zastępuje auto-profil [4k-vaapi] z mpv.conf:
-- profil zdejmował filtr przy każdej zmianie pliku i zakładał go z powrotem w trakcie
-- dekodowania, a przebudowa filtra przy 4K -> 4K (np. "Następny odcinek") potrafiła
-- wywalić sterownik iHD (segfault w vaSyncSurface) i zabić mpv shima.
-- Tu filtr jest ustawiany raz, przed startem dekodera (hook on_preloaded),
-- i zmieniany tylko, gdy nowy plik naprawdę go potrzebuje albo nie.
local mp = require "mp"

local LABEL = "@vaapi4k"
local VF = LABEL .. ":lavfi=[scale_vaapi=w=1920:h=1080:force_original_aspect_ratio=decrease:mode=hq:format=p010]"
local HW = {hevc = true, h264 = true, vp9 = true, mpeg2video = true, vc1 = true}
local on = false

mp.add_hook("on_preloaded", 50, function()
    -- na tym etapie ścieżki nie są jeszcze wybrane: bierzemy główną ścieżkę wideo
    -- (pomijamy okładki - cover.png w plikach to też "video")
    local w, codec = 0, ""
    for _, t in ipairs(mp.get_property_native("track-list", {})) do
        if t.type == "video" and not t.image and not t.albumart and (t.selected or (t["demux-w"] or 0) > w) then
            w, codec = t["demux-w"] or 0, t.codec or ""
            if t.selected then break end
        end
    end
    local hw = mp.get_property("hwdec", "no")
    local want = w > 1920 and HW[codec] == true and hw ~= "no" and hw ~= ""
    if want ~= on then
        mp.msg.info((want and "skaler VA-API wł." or "skaler VA-API wył.") .. " (" .. codec .. " " .. w .. ")")
        if want then
            mp.commandv("vf", "add", VF)
        else
            mp.commandv("vf", "remove", LABEL)
        end
        on = want
    end
end)

-- Przed zamknięciem pliku zdejmij obraz z ekranu, póki filtr jeszcze żyje:
-- inaczej VO trzyma klatkę z puli scale_vaapi, której kontekst VPP zaraz zniknie,
-- i przy następnym rysowaniu iHD czyta zwolnioną powierzchnię (crash).
mp.add_hook("on_unload", 50, function()
    if on then
        mp.set_property("file-local-options/vid", "no")
    end
end)
