package io.deskhelm.android;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Build;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

/** Public release traffic is independent of every paired operator connection. */
final class ReleaseApk {
    private static final String LATEST = "https://api.github.com/repos/cuihuir/deskhelm/releases/latest";
    private static final String DOWNLOAD = "https://github.com/cuihuir/deskhelm/releases/download/";
    private static final Pattern VERSION = Pattern.compile("[0-9]{1,9}\\.[0-9]{1,9}\\.[0-9]{1,9}");
    static final long MAX_BYTES = 32L * 1024 * 1024;
    final String version;
    final String sha256;
    final long size;
    final File file;

    private ReleaseApk(File file, String version, String sha256, long size) {
        this.file = file;
        this.version = version;
        this.sha256 = sha256;
        this.size = size;
    }

    /** A newer published version. Nothing has been downloaded for it. */
    static final class Offer {
        final String version;
        final ReleaseNotes notes;
        private final String url;
        private final String sha256;
        final long size;

        private Offer(String version, ReleaseNotes notes, String url, String sha256, long size) {
            this.version = version;
            this.notes = notes;
            this.url = url;
            this.sha256 = sha256;
            this.size = size;
        }
    }

    /** The version an app download names, or null for any other file. */
    static String apkVersion(String name) {
        String prefix = "DeskHelm-", suffix = "-android.apk";
        if (!name.startsWith(prefix) || !name.endsWith(suffix) || name.length() <= prefix.length() + suffix.length()) return null;
        String version = name.substring(prefix.length(), name.length() - suffix.length());
        return VERSION.matcher(version).matches() ? version : null;
    }

    /** GitHub's refusal once a network has used its free requests. */
    static final class Limited extends IOException {
        final long until;

        Limited(long until) {
            this.until = until;
        }
    }

    /** When the used-up quota returns, in milliseconds, or 0 for any other answer. */
    static long limitedUntil(int status, String remaining, String reset, long now) {
        if (status != 429 && (status != 403 || !"0".equals(remaining))) return 0;
        long hour = now + 3_600_000;
        if (reset != null && reset.matches("[0-9]{1,12}")) {
            long named = Long.parseLong(reset) * 1000;
            if (named > now && named < hour + 60_000) return named + 60_000;
        }
        return hour + 60_000;
    }

    static boolean newer(String candidate, String installed) {
        if (!VERSION.matcher(candidate).matches() || !VERSION.matcher(installed).matches()) return false;
        String[] a = candidate.split("\\.");
        String[] b = installed.split("\\.");
        for (int i = 0; i < 3; i++) {
            int order = Integer.compare(Integer.parseInt(a[i]), Integer.parseInt(b[i]));
            if (order != 0) return order > 0;
        }
        return false;
    }

    static boolean releaseHost(URL url) {
        return "https".equals(url.getProtocol()) && url.getUserInfo() == null
                && (url.getPort() == -1 || url.getPort() == 443)
                && "release-assets.githubusercontent.com".equals(url.getHost());
    }

    private static HttpURLConnection open(String address, boolean asset) throws IOException {
        URL url = new URL(address);
        for (int redirects = 0; redirects <= 3; redirects++) {
            HttpURLConnection http = (HttpURLConnection) url.openConnection();
            http.setInstanceFollowRedirects(false);
            http.setConnectTimeout(10_000);
            http.setReadTimeout(15_000);
            http.setUseCaches(false);
            http.setRequestProperty("User-Agent", "DeskHelm-Android");
            http.setRequestProperty("Accept", asset ? "application/octet-stream" : "application/vnd.github+json");
            http.setRequestProperty("Accept-Encoding", "identity");
            boolean success = false;
            try {
                int status = http.getResponseCode();
                if (status == 200) {
                    success = true;
                    return http;
                }
                long until = limitedUntil(status, http.getHeaderField("X-RateLimit-Remaining"),
                        http.getHeaderField("X-RateLimit-Reset"), System.currentTimeMillis());
                if (until > 0) throw new Limited(until);
                String location = http.getHeaderField("Location");
                if (!asset || location == null || !(status == 301 || status == 302 || status == 307 || status == 308)) {
                    throw new IOException();
                }
                url = new URL(location);
                if (!releaseHost(url)) throw new IOException();
            } finally {
                if (!success) http.disconnect();
            }
        }
        throw new IOException();
    }

    private static File file(Context app) {
        return new File(app.getCacheDir(), "deskhelm-release.apk");
    }

