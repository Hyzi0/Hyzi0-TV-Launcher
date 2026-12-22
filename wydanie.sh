#!/bin/bash
# Buduje wszystko i składa pliki wydania w dist/. Nic nie wysyła.
# Przed nowym wydaniem podnieś versionCode w obu manifestach launcher/ i w plex/app/build.gradle.
set -e
cd "$(dirname "$0")"
export ANDROID_HOME=${ANDROID_HOME:-~/Android/Sdk} JAVA_HOME=${JAVA_HOME:-$(ls -d ~/Android/jdk/jdk-17* | head -1)}
GRADLE=${GRADLE:-$(command -v gradle || ls -d ~/Android/gradle-*/bin/gradle | tail -1)}
unset HYZI_BASE
launcher/build.sh
(cd plex && "$GRADLE" --no-daemon -q assembleRelease)
rm -rf dist; mkdir dist
cp launcher/build/hyzi0-tv.apk launcher/build/hyzi0-tv-instalator.apk dist/
cp plex/app/build/outputs/apk/release/app-release.apk dist/hyzi0-plex.apk
L=$(grep -oP 'versionCode="\K\d+' launcher/AndroidManifest.xml); P=$(grep -oP 'versionCode \K\d+' plex/app/build.gradle)
echo "{\"pl.hyzi.launcher\": $L, \"pl.hyzi.plextv\": $P}" > dist/wersje.json
ls -la dist
