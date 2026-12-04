package io.deskhelm.android;

import android.content.Context;
import android.content.res.Configuration;

enum Appearance {
    SYSTEM("system", R.string.appearance_system, Configuration.UI_MODE_NIGHT_UNDEFINED),
    LIGHT("light", R.string.appearance_light, Configuration.UI_MODE_NIGHT_NO),
    DARK("dark", R.string.appearance_dark, Configuration.UI_MODE_NIGHT_YES);

    final String key;
    final int label;
    private final int night;

    Appearance(String key, int label, int night) {
        this.key = key;
        this.label = label;
        this.night = night;
    }

    static Appearance read(Context context) {
        String saved = context.getSharedPreferences("display", Context.MODE_PRIVATE).getString("appearance", "");
        for (Appearance option : values()) {
            if (option.key.equals(saved)) return option;
        }
        return SYSTEM;
    }

    void save(Context context) {
        context.getSharedPreferences("display", Context.MODE_PRIVATE).edit().putString("appearance", key).apply();
    }

    static Context forActivity(Context base) {
        Appearance choice = read(base);
        if (choice == SYSTEM) return base;
        Configuration override = new Configuration();
        override.uiMode = choice.night;
        return base.createConfigurationContext(override);
    }
}
