# DeskHelm for Android

The native DeskHelm operator app connects to a running `deskhelm web`
instance. It supports Android 8.0 (API 26) and later.

## Build and install

Use JDK 17 or 21 and install Android SDK Platform 35, Build Tools 35.0.0,
and Platform Tools. Open `android/` in Android Studio, or set `JAVA_HOME`
and `ANDROID_HOME` for the command line. From the repository root run

```sh
android/gradlew -p android :app:assembleDebug
adb -d install -r android/app/build/outputs/apk/debug/app-debug.apk
```

The wrapper pins Gradle 8.11.1 and the app uses Android Gradle Plugin 8.10.1.
On Windows invoke `android\gradlew.bat` for the Gradle command.

## Connect over ADB

With a USB-connected Android device, leave `deskhelm web --port 8766` running on
the host. In a second terminal run

```sh
adb -d reverse tcp:8766 tcp:8766
```

Open DeskHelm on the phone and paste the connection URL printed by `deskhelm
web`, in the form `http://127.0.0.1:8766/?token=…`. The app permits HTTP only
for `127.0.0.1` and `localhost`. For other hosts, use the equivalent HTTPS
URL with a certificate trusted by Android's system trust store. The app keeps
the token in memory until you disconnect or the app process exits.

The host must keep the session and Web endpoint running. Select a session
in the app to send a prompt, interrupt, or respond to a live request.
The app resynchronizes when it returns to the foreground. It holds the
token and drafts in memory. Each event and the retained session view have
a 16 MiB mobile limit. The current APK uses direct connections. Device
pairing and public relay access are future milestones.
