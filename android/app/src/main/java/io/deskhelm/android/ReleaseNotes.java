package io.deskhelm.android;

import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** What a version changes, from the installed app or the published release, as plain text. */
final class ReleaseNotes {
    static final String ASSET = "update-notes.txt";
    static final String ENGLISH_ASSET = "update-notes.en.txt";
    static final int MAX_LINE = 48;
    // The same change takes more letters in English.
    static final int MAX_ENGLISH_LINE = 100;
    static final ReleaseNotes NONE = new ReleaseNotes(Collections.emptyList(), Collections.emptyList());
    private static final int MAX_BYTES = 2048;
    private static final int MAX_RELEASE_LINES = 12;
    private static final int MAX_RELEASE_LINE = 600;

    interface Assets {
        InputStream open(String name) throws IOException;
    }

    private final List<String> chinese;
    private final List<String> english;

    private ReleaseNotes(List<String> chinese, List<String> english) {
        this.chinese = chinese;
        this.english = english;
    }

    /** Releases before 0.15.0 carry Chinese notes only. */
    List<String> in(String language) {
        return "en".equals(language) && !english.isEmpty() ? english : chinese;
    }

    static ReleaseNotes load(Assets assets, String version) {
        return new ReleaseNotes(read(assets, ASSET, version, MAX_LINE),
                read(assets, ENGLISH_ASSET, version, MAX_ENGLISH_LINE));
    }

    /** The list under each language's heading of a GitHub release. */
    static ReleaseNotes fromRelease(String body) {
        List<String> chinese = new ArrayList<>(), english = new ArrayList<>(), section = null;
        for (String line : body.split("\\r?\\n")) {
            if (line.startsWith("## ")) {
                String heading = line.substring(3).trim();
                section = heading.equals("简体中文") ? chinese : heading.equals("English") ? english : null;
            } else if (section != null && line.startsWith("- ") && section.size() < MAX_RELEASE_LINES) {
                String note = line.substring(2).replaceAll("\\[([^\\]]*)\\]\\([^)]*\\)", "$1").replaceAll("\\*\\*|`", "").trim();
                if (note.length() > MAX_RELEASE_LINE) note = note.substring(0, MAX_RELEASE_LINE) + "…";
                if (!note.isEmpty()) section.add(note);
            }
        }
        return new ReleaseNotes(Collections.unmodifiableList(chinese), Collections.unmodifiableList(english));
    }

    private static List<String> read(Assets assets, String name, String version, int limit) {
        try (InputStream in = assets.open(name)) {
            return read(in, version, limit);
        } catch (IOException ignored) {
            // One language can be missing without hiding the other.
            return Collections.emptyList();
        }
    }

    static List<String> read(InputStream in, String version, int limit) throws IOException {
        byte[] bytes = new byte[MAX_BYTES + 1];
        int size = 0;
        for (int n; (n = in.read(bytes, size, bytes.length - size)) != -1;) {
            size += n;
            if (size > MAX_BYTES) return Collections.emptyList();
        }
        String[] lines = StandardCharsets.UTF_8.newDecoder()
                .decode(ByteBuffer.wrap(bytes, 0, size)).toString().split("\\r?\\n");
        if (lines.length < 2 || !lines[0].equals(version)) return Collections.emptyList();
        List<String> notes = new ArrayList<>();
        for (int i = 1; i < lines.length && notes.size() < 4; i++) {
            String line = lines[i].trim();
            if (!line.isEmpty() && line.length() <= limit && !notes.contains(line)) notes.add(line);
        }
        return Collections.unmodifiableList(notes);
    }
}
