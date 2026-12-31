# Publishing the Linux installer and Android app

Use a tagged commit with the release version in `pyproject.toml` and the
corresponding uv locks. Include `install.sh`, the launcher's executable
bit, and the Python sources in that commit. For Android, increment the
integer `versionCode` and set the user-facing `versionName` in
`android/app/build.gradle`. Keep the same Android signing identity across
public releases so that users can upgrade in place.

Update `android/app/src/main/assets/update-notes.txt` and `update-notes.en.txt` with each Android build
that changes the version. Put the exact `versionName` on line one, without
the `v`, then 2–4 distinct Chinese sentences describing user-visible changes.
Use plain UTF-8, one item per line, at most 48 UTF-16 units per item, without
bullet prefixes. Check the asset with `sh android/tests/check-pairing.sh`.
The app shows this list after an upgrade and in its settings.

The Android app and the desktop manager offer a new version with the changes
from its GitHub release, before anything is downloaded. Write them as `- `
items, one line each, under the headings `## English` and `## 简体中文`.
Other text in the release is not shown there.

Since 0.8.0 the Android updater reads the latest stable GitHub release.
Keep the tag in `vX.Y.Z` form and check that the API returns the completed
`DeskHelm-<app version>-android.apk` asset with a `sha256:` digest matching the staged APK.
Test upgrades using the previous public APK on a disposable emulator.
After the upgrade checks, run the installed UI checks on an isolated AVD
(`-gpu host` on Linux if software rendering crashes). This command **clears
DeskHelm app data on that emulator**. Never use a personal profile:

```sh
uv run --locked --extra images --with playwright python tools/check-android-app.py --emulator emulator-5554 --reset-app
```

Use a separate same-signer fixture pair to test the updater itself, including
the unknown-source permission step. Keep test feeds out of release builds.

v0.4.0 establishes the first public Android signing identity. Its keystore
stays outside the checkout. The maintainer's `project-secrets` release profile
supplies `ANDROID_KEYSTORE_PATH`, `ANDROID_KEY_ALIAS`,
`ANDROID_KEYSTORE_PASSWORD` and `ANDROID_KEY_PASSWORD`. Keep an offline backup
of the keystore and its passwords for future upgrades. The release notes
provide the public signer certificate SHA-256 for verification.

1. Run the tests for the tagged sources. From the repository root, render
   the Linux asset into an empty staging directory. For example, with
   `tag=v1.2.3` set to the actual tag:

   ```sh
   stage=$(mktemp -d)
   uv run --no-project python tools/release-installer.py "$tag" > "$stage/install.sh"
   bash -n "$stage/install.sh"
   ```

   The renderer loads the template from the tag and pins the full commit
   SHA. The installer downloads that commit's source archive and resolves
   the environment from its lockfile. Run the staged installer in a clean
   user account after the tag is publicly accessible.

2. From the **same tagged sources**, build a signed release APK using
   Android Studio's **Generate Signed Bundle / APK**. Use the project release
   keystore, kept outside Git. Copy the result to `$stage/DeskHelm.apk` and
   verify it against the expected release signer:

   ```sh
   "$ANDROID_HOME/build-tools/35.0.0/apksigner" verify --verbose --print-certs "$stage/DeskHelm.apk"
   "$ANDROID_HOME/cmdline-tools/latest/bin/apkanalyzer" manifest application-id "$stage/DeskHelm.apk"
   "$ANDROID_HOME/cmdline-tools/latest/bin/apkanalyzer" manifest debuggable "$stage/DeskHelm.apk"
   ```

   The application ID must be `io.deskhelm.android` and debuggable must
   be `false`. When a previous public APK exists, check an in-place upgrade.

3. Compute `sha256sum install.sh DeskHelm.apk` in the staging directory and
   upload the resulting `SHA256SUMS` with **install.sh** and **DeskHelm.apk** to the GitHub Release for the
   tag before publishing. Linux users use the one-line command in the
   [quick start](../../README.md#install-on-linux). Android users download
   the signed APK from the same release. Mark a stable release as latest
   when it should serve the default installer URL. Download the published
   assets, check their hashes and run the public installer in a clean account.

For Windows, build the per-user installer from the same tag on Linux. It needs
Go, MinGW (`mingw64-gcc`), NSIS (`mingw32-nsis`), ImageMagick and the official
[embeddable Python](https://www.python.org/downloads/windows/) whose name and
SHA-256 the script pins:

```sh
uv run --no-project python tools/build-windows-installer.py "$stage/DeskHelm-Setup.exe" \
  --revision "$tag" --python python-3.13.15-embed-amd64.zip
```

Build the same manager for Linux with `tools/build-linux-desktop.sh "$tag"
"$stage/DeskHelm-linux-x86_64.tar.gz"`. It compiles in a Debian 12 container
so that older distributions can run it.

Then build the AppImage, which carries the release, Python and that manager (ADR 0084):
`tools/build-appimage.sh "$tag" path/to/deskhelm-desktop "$stage/DeskHelm-x86_64.AppImage"`. Check it on clean
Debian, Ubuntu and Fedora systems, including an upgrade from the previous release.

Before tagging, run `python tools/name-release-files.py --links` so the
documentation links to this version's files. Once the stage holds every package, run
`python tools/name-release-files.py "$stage"`. It renames each package to carry its
version and writes `SHA256SUMS`. Upload everything in the stage. Only `install.sh` keeps a fixed name, because
the install command always fetches the latest one. Managers up to 0.15.2 and apps up to 0.15.0 update only from
`DeskHelm-Setup.exe` and `DeskHelm.apk`; `--for-old-updaters` keeps those two for a release that must reach them.

The installer is not code signed, so the release notes must say
that Windows can warn about an unknown publisher. On a Windows machine check
installation, an upgrade while the Codex app is open, and removal.

A release that changes nothing under `android/` keeps `versionCode` and
`versionName` and skips step 2. Take the previous release's
app, check it against that release's `SHA256SUMS` and signer, and
attach it unchanged under its own version. The release notes say that the app is unchanged and link to the
release that built it.
