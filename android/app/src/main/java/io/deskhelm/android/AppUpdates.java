package io.deskhelm.android;

import android.app.Application;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import java.io.FileInputStream;
import java.io.OutputStream;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/** One process-wide check shared by the periodic job, foreground and settings. */
public final class AppUpdates extends Application {
    private static final int JOB = 801;
    private static final long INTERVAL = TimeUnit.HOURS.toMillis(12);
    private SharedPreferences prefs;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private MainActivity foreground;
    private ReleaseApk ready;
    private Intent confirmation;
    private boolean busy;
    private boolean manual;
    private boolean fetching;
    private boolean showProgress;
    private long received;
    private long total;
    private boolean reviewed;
    private boolean deferred;
    private String installedVersion = "";
    private ReleaseNotes installedNotes = ReleaseNotes.NONE;
    private boolean showInstalledNotes;
    private boolean pausedWithDraft;
    private int checking;
    // A string resource and its values, or 0; worded when it is shown.
    private int status;
    private Object[] statusValues = {};

    static AppUpdates get(Context context) {
        return (AppUpdates) context.getApplicationContext();
    }

    @Override public void onCreate() {
        super.onCreate();
        Language.refresh(this);
        prefs = getSharedPreferences("app_updates", Context.MODE_PRIVATE);
        try {
            PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), 0);
            installedVersion = info.versionName;
            installedNotes = ReleaseNotes.load(getAssets()::open, installedVersion);
            showInstalledNotes = info.lastUpdateTime > info.firstInstallTime && !installedNotes().isEmpty()
                    && !installedVersion.equals(prefs.getString("notes_seen", ""));
        } catch (PackageManager.NameNotFoundException ignored) {
            // Checking for an update does not depend on local release notes.
        }
    }

    @Override public void onConfigurationChanged(Configuration next) {
        super.onConfigurationChanged(next);
        Language.refresh(this);
    }

    String installedVersion() { return installedVersion; }
    List<String> installedNotes() { return installedNotes.in(Language.code()); }

    boolean enabled() { return prefs.getBoolean("auto", true); }
    boolean busy() { return busy; }
    boolean fetching() { return fetching; }
    boolean canInstall() { return !busy && (ready != null || confirmation != null); }
    boolean showingProgress() { return showProgress; }
    long received() { return received; }
    long total() { return total; }

    void hideProgress() {
        showProgress = false;
        if (foreground != null) foreground.refreshUpdates();
    }

    String status() {
        if (status != 0) return Language.text(status, statusValues);
        return Language.text(enabled() ? R.string.updates_auto_on : R.string.updates_auto_off);
    }

    void setEnabled(boolean enabled) {
        prefs.edit().putBoolean("auto", enabled).apply();
        schedule();
        if (!enabled && !manual) {
            checking++;
            if (confirmation != null) {
                abandon(getPackageManager().getPackageInstaller(), prefs.getInt("session", -1));
                confirmation = null;
            }
            ready = null;
            deferred = false;
            fetching = showProgress = false;
            busy = false;
            setStatus(0);
        } else if (enabled) {
            prefs.edit().remove("checked").apply();
            check(false, null);
        }
    }

    private void schedule() {
        JobScheduler scheduler = getSystemService(JobScheduler.class);
        if (!enabled()) {
            scheduler.cancel(JOB);
        } else if (scheduler.getPendingJob(JOB) == null) {
            scheduler.schedule(new JobInfo.Builder(JOB, new ComponentName(this, CheckJob.class))
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setPeriodic(INTERVAL).setPersisted(true).build());
        }
    }

    void resume(MainActivity activity) {
        foreground = activity;
        pausedWithDraft = false;
        schedule();
        activity.refreshUpdates();
        if (activity.showingUpdateDialog() || deferred) return;
        if (confirmation != null || ready != null) {
            advance();
        } else if (showInstalledNotes && !busy && safe()) {
            showInstalledNotes = false;
            prefs.edit().putString("notes_seen", installedVersion).apply();
            activity.showInstalledNotes(() -> {
                if (foreground == activity) check(false, null);
            });
        } else {
            check(false, null);
        }
        activity.refreshUpdates();
    }

    void pause(MainActivity activity) {
        if (foreground == activity) {
            pausedWithDraft = !activity.safeToUpdate();
            foreground = null;
        }
    }

    void checkNow() {
        if (fetching) {
            manual = true;
            showProgress = true;
            foreground.refreshUpdates();
            return;
        }
        if (canInstall()) {
            deferred = false;
            manual = true;
            advance();
            return;
        }
        check(true, null);
    }

    private void setStatus(int text, Object... values) {
        status = text;
        statusValues = values;
        if (foreground != null) foreground.refreshUpdates();
    }

    private void check(boolean requested, Runnable done) {
        long now = System.currentTimeMillis();
        long elapsed = now - prefs.getLong("checked", 0);
        boolean recent = elapsed >= 0 && elapsed < INTERVAL && !prefs.getBoolean("waiting", false);
        if (busy || confirmation != null || (foreground != null && foreground.showingUpdateDialog())
                || (!requested && (!enabled() || recent || ready != null))) {
            if (done != null) main.post(done);
            return;
        }
        int generation = ++checking;
        manual = requested;
        fetching = true;
        showProgress = requested;
        received = total = 0;
        reviewed = false;
        busy = true;
        ready = null;
        prefs.edit().putLong("checked", now).apply();
        setStatus(R.string.update_checking);
        worker.execute(() -> {
            ReleaseApk result = null;
            int message = R.string.update_latest;
            String again = "";
            try {
                result = ReleaseApk.latest(this, (version, bytes, size) -> main.post(() -> {
                    if (generation != checking || !fetching) return;
                    received = bytes;
                    total = size;
                    if (bytes == size) setStatus(R.string.update_verifying);
                    else setStatus(R.string.update_downloading, version);
                }));
            } catch (ReleaseApk.Limited limited) {
                message = R.string.update_limited;
                again = android.text.format.DateFormat.getTimeFormat(this).format(new java.util.Date(limited.until));
            } catch (SecurityException mismatch) {
                message = R.string.update_wrong_signature;
            } catch (Exception failed) {
                message = R.string.update_failed;
            }
            ReleaseApk apk = result;
            int text = message;
            String time = again;
            main.post(() -> {
                if (generation == checking) {
                    fetching = busy = false;
                    if (apk != null) showProgress = false;
                    ready = apk;
                    prefs.edit().putBoolean("waiting", apk != null).apply();
                    if (apk == null) {
                        manual = false;
                        if (time.isEmpty()) setStatus(text);
                        else setStatus(text, time);
                    } else {
                        setStatus(R.string.update_ready, apk.version);
                        advance();
                    }
                }
                // The single worker posts the installer handoff before this
                // barrier. Keep the background job alive until that point.
                if (done != null) worker.execute(() -> main.post(done));
            });
        });
    }

    private boolean safe() {
        return foreground == null ? !pausedWithDraft : foreground.safeToUpdate();
    }

    private void advance() {
        if (deferred || busy || (!manual && !enabled()) || (confirmation == null && ready == null)) return;
        if (!safe()) {
            setStatus(R.string.update_paused);
            return;
        }
        if (confirmation != null) {
            if (foreground == null) return;
            Intent prompt = confirmation;
            confirmation = null;
            try {
                foreground.startActivity(prompt);
                busy = true;
                setStatus(R.string.update_confirm);
            } catch (RuntimeException unavailable) {
                abandon(getPackageManager().getPackageInstaller(), prefs.getInt("session", -1));
                finishUpdate(R.string.update_no_installer);
            }
            return;
        }
        boolean needsPermission = !getPackageManager().canRequestPackageInstalls();
        if (needsPermission || (manual && !reviewed)) {
            if (foreground == null || foreground.showingUpdateDialog()) return;
            if (reviewed) {
                deferInstall(R.string.update_permission_missing);
                return;
            }
            if (needsPermission) setStatus(R.string.update_permission_needed);
            foreground.offerUpdate(ready, needsPermission, () -> {
                reviewed = true;
                if (!needsPermission) {
                    advance();
                    return;
                }
                try {
                    if (foreground != null) foreground.startActivity(new Intent(
                            Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
                } catch (RuntimeException unavailable) {
                    finishUpdate(R.string.update_permission_settings);
                }
            }, () -> deferInstall(R.string.update_later));
            return;
        }
        if (foreground == null && Build.VERSION.SDK_INT < 31) return;
        busy = true;
        showProgress = manual;
        setStatus(R.string.update_installing, ready.version);
        ReleaseApk apk = ready;
        int generation = checking;
        boolean previewed = reviewed;
        boolean requireConfirmation = manual;
        worker.execute(() -> prepare(apk, generation, previewed, requireConfirmation));
    }

    private void prepare(ReleaseApk apk, int generation, boolean previewed, boolean requireConfirmation) {
        PackageInstaller installer = getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params =
                new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(getPackageName());
        params.setSize(apk.size);
        if (Build.VERSION.SDK_INT >= 31) {
            params.setRequireUserAction(requireConfirmation
                    ? PackageInstaller.SessionParams.USER_ACTION_REQUIRED
                    : PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        }
        int id = -1;
        try {
            id = installer.createSession(params);
            try (PackageInstaller.Session session = installer.openSession(id);
                 FileInputStream in = new FileInputStream(apk.file);
                 OutputStream out = session.openWrite("base.apk", 0, apk.size)) {
                ReleaseApk.copyVerified(in, out, apk.size, apk.sha256);
                session.fsync(out);
            }
            // Installation can replace our process before an asynchronous edit reaches disk.
            if (previewed) prefs.edit().putString("notes_seen", apk.version).commit();
            int sessionId = id;
            main.post(() -> commit(installer, sessionId, generation));
        } catch (Exception failed) {
            if (id != -1) abandon(installer, id);
            main.post(() -> {
                if (generation == checking) finishUpdate(R.string.update_prepare_failed);
            });
        }
    }

    private void commit(PackageInstaller installer, int id, int generation) {
        if (generation != checking || !safe() || (!manual && !enabled())) {
            abandon(installer, id);
            if (generation == checking) {
                busy = showProgress = false;
                setStatus(R.string.update_paused_short);
            }
            return;
        }
        try (PackageInstaller.Session session = installer.openSession(id)) {
            Intent callback = new Intent(this, InstallResult.class);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 31) flags |= PendingIntent.FLAG_MUTABLE;
            PendingIntent result = PendingIntent.getBroadcast(this, id, callback, flags);
            prefs.edit().putInt("session", id).putBoolean("waiting", false).apply();
            session.commit(result.getIntentSender());
        } catch (Exception failed) {
            abandon(installer, id);
            finishUpdate(R.string.update_refused);
        }
    }

    private static void abandon(PackageInstaller installer, int id) {
        try {
            installer.abandonSession(id);
        } catch (RuntimeException ignored) {
            // Android may already have discarded the session.
        }
    }

    private void deferInstall(int text) {
        if (ready == null || !ready.file.isFile()) {
            finishUpdate(R.string.update_package_missing);
            return;
        }
        prefs.edit().remove("session").putBoolean("waiting", false).apply();
        confirmation = null;
        deferred = true;
        reviewed = busy = showProgress = false;
        setStatus(text);
    }

    private void finishUpdate(int text) {
        deferred = false;
        prefs.edit().remove("session").putBoolean("waiting", false).apply();
        busy = showProgress = false;
        manual = false;
        ready = null;
        confirmation = null;
        setStatus(text);
    }

    @SuppressWarnings("deprecation")
    private void result(Intent intent) {
        int id = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1);
        if (id < 0 || prefs.getInt("session", -1) != id) return;
        int code = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (code == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            confirmation = intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirmation != null) {
                busy = showProgress = false;
                prefs.edit().putBoolean("waiting", true).apply();
                setStatus(R.string.update_waiting_confirm);
                advance();
                return;
            }
        }
        if (code == PackageInstaller.STATUS_SUCCESS) {
            finishUpdate(R.string.update_done);
        } else if (code == PackageInstaller.STATUS_FAILURE_ABORTED) {
            deferInstall(R.string.update_aborted);
        } else {
            deferInstall(R.string.update_install_failed);
        }
    }

    public static final class InstallResult extends BroadcastReceiver {
        @Override public void onReceive(Context context, Intent intent) {
            get(context).result(intent);
        }
    }

    public static final class CheckJob extends JobService {
        private JobParameters active;
        @Override public boolean onStartJob(JobParameters params) {
            active = params;
            get(this).check(false, () -> {
                if (active == params) {
                    active = null;
                    jobFinished(params, false);
                }
            });
            return true;
        }
        @Override public boolean onStopJob(JobParameters params) {
            active = null;
            return false;
        }
    }
}
