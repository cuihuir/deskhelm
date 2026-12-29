package io.deskhelm.android;

import static io.deskhelm.android.Language.text;

import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Shows, with drawings of the system's own page, how to let the app run in the background (ADR 0076). */
final class BackgroundGuide {
    private final OperatorUi ui;

    private BackgroundGuide(OperatorUi ui) {
        this.ui = ui;
    }

    static AlertDialog show(AlertDialog.Builder builder, OperatorUi ui) {
        Context context = ui.context;
        return builder.setTitle(text(R.string.guide_title))
                .setView(new BackgroundGuide(ui).content())
                .setPositiveButton(text(R.string.open_settings), (dialog, which) -> open(context))
                .setNegativeButton(text(R.string.later), null)
                .show();
    }

    private static void open(Context context) {
        try {
            context.startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.fromParts("package", context.getPackageName(), null)));
        } catch (ActivityNotFoundException missing) {
            context.startActivity(new Intent(Settings.ACTION_SETTINGS));
        }
    }

    private View content() {
        LinearLayout body = ui.column();
        ui.pad(body, 24, 8, 24, 8);
        ui.add(body, ui.label(text(R.string.guide_intro), 14, ui.secondary), 0);
        // Checked on HyperOS 4: both entries are on the page that "去设置" opens.
        if ("xiaomi".equalsIgnoreCase(Build.MANUFACTURER)) {
            step(body, text(R.string.guide_autostart_step), row(text(R.string.guide_battery_saver), "›", false), row(text(R.string.guide_autostart), null, true));
            step(body, text(R.string.guide_battery_saver_step), row(text(R.string.guide_battery_saver), "›", true), row(text(R.string.guide_no_restrictions), "✓", true));
        } else {
            step(body, text(R.string.guide_battery_step), row(text(R.string.notifications), "›", false), row(text(R.string.guide_battery), "›", true));
            step(body, text(R.string.guide_unrestricted_step), row(text(R.string.guide_unrestricted), "✓", true), row(text(R.string.guide_optimized), "", false));
            ui.add(body, ui.label(text(R.string.guide_note), 14, ui.secondary), 12);
        }
        return ui.scroll(body);
    }

    private void step(LinearLayout body, String text, View... rows) {
        ui.add(body, ui.heading(text, 15), 16);
        LinearLayout picture = ui.column();
        picture.setBackground(ui.shape(ui.surface, ui.outline, 14));
        ui.pad(picture, 6, 6, 6, 6);
        // The step says the same in words.
        picture.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        for (View row : rows) ui.add(picture, row, 0);
        ui.add(body, picture, 8);
    }

    /** One line of the system page. Without a mark it ends in a switch that is on. */
    private View row(String title, String mark, boolean target) {
        LinearLayout row = ui.row();
        ui.pad(row, 12, 10, 12, 10);
        if (target) row.setBackground(ui.shape(ui.tinted, ui.accent, 10));
        TextView name = ui.label(title, 15, target ? ui.text : ui.secondary);
        row.addView(name, new LinearLayout.LayoutParams(0, OperatorUi.WRAP, 1));
        if (mark == null) {
            FrameLayout toggle = new FrameLayout(ui.context);
            toggle.setBackground(ui.shape(ui.accent, 0, 11));
            View knob = new View(ui.context);
            knob.setBackground(ui.shape(ui.onAccent, 0, 8));
            FrameLayout.LayoutParams place = new FrameLayout.LayoutParams(ui.dp(16), ui.dp(16), Gravity.CENTER_VERTICAL | Gravity.END);
            place.setMarginEnd(ui.dp(3));
            toggle.addView(knob, place);
            row.addView(toggle, new LinearLayout.LayoutParams(ui.dp(40), ui.dp(22)));
        } else {
            row.addView(ui.label(mark, 16, target ? ui.accent : ui.secondary));
        }
        return row;
    }
}
