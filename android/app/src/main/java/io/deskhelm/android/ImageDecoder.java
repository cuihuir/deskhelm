package io.deskhelm.android;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ColorSpace;

final class ImageDecoder {
    private static final int MAX_SOURCE_SIDE = 8192;
    private static final long MAX_SOURCE_PIXELS = 16L * 1024 * 1024;

    static Bitmap decode(byte[] bytes, int size, String type, int maxSide) {
        if (size == 0) return null;
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(bytes, 0, size, options);
        int width = options.outWidth;
        int height = options.outHeight;
        if (!type.equals(options.outMimeType) || width <= 0 || height <= 0
                || width > MAX_SOURCE_SIDE || height > MAX_SOURCE_SIDE
                || (long) width * height > MAX_SOURCE_PIXELS) return null;

        options.inJustDecodeBounds = false;
        options.inSampleSize = 1;
        options.inScaled = false;
        options.inPreferredConfig = Bitmap.Config.ARGB_8888;
        options.inPreferredColorSpace = ColorSpace.get(ColorSpace.Named.SRGB);
        int longest = Math.max(width, height);
        while (longest > maxSide * options.inSampleSize) options.inSampleSize *= 2;
        Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, size, options);
        if (bitmap != null) {
            if (bitmap.getWidth() > maxSide || bitmap.getHeight() > maxSide) {
                bitmap.recycle();
                return null;
            }
            // 高密度屏幕按逻辑像素显示。
            bitmap.setDensity(android.util.DisplayMetrics.DENSITY_DEFAULT);
        }
        return bitmap;
    }
}
