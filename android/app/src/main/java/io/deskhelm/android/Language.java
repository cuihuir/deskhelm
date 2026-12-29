package io.deskhelm.android;

import android.content.Context;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.os.LocaleList;
import java.util.Locale;

/** The interface language of this phone, and the app's own text in it (ADR 0082). */
enum Language {
    SYSTEM("system", R.string.language_system),
    CHINESE("zh", R.string.language_chinese),
    ENGLISH("en", R.string.language_english);

    final String key;
    final int label;
    // Services, receivers and background jobs have no Activity whose resources follow the choice.
    private static volatile Resources words;
    private static String current = "";

    Language(String key, int label) {
        this.key = key;
        this.label = label;
    }

    static Language read(Context context) {
        String saved = context.getSharedPreferences("display", Context.MODE_PRIVATE).getString("language", "");
        for (Language option : values()) {
            if (option.key.equals(saved)) return option;
        }
        return SYSTEM;
    }

    void save(Context context) {
        context.getSharedPreferences("display", Context.MODE_PRIVATE).edit().putString("language", key).apply();
        refresh(context);
    }

    /** The resolved language, zh or en. */
    static String code() {
        return current;
    }

    static String text(int id, Object... values) {
        return values.length == 0 ? words.getString(id) : words.getString(id, values);
    }

    static String count(int id, int quantity, Object... values) {
        return words.getQuantityString(id, quantity, values);
    }

    /** Any Chinese system shows Simplified Chinese and any other system English. */
    private static Locale locale(Context context) {
        Language choice = read(context);
        Locale system = LocaleList.getDefault().get(0);
        String code = choice == SYSTEM ? system.getLanguage() : choice.key;
        if ("zh".equals(code)) return Locale.SIMPLIFIED_CHINESE;
        return "en".equals(system.getLanguage()) ? system : Locale.ENGLISH;
    }

    static void apply(Context context, Configuration override) {
        override.setLocales(new LocaleList(locale(context)));
    }

    /** Follows a new choice or a new system language. */
    static void refresh(Context context) {
        Configuration override = new Configuration();
        apply(context, override);
        Locale next = override.getLocales().get(0);
        Resources shown = words;
        if (shown != null && next.equals(shown.getConfiguration().getLocales().get(0))) return;
        Context app = context.getApplicationContext();
        words = app.createConfigurationContext(override).getResources();
        String code = "zh".equals(next.getLanguage()) ? "zh" : "en";
        if (code.equals(current)) return;
        boolean switched = !current.isEmpty();
        current = code;
        OperatorWire.language = code;
        SessionAlerts.renameChannels(app);
        if (switched) MainActivity.State.languageChanged();
    }
}
