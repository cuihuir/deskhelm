#!/bin/sh
set -eu

android_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
sdk_jar="${ANDROID_HOME:?Set ANDROID_HOME to the Android SDK directory}/platforms/android-35/android.jar"
classes=$(mktemp -d)
trap 'rm -rf -- "$classes"' EXIT
src="$android_dir/app/src/main/java/io/deskhelm/android"

"${JAVA_HOME:+$JAVA_HOME/bin/}javac" --release 17 -classpath "$sdk_jar" -d "$classes" \
    "$src/PairingEndpoint.java" "$src/PairingInvitation.java" "$src/PairedHost.java" \
    "$src/HostProfiles.java" "$src/OperatorWire.java" "$src/ReleaseApk.java" "$src/ReleaseNotes.java" \
    "$android_dir/tests/PairingChecks.java" "$android_dir/tests/ReleaseChecks.java" \
    "$android_dir/tests/LanguageChecks.java"
"${JAVA_HOME:+$JAVA_HOME/bin/}java" -classpath "$classes:$sdk_jar" io.deskhelm.android.PairingChecks
"${JAVA_HOME:+$JAVA_HOME/bin/}java" -classpath "$classes:$sdk_jar" io.deskhelm.android.ReleaseChecks \
    "$android_dir/app/src/main/assets/update-notes.txt" "$android_dir/app/src/main/assets/update-notes.en.txt" \
    "$android_dir/app/build.gradle"
"${JAVA_HOME:+$JAVA_HOME/bin/}java" -classpath "$classes" io.deskhelm.android.LanguageChecks "$android_dir/app/src/main"
