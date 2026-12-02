# DeskHelm for Android

The native DeskHelm operator app pairs with the Linux host over local Wi-Fi. It supports Android 8.0 (API 26) and later.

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

## Pair over Wi-Fi

1. Connect the phone and computer to the same reachable LAN. On the computer
   start your agent as usual, for example with `deskhelm codex`. For an
   isolated demo use `deskhelm simulate`.
2. Open a second terminal and run `deskhelm pair`. The host uses OpenSSL and
   the libqrencode shared library. If it cannot select a LAN address, pass
   `--host <computer-LAN-IPv4>`. The default TCP port is 8767. The phone
   must be able to reach it through your local network and firewall.
3. In the Android app, tap **扫描配对二维码**, allow camera access and scan the
   terminal. The QR grants operator access to the selected Bridge for the
   device that redeems it first. Press Enter in the terminal to replace an
   expired code. For manual entry, type `link` in the pairing terminal and
   use **粘贴配对码** in the app.
4. Keep the agent and pairing terminal running while using the app. The app
   stores one paired host using Android Keystore. It can reconnect after a
   restart at the same address and port. Use `list` in the pairing terminal
   to see device IDs and `revoke <id>` to disconnect a device and invalidate
   its credential. Forgetting the host on the phone deletes its local copy.
   Type `q` to close the listener.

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
The app resynchronizes when it returns to the foreground. It holds manually entered Web tokens and drafts in memory. Each event and
the retained session view have a 16 MiB mobile limit. Tailscale handoff
and public relay access are deferred.
