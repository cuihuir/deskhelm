package io.deskhelm.android;

import static io.deskhelm.android.OperatorUi.WRAP;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ColorSpace;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.TextUtils;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.IOException;
import java.io.InputStream;
import java.net.CookieHandler;
import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import javax.net.ssl.HttpsURLConnection;

final class ImagePreview extends LinearLayout {
    private static final int MAX_BYTES = 4 * 1024 * 1024;
    private static final int MAX_SOURCE_SIDE = 8192;
    private static final long MAX_SOURCE_PIXELS = 16L * 1024 * 1024;
    private static final int MAX_PREVIEW_SIDE = 768;
    private static final int MAX_RETAINED = 12;
    private static final int IO_TIMEOUT_MS = 3000;
    private static final int LOAD_TIMEOUT_MS = 12_000;
    private static final String MEDIA_TYPES = "image/png, image/jpeg, image/webp";
    private static final Pattern DOMAIN = Pattern.compile("(?:[a-z0-9-]+\\.)+[a-z][a-z0-9-]*",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern LOCAL_SUFFIX = Pattern.compile(
            "\\.(?:localhost|local|localdomain|internal|lan|home|arpa)$", Pattern.CASE_INSENSITIVE);
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final ThreadPoolExecutor LOADS = executor(2, 4, "deskhelm-image");
    private static final ThreadPoolExecutor DISCONNECTS = executor(2, 4, "deskhelm-image-disconnect");

    // Includes requested and displayed previews. Accessed only by the main thread.
    private static int retained;

    private final URI source;
    private final String details;
    private final Button action;
    private final TextView status;
    private final ImageView image;
    private boolean reserved;
    private Request active;

    static View create(OperatorUi ui, String alt, String target) {
        return new ImagePreview(ui, alt, httpsSource(target));
    }

    private ImagePreview(OperatorUi ui, String alt, URI source) {
        super(ui.context);
        setOrientation(VERTICAL);
        this.source = source;
        int units = alt.offsetByCodePoints(0, Math.min(160, alt.codePointCount(0, alt.length())));
        String name = alt.substring(0, units).replaceAll("[\\p{Cc}\\p{Cf}\\p{Zl}\\p{Zp}]", " ").trim();
        if (units < alt.length()) name += "…";
        if (name.isEmpty()) name = "外部图片";
        details = name + (source == null ? "" : "，" + source.getHost());

        LinearLayout row = ui.row();
        action = ui.button("查看图片", false);
        action.setOnClickListener(view -> {
            if (imageVisible()) reset();
            else load();
        });
        row.addView(action, new LayoutParams(WRAP, WRAP));

        LinearLayout caption = ui.column();
        caption.setImportantForAccessibility(source == null ? IMPORTANT_FOR_ACCESSIBILITY_AUTO
                : IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        TextView title = ui.label(name, 13, ui.text);
        title.setMaxLines(2);
        title.setEllipsize(TextUtils.TruncateAt.END);
        ui.add(caption, title, 0);
        if (source != null) ui.add(caption, ui.label(source.getHost(), 12, ui.secondary), 0);
        LayoutParams captionParams = new LayoutParams(0, WRAP, 1);
        if (source != null) captionParams.setMarginStart(ui.dp(10));
        row.addView(caption, captionParams);

        status = ui.label("", 12, ui.secondary);
        status.setAccessibilityLiveRegion(ACCESSIBILITY_LIVE_REGION_POLITE);

        image = new ImageView(ui.context);
        image.setContentDescription(name);
        image.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_YES);
        image.setAdjustViewBounds(true);
        image.setMaxHeight(ui.dp(360));
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);

        ui.add(this, row, 0);
        ui.add(this, status, 4);
        LayoutParams imageParams = new LayoutParams(WRAP, WRAP);
        imageParams.topMargin = ui.dp(6);
        addView(image, imageParams);
        reset();
    }

    private static ThreadPoolExecutor executor(int workers, int queued, String name) {
        ThreadPoolExecutor pool = new ThreadPoolExecutor(workers, workers, 15, TimeUnit.SECONDS,
                new ArrayBlockingQueue<>(queued), job -> new Thread(job, name));
        pool.allowCoreThreadTimeOut(true);
        return pool;
    }

    private static URI httpsSource(String target) {
        if (target.length() > 8192) return null;
        try {
            URI uri = new URI(target);
            if (!"https".equalsIgnoreCase(uri.getScheme())) return null;
            String userInfo = uri.getRawUserInfo();
            if (userInfo != null) {
                if (!userInfo.isEmpty() && !userInfo.equals(":")) return null;
                uri = new URI("https://" + target.substring(target.indexOf('@') + 1));
            }
            String host = uri.getHost();
            int port = uri.getPort();
            if (host == null || port == 0 || port > 65535) return null;
            String domain = host.endsWith(".") ? host.substring(0, host.length() - 1) : host;
            if (!DOMAIN.matcher(domain).matches() || LOCAL_SUFFIX.matcher(domain).find()) return null;
            String authority = port == -1 ? host : host + ":" + port;
            return authority.equalsIgnoreCase(uri.getRawAuthority()) ? uri : null;
        } catch (URISyntaxException invalid) {
            return null;
        }
    }

    private void load() {
        if (source == null || reserved || !isShown() || getWindowVisibility() != VISIBLE) return;
        if (retained >= MAX_RETAINED) {
            fail("请先收起其他图片");
            return;
        }
        retained++;
        reserved = true;
        active = new Request();
        try {
            LOADS.execute(active);
        } catch (RejectedExecutionException full) {
            fail("图片加载繁忙");
            return;
        }
        MAIN.postDelayed(active.timeout, LOAD_TIMEOUT_MS);
        action.setEnabled(false);
        showStatus("正在加载图片…");
    }

