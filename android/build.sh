#!/bin/bash
# Builds MyVideos.apk. Needs a JDK (17 or newer) and the Android SDK with platform 34 and build-tools, as Android Studio installs them.
# Elsewhere than ~/Android/Sdk or without javac on the PATH: ANDROID_HOME=... JAVA_HOME=... ./build.sh
set -euo pipefail
cd "$(dirname "$0")"
SDK=${ANDROID_HOME:-$HOME/Android/Sdk}
JAR=$SDK/platforms/android-34/android.jar
TOOLS=$(ls -d "$SDK"/build-tools/*/ | sort -V | tail -1)
PATH=${JAVA_HOME:+$JAVA_HOME/bin:}$TOOLS:$PATH
[ -f "$JAR" ] || { echo "Missing: $JAR" >&2; exit 1; }
command -v javac >/dev/null || { echo "No javac. Set JAVA_HOME to a JDK." >&2; exit 1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir "$T/classes" "$T/gen"
aapt2 compile --dir res -o "$T/res.zip"
aapt2 link -I "$JAR" --manifest AndroidManifest.xml --java "$T/gen" -o "$T/app.apk" "$T/res.zip"
javac -nowarn --release 8 -Xlint:-options -cp "$JAR" -d "$T/classes" src/com/family/myvideos/*.java "$T"/gen/com/family/myvideos/R.java
d8 --release --min-api 26 --lib "$JAR" --output "$T" "$T"/classes/com/family/myvideos/*.class
(cd "$T" && python3 -c 'import zipfile; zipfile.ZipFile("app.apk", "a", zipfile.ZIP_DEFLATED).write("classes.dex")')
zipalign -f 4 "$T/app.apk" "$T/aligned.apk"
# Keep signing.jks: updates install over the old app only when signed with the same key
[ -f signing.jks ] || keytool -genkeypair -keystore signing.jks -storepass myvideos -alias app \
    -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=My Videos"
apksigner sign --ks signing.jks --ks-pass pass:myvideos --out MyVideos.apk "$T/aligned.apk"
rm -f MyVideos.apk.idsig
echo "Built $(pwd)/MyVideos.apk"