    /** Asks GitHub for a newer version, or returns null. It never downloads. */
    static Offer latest(Context app) throws Exception {
        HttpURLConnection http = open(LATEST, false);
        JSONObject release;
        try {
            release = OperatorWire.readObject(http.getInputStream(), 512 * 1024);
        } finally {
            http.disconnect();
        }
        String tag = release.getString("tag_name");
        if (release.getBoolean("draft") || release.getBoolean("prerelease") || !tag.startsWith("v")
                || !VERSION.matcher(tag.substring(1)).matches()) throw new IOException();
        String installed = app.getPackageManager().getPackageInfo(app.getPackageName(), 0).versionName;
        if (!newer(tag.substring(1), installed)) {
            file(app).delete();
            return null;
        }
        JSONArray assets = release.getJSONArray("assets");
        for (int i = 0; i < assets.length(); i++) {
            JSONObject asset = assets.getJSONObject(i);
            String name = asset.getString("name");
            String named = apkVersion(name);
            if (named == null) continue;
            // Releases that change only the computer carry the app's earlier version.
            if (!newer(named, installed)) {
                file(app).delete();
                return null;
            }
            String digest = asset.getString("digest");
            long size = asset.getLong("size");
            String url = DOWNLOAD + tag + "/" + name;
            if (!url.equals(asset.getString("browser_download_url")) || !"uploaded".equals(asset.getString("state"))
                    || !digest.matches("sha256:[a-f0-9]{64}") || size <= 0 || size > MAX_BYTES) throw new IOException();
            return new Offer(named, ReleaseNotes.fromRelease(release.optString("body")), url, digest.substring(7), size);
        }
        throw new IOException();
    }

    /** The verified package of an offer, or null when it is no newer than this app. */
    static ReleaseApk download(Context app, Offer offer, java.util.function.LongConsumer progress) throws Exception {
        PackageManager pm = app.getPackageManager();
        PackageInfo installed = pm.getPackageInfo(app.getPackageName(), signatureFlags());
        File file = file(app);
        try {
            download(offer.url, file, offer.size, offer.sha256, progress);
            String version = verify(pm, installed, file, offer.version);
            return version == null ? null : new ReleaseApk(file, version, offer.sha256, offer.size);
        } catch (Exception error) {
            file.delete();
            throw error;
        }
    }

    private static void download(String url, File file, long size, String sha256,
                                 java.util.function.LongConsumer progress) throws Exception {
        HttpURLConnection http = open(url, true);
        try (InputStream in = http.getInputStream(); FileOutputStream out = new FileOutputStream(file)) {
            long length = http.getContentLengthLong();
            if (length >= 0 && length != size) throw new IOException();
            copyVerified(in, out, size, sha256, progress);
        } finally {
            http.disconnect();
        }
    }

    static void copyVerified(InputStream in, java.io.OutputStream out, long expected, String hash) throws Exception {
        copyVerified(in, out, expected, hash, null);
    }

    static void copyVerified(InputStream in, java.io.OutputStream out, long expected, String hash,
                             java.util.function.LongConsumer progress) throws Exception {
        if (expected <= 0 || expected > MAX_BYTES) throw new IOException();
        long lastPercent = 0;
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        long total = 0;
        long deadline = System.nanoTime() + 120_000_000_000L;
        byte[] buffer = new byte[32768];
        int count;
        while ((count = in.read(buffer)) != -1) {
            total += count;
            if (total > expected || System.nanoTime() > deadline || Thread.currentThread().isInterrupted()) {
                throw new IOException();
            }
            digest.update(buffer, 0, count);
            out.write(buffer, 0, count);
            long percent = total * 100 / expected;
            if (progress != null && percent > lastPercent) {
                lastPercent = percent;
                progress.accept(total);
            }
        }
        StringBuilder hex = new StringBuilder();
        for (byte b : digest.digest()) hex.append(Integer.toHexString((b & 255) | 256).substring(1));
        if (total != expected || !hash.contentEquals(hex)) throw new IOException();
    }

    @SuppressWarnings("deprecation")
    private static int signatureFlags() {
        return Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
    }

    @SuppressWarnings("deprecation")
    private static Signature[] signers(PackageInfo info) {
        if (Build.VERSION.SDK_INT < 28) return info.signatures;
        return info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners();
    }

    @SuppressWarnings("deprecation")
    private static long code(PackageInfo info) {
        return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
    }

    private static String verify(PackageManager pm, PackageInfo installed, File file, String version) throws IOException {
        PackageInfo next = pm.getPackageArchiveInfo(file.getAbsolutePath(), signatureFlags());
        if (next == null || !installed.packageName.equals(next.packageName)
                || next.applicationInfo == null || (next.applicationInfo.flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            throw new IOException();
        }
        Signature[] current = signers(installed);
        Signature[] incoming = signers(next);
        if (current == null || incoming == null || current.length != 1 || incoming.length != 1
                || !current[0].equals(incoming[0])) throw new SecurityException();
        // Linux-only releases can carry an unchanged APK from an earlier tag.
        if (code(next) <= code(installed)) {
            file.delete();
            return null;
        }
        if (!newer(next.versionName, installed.versionName) || newer(next.versionName, version)) throw new IOException();
        return next.versionName;
    }
}
