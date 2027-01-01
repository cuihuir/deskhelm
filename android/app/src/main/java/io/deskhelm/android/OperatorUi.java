package io.deskhelm.android;

import android.animation.ValueAnimator;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.InsetDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.PathInterpolator;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

final class OperatorUi {
    static final int MATCH = ViewGroup.LayoutParams.MATCH_PARENT;
    static final int WRAP = ViewGroup.LayoutParams.WRAP_CONTENT;

    final Context context;
    final boolean dark;
    final int background;
    final int surface;
    final int raised;
    final int outline;
    final int text;
    final int secondary;
    final int accent;
    final int onAccent;
    final int tinted;
    final int warning;
    final int warningSurface;
    final int error;
    final int success;
    final int code;

    OperatorUi(Context context) {
        this.context = context;
        dark = (context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                == Configuration.UI_MODE_NIGHT_YES;
        background = color(0xFFFFFF, 0x121212);
        surface = color(0xF6F6F4, 0x1C1C1C);
        raised = color(0xECECE9, 0x2A2A2A);
        outline = color(0xDEDEDA, 0x383838);
        text = color(0x1B1B1A, 0xECECEC);
        secondary = color(0x5C5C58, 0xB0B0B0);
        accent = color(0x2458D3, 0x8AB0FF);
        onAccent = color(0xFFFFFF, 0x10203F);
        tinted = color(0xDCE6FB, 0x2A3C5E);
        warning = color(0x79500A, 0xF1BF62);
        warningSurface = color(0xFFF2D9, 0x332818);
        error = color(0xA52B2C, 0xFF9B96);
        success = color(0x1C7144, 0x75DCA2);
        code = color(0xF4F4F2, 0x0D0D0D);
    }

    private int color(int light, int night) {
        return 0xFF000000 | (dark ? night : light);
    }

    int dp(float value) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value,
                context.getResources().getDisplayMetrics()));
    }

    LinearLayout column() {
        LinearLayout layout = new LinearLayout(context);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    LinearLayout row() {
        LinearLayout layout = new LinearLayout(context);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        return layout;
    }

    void pad(View view, int left, int top, int right, int bottom) {
        view.setPadding(dp(left), dp(top), dp(right), dp(bottom));
    }

    void add(LinearLayout layout, View view, int top) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(MATCH, WRAP);
        params.topMargin = dp(top);
        layout.addView(view, params);
    }

    void action(LinearLayout row, View view, int start) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(WRAP, WRAP);
        params.setMarginStart(dp(start));
        row.addView(view, params);
    }

    View divider() {
        View line = new View(context);
        line.setBackgroundColor(outline);
        line.setLayoutParams(new LinearLayout.LayoutParams(MATCH, dp(1)));
        line.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        return line;
    }

    void divider(LinearLayout layout, int topMargin) {
        View line = divider();
        ((LinearLayout.LayoutParams) line.getLayoutParams()).topMargin = dp(topMargin);
        layout.addView(line);
    }

    ScrollView scroll(LinearLayout content) {
        ScrollView scroll = new ScrollView(context);
        scroll.setFillViewport(true);
        scroll.addView(content, new ScrollView.LayoutParams(MATCH, WRAP));
        return scroll;
    }

    TextView label(String value, float size, int color) {
        TextView view = new TextView(context);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    TextView heading(String value, float size) {
        TextView view = label(value, size, text);
        view.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        if (android.os.Build.VERSION.SDK_INT >= 28) view.setAccessibilityHeading(true);
        return view;
    }

    EditText editor(String hint, int maxUnits) {
        EditText field = new EditText(context);
        field.setTextSize(16);
        field.setTextColor(text);
        field.setHintTextColor(secondary);
        field.setHint(hint);
        GradientDrawable focused = shape(background, accent, 16);
        android.graphics.drawable.StateListDrawable frame = new android.graphics.drawable.StateListDrawable();
        frame.addState(new int[]{android.R.attr.state_focused}, focused);
        frame.addState(new int[0], shape(background, outline, 16));
        field.setBackground(frame);
        field.setHighlightColor(tinted);
        field.setSaveEnabled(false);
        field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        field.setFilters(new android.text.InputFilter[]{
                new android.text.InputFilter.LengthFilter(maxUnits),
        });
        pad(field, 12, 10, 12, 10);
        return field;
    }

    Button button(String title, boolean primary) {
        Button button = new Button(context);
        button.setText(title);
        button.setAllCaps(false);
        button.setTextSize(14);
        button.setMinHeight(dp(48));
        button.setMinimumHeight(dp(48));
        button.setMinWidth(dp(48));
        button.setMinimumWidth(dp(48));
        button.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        button.setTextColor(primary ? onAccent : accent);
        button.setStateListAnimator(null);
        button.setBackground(touch(primary ? accent : raised, 0, 12));
        pad(button, 14, 6, 14, 6);
        return button;
    }

    /** The agent's own mark, or its first letter when there is none. */
    View agentMark(String agentId, String label, int size) {
        int drawing = switch (agentId) {
            case "claude" -> R.drawable.agent_claude;
            case "codex" -> R.drawable.agent_codex;
            case "grok" -> R.drawable.agent_grok;
            default -> 0;
        };
        View mark;
        if (drawing == 0) {
            TextView letter = heading(label.isEmpty() ? "?" : label.substring(0, label.offsetByCodePoints(0, 1)), 14);
            letter.setGravity(Gravity.CENTER);
            if (android.os.Build.VERSION.SDK_INT >= 28) letter.setAccessibilityHeading(false);
            mark = letter;
        } else {
            android.widget.ImageView image = new android.widget.ImageView(context);
            image.setImageResource(drawing);
            image.setColorFilter("claude".equals(agentId) ? 0xFFD97757 : text);
            mark = image;
        }
        mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        mark.setLayoutParams(new LinearLayout.LayoutParams(dp(size), dp(size)));
        return mark;
    }

    /** A titled block of settings. Rows added to it are separated by hairlines. */
    LinearLayout group(LinearLayout page, String title) {
        if (!title.isEmpty()) {
            TextView heading = heading(title, 13);
            heading.setTextColor(secondary);
            pad(heading, 16, 0, 16, 0);
            add(page, heading, 24);
        }
        LinearLayout group = column();
        group.setBackground(shape(surface, 0, 12));
        group.setClipToOutline(true);
        GradientDrawable line = new GradientDrawable();
        line.setColor(outline);
        line.setSize(0, Math.max(1, dp(0.5f)));
        group.setDividerDrawable(new InsetDrawable(line, dp(16), 0, 0, 0));
        group.setShowDividers(LinearLayout.SHOW_DIVIDER_MIDDLE);
        add(page, group, title.isEmpty() ? 16 : 8);
        return group;
    }

    /** One line of a group: a title, an optional summary below it, and a value or a control at the end. */
    final class Row extends LinearLayout {
        final TextView title;
        final TextView summary;
        final TextView value;

        private Row(String name, boolean opens) {
            super(OperatorUi.this.context);
            setGravity(Gravity.CENTER_VERTICAL);
            setMinimumHeight(dp(56));
            pad(this, 16, 10, opens ? 10 : 16, 10);
            LinearLayout words = column();
            title = label(name, 16, text);
            summary = label("", 13, secondary);
            summary.setLineSpacing(dp(2), 1);
            OperatorUi.this.add(words, title, 0);
            OperatorUi.this.add(words, summary, 3);
            addView(words, new LayoutParams(0, WRAP, 1));
            value = label("", 15, secondary);
            value.setSingleLine();
            action(this, value, 12);
            summary.setVisibility(GONE);
            value.setVisibility(GONE);
            if (opens) {
                setFocusable(true);
                setBackground(touch(0, 0, 0));
                addView(icon(Icon.CHEVRON, secondary, 0, 24));
            }
        }

        Row summary(String words) {
            if (!android.text.TextUtils.equals(summary.getText(), words)) summary.setText(words);
            summary.setVisibility(words.isEmpty() ? GONE : VISIBLE);
            return this;
        }

        Row mark(View mark) {
            ((LayoutParams) mark.getLayoutParams()).setMarginEnd(dp(12));
            addView(mark, 0);
            return this;
        }

        Row value(String words) {
            value.setText(words);
            value.setVisibility(words.isEmpty() ? GONE : VISIBLE);
            return this;
        }
    }

    Row openRow(LinearLayout group, String title, Runnable open) {
        Row row = new Row(title, true);
        row.setOnClickListener(view -> open.run());
        row.setAccessibilityDelegate(new View.AccessibilityDelegate() {
            @Override
            public void onInitializeAccessibilityNodeInfo(View host, android.view.accessibility.AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(host, info);
                info.setClassName(Button.class.getName());
            }
        });
        add(group, row, 0);
        return row;
    }

    /** A row whose whole width toggles its switch. The switch carries the name for screen readers. */
    Row switchRow(LinearLayout group, String title, android.widget.Switch control) {
        Row row = new Row(title, false);
        control.setContentDescription(title);
        row.title.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        control.setMinHeight(dp(36));
        action(row, control, 12);
        row.setBackground(touch(0, 0, 0));
        row.setOnClickListener(view -> control.toggle());
        row.setFocusable(false);
        add(group, row, 0);
        return row;
    }

    enum Icon { MENU, CLOSE, BACK, ADD, COMPOSE, CHECK, COMPUTER, CHEVRON, CHEVRON_UP, CHEVRON_DOWN, ATTACHMENT, SEND, ARROW_DOWN, STOP, NOTICE, TERMINAL, SETTINGS }

    View icon(Icon icon, int color, int fill, int size) {
        android.widget.ImageView view = new android.widget.ImageView(context);
        view.setImageDrawable(new NavigationIcon(icon, color));
        view.setScaleType(android.widget.ImageView.ScaleType.CENTER);
        view.setBackground(shape(fill, 0, 14));
        view.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        view.setLayoutParams(new LinearLayout.LayoutParams(dp(size), dp(size)));
        return view;
    }

    void startIcon(Button button, Icon icon, int color) {
        button.setCompoundDrawablesRelativeWithIntrinsicBounds(new NavigationIcon(icon, color), null, null, null);
        button.setCompoundDrawablePadding(dp(8));
    }

    void endIcon(Button button, Icon icon, int color) {
        button.setCompoundDrawablesRelativeWithIntrinsicBounds(null, null, new NavigationIcon(icon, color), null);
        button.setCompoundDrawablePadding(dp(8));
    }

    ImageButton iconButton(Icon icon, String label) {
        return iconButton(icon, label, surface, text);
    }

    ImageButton iconButton(Icon icon, String label, int fill, int foreground) {
        ImageButton button = new ImageButton(context);
        button.setContentDescription(label);
        button.setMinimumHeight(dp(48));
        button.setMinimumWidth(dp(48));
        button.setBackground(touch(fill, 0, 14));
        button.setImageDrawable(new NavigationIcon(icon, foreground));
        return button;
    }

    ImageButton composerAction(Icon icon, String label, int fill, int foreground) {
        ImageButton button = iconButton(icon, label, 0, foreground);
        button.setBackground(new InsetDrawable(touch(fill, 0, 24), dp(7)));
        button.setPadding(0, 0, 0, 0);
        button.setScaleType(android.widget.ImageView.ScaleType.CENTER);
        button.setTooltipText(label);
        return button;
    }

    private final class NavigationIcon extends Drawable {
        private final Icon icon;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

        NavigationIcon(Icon icon, int color) {
            this.icon = icon;
            paint.setColor(color);
            paint.setStrokeWidth(1.8f);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeJoin(Paint.Join.ROUND);
            paint.setStrokeCap(Paint.Cap.ROUND);
        }

        @Override
        public int getIntrinsicWidth() {
            return dp(24);
        }

        @Override
        public int getIntrinsicHeight() {
            return dp(24);
        }

        @Override
        public void draw(Canvas canvas) {
            canvas.save();
            canvas.translate(getBounds().left, getBounds().top);
            canvas.scale(getBounds().width() / 24f, getBounds().height() / 24f);
            switch (icon) {
                case MENU:
                    canvas.drawLine(4, 7, 20, 7, paint);
                    canvas.drawLine(4, 12, 17, 12, paint);
                    canvas.drawLine(4, 17, 13, 17, paint);
                    break;
                case CLOSE:
                    canvas.drawLine(6, 6, 18, 18, paint);
                    canvas.drawLine(18, 6, 6, 18, paint);
                    break;
                case BACK:
                    canvas.drawLine(5, 12, 19, 12, paint);
                    canvas.drawLine(5, 12, 11, 6, paint);
                    canvas.drawLine(5, 12, 11, 18, paint);
                    break;
                case ADD:
                    canvas.drawLine(5, 12, 19, 12, paint);
                    canvas.drawLine(12, 5, 12, 19, paint);
                    break;
                case COMPOSE:
                    android.graphics.Path page = new android.graphics.Path();
                    page.moveTo(11, 5);
                    page.lineTo(6, 5);
                    page.quadTo(4, 5, 4, 7);
                    page.lineTo(4, 18);
                    page.quadTo(4, 20, 6, 20);
                    page.lineTo(17, 20);
                    page.quadTo(19, 20, 19, 18);
                    page.lineTo(19, 13);
                    canvas.drawPath(page, paint);
                    android.graphics.Path pencil = new android.graphics.Path();
                    pencil.moveTo(10, 14);
                    pencil.lineTo(11, 10);
                    pencil.lineTo(18, 3);
                    pencil.lineTo(21, 6);
                    pencil.lineTo(14, 13);
                    pencil.close();
                    canvas.drawPath(pencil, paint);
                    break;
                case CHECK:
                    canvas.drawLine(5, 12, 10, 17, paint);
                    canvas.drawLine(10, 17, 19, 7, paint);
                    break;
                case COMPUTER:
                    canvas.drawRoundRect(3, 4, 21, 16, 2, 2, paint);
                    canvas.drawLine(12, 16, 12, 20, paint);
                    canvas.drawLine(8, 20, 16, 20, paint);
                    break;
                case CHEVRON:
                    canvas.drawLine(10, 6, 16, 12, paint);
                    canvas.drawLine(16, 12, 10, 18, paint);
                    break;
                case CHEVRON_UP:
                    canvas.drawLine(6, 14, 12, 8, paint);
                    canvas.drawLine(12, 8, 18, 14, paint);
                    break;
                case CHEVRON_DOWN:
                    canvas.drawLine(6, 10, 12, 16, paint);
                    canvas.drawLine(12, 16, 18, 10, paint);
                    break;
                case ATTACHMENT:
                    android.graphics.Path clip = new android.graphics.Path();
                    clip.moveTo(8, 13);
                    clip.lineTo(14.5f, 6.5f);
                    clip.cubicTo(16.5f, 4.5f, 19.5f, 7.5f, 17.5f, 9.5f);
                    clip.lineTo(9.5f, 17.5f);
                    clip.cubicTo(6.2f, 20.8f, 1.2f, 15.8f, 4.5f, 12.5f);
                    clip.lineTo(13.5f, 3.5f);
                    clip.cubicTo(18.2f, -1.2f, 25.2f, 5.8f, 20.5f, 10.5f);
                    clip.lineTo(11.5f, 19.5f);
                    canvas.drawPath(clip, paint);
                    break;
                case SEND:
                    canvas.drawLine(12, 19, 12, 5, paint);
                    canvas.drawLine(6, 11, 12, 5, paint);
                    canvas.drawLine(12, 5, 18, 11, paint);
                    break;
                case ARROW_DOWN:
                    canvas.drawLine(12, 5, 12, 19, paint);
                    canvas.drawLine(6, 13, 12, 19, paint);
                    canvas.drawLine(12, 19, 18, 13, paint);
                    break;
                case STOP:
                    canvas.drawRoundRect(6, 6, 18, 18, 2, 2, paint);
                    break;
                case NOTICE:
                    canvas.drawCircle(12, 12, 9, paint);
                    canvas.drawLine(12, 11, 12, 16, paint);
                    canvas.drawLine(12, 8, 12, 8.1f, paint);
                    break;
                case TERMINAL:
                    canvas.drawRoundRect(2, 4, 22, 20, 3, 3, paint);
                    canvas.drawLine(6, 9, 9, 12, paint);
                    canvas.drawLine(9, 12, 6, 15, paint);
                    canvas.drawLine(12, 15, 17, 15, paint);
                    break;
                case SETTINGS:
                    for (int line = 7; line <= 17; line += 5) {
                        int knob = line == 12 ? 15 : 9;
                        canvas.drawLine(4, line, knob - 2, line, paint);
                        canvas.drawCircle(knob, line, 2, paint);
                        canvas.drawLine(knob + 2, line, 20, line, paint);
                    }
                    break;
            }
            canvas.restore();
        }

        @Override
        public void setAlpha(int alpha) {
            paint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter filter) {
            paint.setColorFilter(filter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }

    void enable(View view, boolean enabled) {
        view.setEnabled(enabled);
        view.setAlpha(enabled ? 1 : 0.54f);
    }

    static boolean animationsEnabled() {
        return ValueAnimator.areAnimatorsEnabled();
    }

    void enter(View view, int x, int y, float alpha, int duration) {
        view.animate().cancel();
        view.setTranslationX(0);
        view.setTranslationY(0);
        view.setAlpha(1);
        if (!animationsEnabled()) return;
        view.setTranslationX(dp(x));
        view.setTranslationY(dp(y));
        view.setAlpha(alpha);
        view.animate().translationX(0).translationY(0).alpha(1).setDuration(duration)
                .setInterpolator(new PathInterpolator(0.2f, 0f, 0f, 1f)).start();
    }

    GradientDrawable shape(int fill, int border, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        shape.setCornerRadius(dp(radius));
        if (border != 0) shape.setStroke(dp(1), border);
        return shape;
    }

    RippleDrawable touch(int fill, int border, int radius) {
        return new RippleDrawable(new ColorStateList(
                new int[][]{{android.R.attr.state_focused}, {}},
                new int[]{dark ? 0x458AB0FF : 0x382458D3, dark ? 0x24FFFFFF : 0x14000000}),
                shape(fill, border, radius), shape(Color.WHITE, 0, radius));
    }

    static String string(JSONObject object, String key) {
        if (object == null) return "";
        Object value = object.opt(key);
        return value instanceof String ? (String) value : "";
    }

    static JSONArray array(JSONObject object, String key) {
        JSONArray items = object == null ? null : object.optJSONArray(key);
        return items == null ? new JSONArray() : items;
    }

    static JSONObject put(JSONObject object, String key, Object value) {
        try {
            return object.put(key, value);
        } catch (JSONException exception) {
            throw new IllegalArgumentException("Invalid internal JSON value", exception);
        }
    }

    static String first(String value, String fallback) {
        return value.isEmpty() ? fallback : value;
    }
}
