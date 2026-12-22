#!/bin/bash
# Buduje hyzi0-tv.apk i hyzi0-tv-instalator.apk bez Gradle (Android SDK build-tools 35 + JDK 17).
#   ANDROID_HOME, JAVA_HOME — ścieżki narzędzi
#   HYZI_KEYSTORE, HYZI_KEYSTORE_PASS — klucz podpisu (nigdy nie wrzucaj go do repo)
#   HYZI_BASE — skąd instalator bierze hyzi0-plex.apk (do testów; domyślnie wydania na GitHubie)
set -e
cd "$(dirname "$0")"
SDK=${ANDROID_HOME:-~/Android/Sdk}; BT=$SDK/build-tools/35.0.1; JAR=$SDK/platforms/android-35/android.jar
export JAVA_HOME=${JAVA_HOME:-$(ls -d ~/Android/jdk/jdk-17* | head -1)}; export PATH=$JAVA_HOME/bin:$PATH
KS=${HYZI_KEYSTORE:-~/.config/hyzi0-tv/podpis.keystore}
BASE=${HYZI_BASE:-https://github.com/Hyzi0/Hyzi0-TV-Launcher/releases/latest/download/}
rm -rf build; mkdir -p build/gen build/classes build/res
echo "package pl.hyzi.launcher; class Zrodlo { static final String BASE = \"$BASE\"; }" > build/gen/Zrodlo.java
$BT/aapt2 compile --dir res -o build/res/res.zip
mkdir -p build/m
for w in hyzi0-tv:AndroidManifest.xml:pl.hyzi.launcher hyzi0-tv-instalator:InstalatorManifest.xml:pl.hyzi.instalator; do
  IFS=: read -r N M PKG <<< "$w"
  cp $M build/m/$N.xml
  [[ $BASE == http://* ]] && sed -i 's/<application /<application android:usesCleartextTraffic="true" /' build/m/$N.xml
  $BT/aapt2 link -I $JAR --manifest build/m/$N.xml --rename-manifest-package $PKG -A assets -o build/$N-base.apk build/res/res.zip --java build/gen
done
javac -source 11 -target 11 -encoding UTF-8 -Xlint:-options -nowarn -cp $JAR -d build/classes $(find src build/gen -name '*.java')
$BT/d8 --min-api 28 --lib $JAR --output build $(find build/classes -name '*.class')
for N in hyzi0-tv hyzi0-tv-instalator; do
  (cd build && zip -q $N-base.apk classes.dex)
  $BT/zipalign -f 4 build/$N-base.apk build/$N-aligned.apk
  $BT/apksigner sign --ks "$KS" --ks-pass "pass:${HYZI_KEYSTORE_PASS:-android}" --out build/$N.apk build/$N-aligned.apk
  echo "OK: $(pwd)/build/$N.apk"
done
