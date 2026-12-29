package io.deskhelm.android;

import static io.deskhelm.android.Language.text;
import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.os.Build;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewTreeObserver;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.PopupWindow;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;

import java.util.List;
import java.util.function.BiConsumer;
import java.util.function.Consumer;

/** A scoped draft of the next model and effort, anchored to the composer. */
final class ModelPicker {
    final boolean allowEffort;
    private final View anchor;
    private final OperatorUi ui;
    private final SessionSettings data;
    private final BiConsumer<String, String> apply;
    private final PopupWindow window;
    private final LinearLayout content;
    private final ScrollView scroll;
    private final boolean keyboardMode;
    private final ViewTreeObserver observer;
    private final ViewTreeObserver.OnGlobalLayoutListener relayout = this::place;
    private final Rect position = new Rect();
    private boolean restoreFocus = true;

    static ModelPicker show(View anchor, OperatorUi ui, SessionSettings data, boolean allowEffort,
                            BiConsumer<String, String> apply, Consumer<ModelPicker> onDismiss) {
        if (!anchor.isShown() || !anchor.isLaidOut() || !anchor.isAttachedToWindow()) return null;
        ModelPicker picker = new ModelPicker(anchor, ui, data, allowEffort, apply, onDismiss);
        View initialFocus = picker.renderModels();
        picker.place();
        if (!picker.window.isShowing()) return null;
        picker.observer.addOnGlobalLayoutListener(picker.relayout);
        picker.focus(initialFocus);
        return picker;
    }

    private ModelPicker(View anchor, OperatorUi ui, SessionSettings data, boolean allowEffort,
                        BiConsumer<String, String> apply, Consumer<ModelPicker> onDismiss) {
        this.anchor = anchor;
        this.ui = ui;
        this.data = data;
        this.allowEffort = allowEffort;
        this.apply = apply;
        keyboardMode = !anchor.isInTouchMode();
        observer = anchor.getViewTreeObserver();
        content = ui.column();
        ui.pad(content, 8, 2, 8, 4);
        content.setFocusableInTouchMode(true);
        scroll = ui.scroll(content);
        scroll.setFillViewport(false);
        scroll.setFocusable(false);
        scroll.setClipToOutline(true);
        scroll.setScrollBarSize(ui.dp(2));
        scroll.setBackground(ui.shape(ui.surface, 0, 12));
        window = new PopupWindow(scroll, WRAP, WRAP, true);
        window.setBackgroundDrawable(ui.shape(ui.surface, 0, 12));
        window.setElevation(ui.dp(6));
        window.setOutsideTouchable(true);
        window.setInputMethodMode(PopupWindow.INPUT_METHOD_NOT_NEEDED);
        window.setAnimationStyle(0);
        window.setOnDismissListener(() -> {
            if (observer.isAlive()) observer.removeOnGlobalLayoutListener(relayout);
            if (restoreFocus && keyboardMode && anchor.isShown() && anchor.isEnabled()) anchor.requestFocus();
            onDismiss.accept(this);
        });
    }

    private View renderModels() {
        content.removeAllViews();
        View close = header(text(R.string.model_choose), false);
        if (!data.available || data.models.isEmpty()) {
            String message = !data.available || data.modelsUnavailable
                    ? text(R.string.model_list_unavailable) : text(R.string.model_list_empty);
            TextView status = ui.label(message, 14, ui.text);
            ui.pad(status, 8, 8, 8, 8);
            ui.add(content, status, 0);
            return close;
        }
        View first = null;
        View current = null;
        for (SessionSettings.Model model : data.models) {
            boolean inUse = model.id.equals(data.currentModel);
            Button row = ui.button(model.name, false);
            row.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
            row.setBackground(ui.touch(0, 0, 6));
            row.setTypeface(Typeface.DEFAULT, Typeface.NORMAL);
            row.setTextColor(ui.text);
            ui.pad(row, 10, 4, 10, 4);
            row.setSelected(inUse);
            if (inUse) ui.endIcon(row, OperatorUi.Icon.CHECK, ui.accent);
            row.setOnClickListener(view -> renderEfforts(model));
            ui.add(content, row, 0);
            if (first == null) first = row;
            if (inUse) current = row;
        }
        ui.divider(content, 4);
        Button reset = ui.button(text(R.string.model_reset), false);
        reset.setTextSize(13);
        reset.setTextColor(ui.secondary);
        reset.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
        reset.setBackground(ui.touch(0, 0, 6));
        ui.pad(reset, 10, 4, 10, 4);
        reset.setOnClickListener(view -> commit(null, null));
        ui.add(content, reset, 0);
        return current == null ? first : current;
    }

