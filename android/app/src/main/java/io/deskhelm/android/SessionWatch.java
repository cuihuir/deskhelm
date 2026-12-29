package io.deskhelm.android;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.net.Network;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

/** Holds the operator connection while the app is out of sight, if the user asked for it (ADR 0076). */
public final class SessionWatch extends Service {
    private static final String STOP = "io.deskhelm.android.STOP_WATCHING";
    private final Handler main = new Handler(Looper.getMainLooper());
    private MainActivity.State state;
    private ConnectivityManager.NetworkCallback network;
    private String shown = "";

    static boolean enabled(Context context) {
        return context.getSharedPreferences("notifications", MODE_PRIVATE).getBoolean("watch", false);
    }

    /** The user turned it on, but Android did not allow notifications then. */
    static boolean wanted(Context context) {
        return context.getSharedPreferences("notifications", MODE_PRIVATE).getBoolean("wanted", false);
    }

    static void want(Context context) {
        context.getSharedPreferences("notifications", MODE_PRIVATE).edit().putBoolean("wanted", true).apply();
    }

    static boolean allowed(Context context) {
        return context.getSystemService(NotificationManager.class).areNotificationsEnabled();
    }

    static void setEnabled(Context context, boolean enabled) {
        context.getSharedPreferences("notifications", MODE_PRIVATE).edit()
                .putBoolean("watch", enabled).remove("wanted").apply();
        if (enabled) start(context);
        else context.stopService(new Intent(context, SessionWatch.class));
    }

    /** The app came to the front, perhaps from the system's notification settings. */
    static void resume(Context context) {
        if (!enabled(context) && wanted(context) && allowed(context)) setEnabled(context, true);
        else start(context);
    }

    static void start(Context context) {
        if (!enabled(context)) return;
        try {
            context.startForegroundService(new Intent(context, SessionWatch.class));
        } catch (IllegalStateException | SecurityException refused) {
            // Android can refuse a start from the background; opening the app starts it again.
        }
    }

    @Override public IBinder onBind(Intent intent) {
        return null;
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && STOP.equals(intent.getAction())) {
            setEnabled(this, false);
            return START_NOT_STICKY;
        }
        if (state == null) {
            SessionAlerts.channels(this);
            state = MainActivity.State.shared(this);
        }
        try {
            // Every startForegroundService call has to be answered.
            Notification status = status();
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(SessionAlerts.WATCH_ID, status, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else startForeground(SessionAlerts.WATCH_ID, status);
        } catch (IllegalStateException | SecurityException refused) {
            stopSelf();
            return START_NOT_STICKY;
        }
        state.watch(this);
        if (network == null) {
            network = new ConnectivityManager.NetworkCallback() {
                @Override public void onAvailable(Network available) {
                    main.post(() -> {
                        if (state != null && !state.view.ready) state.client.reconnect();
                    });
                }
            };
            getSystemService(ConnectivityManager.class).registerDefaultNetworkCallback(network);
        }
        return START_STICKY;
    }

    void update() {
        String text = state.watchStatus();
        if (text.equals(shown)) return;
        getSystemService(NotificationManager.class).notify(SessionAlerts.WATCH_ID, status());
    }

    private Notification status() {
        shown = state.watchStatus();
        return SessionAlerts.watching(this, shown, new Intent(this, SessionWatch.class).setAction(STOP));
    }

    @Override public void onDestroy() {
        if (network != null) getSystemService(ConnectivityManager.class).unregisterNetworkCallback(network);
        network = null;
        if (state != null) state.unwatch(this);
        state = null;
        super.onDestroy();
    }

    /** A decision taken on a notification. The Bridge checks it again by its approval id. */
    public static final class Decision extends BroadcastReceiver {
        @Override public void onReceive(Context context, Intent intent) {
            MainActivity.State.decide(context, intent);
        }
    }

    /** Watching goes on after a restart of the phone or an update of the app. */
    public static final class Boot extends BroadcastReceiver {
        @Override public void onReceive(Context context, Intent intent) {
            if (Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())
                    || Intent.ACTION_MY_PACKAGE_REPLACED.equals(intent.getAction())) start(context);
        }
    }
}
