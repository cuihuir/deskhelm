package io.deskhelm.android;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Rect;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.ViewTreeObserver;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.Toast;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

import static io.deskhelm.android.Language.text;
import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;

// 仅由会话条目以明确的凭据作用域创建，不能由 XML 实例化。
@android.annotation.SuppressLint("ViewConstructor")
final class SessionPreview extends FrameLayout {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final ThreadPoolExecutor LOADS = new ThreadPoolExecutor(2, 2, 15, TimeUnit.SECONDS,
            new ArrayBlockingQueue<>(10), task -> new Thread(task, "DeskHelm session image"));
    private static final int TIMEOUT_MS = 15_000;
    private final OperatorUi ui;
    private final OperatorClient.SessionImages session;
    private final String ref;
    private final String name;
    private final ImageView thumbnail;
    private final Button action;
    private final Rect bounds = new Rect();
    private final ViewTreeObserver.OnGlobalLayoutListener layout = this::checkViewport;
    private final ViewTreeObserver.OnScrollChangedListener scroll = this::checkViewport;
    private boolean loaded;
    private boolean originalOnly;
    private ImageViewer viewer;
    private Load active;

    SessionPreview(OperatorUi ui, String label, OperatorClient.SessionImages session, String ref) {
        super(ui.context);
        this.ui = ui;
        this.session = session;
        this.ref = ref;
        name = label.isEmpty() ? text(R.string.image_session) : label;
        setBackground(ui.shape(ui.surface, 0, 12));
        thumbnail = new ImageView(ui.context);
        thumbnail.setScaleType(ImageView.ScaleType.FIT_CENTER);
        thumbnail.setContentDescription(text(R.string.pair, text(R.string.image_open_original), name));
        thumbnail.setOnClickListener(view -> openViewer());
        // 保持固定占位，图片进出可见区时不改变滚动位置。
        addView(thumbnail, new LayoutParams(MATCH, ui.dp(180)));
        action = ui.button(text(R.string.image_view), false);
        action.setOnClickListener(view -> {
            if (originalOnly) openViewer();
            else load(false);
        });
        addView(action, new LayoutParams(WRAP, WRAP, Gravity.CENTER));
        clear();
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        getViewTreeObserver().addOnGlobalLayoutListener(layout);
        getViewTreeObserver().addOnScrollChangedListener(scroll);
    }

    @Override protected void onDetachedFromWindow() {
        getViewTreeObserver().removeOnGlobalLayoutListener(layout);
        getViewTreeObserver().removeOnScrollChangedListener(scroll);
        clear();
        super.onDetachedFromWindow();
    }

