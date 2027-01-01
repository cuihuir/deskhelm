package io.deskhelm.android;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import java.io.IOException;
import java.io.OutputStream;

/** Adds one downloaded original to the system gallery, byte for byte. */
final class ImageSaver {
    static final String FOLDER = Environment.DIRECTORY_PICTURES + "/DeskHelm";

    /** Android 10 and newer let an app add its own pictures without a storage permission. */
    static boolean supported() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q;
    }

    static boolean save(Context context, byte[] bytes, String type, String name) {
        if (!supported()) return false;
        ContentResolver resolver = context.getContentResolver();
        ContentValues values = new ContentValues();
        values.put(MediaStore.Images.Media.DISPLAY_NAME, fileName(name, type));
        values.put(MediaStore.Images.Media.MIME_TYPE, type);
        values.put(MediaStore.Images.Media.RELATIVE_PATH, FOLDER);
        values.put(MediaStore.Images.Media.IS_PENDING, 1);
        Uri added = null;
        try {
            added = resolver.insert(MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), values);
            if (added == null) return false;
            try (OutputStream output = resolver.openOutputStream(added)) {
                if (output == null) throw new IOException();
                output.write(bytes);
            }
            values.clear();
            values.put(MediaStore.Images.Media.IS_PENDING, 0);
            if (resolver.update(added, values, null, null) != 1) throw new IOException();
            return true;
        } catch (IOException | RuntimeException error) {
            // 不留下写了一半的图片，也不记录文件名。
            if (added != null) {
                try {
                    resolver.delete(added, null, null);
                } catch (RuntimeException ignored) {
                    // 系统会自行清理未完成的条目。
                }
            }
            return false;
        }
    }

    /** The label can be a file name or a reply's image description. */
    static String fileName(String label, String type) {
        String extension = switch (type) {
            case "image/jpeg" -> ".jpg";
            case "image/webp" -> ".webp";
            case "image/gif" -> ".gif";
            default -> ".png";
        };
        String name = label.replaceAll("(?i)\\.(?:png|jpe?g|webp|gif)$", "")
                .replaceAll("[\\p{C}\\p{Zl}\\p{Zp}\\\\/:*?\"<>|]+", " ").trim();
        name = name.substring(0, name.offsetByCodePoints(0, Math.min(60, name.codePointCount(0, name.length()))));
        name = name.replaceAll("^[. ]+|[. ]+$", "");
        return (name.isEmpty() ? "DeskHelm" : name) + extension;
    }
}
