package io.deskhelm.android;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

public final class ReleaseChecks {
    private static final String ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";

    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Unexpected release policy result");
    }

    private static void rejected(String bytes, long length, String digest) throws Exception {
        try {
            copy(bytes, length, digest);
        } catch (IOException expected) {
            return;
        }
        throw new AssertionError("Invalid update accepted");
    }

    private static byte[] copy(String value, long length, String digest) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ReleaseApk.copyVerified(new ByteArrayInputStream(value.getBytes(StandardCharsets.UTF_8)), out, length, digest);
        return out.toByteArray();
    }

    private static List<String> notes(String content) throws IOException {
        return ReleaseNotes.read(new ByteArrayInputStream(content.getBytes(StandardCharsets.UTF_8)), "1.2.3", ReleaseNotes.MAX_LINE);
    }

    private static void checkNotes(Path asset, Path english, Path build) throws IOException {
        check(notes("1.2.2\n旧版说明").isEmpty());
        check(notes("1.2.3\n\n").isEmpty());
        check(notes("1.2.3\n" + "a".repeat(2048)).isEmpty());
        check(notes("1.2.3\r\n甲\r\n甲\r\n 乙 \n丙\n丁\n戊").equals(List.of("甲", "乙", "丙", "丁")));
        check(notes("1.2.3\n" + "字".repeat(49) + "\n简短说明").equals(List.of("简短说明")));
        var version = Pattern.compile("versionName = '([^']+)'").matcher(Files.readString(build));
        check(version.find());
        String installed = version.group(1);
        List<String> lines = Files.readAllLines(asset);
        List<String> translated = Files.readAllLines(english);
        check(lines.size() >= 3 && lines.size() <= 5 && lines.get(0).equals(installed));
        check(translated.size() == lines.size() && translated.get(0).equals(installed));
        for (String line : lines) check(line.length() <= ReleaseNotes.MAX_LINE);
        for (String line : translated) check(line.length() <= ReleaseNotes.MAX_ENGLISH_LINE);
        ReleaseNotes bundled = ReleaseNotes.load(name -> Files.newInputStream(asset.resolveSibling(name)), installed);
        check(bundled.in("zh").equals(lines.subList(1, lines.size())));
        check(bundled.in("en").equals(translated.subList(1, translated.size())));
        // Releases before 0.15.0 carry Chinese notes only.
        check(ReleaseNotes.load(name -> {
            if (name.equals(ReleaseNotes.ENGLISH_ASSET)) throw new IOException();
            return Files.newInputStream(asset);
        }, installed).in("en").equals(bundled.in("zh")));
    }

    private static void checkPublishedNotes() {
        ReleaseNotes notes = ReleaseNotes.fromRelease("# DeskHelm 1.2.3\r\n\r\n- Outside\r\n## English\r\n\r\n"
                + "- **Faster.** See [the guide](https://example.org/a) and `deskhelm`.\r\nParagraph\r\n  - Nested\r\n- \r\n"
                + "## 简体中文\r\n\r\n- **更快**：见[指南](https://example.org/b)。\r\n- 第二项\r\n"
                + "## Downloads / 下载\r\n\r\n- Android: `DeskHelm.apk`\r\n");
        check(notes.in("en").equals(List.of("Faster. See the guide and deskhelm.")));
        check(notes.in("zh").equals(List.of("更快：见指南。", "第二项")));
        check(ReleaseNotes.fromRelease("").in("zh").isEmpty() && ReleaseNotes.fromRelease("- 无标题").in("en").isEmpty());
        ReleaseNotes many = ReleaseNotes.fromRelease("## 简体中文\n" + ("- " + "字".repeat(700) + "\n").repeat(20));
        check(many.in("zh").size() == 12 && many.in("zh").get(0).length() == 601);
    }

    private static void checkProgress() throws Exception {
        List<Long> received = new ArrayList<>();
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ByteArrayInputStream in = new ByteArrayInputStream("abc".getBytes(StandardCharsets.UTF_8)) {
            @Override public int read(byte[] bytes, int start, int length) {
                return super.read(bytes, start, 1);
            }
        };
        ReleaseApk.copyVerified(in, out, 3, ABC_SHA256, bytes -> {
            check(out.size() == bytes);
            received.add(bytes);
        });
        check(received.equals(List.of(1L, 2L, 3L)));
        received.clear();
        try {
            ReleaseApk.copyVerified(new ByteArrayInputStream(new byte[4]), out, 3, ABC_SHA256, received::add);
            throw new AssertionError("超限下载未被拒绝");
        } catch (IOException expected) {
            check(received.isEmpty());
        }
    }

    public static void main(String[] args) throws Exception {
        checkProgress();
        checkPublishedNotes();
        checkNotes(Path.of(args[0]), Path.of(args[1]), Path.of(args[2]));
        check(ReleaseApk.newer("0.10.0", "0.9.9"));
        check(ReleaseApk.newer("1.0.0", "0.99.9"));
        check(ReleaseApk.newer("0.8.1", "0.8.0"));
        for (String name : new String[]{"0.8.0", "0.7.99", "0.9.0-rc.1", "1", "2.0.1/other", "9999999999.0.0"}) {
            check(!ReleaseApk.newer(name, "0.8.0"));
        }
        check(ReleaseApk.limitedUntil(403, "0", "1600", 1_000_000) == 1_660_000);
        check(ReleaseApk.limitedUntil(429, null, "soon", 1_000_000) == 4_660_000);
        check(ReleaseApk.limitedUntil(403, "12", "1600", 1_000_000) == 0);
        check(ReleaseApk.limitedUntil(404, "0", "1600", 1_000_000) == 0);
        check("0.15.3".equals(ReleaseApk.apkVersion("DeskHelm-0.15.3-android.apk")));
        for (String name : new String[]{"DeskHelm.apk", "DeskHelm-android.apk", "DeskHelm-1.0-android.apk", "DeskHelm--android.apk",
                "DeskHelm-0.15.3-linux-x86_64.AppImage", "DeskHelm-0.15.3/../x-android.apk"}) {
            check(ReleaseApk.apkVersion(name) == null);
        }
        check(ReleaseApk.releaseHost(new URL("https://release-assets.githubusercontent.com/file")));
        for (String url : new String[]{"http://release-assets.githubusercontent.com/file",
                "https://release-assets.githubusercontent.com.invalid/file", "https://example.org/file",
                "https://someone@release-assets.githubusercontent.com/file", "https://release-assets.githubusercontent.com:8000/"}) {
            check(!ReleaseApk.releaseHost(new URL(url)));
        }
        check("abc".equals(new String(copy("abc", 3, ABC_SHA256), StandardCharsets.UTF_8)));
        rejected("abc", 4, ABC_SHA256);
        rejected("abc", 2, ABC_SHA256);
        rejected("abc", ReleaseApk.MAX_BYTES + 1, ABC_SHA256);
        rejected("abd", 3, ABC_SHA256);
        rejected("abc", 3, "0".repeat(64));
        System.out.println("Android release update checks passed");
    }
}
