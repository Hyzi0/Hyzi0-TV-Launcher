# Hyzi0 TV

Ekran główny dla Google TV / Android TV bez reklam: animowane tapety, duże kafle, wejścia HDMI i własne funkcje przycisków pilota. Instalator dodaje od razu Plexa, SmartTube i Immicha.

![Ekran główny Hyzi0 TV](zrzuty/ekran-glowny.jpg)

| Wejścia telewizora w 3. rzędzie | Własne funkcje przycisków pilota |
|---|---|
| ![Wejścia HDMI](zrzuty/wejscia.jpg) | ![Przyciski pilota](zrzuty/przyciski.jpg) |

<sub>Zrzuty z emulatora Google TV. Wejścia HDMI są na nich przykładowe, u Ciebie pojawią się wejścia Twojego telewizora.</sub>

## Instalacja (ok. 10 minut)

1. Na telewizorze zainstaluj ze Sklepu Play aplikację **Downloader** (AFTVnews).
2. Zezwól jej na instalowanie: *Ustawienia → Aplikacje → Zabezpieczenia i ograniczenia → Nieznane źródła*. Nazwy mogą się trochę różnić.
3. W Downloaderze wpisz kod **`8445223`** i pobierz instalator.

   <sub>Gdyby kod nie działał, wpisz pełny adres: `github.com/Hyzi0/Hyzi0-TV-Launcher/releases/latest/download/hyzi0-tv-instalator.apk`. Możesz też przenieść ten plik na telewizor pendrive'em i otworzyć go w menedżerze plików.</sub>
4. Otwórz **Instalator Hyzi0 TV** i rób to, co na ekranie. Kreator zainstaluje aplikacje, pobierze tapety, włączy przycisk HOME i poprowadzi przez logowanie.

> Pobieraj **instalator**, a nie `hyzi0-tv.apk`. Od Androida 13 system po cichu blokuje usługę przycisku HOME w aplikacjach zainstalowanych wprost z pliku.

| 1. Start | 2. Wybór aplikacji |
|---|---|
| ![Start kreatora](zrzuty/kreator-start.jpg) | ![Wybór aplikacji](zrzuty/kreator-aplikacje.jpg) |
| **3. Animowane tapety** | **4. Logowanie na własne konta** |
| ![Tapety](zrzuty/kreator-tapety.jpg) | ![Logowanie](zrzuty/kreator-logowanie.jpg) |

Każdy loguje się na własne konta. W repozytorium i w aplikacjach nie ma żadnych kont, adresów serwerów ani haseł.

| Aplikacja | Skąd | Logowanie |
|---|---|---|
| Hyzi0 Plex | to repozytorium (`plex/`) | kod na plex.tv/link |
| SmartTube | [yuliskov/SmartTube](https://github.com/yuliskov/SmartTube) | Ustawienia → Konta, kod na yt.be/activate |
| Immich | [giejay/Immich-Android-TV](https://github.com/giejay/Immich-Android-TV) | adres Twojego serwera i konto |

## Obsługa

- **Kafle:** przytrzymaj OK, żeby dodać do ulubionych, przesunąć albo zmienić tapetę.
- **Wejścia (3. rząd):** HDMI, AV i antena. Jasne = coś podłączone. Przytrzymaj OK, żeby zmienić nazwę albo ukryć. Przystawki bez wejść HDMI nie mają tego rzędu.
- **Przyciski pilota:** *Ustawienia → Przyciski pilota → Dodaj przycisk*, naciśnij przycisk i wybierz, co ma robić. Jeśli telewizor sam obsługuje przycisk (często Netflix i YouTube), użyj *Podmień aplikację otwieraną przez pilota*.
- **Ustawienia:** kafel na końcu 2. rzędu ([zrzut](zrzuty/ustawienia.jpg)).
- **Własne tapety:** pliki `.mp4` w folderze `Movies/Tapety`.
- **Powrót do Google TV:** *Ustawienia → Otwórz zwykły Google TV*. Na stałe: wyłącz usługę w ułatwieniach dostępu albo odinstaluj Hyzi0 TV.

## Prywatność

Usługa ułatwień dostępu jest potrzebna, bo Google TV nie pozwala zmienić ekranu głównego. Sprawdza tylko, która aplikacja się otworzyła i jaki przycisk wciśnięto. Nie czyta ekranu ([kod](launcher/src/pl/hyzi/launcher/HomeWatcher.java)). Hyzi0 TV łączy się tylko z GitHubem (aplikacje, aktualizacje) i Mixkitem (tapety).

## Gdy coś nie działa

Wersja 1.1 była sprawdzana na Google TV 14. Wymaga Androida 9 lub nowszego. Problemy zgłaszaj w [Issues](https://github.com/Hyzi0/Hyzi0-TV-Launcher/issues), podając model telewizora.

- **Usługa HOME sama się wyłącza:** odinstaluj Hyzi0 TV i zainstaluj je ponownie przez instalator. Z komputera: `adb shell appops set pl.hyzi.launcher ACCESS_RESTRICTED_SETTINGS allow`.
- **Wygaszacz z tapetami:** Google TV nie ma go w menu. Po `adb shell pm grant pl.hyzi.launcher android.permission.WRITE_SECURE_SETTINGS` pojawi się w Ustawieniach Hyzi0 TV.

## Wersja na komputer z Linuksem

Ten sam interfejs Plexa i ten sam wygaszacz działają też na małym PC pod telewizorem (Fedora, Plasma Bigscreen): `surface/wdroz.sh użytkownik@adres`.

| Katalog | Co zawiera |
|---|---|
| `plex/wspolne/` | interfejs i rdzeń wspólne dla obu urządzeń |
| `plex/app/` | Android: odtwarzacz, muzyka, pobieranie |
| `plex/surface/` | Linux: odtwarzanie przez mpv |
| `launcher/` | ekran główny i wygaszacz na Androida |
| `surface/` | wygaszacz na Linuksa i skrypt wdrożenia |

## Budowanie

`./wydanie.sh` składa pliki wydania w `dist/` (Android SDK 35 i 36, JDK 17, Gradle 8.14).

Kod: CC0. Czcionka Open Sans ma własną licencję, a gotowy APK Hyzi0 Plex zawiera dekoder na GPL-3.0. Projekt nie jest związany z Plex, Google, SmartTube, Immich ani Mixkit.
