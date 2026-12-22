-- muzyka-stop.lua: startuje film (Plex shim / pobrane offline) -> zatrzymaj muzykę z Plex TV
-- (osobny mpv na profilu stereo), zanim ten mpv otworzy dźwięk. Serwer Plex TV przywraca wtedy profil 7.1,
-- więc TrueHD/AC-3 idą normalnie. Mpv muzyki startuje z --no-config, więc tego skryptu nie ładuje.
local mp = require "mp"
local utils = require "mp.utils"
mp.add_hook("on_load", 10, function()
    if not utils.file_info("/tmp/mpv-muzyka") then return end
    mp.msg.info("zatrzymuję muzykę Plex TV")
    mp.command_native({name = "subprocess", playback_only = false, capture_stdout = true, capture_stderr = true,
        args = {"curl", "-s", "-m", "6", "-X", "POST", "-H", "Content-Type: application/json",
                "-d", '{"cmd":"stop"}', "http://127.0.0.1:8765/api/music/ctl"}})
end)
