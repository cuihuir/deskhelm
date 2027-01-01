package io.deskhelm.android;

import android.app.Dialog;
import android.graphics.Bitmap;
import android.graphics.Matrix;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.Window;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import static io.deskhelm.android.Language.text;
import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;

final class ImageViewer extends Dialog {
    private final ZoomImage image;
    private final TextView status;
    private final Button save;

    ImageViewer(OperatorUi ui, String title) {
        super(ui.context, ui.dark ? android.R.style.Theme_Material_NoActionBar
                : android.R.style.Theme_Material_Light_NoActionBar);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        FrameLayout frame = new FrameLayout(getContext());
        frame.setBackgroundColor(ui.background);
        frame.setFitsSystemWindows(true);
        image = new ZoomImage(ui);
        image.setContentDescription(title);
        image.setOnClickListener(v -> dismiss());
        frame.addView(image, new FrameLayout.LayoutParams(MATCH, MATCH));
        status = ui.label(text(R.string.image_loading_original), 14, ui.secondary);
        frame.addView(status, new FrameLayout.LayoutParams(WRAP, WRAP, Gravity.CENTER));
        LinearLayout actions = ui.row();
        save = ui.button(text(R.string.image_save), false);
        save.setVisibility(Button.GONE);
        actions.addView(save, new LinearLayout.LayoutParams(WRAP, WRAP));
        Button close = ui.button(text(R.string.close), false);
        close.setOnClickListener(v -> dismiss());
        FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(WRAP, WRAP, Gravity.TOP | Gravity.END);
        params.topMargin = params.rightMargin = ui.dp(12);
        LinearLayout.LayoutParams closeParams = new LinearLayout.LayoutParams(WRAP, WRAP);
        closeParams.setMarginStart(ui.dp(8));
        actions.addView(close, closeParams);
        frame.addView(actions, params);
        setContentView(frame);
    }

    void display(Bitmap bitmap, Runnable onSave) {
        status.setVisibility(TextView.GONE);
        image.setImageBitmap(bitmap);
        image.fit();
        if (!ImageSaver.supported()) return;
        save.setOnClickListener(v -> {
            save.setEnabled(false);
            save.setText(text(R.string.image_saving));
            onSave.run();
        });
        save.setVisibility(Button.VISIBLE);
    }

    void saved(boolean done) {
        save.setText(text(done ? R.string.image_saved : R.string.image_save));
        save.setEnabled(!done);
    }

    void error(String message) {
        status.setText(message);
    }

    private static final class ZoomImage extends ImageView {
        private final Matrix matrix = new Matrix();
        private final GestureDetector gestures;
        private final ScaleGestureDetector pinch;
        private boolean multiTouch;
        private boolean dismissOnUp;
        private float minimum;
        private float scale;
        private float left;
        private float top;

        ZoomImage(OperatorUi ui) {
            super(ui.context);
            setScaleType(ScaleType.MATRIX);
            pinch = new ScaleGestureDetector(ui.context, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
                @Override public boolean onScale(ScaleGestureDetector detector) {
                    zoom(detector.getScaleFactor(), detector.getFocusX(), detector.getFocusY());
                    return true;
                }
            });
            pinch.setQuickScaleEnabled(false);
            gestures = new GestureDetector(ui.context, new GestureDetector.SimpleOnGestureListener() {
                @Override public boolean onDown(MotionEvent event) { return true; }

                @Override public boolean onScroll(MotionEvent start, MotionEvent event, float dx, float dy) {
                    if (multiTouch) return true;
                    if (scale <= minimum) {
                        dismissOnUp = true;
                    } else {
                        left -= dx;
                        top -= dy;
                        apply();
                    }
                    return true;
                }

                @Override public boolean onDoubleTap(MotionEvent event) {
                    if (scale > minimum) fit();
                    else zoom(2.5f, event.getX(), event.getY());
                    return true;
                }

                @Override public boolean onSingleTapConfirmed(MotionEvent event) {
                    return performClick();
                }
            });
            gestures.setIsLongpressEnabled(false);
        }

        // 在 onSingleTapConfirmed 中调用 performClick，避免把双击算成两次单击。
        @android.annotation.SuppressLint("ClickableViewAccessibility")
        @Override public boolean onTouchEvent(MotionEvent event) {
            int action = event.getActionMasked();
            if (action == MotionEvent.ACTION_DOWN) {
                multiTouch = false;
                dismissOnUp = false;
            } else if (action == MotionEvent.ACTION_POINTER_DOWN) {
                // 单指滑动可能是双指缩放的开头，等最后一指松开再决定是否关闭。
                multiTouch = true;
                dismissOnUp = false;
            }
            pinch.onTouchEvent(event);
            gestures.onTouchEvent(event);
            if (action == MotionEvent.ACTION_UP && dismissOnUp) performClick();
            return true;
        }

        @Override public boolean performClick() {
            return super.performClick();
        }

        @Override protected void onSizeChanged(int w, int h, int oldWidth, int oldHeight) {
            super.onSizeChanged(w, h, oldWidth, oldHeight);
            fit();
        }

        private void fit() {
            if (getDrawable() == null) return;
            minimum = Math.min((float) getWidth() / getDrawable().getIntrinsicWidth(),
                    (float) getHeight() / getDrawable().getIntrinsicHeight());
            scale = minimum;
            apply();
        }

        private void zoom(float factor, float x, float y) {
            if (scale <= 0) return;
            float next = Math.max(minimum, Math.min(minimum * 8, scale * factor));
            left = x - (x - left) * next / scale;
            top = y - (y - top) * next / scale;
            scale = next;
            apply();
        }

        private void apply() {
            if (getDrawable() == null) return;
            float dx = getWidth() - scale * getDrawable().getIntrinsicWidth();
            float dy = getHeight() - scale * getDrawable().getIntrinsicHeight();
            left = dx >= 0 ? dx / 2 : Math.max(dx, Math.min(0, left));
            top = dy >= 0 ? dy / 2 : Math.max(dy, Math.min(0, top));
            matrix.setScale(scale, scale);
            matrix.postTranslate(left, top);
            setImageMatrix(matrix);
        }
    }
}
