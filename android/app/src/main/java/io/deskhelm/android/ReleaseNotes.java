package io.deskhelm.android;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/** Plain text from the installed app or a verified update, never a separate network request. */
final class ReleaseNotes {
    static final String ASSET = "update-notes.txt";
    static final String ENGLISH_ASSET = "update-notes.en.txt";
    static final int MAX_LINE = 48;
    // The same change takes more letters in English.
    static final int MAX_ENGLISH_LINE = 100;
    static final ReleaseNotes NONE = new ReleaseNotes(Collections.emptyList(), Collections.emptyList());
    private static final int MAX_BYTES = 2048;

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

    static ReleaseNotes fromApk(File file, String version) {
        try (ZipFile zip = new ZipFile(file)) {
            return load(name -> {
                ZipEntry entry = zip.getEntry("assets/" + name);
                if (entry == null || entry.getSize() > MAX_BYTES) throw new FileNotFoundException();
                return zip.getInputStream(entry);
            }, version);
        } catch (IOException ignored) {
            // Optional release copy must never prevent an otherwise valid update.
            return NONE;
        }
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