    private void renderEfforts(SessionSettings.Model model) {
        content.removeAllViews();
        View back = header(model.name, true);
        boolean showGauge = allowEffort && !model.efforts.isEmpty();
        LinearLayout actions = ui.row();
        Button confirm = ui.button(text(R.string.model_apply), false);
        confirm.setBackground(ui.touch(0, 0, 6));
        ui.pad(confirm, 10, 4, 10, 4);
        if (showGauge) {
            String current = model.id.equals(data.currentModel) ? data.currentEffort : "";
            LinearLayout labels = ui.row();
            ui.pad(labels, 8, 0, 8, 0);
            TextView caption = ui.label(text(R.string.effort), 13, ui.secondary);
            labels.addView(caption, new LinearLayout.LayoutParams(0, WRAP, 1));
            TextView level = ui.label("", 13, ui.accent);
            level.setGravity(Gravity.END);
            level.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
            labels.addView(level, new LinearLayout.LayoutParams(0, WRAP, 1));
            ui.add(content, labels, 8);
            EffortGauge gauge = new EffortGauge(ui, model.efforts);
            gauge.setProgress(model.efforts.indexOf(current) + 1);
            gauge.describe(level);
            gauge.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
                @Override
                public void onProgressChanged(SeekBar bar, int progress, boolean fromUser) { gauge.describe(level); }

                @Override
                public void onStartTrackingTouch(SeekBar bar) {}

                @Override
                public void onStopTrackingTouch(SeekBar bar) {}
            });
            content.addView(gauge, new LinearLayout.LayoutParams(MATCH, ui.dp(48)));
            Button useDefault = ui.button(text(R.string.effort_use_default), false);
            useDefault.setTextSize(13);
            useDefault.setTextColor(ui.secondary);
            useDefault.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
            useDefault.setBackground(ui.touch(0, 0, 6));
            ui.pad(useDefault, 8, 4, 8, 4);
            useDefault.setOnClickListener(view -> gauge.setProgress(0));
            actions.addView(useDefault, new LinearLayout.LayoutParams(0, WRAP, 1));
            confirm.setOnClickListener(view -> commit(model.id, gauge.effort()));
        } else {
            confirm.setOnClickListener(view -> commit(model.id, null));
            actions.setGravity(Gravity.END);
        }
        LinearLayout.LayoutParams button = new LinearLayout.LayoutParams(WRAP, WRAP);
        button.setMarginStart(ui.dp(8));
        actions.addView(confirm, button);
        TextView scope = ui.label(data.savedByAgent
                ? text(R.string.model_scope_saved)
                : text(R.string.model_scope_next), 12, ui.secondary);
        ui.pad(scope, 8, 0, 8, 0);
        ui.add(content, scope, 2);
        ui.divider(content, 8);
        ui.add(content, actions, 0);
        scroll.scrollTo(0, 0);
        place();
        focus(back);
    }

    private View header(String name, boolean back) {
        if (Build.VERSION.SDK_INT >= 28) scroll.setAccessibilityPaneTitle(name);
        LinearLayout row = ui.row();
        ImageView action = back ? ui.iconButton(OperatorUi.Icon.BACK, text(R.string.model_back), 0, ui.secondary)
                : ui.iconButton(OperatorUi.Icon.CLOSE, text(R.string.model_close), 0, ui.secondary);
        action.setScaleType(ImageView.ScaleType.FIT_CENTER);
        ui.pad(action, 15, 15, 15, 15);
        if (back) {
            action.setOnClickListener(view -> {
                View target = renderModels();
                scroll.scrollTo(0, 0);
                place();
                focus(target);
            });
            row.addView(action);
        } else {
            action.setOnClickListener(view -> window.dismiss());
        }
        TextView title = ui.heading(name, back ? 15 : 14);
        ui.pad(title, back ? 0 : 8, 0, 4, 0);
        row.addView(title, new LinearLayout.LayoutParams(0, WRAP, 1));
        if (!back) row.addView(action);
        ui.add(content, row, 0);
        return action;
    }

    private void commit(String model, String effort) {
        if (!window.isShowing()) return;
        window.dismiss();
        apply.accept(model, effort);
    }

    private void focus(View target) {
        (keyboardMode ? target : content).requestFocus();
    }

    private void place() {
        if (!anchor.isShown() || !anchor.isAttachedToWindow()) {
            dismiss();
            return;
        }
        Rect safe = new Rect();
        anchor.getWindowVisibleDisplayFrame(safe);
        int margin = ui.dp(8);
        safe.inset(margin, margin);
        if (safe.isEmpty()) return;
        int width = Math.min(ui.dp(248), safe.width());
        scroll.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(Math.min(safe.height(), ui.dp(288)), View.MeasureSpec.AT_MOST));
        int desiredHeight = scroll.getMeasuredHeight();

        int[] location = new int[2];
        anchor.getLocationOnScreen(location);
        int anchorTop = location[1];
        int anchorBottom = anchorTop + anchor.getHeight();
        int above = Math.max(0, anchorTop - safe.top - margin);
        int below = Math.max(0, safe.bottom - anchorBottom - margin);
        boolean showAbove = above >= desiredHeight || above >= below;
        int available = showAbove ? above : below;
        // A shallow keyboard viewport can use space across the anchor. The entire pane scrolls.
        int height = Math.min(desiredHeight, available < ui.dp(148) ? safe.height() : available);
        int top = showAbove ? anchorTop - margin - height : anchorBottom + margin;
        top = Math.max(safe.top, Math.min(top, safe.bottom - height));
        int left = location[0] + (anchor.getLayoutDirection() == View.LAYOUT_DIRECTION_RTL ? anchor.getWidth() - width : 0);
        left = Math.max(safe.left, Math.min(left, safe.right - width));
        int x = left - location[0];
        int y = top - anchorBottom;
        Rect next = new Rect(x, y, x + width, y + height);
        if (window.isShowing()) {
            if (!position.equals(next)) window.update(anchor, x, y, width, height);
        } else {
            window.setWidth(width);
            window.setHeight(height);
            window.showAsDropDown(anchor, x, y, Gravity.LEFT);
        }
        position.set(next);
    }

    void dismiss() {
        restoreFocus = false;
        window.dismiss();
    }

    /** Keep SeekBar's keyboard and accessibility range while drawing one cell per catalog level. */
    private static final class EffortGauge extends SeekBar {
        private final OperatorUi ui;
        private final List<String> efforts;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float touchSlop;
        private float touchStart;
        private boolean dragging;

        EffortGauge(OperatorUi ui, List<String> efforts) {
            super(ui.context);
            this.ui = ui;
            this.efforts = efforts;
            touchSlop = ViewConfiguration.get(ui.context).getScaledTouchSlop();
            setMin(0);
            setMax(efforts.size());
            setKeyProgressIncrement(1);
            setContentDescription(text(R.string.effort));
            setBackground(ui.touch(0, 0, 8));
            paint.setTextSize(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, 12, getResources().getDisplayMetrics()));
            paint.setTextAlign(Paint.Align.CENTER);
        }

        String effort() {
            return getProgress() == 0 ? null : efforts.get(getProgress() - 1);
        }

        void describe(TextView level) {
            String value = getProgress() == 0 ? text(R.string.effort_default) : SessionSettings.effortLabel(effort());
            level.setText(value);
            level.setTextColor(getProgress() == 0 ? ui.secondary : ui.accent);
            if (Build.VERSION.SDK_INT >= 30) setStateDescription(value);
            else setContentDescription(text(R.string.effort_value, value));
            invalidate();
        }

        @Override
        protected synchronized void onDraw(Canvas canvas) {
            float inset = ui.dp(6);
            float cell = (getWidth() - 2 * inset) / efforts.size();
            float gap = ui.dp(4);
            boolean showLabels = paint.getTextSize() <= ui.dp(17);
            for (String effort : efforts) {
                showLabels &= paint.measureText(SessionSettings.effortLabel(effort)) <= cell - gap;
            }
            float bottom = getHeight() / 2f + ui.dp(showLabels ? 2 : 10);
            for (int i = 0; i < efforts.size(); i++) {
                int column = getLayoutDirection() == LAYOUT_DIRECTION_RTL ? efforts.size() - 1 - i : i;
                float left = inset + column * cell + gap / 2;
                float top = bottom - ui.dp(5 + 2 * i);
                float right = left + cell - gap;
                boolean active = i < getProgress();
                paint.setColor(active ? ui.accent : ui.raised);
                canvas.drawRoundRect(left, top, right, bottom, ui.dp(2), ui.dp(2), paint);
                if (!active) {
                    paint.setColor(ui.secondary);
                    paint.setAlpha(184);
                    paint.setStyle(Paint.Style.STROKE);
                    paint.setStrokeWidth(ui.dp(1));
                    canvas.drawRoundRect(left, top, right, bottom, ui.dp(2), ui.dp(2), paint);
                    paint.setStyle(Paint.Style.FILL);
                }
                if (showLabels) {
                    paint.setColor(i + 1 == getProgress() ? ui.accent : ui.secondary);
                    canvas.drawText(SessionSettings.effortLabel(efforts.get(i)), inset + column * cell + cell / 2,
                            bottom + ui.dp(4) - paint.ascent(), paint);
                }
            }
        }

        @Override
        public boolean onTouchEvent(MotionEvent event) {
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    touchStart = event.getX();
                    setPressed(true);
                    return true;
                case MotionEvent.ACTION_MOVE:
                    if (!dragging && Math.abs(event.getX() - touchStart) > touchSlop) {
                        dragging = true;
                        getParent().requestDisallowInterceptTouchEvent(true);
                    }
                    if (dragging) chooseAt(event.getX());
                    return true;
                case MotionEvent.ACTION_UP:
                    chooseAt(event.getX());
                    if (!dragging) performClick();
                    break;
                case MotionEvent.ACTION_CANCEL:
                    break;
                default:
                    return true;
            }
            dragging = false;
            setPressed(false);
            return true;
        }

        private void chooseAt(float x) {
            int count = efforts.size();
            float inset = ui.dp(6);
            int cell = (int) ((x - inset) / (getWidth() - 2 * inset) * count);
            cell = Math.max(0, Math.min(count - 1, cell));
            setProgress(getLayoutDirection() == LAYOUT_DIRECTION_RTL ? count - cell : cell + 1);
        }
    }
}
