package io.deskhelm.android;

import java.io.File;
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
    private static final int MAX_BYTES = 2048;

    static List<String> fromApk(File file, String version) {
        try (ZipFile zip = new ZipFile(file)) {
            ZipEntry entry = zip.getEntry("assets/" + ASSET);
            if (entry != null && entry.getSize() <= MAX_BYTES) {
                try (InputStream in = zip.getInputStream(entry)) {
                    return read(in, version);
                }
            }
        } catch (IOException ignored) {
            // Optional release copy must never prevent an otherwise valid update.
        }
        return Collections.emptyList();
    }

    static List<String> read(InputStream in, String version) throws IOException {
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
            if (!line.isEmpty() && line.length() <= 48 && !notes.contains(line)) notes.add(line);
        }
        return Collections.unmodifiableList(notes);
    }
}
