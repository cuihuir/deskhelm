package io.deskhelm.android;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;

/** A document picked for one conversation. The URI's temporary read grant stays on this device. */
final class PromptAttachment {
    static final int MAX_BYTES = 8 * 1024 * 1024;
    static final int MAX_DRAFTS = 4;
    static final int TOO_LARGE = R.string.attachment_too_large;
    static final int READ_FAILED = R.string.attachment_read_failed;

    final Uri uri;
    final String name;

    private PromptAttachment(Uri uri, String name) {
        this.uri = uri;
        this.name = name;
    }

    static PromptAttachment inspect(ContentResolver resolver, Uri uri) throws IOException {
        if (!ContentResolver.SCHEME_CONTENT.equals(uri.getScheme())) throw new IOException();
        try (Cursor result = resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE},
                null, null, null)) {
            if (result == null || !result.moveToFirst()) throw new IOException();
            int nameColumn = result.getColumnIndex(OpenableColumns.DISPLAY_NAME);
            int sizeColumn = result.getColumnIndex(OpenableColumns.SIZE);
            if (sizeColumn >= 0 && !result.isNull(sizeColumn) && result.getLong(sizeColumn) > MAX_BYTES) {
                throw new TooLarge();
            }
            String name = nameColumn < 0 ? null : result.getString(nameColumn);
            if (name == null || name.isEmpty()) throw new IOException();
            return new PromptAttachment(uri, name);
        }
    }

    Encoded read(ContentResolver resolver) throws IOException {
        try (InputStream input = resolver.openInputStream(uri)) {
            if (input == null) throw new IOException();
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buffer = new byte[64 * 1024];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (Thread.currentThread().isInterrupted()) throw new IOException();
                if (count > MAX_BYTES - bytes.size()) throw new TooLarge();
                bytes.write(buffer, 0, count);
            }
            return new Encoded(name, Base64.encode(bytes.toByteArray(), Base64.NO_WRAP));
        }
    }

    static final class Encoded {
        final String name;
        final byte[] data;

        private Encoded(String name, byte[] data) {
            this.name = name;
            this.data = data;
        }
    }

    static final class TooLarge extends IOException {}
}