    private boolean imageVisible() {
        return image.getVisibility() == VISIBLE;
    }

    private void setAction(String label) {
        action.setText(label);
        action.setContentDescription(label + "，" + details);
        action.setEnabled(true);
    }

    private void showStatus(String message) {
        status.setVisibility(VISIBLE);
        status.setText(message);
    }

    private void fail(String message) {
        release();
        setAction("重试");
        showStatus(message);
    }

    private void release() {
        if (active != null) {
            MAIN.removeCallbacks(active.timeout);
            active.cancel();
            active = null;
        }
        if (reserved) {
            retained--;
            reserved = false;
        }
        image.setImageDrawable(null);
        image.setVisibility(GONE);
    }

    private void reset() {
        release();
        if (source == null) {
            action.setVisibility(GONE);
            showStatus("图片地址不受支持");
        } else {
            status.setVisibility(GONE);
            setAction("查看图片");
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        reset();
        super.onDetachedFromWindow();
    }

    @Override
    protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        if (visibility != VISIBLE && reserved) reset();
    }

    @Override
    protected void onVisibilityChanged(View changedView, int visibility) {
        super.onVisibilityChanged(changedView, visibility);
        if (visibility != VISIBLE && reserved) reset();
    }

    private final class Request implements Runnable {
        private final long expires = SystemClock.elapsedRealtime() + LOAD_TIMEOUT_MS;
        private final Runnable timeout = () -> fail("图片加载超时");
        private volatile boolean canceled;
        private volatile HttpsURLConnection connection;

        void cancel() {
            canceled = true;
            LOADS.remove(this);
            HttpsURLConnection opened = connection;
            if (opened != null) {
                try {
                    DISCONNECTS.execute(opened::disconnect);
                } catch (RejectedExecutionException busy) {
                    // The worker closes its connection when the read deadline expires.
                }
            }
        }

        @Override
        public void run() {
            Bitmap bitmap = null;
            try {
                bitmap = download();
            } catch (IOException | RuntimeException failure) {
                // Network and decode errors can contain the untrusted URL.
            }
            Bitmap result = bitmap;
            MAIN.post(() -> complete(result));
        }

        private void complete(Bitmap bitmap) {
            if (active != this || !isShown() || getWindowVisibility() != VISIBLE) {
                if (bitmap != null) bitmap.recycle();
                if (active == this) reset();
                return;
            }
            MAIN.removeCallbacks(timeout);
            active = null;
            if (bitmap == null) {
                fail("图片无法显示");
                return;
            }
            status.setVisibility(GONE);
            image.setImageBitmap(bitmap);
            image.setVisibility(VISIBLE);
            setAction("收起图片");
            image.announceForAccessibility("图片已加载，" + details);
        }

        private int remaining() throws IOException {
            long remaining = expires - SystemClock.elapsedRealtime();
            if (canceled || remaining <= 0) throw new IOException();
            return (int) Math.min(IO_TIMEOUT_MS, remaining);
        }

        private Bitmap download() throws IOException {
            // URLConnection may delegate cookies to a process-wide handler.
            if (CookieHandler.getDefault() != null) throw new IOException();
            int timeout = remaining();
            HttpsURLConnection opened = (HttpsURLConnection) source.toURL().openConnection();
            connection = opened;
            try {
                remaining();
                opened.setInstanceFollowRedirects(false);
                opened.setUseCaches(false);
                opened.setConnectTimeout(timeout);
                opened.setReadTimeout(timeout);
                opened.setRequestProperty("Connection", "close");
                opened.setRequestProperty("Accept", MEDIA_TYPES);
                opened.setRequestProperty("Accept-Encoding", "identity");
                if (opened.getResponseCode() != 200) throw new IOException();
                String type = mediaType(opened.getContentType());
                String encoding = opened.getContentEncoding();
                long length = opened.getContentLengthLong();
                if (type == null || length > MAX_BYTES || length == 0
                        || encoding != null && !"identity".equalsIgnoreCase(encoding.trim())) {
                    throw new IOException();
                }
                byte[] bytes = new byte[length < 0 ? MAX_BYTES : (int) length];
                int size = 0;
                try (InputStream input = opened.getInputStream()) {
                    while (size < bytes.length) {
                        remaining();
                        int count = input.read(bytes, size, bytes.length - size);
                        if (count == -1) break;
                        size += count;
                    }
                    remaining();
                    if ((size == bytes.length && input.read() != -1) || (length >= 0 && size != length)) {
                        throw new IOException();
                    }
                }
                remaining();
                return decode(bytes, size, type);
            } finally {
                connection = null;
                opened.disconnect();
            }
        }
    }

    private static String mediaType(String raw) {
        if (raw == null) return null;
        int suffix = raw.indexOf(';');
        String type = (suffix == -1 ? raw : raw.substring(0, suffix)).trim().toLowerCase(Locale.ROOT);
        return switch (type) {
            case "image/png", "image/jpeg", "image/webp" -> type;
            default -> null;
        };
    }

    private static Bitmap decode(byte[] bytes, int size, String type) {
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
        while (longest > MAX_PREVIEW_SIDE * options.inSampleSize) options.inSampleSize *= 2;
        Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, size, options);
        if (bitmap != null) {
            if (bitmap.getWidth() > MAX_PREVIEW_SIDE || bitmap.getHeight() > MAX_PREVIEW_SIDE) {
                bitmap.recycle();
                return null;
            }
            // Treat web image pixels as logical pixels on high-density phone screens.
            bitmap.setDensity(android.util.DisplayMetrics.DENSITY_DEFAULT);
        }
        return bitmap;
    }
}
