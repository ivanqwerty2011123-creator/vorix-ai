#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
test -n "$sdk"
bt="$sdk/build-tools/35.0.0"
jar="$sdk/platforms/android-35/android.jar"
test -f "$jar"
out="$PWD/build"
mkdir -p "$out/res/drawable-xxhdpi" "$out/gen" "$out/classes" "$out/dex"
base64 -d icon.png.base64 > "$out/res/drawable-xxhdpi/veltrix_icon.png"
"$bt/aapt2" compile --dir "$out/res" -o "$out/resources.zip"
"$bt/aapt2" link -I "$jar" --manifest AndroidManifest.xml --java "$out/gen" -o "$out/unsigned.apk" "$out/resources.zip"
javac --release 8 -cp "$jar" -d "$out/classes" $(find src "$out/gen" -name '*.java')
"$bt/d8" --min-api 23 --lib "$jar" --output "$out/dex" $(find "$out/classes" -name '*.class')
(cd "$out/dex" && zip -q -j "$out/unsigned.apk" classes.dex)
"$bt/zipalign" -f 4 "$out/unsigned.apk" "$out/aligned.apk"
# Ephemeral debug signing key, never a production signing key.
keytool -genkeypair -keystore "$out/test.keystore" -storepass android -keypass android -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 365 -dname "CN=VELTRIX Test Build" -noprompt
"$bt/apksigner" sign --ks "$out/test.keystore" --ks-key-alias androiddebugkey --ks-pass pass:android --key-pass pass:android --out "$out/VELTRIX-1.0-beta-test.apk" "$out/aligned.apk"
"$bt/apksigner" verify --verbose --print-certs "$out/VELTRIX-1.0-beta-test.apk"
"$bt/aapt" dump badging "$out/VELTRIX-1.0-beta-test.apk"
"$bt/zipalign" -c 4 "$out/VELTRIX-1.0-beta-test.apk"
(cd "$out" && sha256sum VELTRIX-1.0-beta-test.apk > SHA256SUMS.txt)