    @Override protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        if (visibility != VISIBLE && loaded) clear();
        if (visibility == VISIBLE) requestLayout();
    }

    private void checkViewport() {
        if (getWindowVisibility() != VISIBLE || !isShown() || !getLocalVisibleRect(bounds) || !session.current()) {
            if (loaded) clear();
        } else if (!loaded) load(false);
    }

    private void clear() {
        cancel();
        if (viewer != null) viewer.dismiss();
        viewer = null;
        loaded = false;
        originalOnly = false;
        thumbnail.setImageDrawable(null);
        thumbnail.setVisibility(INVISIBLE);
        action.setVisibility(VISIBLE);
        action.setEnabled(false);
        action.setText(text(R.string.image_view));
    }

    private void openViewer() {
        if (viewer != null || !session.current()) return;
        viewer = new ImageViewer(ui, name);
        viewer.setOnDismissListener(dialog -> {
            if (dialog != viewer) return;
            viewer = null;
            cancel();
            (originalOnly ? action : thumbnail).requestFocus();
        });
        viewer.show();
        load(true);
    }

    /** Saves what the viewer already holds, and finishes even if it closes meanwhile. */
    private void save(ImageViewer shown, byte[] bytes, String type) {
        Context context = ui.context.getApplicationContext();
        new Thread(() -> {
            boolean done = ImageSaver.save(context, bytes, type, name);
            MAIN.post(() -> {
                shown.saved(done);
                Toast.makeText(context, done ? text(R.string.image_saved_to, ImageSaver.FOLDER)
                        : text(R.string.image_save_failed), Toast.LENGTH_SHORT).show();
            });
        }, "DeskHelm image save").start();
    }

    private void cancel() {
        if (active == null) return;
        MAIN.removeCallbacks(active.timeout);
        LOADS.remove(active);
        active.canceled = true;
        active.wire.stop();
        active = null;
    }

    private void load(boolean full) {
        if (active != null || !session.current()) return;
        loaded = true;
        if (!full) {
            action.setText(text(R.string.image_loading));
            action.setEnabled(false);
        }
        android.util.DisplayMetrics screen = getResources().getDisplayMetrics();
        active = new Load(full, full ? Math.min(2560, Math.max(screen.widthPixels, screen.heightPixels)) : 768);
        MAIN.postDelayed(active.timeout, TIMEOUT_MS);
        try {
            LOADS.execute(active);
        } catch (RejectedExecutionException busy) {
            active.complete(null, 503);
        }
    }

    private final class Load implements Runnable {
        private final boolean full;
        private final int maxSide;
        private final long deadline = SystemClock.elapsedRealtime() + TIMEOUT_MS;
        private final Runnable timeout = () -> complete(null, 408);
        private volatile boolean canceled;
        // The downloaded original, written before complete() is posted.
        private byte[] original;
        private String type;
        private final OperatorClient.Request wire = session.newRequest();

        Load(boolean full, int maxSide) {
            this.full = full;
            this.maxSide = maxSide;
        }

        @Override public void run() {
            HttpURLConnection connection = null;
            int code = 0;
            Bitmap bitmap = null;
            try {
                checkTime();
                connection = session.open(ref, full, 5000);
                if (!wire.attach(connection)) {
                    connection.disconnect();
                    return;
                }
                connection.setRequestProperty("Accept-Encoding", "identity");
                checkTime();
                code = connection.getResponseCode();
                if (code == 401 && !canceled) session.rejected();
                if (code == 200) {
                    type = OperatorWire.imageType(connection);
                    long length = connection.getContentLengthLong();
                    if (length < 1 || length > 8 * 1024 * 1024) throw new IOException();
                    byte[] bytes = new byte[(int) length];
                    try (InputStream input = connection.getInputStream()) {
                        int offset = 0;
                        while (offset < bytes.length) {
                            checkTime();
                            int read = input.read(bytes, offset, bytes.length - offset);
                            if (read <= 0) throw new IOException();
                            offset += read;
                        }
                        if (input.read() != -1) throw new IOException();
                    }
                    checkTime();
                    bitmap = ImageDecoder.decode(bytes, bytes.length, type, maxSide);
                    if (full) original = bytes;
                }
            } catch (IOException error) {
                if (!canceled) session.failed(error);
            } catch (RuntimeException error) {
                // 不记录下载地址或解码器错误。
            } finally {
                if (connection != null) wire.finish(connection);
            }
            Bitmap result = bitmap;
            int status = code;
            MAIN.post(() -> complete(result, status));
        }

        private void checkTime() throws IOException {
            if (canceled || SystemClock.elapsedRealtime() >= deadline) throw new IOException();
        }

        private void complete(Bitmap bitmap, int code) {
            if (active != this || !session.current()) {
                if (bitmap != null) bitmap.recycle();
                if (active == this) clear();
                return;
            }
            cancel();
            String message = switch (code) {
                case 404 -> text(R.string.image_expired);
                case 408 -> text(R.string.image_timeout);
                case 503 -> text(R.string.image_busy);
                default -> text(R.string.image_failed);
            };
            if (full) {
                if (bitmap == null) viewer.error(message);
                else {
                    ImageViewer shown = viewer;
                    byte[] bytes = original;
                    String format = type;
                    shown.display(bitmap, () -> save(shown, bytes, format));
                }
            } else if (bitmap != null) {
                action.setVisibility(GONE);
                thumbnail.setImageBitmap(bitmap);
                thumbnail.setVisibility(VISIBLE);
            } else {
                originalOnly = code == 413;
                action.setText(originalOnly ? text(R.string.image_open_original) : code == 404 ? message : text(R.string.image_retry, message));
                action.setEnabled(code != 404);
            }
        }
    }
}
