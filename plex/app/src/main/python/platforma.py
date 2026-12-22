"""Ustawienia rdzenia dla Androida (ścieżki podaje PlexApp.java)."""
import os
CONF_DIR = os.environ["PLEXTV_CONF"]
THUMB_DIR = os.environ["PLEXTV_TMP"]
PRODUKT, WERSJA, NAZWA, SYSTEM = "Hyzi0 Plex", "1.3", os.environ.get("PLEXTV_NAME", "Android TV"), "Android"
