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
    private ReleaseApk.Offer offer;
    private ReleaseApk ready;
    private Intent confirmation;
    private boolean busy;
    private boolean manual;
    private boolean fetching;
    private boolean showProgress;
    private long received;
    private long total;
    private boolean askedPermission;
    private boolean deferred;
    private String installedVersion = "";
    private ReleaseNotes installedNotes = ReleaseNotes.NONE;
    private boolean showInstalledNotes;
    private boolean pausedWithDraft;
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
    boolean canReview() { return !busy && offer != null; }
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
        if (enabled) {
            prefs.edit().remove("checked").apply();
            check(false, null);
        } else if (!busy && offer == null && ready == null && confirmation == null) {
            setStatus(0);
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
            propose(false);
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
            // A check already running answers this request too.
            manual = true;
            showProgress = true;
            foreground.refreshUpdates();
            return;
        }
        if (canInstall()) {
            deferred = false;
            advance();
            return;
        }
        if (offer != null) propose(true);
        else check(true, null);
    }

    private void setStatus(int text, Object... values) {
        status = text;
        statusValues = values;
        if (foreground != null) foreground.refreshUpdates();
    }

    /** Asks for a newer version and shows what it changes. Only the user's answer downloads it. */
    private void check(boolean requested, Runnable done) {
        long now = System.currentTimeMillis();
        long elapsed = now - prefs.getLong("checked", 0);
        // An offer lost with its process before it was answered is asked for again.
        boolean lost = offer == null && prefs.getBoolean("waiting", false);
        boolean recent = elapsed >= 0 && elapsed < INTERVAL && !lost;
        if (busy || ready != null || confirmation != null || (foreground != null && foreground.showingUpdateDialog())
                || (!requested && (!enabled() || recent))) {
            if (done != null) main.post(done);
            return;
        }
        manual = requested;
        fetching = busy = true;
        showProgress = requested;
        received = total = 0;
        prefs.edit().putLong("checked", now).apply();
        setStatus(R.string.update_checking);
        worker.execute(() -> {
            ReleaseApk.Offer found = null;
            Exception failure = null;
            try {
                found = ReleaseApk.latest(this);
            } catch (Exception failed) {
                failure = failed;
            }
            ReleaseApk.Offer result = found;
            Exception error = failure;
            main.post(() -> {
                fetching = busy = false;
                if (error == null) {
                    offer = result;
                    prefs.edit().putBoolean("waiting", result != null && !declined(result)).apply();
                }
                if (offer != null) {
                    showProgress = false;
                    setStatus(R.string.update_available, offer.version);
                    propose(manual);
                } else if (error != null) {
                    explain(error);
                } else {
                    setStatus(R.string.update_latest);
                }
                manual = false;
                if (done != null) done.run();
            });
        });
    }

    private boolean declined(ReleaseApk.Offer offer) {
        return offer.version.equals(prefs.getString("declined", ""));
    }

    /** Shows an offer. Without a request it interrupts nobody's work and asks once per version. */
    private void propose(boolean requested) {
        if (offer == null || busy || foreground == null || foreground.showingUpdateDialog()
                || (!requested && (!enabled() || declined(offer) || !safe()))) return;
        ReleaseApk.Offer shown = offer;
        foreground.offerUpdate(shown, () -> download(shown), () ->
                prefs.edit().putString("declined", shown.version).putBoolean("waiting", false).apply());
    }

    private void download(ReleaseApk.Offer accepted) {
        if (busy) return;
        if (!safe()) {
            setStatus(R.string.update_paused);
            return;
        }
        fetching = busy = showProgress = true;
        askedPermission = deferred = false;
        received = total = 0;
        setStatus(R.string.update_downloading, accepted.version);
        worker.execute(() -> {
            ReleaseApk result = null;
            Exception failure = null;
            try {
                result = ReleaseApk.download(this, accepted, bytes -> main.post(() -> {
                    received = bytes;
                    total = accepted.size;
                    if (bytes == accepted.size) setStatus(R.string.update_verifying);
                    else setStatus(R.string.update_downloading, accepted.version);
                }));
            } catch (Exception failed) {
                failure = failed;
            }
            ReleaseApk apk = result;
            Exception error = failure;
            main.post(() -> {
                fetching = busy = false;
                if (error != null) {
                    explain(error);
                    return;
                }
                offer = null;
                ready = apk;
                prefs.edit().putBoolean("waiting", apk != null).apply();
                if (apk == null) {
                    setStatus(R.string.update_latest);
                } else {
                    showProgress = false;
                    setStatus(R.string.update_ready, apk.version);
                    advance();
                }
            });
        });
    }

    private void explain(Exception error) {
        if (error instanceof ReleaseApk.Limited) {
            setStatus(R.string.update_limited, android.text.format.DateFormat.getTimeFormat(this)
                    .format(new java.util.Date(((ReleaseApk.Limited) error).until)));
        } else {
            setStatus(error instanceof SecurityException ? R.string.update_wrong_signature : R.string.update_failed);
        }
    }

    private boolean safe() {
        return foreground == null ? !pausedWithDraft : foreground.safeToUpdate();
    }

    /** Continues an update the user accepted. */
    private void advance() {
        if (deferred || busy || (confirmation == null && ready == null)) return;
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
        if (foreground == null) return;
        if (!getPackageManager().canRequestPackageInstalls()) {
            if (foreground.showingUpdateDialog()) return;
            if (askedPermission) {
                deferInstall(R.string.update_permission_missing);
                return;
            }
            setStatus(R.string.update_permission_needed);
            foreground.askInstallPermission(ready.version, () -> {
                askedPermission = true;
                try {
                    if (foreground != null) foreground.startActivity(new Intent(
                            Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
                } catch (RuntimeException unavailable) {
                    finishUpdate(R.string.update_permission_settings);
                }
            }, () -> deferInstall(R.string.update_later));
            return;
        }
        busy = showProgress = true;
        setStatus(R.string.update_installing, ready.version);
        ReleaseApk apk = ready;
        worker.execute(() -> prepare(apk));
    }

    private void prepare(ReleaseApk apk) {
        PackageInstaller installer = getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params =
                new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(getPackageName());
        params.setSize(apk.size);
        if (Build.VERSION.SDK_INT >= 31) {
            params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED);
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
            prefs.edit().putString("notes_seen", apk.version).commit();
            int sessionId = id;
            main.post(() -> commit(installer, sessionId));
        } catch (Exception failed) {
            if (id != -1) abandon(installer, id);
            main.post(() -> finishUpdate(R.string.update_prepare_failed));
        }
    }

    private void commit(PackageInstaller installer, int id) {
        if (!safe()) {
            abandon(installer, id);
            busy = showProgress = false;
            setStatus(R.string.update_paused_short);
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
        askedPermission = busy = showProgress = false;
        setStatus(text);
    }

    private void finishUpdate(int text) {
        deferred = false;
        prefs.edit().remove("session").putBoolean("waiting", false).apply();
        busy = showProgress = false;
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
