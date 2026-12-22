# Hyzi0 Plex

Nieoficjalny odtwarzacz Plexa na Google TV / Android TV. Nie jest związany z firmą Plex, Inc.

- `wspolne/assets/static/` — interfejs, wspólny dla Androida i Linuksa
- `wspolne/python/rdzen.py` — wspólna obsługa konta i biblioteki; różnice między urządzeniami: `platforma.py` i `platforma.js`
- `surface/` — wersja na Linuksa (odtwarza przez plex-mpv-shim i mpv)
- `app/src/main/python/server.py` — lokalny serwer aplikacji (Chaquopy, Python 3.11, tylko 127.0.0.1)
- `app/src/main/java/` — odtwarzacz Media3 (`PlayerActivity`), muzyka, pobieranie; `Bridge` łączy Pythona z Javą

Logowanie kodem z plex.tv/link. Token zostaje w prywatnych plikach aplikacji na telewizorze.

Budowanie: `gradle assembleRelease` (Gradle 8.14, JDK 17, Android SDK 36). Klucz podpisu: `HYZI_KEYSTORE`, `HYZI_KEYSTORE_PASS`.

APK zawiera `org.jellyfin.media3:media3-ffmpeg-decoder` (GPL-3.0), więc gotowy plik podlega GPL-3.0.
