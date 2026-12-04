package io.deskhelm.android;

import android.animation.ValueAnimator;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;
import android.view.animation.LinearInterpolator;

/** Three quiet beats for a running turn. The adjacent label carries the accessible state. */
final class ActivityIndicator extends View {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float unit;
    private final ValueAnimator beat = ValueAnimator.ofFloat(0f, 1f);
    private boolean working;

    ActivityIndicator(OperatorUi ui) {
        super(ui.context);
        unit = getResources().getDisplayMetrics().density;
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        paint.setColor(ui.secondary);
        beat.setDuration(1100);
        beat.setInterpolator(new LinearInterpolator());
        beat.setRepeatCount(ValueAnimator.INFINITE);
        beat.addUpdateListener(value -> invalidate());
    }

    void show(int color, boolean active) {
        if (paint.getColor() != color || working != active) {
            paint.setColor(color);
            working = active;
            invalidate();
        }
        syncAnimation();
    }

    private void syncAnimation() {
        boolean play = working && isAttachedToWindow() && isShown() && getWindowVisibility() == VISIBLE
                && OperatorUi.animationsEnabled();
        if (play && !beat.isStarted()) beat.start();
        if (!play && beat.isStarted()) beat.cancel();
    }

    @Override
    public void onVisibilityAggregated(boolean visible) {
        super.onVisibilityAggregated(visible);
        if (visible) syncAnimation();
        else beat.cancel();
    }

    @Override
    protected void onDetachedFromWindow() {
        beat.cancel();
        super.onDetachedFromWindow();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float center = getHeight() / 2f;
        if (!working) {
            canvas.drawCircle(getWidth() / 2f, center, 2.5f * unit, paint);
            return;
        }
        float phase = beat.isRunning() ? (float) beat.getAnimatedValue() : 0f;
        for (int i = 0; i < 3; i++) {
            float lift = beat.isRunning() ? (float) Math.max(0, Math.sin((phase - i * 0.16f) * Math.PI * 2)) : 0;
            canvas.drawCircle(getWidth() / 2f + (i - 1) * 6 * unit, center - lift * 2 * unit,
                    1.8f * unit, paint);
        }
    }
}
