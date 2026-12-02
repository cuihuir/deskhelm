package io.deskhelm.android;

import android.content.Context;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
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
    final int error;
    final int success;
    final int code;

    OperatorUi(Context context) {
        this.context = context;
        dark = (context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                == Configuration.UI_MODE_NIGHT_YES;
        background = color(0xFFFFFF, 0x0E0F12);
        surface = color(0xF7F7F8, 0x14161A);
        raised = color(0xEEF1F6, 0x20242B);
        outline = color(0xD8DCE4, 0x343A44);
        text = color(0x16181D, 0xE9EBF0);
        secondary = color(0x535C6B, 0xB4B9C4);
        accent = color(0x2352CE, 0xA6BDFF);
        onAccent = color(0xFFFFFF, 0x182449);
        tinted = color(0xE9EFFF, 0x202C49);
        warning = color(0x805408, 0xF1BF62);
        error = color(0xA52B2C, 0xFF9B96);
        success = color(0x1C7144, 0x75DCA2);
        code = color(0xF1F3F7, 0x0A0B0D);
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
        field.setBackground(shape(code, outline, 12));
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

    void enable(View view, boolean enabled) {
        view.setEnabled(enabled);
        view.setAlpha(enabled ? 1 : 0.54f);
    }

    GradientDrawable shape(int fill, int border, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        shape.setCornerRadius(dp(radius));
        if (border != 0) shape.setStroke(dp(1), border);
        return shape;
    }

    RippleDrawable touch(int fill, int border, int radius) {
        return new RippleDrawable(ColorStateList.valueOf(dark ? 0x33FFFFFF : 0x24000000),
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
