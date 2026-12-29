package io.deskhelm.android;

import android.content.Context;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Consumer;
import java.util.regex.Pattern;

/** Foreground operator connection. Its public methods and callbacks run on the main thread. */
public final class OperatorClient {
    private static final int COMMAND_TIMEOUT_MS = 15_000;
    private static final int UPLOAD_TIMEOUT_MS = 65_000;
    private static final int STREAM_TIMEOUT_MS = 25_000;
    private static final int LAUNCH_TIMEOUT_MS = 55_000;
    private static final int LAUNCH_READ_TIMEOUT_MS = 5_000;
    private static final Pattern COMMAND_ID = Pattern.compile("[A-Za-z0-9_-]{8,64}");
    // Serialize credential changes even if an Activity closes and another is opened.
    private static final ThreadPoolExecutor PAIRING_WORK = new ThreadPoolExecutor(0, 1, 30, TimeUnit.SECONDS,
            new ArrayBlockingQueue<>(4), task -> new Thread(task, "DeskHelm pairing"));

    private enum PairingKind { RESTORE, EXCHANGE, SAVE, SELECT, FORGET }

    public interface Listener {
        void onState(View state);
        void onResult(String hostId, long generation, String commandId, String code);
    }

    public interface LaunchListener {
        void onReply(JSONObject body, String failure);
    }

    /** Display information only. Credentials remain in the paired endpoint. */
    public static final class Host {
        public final String id;
        public final String label;
        public final String address;

        private Host(HostProfiles.Profile profile) {
            id = profile.id;
            address = profile.paired.host.ip + ":" + profile.paired.host.port;
            label = profile.alias.isEmpty() ? address : profile.alias;
        }
    }

    public static final class View {
        public final String status;
        public final boolean ready;
        public final boolean reconnectable;
        public final boolean paired;
        public final String hostId;
        public final long generation;
        public final List<Host> hosts;
        public final String pairingStatus;
        /** Read-only, possibly null before the first snapshot. */
        public final JSONObject snapshot;

        private View(String status, boolean ready, boolean reconnectable, String hostId, long generation,
                     List<Host> hosts, String pairingStatus, JSONObject snapshot) {
            this.status = status;
            this.ready = ready;
            this.reconnectable = reconnectable;
            this.hostId = hostId;
            this.generation = generation;
            this.hosts = hosts;
            this.pairingStatus = pairingStatus;
            this.snapshot = snapshot;
            paired = hosts.stream().anyMatch(host -> host.id.equals(hostId));
        }
    }

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Listener listener;
    private final PairedHostStore pairStore;
    private final ThreadPoolExecutor reads = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(1), task -> new Thread(task, "DeskHelm events"));
    private final ExecutorService writes = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS,
            new SynchronousQueue<>(), task -> new Thread(task, "DeskHelm control"));
    private final ThreadPoolExecutor launches = new ThreadPoolExecutor(2, 2, 0, TimeUnit.MILLISECONDS,
            new SynchronousQueue<>(), task -> new Thread(task, "DeskHelm launch"));
    private final ThreadPoolExecutor sessionCatalogs = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(1), task -> new Thread(task, "DeskHelm session catalog"));
    private final ExecutorService cleanup = new ThreadPoolExecutor(2, 2, 0, TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(2), task -> new Thread(task, "DeskHelm disconnect"));
    private final AtomicLong generations = new AtomicLong();
    private OperatorWire.Endpoint endpoint;
    private HostProfiles profiles = HostProfiles.EMPTY;
    private List<Host> hosts = Collections.emptyList();
    private String hostId = "";
    private long generation;
    private String connectionStatus = "signed_out";
    private String pairingStatus;
    private PairingJob pairingJob;
    private boolean pairRejected;
    private Stream stream;
    private Attempt visibleAttempt;
    private Send pending;
    private SettingsRequest pendingSettings;
    private LaunchRequest pendingCatalog;
    private LaunchRequest pendingLaunch;
    private View view = new View("signed_out", false, false, "", 0, hosts, null, null);
    private boolean suspended = true;
    private boolean wordsStale;
    private boolean closed;

    public OperatorClient(Context context, Listener listener) {
        this.listener = listener;
        pairStore = new PairedHostStore(context);
    }

    public void connect(String entryLink) {
        if (closed || changingSelection()) return;
        OperatorWire.Endpoint direct;
        try {
            direct = OperatorWire.parseEntry(entryLink);
        } catch (IllegalArgumentException error) {
            publishPairing("invalid_link");
            return;
        }
        deactivatePairing();
        stopStream();
        hostId = "entry-" + UUID.randomUUID();
        endpoint = direct;
        pairRejected = false;
        pairingStatus = null;
        startStream("connecting", null);
    }

    static boolean isPairingCode(String qr) {
        try {
            PairingInvitation.parse(qr);
            return true;
        } catch (IllegalArgumentException malformed) {
            return false;
        }
    }

    public void restore() {
        if (closed || pairingJob != null || !hostId.isEmpty() || !hosts.isEmpty()) return;
        beginStorage(PairingKind.RESTORE, "restoring", true, pairStore::load);
    }

    public void pair(String qr) {
        if (closed || (pairingJob != null && (pairingJob.kind != PairingKind.RESTORE
                || pairingJob.nextInvitation != null))) return;
        PairingInvitation invitation;
        try {
            invitation = PairingInvitation.parse(qr);
        } catch (IllegalArgumentException malformed) {
            publishPairing("invalid_pairing");
            return;
        }
        if (!profiles.canAdd(invitation.host)) {
            publishPairing("pairing_limit");
            return;
        }
        if (pairingJob != null) {
            // A scanner result can be delivered while the recreated Activity loads its saved pair.
            pairingJob.nextInvitation = invitation;
            publishPairing("pairing");
            return;
        }
        startPairing(invitation);
    }

    private void startPairing(PairingInvitation invitation) {
        beginPairing(new PairingJob(PairingKind.EXCHANGE, job -> exchange(job, invitation)), "pairing");
    }

    public boolean cancelPair() {
        if (pairingJob == null) return true;
        switch (pairingJob.kind) {
            case SAVE:
                return false;
            case EXCHANGE:
                cancelPairing();
                publishPairing(null);
                break;
            case RESTORE:
                if (pairingJob.nextInvitation != null) {
                    pairingJob.nextInvitation = null;
                    publishPairing("restoring");
                }
                break;
            default:
                break;
        }
        return true;
    }

    public void forget(String id) {
        if (closed || pairingJob != null || profiles.find(id) == null) return;
        boolean active = hostId.equals(id);
        if (active) {
            stopStream();
            deactivateHost("forgetting");
        }
        beginStorage(PairingKind.FORGET, "forgetting", active, () -> pairStore.forget(id));
    }

    public void switchHost(String id) {
        if (closed || pairingJob != null || profiles.find(id) == null) return;
        if (hostId.equals(id) && profiles.activeId.equals(id)) {
            if (!view.ready) reconnect();
            return;
        }
        stopStream();
        hostId = id;
        pairRejected = false;
        deactivateHost("connecting");
        beginStorage(PairingKind.SELECT, "switching", true, () -> pairStore.select(id));
    }

    public void reconnect() {
        if (closed || suspended || changingSelection() || pairRejected) return;
        if (endpoint == null) {
            HostProfiles.Profile profile = profiles.find(hostId);
            if (profile == null) return;
            if (!profiles.activeId.equals(hostId)) {
                switchHost(hostId);
                return;
            }
            endpoint = new OperatorWire.Endpoint(profile.paired);
        }
        if (pairingJob == null) pairingStatus = null;
        startStream("reconnecting", view.snapshot);
    }

    /** Reads the snapshot again in a new language, once nothing sent waits for its answer. */
    void refreshWords() {
        if (closed || stream == null) return;
        wordsStale = pending != null || pendingLaunch != null;
        if (!wordsStale) startStream("reconnecting", view.snapshot);
    }

    public void suspend() {
        if (closed || suspended) return;
        suspended = true;
        stopStream();
        if (endpoint != null) publish("reconnecting", view.snapshot, null);
    }

    public void resume() {
        if (closed || !suspended) return;
        suspended = false;
        if (endpoint != null) startStream("reconnecting", view.snapshot);
    }

    public void disconnect() {
        if (closed || changingSelection()) return;
        deactivatePairing();
        stopStream();
        if (profiles.find(hostId) == null) hostId = "";
        pairingStatus = null;
        deactivateHost("signed_out");
    }

    public void close() {
        if (closed) return;
        closed = true;
        stopStream();
        if (pairingJob != null && (pairingJob.kind == PairingKind.RESTORE || pairingJob.kind == PairingKind.EXCHANGE)) {
            cancelPairing();
        }
        pairingJob = null;
        endpoint = null;
        profiles = HostProfiles.EMPTY;
        hosts = Collections.emptyList();
        visibleAttempt = null;
        view = new View("signed_out", false, false, "", 0, hosts, null, null);
        reads.shutdownNow();
        writes.shutdownNow();
        launches.shutdownNow();
        sessionCatalogs.shutdownNow();
        cleanup.shutdown();
    }

    public void send(JSONObject body, String requestedHost, long requestedGeneration) {
        send(body, requestedHost, requestedGeneration, 0, null);
    }

    void sendSettings(JSONObject body, String requestedHost, long requestedGeneration, long revision) {
        send(body, requestedHost, requestedGeneration, revision, null);
    }

    void sendPromptWithAttachment(JSONObject body, String requestedHost, long requestedGeneration,
                                  PromptAttachment.Encoded attachment) {
        send(body, requestedHost, requestedGeneration, 0, attachment);
    }

    private void send(JSONObject body, String requestedHost, long requestedGeneration, long settingsRevision,
                      PromptAttachment.Encoded attachment) {
        if (closed) return;
        Object id = body == null ? null : body.opt("command_id");
        if (!(id instanceof String) || !COMMAND_ID.matcher((String) id).matches()) {
            deliverResult(requestedHost, requestedGeneration, "", "invalid_control_request");
            return;
        }
        Attempt attempt = visibleAttempt;
        if (!inScope(requestedHost, requestedGeneration) || attempt == null) {
            deliverResult(requestedHost, requestedGeneration, (String) id, "command_not_sent");
            return;
        }
        if (pending != null) {
            deliverResult(requestedHost, requestedGeneration, (String) id, "client_busy");
            return;
        }
        Send request;
        try {
            request = new Send(attempt, body, (String) id, view.snapshot.getString("epoch"), settingsRevision, attachment);
        } catch (JSONException error) {
            deliverResult(requestedHost, requestedGeneration, (String) id, "invalid_control_request");
            return;
        }
        String rejected = attempt.reserve(request, false);
        if (rejected != null) {
            deliverResult(requestedHost, requestedGeneration, request.id, rejected);
            return;
        }
        pending = request;
        main.postDelayed(request.timeout, request.timeoutMillis());
        try {
            writes.execute(() -> post(request));
        } catch (RejectedExecutionException error) {
            request.complete("client_busy");
        }
    }

    final class SessionImages {
        private final Attempt attempt;
        private final long expectedGeneration;
        private final String key;
        private final String epoch;

        private SessionImages(Attempt attempt, long generation, String key, String epoch) {
            this.attempt = attempt;
            this.expectedGeneration = generation;
            this.key = key;
            this.epoch = epoch;
        }

        boolean current() {
            return attempt != null && visibleAttempt == attempt && inScope(attempt.source.hostId, expectedGeneration)
                    && attempt.imageCurrent(expectedGeneration, epoch, key);
        }

        Request newRequest() {
            return new Request();
        }

        HttpURLConnection open(String ref, boolean original, int timeout) throws IOException {
            if (attempt == null || !attempt.imageCurrent(expectedGeneration, epoch, key)) throw new IOException();
            return attempt.source.endpoint.open("/api/image?key=" + Uri.encode(key) + "&ref=" + ref
                    + "&size=" + (original ? "original" : "thumb"), timeout);
        }

        void rejected() {
            main.post(() -> {
                if (current()) unauthorized(attempt.source);
            });
        }

        void failed(IOException error) {
            if (attempt != null && PairingEndpoint.tlsFailure(error)) reportTlsFailure(attempt, expectedGeneration, error);
        }
    }

    /** Reads one subagent's transcript from the computer shown now, or returns null. */
    AgentFeed openAgent(String host, long generation, String key, String ref, AgentFeed.Listener listener) {
        if (!inScope(host, generation) || visibleAttempt == null) return null;
        AgentFeed feed = new AgentFeed(visibleAttempt.source.endpoint, new Request(), generation, key, ref, listener);
        feed.start();
        return feed;
    }

    SessionImages sessionImages(String host, long generation, String key, String epoch) {
        return new SessionImages(inScope(host, generation) ? visibleAttempt : null, generation, key, epoch);
    }

    void loadSessionSettings(String requestedHost, long requestedGeneration, String key, String epoch, long revision,
                             Consumer<SessionSettings> listener) {
        if (closed) return;
        Attempt attempt = visibleAttempt;
        if (!inScope(requestedHost, requestedGeneration) || attempt == null
                || !attempt.settingsCurrent(requestedGeneration, epoch, key, revision)) {
            main.post(() -> { if (!closed) listener.accept(null); });
            return;
        }
        if (pendingSettings != null) pendingSettings.cancel();
        SettingsRequest request = new SettingsRequest(attempt, requestedGeneration, key, epoch, revision, listener);
        pendingSettings = request;
        main.postDelayed(request.timeout, COMMAND_TIMEOUT_MS);
        try {
            sessionCatalogs.execute(request);
        } catch (RejectedExecutionException busy) {
            request.cancel();
        }
    }

    void loadLaunchCatalog(String requestedHost, long requestedGeneration, String epoch,
                           OperatorLaunch.Folder folder, LaunchListener listener) {
        startLaunch(requestedHost, requestedGeneration, epoch, null, null, null, false, folder, listener);
    }

    void launchSession(String requestedHost, long requestedGeneration, String launchEpoch, String project,
                       String vendor, String id, boolean fullAccess, OperatorLaunch.Folder folder, LaunchListener listener) {
        if (!OperatorLaunch.validTarget(project, vendor) || !validLaunchId(launchEpoch, id)) {
            main.post(() -> { if (!closed) listener.onReply(null, "invalid_launch_request"); });
            return;
        }
        startLaunch(requestedHost, requestedGeneration, launchEpoch, project, vendor, id, fullAccess, folder, listener);
    }

    private static boolean validLaunchId(String epoch, String id) {
        return OperatorLaunch.validEpoch(epoch) && id != null && COMMAND_ID.matcher(id).matches();
    }

    private void startLaunch(String requestedHost, long requestedGeneration, String launchEpoch, String project,
                             String vendor, String id, boolean fullAccess, OperatorLaunch.Folder folder, LaunchListener listener) {
        if (closed) return;
        Attempt attempt = visibleAttempt;
        boolean catalog = id == null;
        String error = null;
        if (!inScope(requestedHost, requestedGeneration) || attempt == null) error = "command_not_sent";
        else if ((catalog ? pendingCatalog : pendingLaunch) != null) error = "client_busy";
        if (error != null) {
            String failure = error;
            main.post(() -> { if (!closed) listener.onReply(null, failure); });
            return;
        }
        LaunchRequest request = new LaunchRequest(attempt, view.snapshot.optString("epoch"),
                launchEpoch, project, vendor, id, fullAccess, folder, listener);
        if (!attempt.reserve(request)) {
            main.post(() -> { if (!closed) listener.onReply(null, "command_not_sent"); });
            return;
        }
        if (catalog) pendingCatalog = request;
        else pendingLaunch = request;
        main.postDelayed(request.timeout, catalog ? COMMAND_TIMEOUT_MS : LAUNCH_TIMEOUT_MS);
        try {
            launches.execute(request);
        } catch (RejectedExecutionException errorBusy) {
            request.complete(OperatorLaunch.failure("client_busy"));
        }
    }

    private boolean inScope(String requestedHost, long requestedGeneration) {
        return view.ready && view.hostId.equals(requestedHost) && view.generation == requestedGeneration;
    }

    private boolean changingSelection() {
        return pairingJob != null && (pairingJob.kind == PairingKind.SELECT
                || pairingJob.kind == PairingKind.FORGET && pairingJob.activate);
    }

    private void deactivatePairing() {
        if (pairingJob == null) return;
        if (pairingJob.kind == PairingKind.EXCHANGE) cancelPairing();
        else {
            pairingJob.activate = false;
            pairingJob.nextInvitation = null;
        }
    }

    private void cancelPairing() {
        PairingJob previous = pairingJob;
        if (previous == null) return;
        pairingJob = null;
        previous.canceled = true;
        main.removeCallbacks(previous.timeout);
        PAIRING_WORK.remove(previous);
        previous.wire.stop();
    }

    private void beginPairing(PairingJob job, String status) {
        pairingJob = job;
        try {
            PAIRING_WORK.execute(job);
        } catch (RejectedExecutionException error) {
            finishPairing(job, null, null, job.kind == PairingKind.EXCHANGE ? "pairing_error" : "pairing_storage_error");
            return;
        }
        if (job.kind == PairingKind.EXCHANGE) main.postDelayed(job.timeout, COMMAND_TIMEOUT_MS + 5_000);
        publishPairing(status);
    }

    private interface ProfileOperation {
        HostProfiles run() throws IOException, GeneralSecurityException, JSONException;
    }

    private void beginStorage(PairingKind kind, String status, boolean activate, ProfileOperation operation) {
        PairingJob job = new PairingJob(kind, work -> {
            try {
                work.deliver(null, operation.run(), null);
            } catch (IOException | GeneralSecurityException | JSONException | RuntimeException error) {
                work.deliver(null, null, "pairing_storage_error");
            }
        });
        job.activate = activate;
        beginPairing(job, status);
    }

    private void exchange(PairingJob job, PairingInvitation invitation) {
        HttpURLConnection connection = null;
        boolean tracked = false;
        try {
            connection = invitation.open(COMMAND_TIMEOUT_MS);
            tracked = job.wire.attach(connection);
            if (tracked && !job.canceled) {
                PairedHost paired = invitation.exchange(connection, () -> job.canceled);
                if (paired != null) job.deliver(paired, null, null);
            }
        } catch (PairingInvitation.Rejected error) {
            job.deliver(null, null, "pairing_rejected");
        } catch (PairingEndpoint.TlsUnavailable error) {
            job.deliver(null, null, "tls_unavailable");
        } catch (IOException error) {
            job.deliver(null, null, PairingEndpoint.tlsFailure(error) ? "pairing_untrusted" : "pairing_error");
        } catch (JSONException | RuntimeException error) {
            job.deliver(null, null, "pairing_error");
        } finally {
            if (tracked) job.wire.finish(connection);
            else if (connection != null) connection.disconnect();
        }
    }

    private void finishPairing(PairingJob job, PairedHost paired, HostProfiles saved, String failure) {
        if (closed || pairingJob != job) return;
        pairingJob = null;
        main.removeCallbacks(job.timeout);
        if (failure != null) {
            if (job.kind == PairingKind.SELECT || job.kind == PairingKind.FORGET && job.activate) {
                connectionStatus = "pairing_storage_error";
            }
            if (job.activate || job.kind == PairingKind.FORGET) publishPairing(failure);
            else publishPairing(null);
            return;
        }
        if (job.kind == PairingKind.EXCHANGE) {
            beginStorage(PairingKind.SAVE, "pairing", true, () -> pairStore.add(paired));
            return;
        }
        profiles = saved;
        List<Host> display = new ArrayList<>(profiles.hosts.size());
        for (HostProfiles.Profile profile : profiles.hosts) display.add(new Host(profile));
        hosts = Collections.unmodifiableList(display);
        pairingStatus = job.nextInvitation == null ? null : "pairing";
        if (job.activate) activateSavedHost();
        else publishPairing(pairingStatus);
        if (job.nextInvitation != null) {
            if (profiles.canAdd(job.nextInvitation.host)) startPairing(job.nextInvitation);
            else publishPairing("pairing_limit");
        }
    }

    private void activateSavedHost() {
        stopStream();
        generation = generations.incrementAndGet();
        hostId = profiles.activeId;
        pairRejected = false;
        HostProfiles.Profile profile = profiles.find(hostId);
        if (profile == null) {
            endpoint = null;
            publish("signed_out", null, null);
        } else {
            endpoint = new OperatorWire.Endpoint(profile.paired);
            startStream("connecting", null);
        }
    }

    private void deactivateHost(String status) {
        endpoint = null;
        generation = generations.incrementAndGet();
        publish(status, null, null);
    }

    private final class PairingJob implements Runnable {
        final PairingKind kind;
        final Consumer<PairingJob> work;
        final Request wire = new Request();
        final Runnable timeout = this::expire;
        volatile boolean canceled;
        PairingInvitation nextInvitation;
        boolean activate = true;

        PairingJob(PairingKind kind, Consumer<PairingJob> work) {
            this.kind = kind;
            this.work = work;
        }

        @Override public void run() {
            if (!canceled) work.accept(this);
        }

        void deliver(PairedHost paired, HostProfiles saved, String failure) {
            main.post(() -> finishPairing(this, paired, saved, failure));
        }

        private void expire() {
            if (pairingJob != this) return;
            cancelPairing();
            publishPairing("pairing_error");
        }
    }

    private void startStream(String status, JSONObject snapshot) {
        stopStream();
        wordsStale = false;
        generation = generations.incrementAndGet();
        if (!suspended) {
            stream = new Stream(endpoint, hostId, snapshot);
            reads.execute(stream);
        }
        publish(status, snapshot, null);
    }

    private void stopStream() {
        Stream previous = stream;
        stream = null;
        visibleAttempt = null;
        if (previous != null) {
            previous.stop();
            reads.remove(previous);
        }
        // Settle a retired send in its original host before publishing the next host.
        if (pending != null) {
            Send retired = pending;
            retired.cancel();
            retired.deliver();
        }
        if (pendingCatalog != null) pendingCatalog.retire();
        if (pendingLaunch != null) pendingLaunch.retire();
        if (pendingSettings != null) pendingSettings.cancel();
    }

    private void publish(String status, JSONObject snapshot, Attempt attempt) {
        connectionStatus = status;
        visibleAttempt = attempt;
        boolean reconnectable = !changingSelection() && !pairRejected
                && (endpoint != null || profiles.find(hostId) != null);
        String visibleStatus = hostId.isEmpty() && pairingStatus != null ? pairingStatus : status;
        view = new View(visibleStatus, attempt != null && status.equals("connected"), reconnectable,
                hostId, generation, hosts, pairingStatus, snapshot);
        listener.onState(view);
    }

    private void publishPairing(String status) {
        pairingStatus = status;
        publish(connectionStatus, view.snapshot, visibleAttempt);
    }

    private void unauthorized(Stream source) {
        if (stream != source) return;
        stopStream();
        if (source.endpoint.isPaired()) pairRejected = true;
        deactivateHost("unauthorized");
    }

    private void tlsFailure(Stream source, IOException error) {
        if (stream != source) return;
        stopStream();
        pairRejected = true;
        deactivateHost(error instanceof PairingEndpoint.TlsUnavailable ? "tls_unavailable" : "connection_untrusted");
    }

    private void reportTlsFailure(Attempt source, long sourceGeneration, IOException error) {
        main.post(() -> {
            if (visibleAttempt == source && generation == sourceGeneration) tlsFailure(source.source, error);
        });
    }

    private void deliverResult(String requestedHost, long requestedGeneration, String id, String code) {
        main.post(() -> {
            if (!closed) listener.onResult(requestedHost, requestedGeneration, id, code);
        });
    }

    private void post(Send send) {
        HttpURLConnection connection = null;
        boolean tracked = false;
        String result = "command_not_sent";
        try {
            connection = send.attempt.source.endpoint.open("/api/control", send.timeoutMillis());
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Accept", "application/json");
            // The system HTTP client cannot replay a streamed request body.
            connection.setFixedLengthStreamingMode(send.length);
            tracked = send.wire.attach(connection);
            if (tracked) {
                result = send.attempt.reserve(send, true);
                if (result == null) {
                    try (OutputStream output = connection.getOutputStream()) {
                        if (send.done()) return;
                        output.write(send.bytes);
                        if (send.attachmentData != null) {
                            output.write(send.attachmentData);
                            output.write(ATTACHMENT_END);
                        }
                    }
                    result = OperatorWire.receipt(connection, send.id, send.attachmentData != null);
                }
            }
        } catch (IOException error) {
            if (send.attempt.source.endpoint.isPaired() && PairingEndpoint.tlsFailure(error)) {
                reportTlsFailure(send.attempt, send.generation, error);
                result = "command_not_sent";
            } else {
                result = send.started ? "request_lost" : "command_not_sent";
            }
        } catch (JSONException | SecurityException error) {
            result = send.started ? "request_lost" : "command_not_sent";
        } finally {
            send.complete(result == null ? "request_lost" : result);
            if (tracked) send.wire.finish(connection);
            else if (connection != null) connection.disconnect();
        }
    }

    private final class Stream implements Runnable {
        final OperatorWire.Endpoint endpoint;
        final String hostId;
        private JSONObject snapshot;
        private Attempt attempt;
        private Thread worker;
        private boolean stopped;
        private Runnable delivery;
        private String nextStatus;
        private JSONObject nextSnapshot;
        private Attempt nextAttempt;
        private long nextGeneration;

        Stream(OperatorWire.Endpoint endpoint, String hostId, JSONObject snapshot) {
            this.endpoint = endpoint;
            this.hostId = hostId;
            this.snapshot = snapshot;
        }

        @Override public void run() {
            synchronized (this) {
                if (stopped) return;
                worker = Thread.currentThread();
            }
            try {
                int delay = 1_000;
                while (true) {
                    Attempt opening = new Attempt(this);
                    synchronized (this) {
                        if (stopped) return;
                        attempt = opening;
                    }
                    try {
                        if (!read(opening)) return;
                    } catch (IOException error) {
                        if (endpoint.isPaired() && PairingEndpoint.tlsFailure(error)) {
                            main.post(() -> tlsFailure(this, error));
                            return;
                        }
                    } catch (JSONException | SecurityException error) {
                        // A fresh read is safe after a transport error or revision gap.
                    } finally {
                        opening.end();
                    }
                    enqueue("connection_error", snapshot, null, opening.generation);
                    if (opening.receivedSnapshot) delay = 1_000;
                    Thread.sleep(delay);
                    delay = Math.min(delay * 2, 30_000);
                    enqueue("reconnecting", snapshot, null, opening.generation);
                }
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            } finally {
                synchronized (this) {
                    worker = null;
                }
            }
        }

        private boolean read(Attempt opening) throws IOException, JSONException {
            HttpURLConnection connection = endpoint.open("/api/events", STREAM_TIMEOUT_MS);
            connection.setRequestProperty("Accept", "text/event-stream");
            if (!opening.wire.attach(connection)) {
                connection.disconnect();
                return false;
            }
            InputStream input = null;
            try {
                int response = connection.getResponseCode();
                if (response == 401) {
                    main.post(() -> unauthorized(this));
                    return false;
                }
                if (response != 200 || !OperatorWire.hasMediaType(connection, "text/event-stream")) throw new IOException();
                OperatorProjection projection = new OperatorProjection(snapshot);
                input = connection.getInputStream();
                OperatorWire.Events events = new OperatorWire.Events(input);
                OperatorWire.Event event;
                long eventTimeout = TimeUnit.MILLISECONDS.toNanos(STREAM_TIMEOUT_MS);
                while ((event = events.next(System.nanoTime() + eventTimeout, opening.receivedSnapshot)) != null) {
                    if (!opening.active()) return false;
                    if (event == OperatorWire.HEARTBEAT || !projection.apply(event)) continue;
                    snapshot = projection.view();
                    boolean connected = snapshot.optBoolean("connected");
                    opening.update(snapshot);
                    enqueue(connected ? "connected" : "bridge_unavailable", snapshot, connected ? opening : null,
                            opening.generation);
                }
                return true;
            } finally {
                opening.end();
                try {
                    if (input != null) input.close();
                } finally {
                    opening.wire.finish(connection);
                }
            }
        }

        private synchronized void enqueue(String status, JSONObject snapshot, Attempt present, long generation) {
            if (stopped) return;
            nextStatus = status;
            nextSnapshot = snapshot;
            nextAttempt = present;
            nextGeneration = generation;
            if (delivery == null) {
                delivery = this::flush;
                main.post(delivery);
            }
        }

        private void flush() {
            String status;
            JSONObject snapshot;
            Attempt present;
            long publishedGeneration;
            synchronized (this) {
                delivery = null;
                if (stopped) return;
                status = nextStatus;
                snapshot = nextSnapshot;
                present = nextAttempt;
                publishedGeneration = nextGeneration;
            }
            if (stream != this || !hostId.equals(OperatorClient.this.hostId)) return;
            generation = publishedGeneration;
            if (present != null && !present.current(publishedGeneration)) publish("reconnecting", snapshot, null);
            else publish(status, snapshot, present);
        }

        void stop() {
            Attempt opening;
            synchronized (this) {
                if (stopped) return;
                stopped = true;
                if (delivery != null) main.removeCallbacks(delivery);
                if (worker != null) worker.interrupt();
                opening = attempt;
            }
            if (opening != null) {
                opening.end();
                opening.wire.stop();
            }
        }
    }

    private final class Attempt {
        final Stream source;
        volatile long generation = generations.incrementAndGet();
        final Request wire = new Request();
        private JSONObject snapshot;
        private Send reserved;
        private LaunchRequest catalog;
        private LaunchRequest launch;
        private boolean ended;
        boolean receivedSnapshot;

        Attempt(Stream source) {
            this.source = source;
        }

        synchronized boolean active() {
            return !ended;
        }

        synchronized boolean current(long expectedGeneration) {
            return !ended && generation == expectedGeneration;
        }

        void update(JSONObject next) {
            Send displaced = null;
            LaunchRequest displacedCatalog = null;
            LaunchRequest displacedLaunch = null;
            synchronized (this) {
                if (ended) return;
                if (snapshot != null && (!snapshot.opt("epoch").equals(next.opt("epoch"))
                        || snapshot.optBoolean("connected") != next.optBoolean("connected"))) {
                    generation = generations.incrementAndGet();
                    displaced = reserved;
                    reserved = null;
                    displacedCatalog = catalog;
                    catalog = null;
                    displacedLaunch = launch;
                    launch = null;
                }
                snapshot = next;
                receivedSnapshot = true;
            }
            if (displaced != null) displaced.cancel();
            if (displacedCatalog != null) displacedCatalog.cancel();
            if (displacedLaunch != null) displacedLaunch.cancel();
        }

        synchronized String reserve(Send send, boolean begin) {
            if (!canWrite(send.generation, send.epoch)) return "command_not_sent";
            JSONObject session = OperatorProjection.session(snapshot, send.key);
            if (session == null || !"active".equals(session.opt("lifecycle"))) return "target_inactive";
            if (send.attachmentData != null) {
                if (session.optInt("max_attachment_bytes") <= 0) return "unsupported";
            }
            if ("configure_session".equals(send.kind)) {
                if (send.changesAccess ? !SessionSettings.accessEnabled(session)
                        : !SessionSettings.supports(session, "model")) return "unsupported";
                if (send.settingsRevision <= 0 || SessionSettings.revision(session) != send.settingsRevision) {
                    return "catalog_changed";
                }
            }
            if (send.approvalId != null) {
                JSONObject ticket = ticket(session, send.approvalId);
                if (ticket == null) return "approval_not_found";
                boolean dismiss = send.kind.equals("dismiss_input");
                String expectedKind = dismiss || send.kind.equals("answer") ? "input" : "approval";
                if (!ticket.optBoolean(dismiss ? "dismissible" : "answerable")
                        || !expectedKind.equals(ticket.opt("kind"))) return "unsupported";
                if (ticket.optLong("expires_at") <= System.currentTimeMillis()) return "expired";
            }
            if (begin) return reserved == send && send.start() ? null : "command_not_sent";
            reserved = send;
            return null;
        }

        synchronized void finished(Send send) {
            if (reserved == send) reserved = null;
        }

        private boolean canWrite(long expectedGeneration, String epoch) {
            return !ended && generation == expectedGeneration && snapshot != null
                    && snapshot.optBoolean("connected") && epoch.equals(snapshot.opt("epoch"));
        }

        synchronized boolean imageCurrent(long generation, String epoch, String key) {
            return canWrite(generation, epoch) && OperatorProjection.session(snapshot, key) != null;
        }

        synchronized boolean settingsCurrent(long expectedGeneration, String epoch, String key, long revision) {
            if (!canWrite(expectedGeneration, epoch)) return false;
            JSONObject session = OperatorProjection.session(snapshot, key);
            return revision > 0 && SessionSettings.revision(session) == revision
                    && "active".equals(session.opt("lifecycle"))
                    && (SessionSettings.supports(session, "model") || SessionSettings.supports(session, "access"));
        }

        synchronized boolean reserve(LaunchRequest request) {
            if (!canWrite(request.generation, request.bridgeEpoch)) return false;
            if (request.id == null) catalog = request;
            else launch = request;
            return true;
        }

        synchronized boolean start(LaunchRequest request, boolean write) {
            return canWrite(request.generation, request.bridgeEpoch)
                    && (request.id == null ? catalog : launch) == request && request.start(write);
        }

        synchronized void finished(LaunchRequest request) {
            if (catalog == request) catalog = null;
            if (launch == request) launch = null;
        }

        void end() {
            Send abandoned;
            LaunchRequest abandonedCatalog;
            LaunchRequest abandonedLaunch;
            synchronized (this) {
                if (ended) return;
                ended = true;
                abandoned = reserved;
                reserved = null;
                abandonedCatalog = catalog;
                catalog = null;
                abandonedLaunch = launch;
                launch = null;
            }
            if (abandoned != null) abandoned.cancel();
            if (abandonedCatalog != null) abandonedCatalog.cancel();
            if (abandonedLaunch != null) abandonedLaunch.cancel();
        }
    }

    private static JSONObject ticket(JSONObject session, String id) {
        JSONArray approvals = session.optJSONArray("approvals");
        if (approvals == null) return null;
        for (int index = 0; index < approvals.length(); index++) {
            JSONObject ticket = approvals.optJSONObject(index);
            if (ticket != null && id.equals(ticket.opt("approval_id"))) return ticket;
        }
        return null;
    }

    private static final byte[] ATTACHMENT_END = "\"}}".getBytes(StandardCharsets.US_ASCII);

    private final class Send {
        final Attempt attempt;
        final long generation;
        final String id;
        final String epoch;
        final String key;
        final String kind;
        final long settingsRevision;
        final boolean changesAccess;
        final String approvalId;
        final byte[] bytes;
        final byte[] attachmentData;
        final int length;
        final Request wire = new Request();
        final Runnable timeout = this::cancel;
        boolean started;
        private String completionCode;
        private boolean delivered;

        Send(Attempt attempt, JSONObject value, String id, String epoch, long settingsRevision,
             PromptAttachment.Encoded attachment) throws JSONException {
            this.attempt = attempt;
            generation = view.generation;
            this.id = id;
            this.epoch = epoch;
            key = OperatorProjection.target(value);
            kind = OperatorProjection.text(value, "kind");
            this.settingsRevision = settingsRevision;
            changesAccess = value.has("access");
            switch (kind) {
                case "approve":
                case "reject":
                case "answer":
                case "dismiss_input":
                    approvalId = OperatorProjection.identity(OperatorProjection.text(value, "approval_id"));
                    break;
                case "focus":
                case "interrupt":
                case "submit_prompt":
                case "withdraw_prompt":
                case "steer_prompt":
                case "configure_session":
                    approvalId = null;
                    break;
                default:
                    throw new JSONException("Invalid command kind");
            }
            String json = value.toString();
            int limit = attachment == null ? OperatorWire.MAX_CONTROL_BYTES : OperatorWire.MAX_ATTACHMENT_CONTROL_BYTES;
            if (json == null || json.length() > limit) throw new JSONException("Invalid command body");
            if (attachment == null) {
                attachmentData = null;
            } else {
                if (!kind.equals("submit_prompt")) throw new JSONException("Invalid command kind");
                // Base64's alphabet is JSON-safe. Stream it directly to avoid copying it
                // into a second giant string or letting JSONObject escape its slash bytes.
                json = json.substring(0, json.length() - 1) + ",\"attachment\":{\"name\":"
                        + JSONObject.quote(attachment.name) + ",\"data\":\"";
                attachmentData = attachment.data;
            }
            bytes = json.getBytes(StandardCharsets.UTF_8);
            length = bytes.length + (attachmentData == null ? 0 : attachmentData.length + ATTACHMENT_END.length);
            if (length > limit) throw new JSONException("Invalid command body");
        }

        int timeoutMillis() {
            return attachmentData == null ? COMMAND_TIMEOUT_MS : UPLOAD_TIMEOUT_MS;
        }

        synchronized boolean start() {
            if (completionCode != null) return false;
            started = true;
            return true;
        }

        synchronized boolean done() {
            return completionCode != null;
        }

        void cancel() {
            complete(null);
            wire.stop();
        }

        void complete(String result) {
            synchronized (this) {
                if (completionCode != null) return;
                completionCode = result == null ? (started ? "request_lost" : "command_not_sent") : result;
            }
            attempt.finished(this);
            main.post(this::deliver);
        }

        void deliver() {
            if (delivered) return;
            delivered = true;
            main.removeCallbacks(timeout);
            if (pending == this) pending = null;
            if (wordsStale) main.post(OperatorClient.this::refreshWords);
            if (closed) return;
            String code;
            synchronized (this) {
                code = completionCode;
            }
            listener.onResult(attempt.source.hostId, generation, id, code);
            if (code.equals("unauthorized") && visibleAttempt == attempt && OperatorClient.this.generation == generation) {
                unauthorized(attempt.source);
            }
        }
    }

    private final class SettingsRequest implements Runnable {
        final Attempt attempt;
        final long generation;
        final String key;
        final String epoch;
        final long revision;
        final Consumer<SessionSettings> listener;
        final Request wire = new Request();
        final Runnable timeout = this::cancel;
        private boolean completed;

        SettingsRequest(Attempt attempt, long generation, String key, String epoch, long revision,
                        Consumer<SessionSettings> listener) {
            this.attempt = attempt;
            this.generation = generation;
            this.key = key;
            this.epoch = epoch;
            this.revision = revision;
            this.listener = listener;
        }

        @Override
        public void run() {
            HttpURLConnection connection = null;
            boolean tracked = false;
            SessionSettings settings = null;
            boolean unauthorized = false;
            try {
                String[] target = key.split("\u001f", -1);
                String path = "/api/catalog?agent_id=" + Uri.encode(target[0])
                        + "&session_id=" + Uri.encode(target[1]) + "&project_id=" + Uri.encode(target[2]);
                connection = attempt.source.endpoint.open(path, COMMAND_TIMEOUT_MS);
                connection.setRequestProperty("Accept", "application/json");
                tracked = wire.attach(connection);
                if (tracked && attempt.settingsCurrent(generation, epoch, key, revision)) {
                    int status = connection.getResponseCode();
                    unauthorized = status == 401;
                    if (status == 200 && OperatorWire.hasMediaType(connection, "application/json")) {
                        settings = SessionSettings.read(OperatorWire.readObject(connection.getInputStream(),
                                SessionSettings.RESPONSE_LIMIT), key);
                    }
                }
            } catch (IOException error) {
                if (PairingEndpoint.tlsFailure(error)) reportTlsFailure(attempt, generation, error);
            } catch (JSONException | RuntimeException error) {
                // Malformed data and unavailable catalog share the same read-only failure.
            } finally {
                complete(settings, unauthorized);
                if (tracked) wire.finish(connection);
                else if (connection != null) connection.disconnect();
            }
        }

        void cancel() {
            complete(null, false);
            sessionCatalogs.remove(this);
            wire.stop();
        }

        private synchronized void complete(SessionSettings settings, boolean rejected) {
            if (completed) return;
            completed = true;
            main.post(() -> {
                main.removeCallbacks(timeout);
                if (pendingSettings != this) return;
                pendingSettings = null;
                if (closed || visibleAttempt != attempt || !inScope(attempt.source.hostId, generation)) return;
                if (rejected) {
                    unauthorized(attempt.source);
                    return;
                }
                listener.accept(attempt.settingsCurrent(generation, epoch, key, revision) ? settings : null);
            });
        }
    }

    private final class LaunchRequest implements Runnable {
        final Attempt attempt;
        final long generation;
        final String bridgeEpoch;
        final String launchEpoch;
        final OperatorLaunch.Folder folder;
        final boolean fullAccess;
        final String project;
        final String vendor;
        final String id;
        final LaunchListener listener;
        final Request wire = new Request();
        final Runnable timeout = this::cancel;
        private boolean mayHaveSent;
        private OperatorLaunch.Reply outcome;
        private boolean delivered;

        LaunchRequest(Attempt attempt, String bridgeEpoch, String launchEpoch, String project,
                      String vendor, String id, boolean fullAccess, OperatorLaunch.Folder folder, LaunchListener listener) {
            this.attempt = attempt;
            generation = view.generation;
            this.bridgeEpoch = bridgeEpoch;
            this.launchEpoch = launchEpoch;
            this.fullAccess = fullAccess;
            this.folder = folder;
            this.project = project;
            this.vendor = vendor;
            this.id = id;
            this.listener = listener;
        }

        @Override public void run() {
            try {
                if (id == null) complete(request(folder == null ? "/api/launch/catalog" : folder.catalogPath(launchEpoch), null));
                else submit();
            } catch (IOException | JSONException | RuntimeException error) {
                complete(OperatorLaunch.failure(id == null ? "launch_catalog_unavailable" : "request_lost"));
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                cancel();
            }
        }

        private void submit() throws JSONException, InterruptedException {
            JSONObject command = new JSONObject().put("epoch", launchEpoch).put("command_id", id)
                    .put("project_id", project).put("agent_id", vendor);
            if (fullAccess) command.put("access", "full");
            byte[] body = command.toString().getBytes(StandardCharsets.UTF_8);
            try {
                OperatorLaunch.Reply reply = request("/api/launch", body);
                if (!reply.pending()) {
                    complete(reply);
                    return;
                }
            } catch (IOException | JSONException error) {
                if (error instanceof IOException && PairingEndpoint.tlsFailure((IOException) error)) {
                    complete(OperatorLaunch.failure("command_not_sent"));
                    return;
                }
                // The POST may have arrived. Check its original receipt without repeating it.
                if (!mayHaveSent()) {
                    complete(OperatorLaunch.failure("command_not_sent"));
                    return;
                }
            }
            poll();
        }

        private void poll() throws InterruptedException {
            String path = OperatorLaunch.receiptPath(launchEpoch, id);
            long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(LAUNCH_TIMEOUT_MS);
            while (!done() && System.nanoTime() < deadline) {
                try {
                    OperatorLaunch.Reply reply = request(path, null);
                    if (!reply.pending() && !"launch_not_found".equals(reply.failure)) {
                        if (reply.failure != null) reply = OperatorLaunch.failure("request_lost");
                        complete(reply);
                        return;
                    }
                } catch (IOException | JSONException error) {
                    if (error instanceof IOException && PairingEndpoint.tlsFailure((IOException) error)) break;
                }
                Thread.sleep(750);
            }
            complete(OperatorLaunch.failure("request_lost"));
        }

        private OperatorLaunch.Reply request(String path, byte[] payload) throws IOException, JSONException {
            HttpURLConnection connection = null;
            boolean tracked = false;
            try {
                connection = attempt.source.endpoint.open(path, LAUNCH_READ_TIMEOUT_MS);
                connection.setRequestProperty("Accept", "application/json");
                if (payload != null) {
                    connection.setRequestMethod("POST");
                    connection.setDoOutput(true);
                    connection.setRequestProperty("Content-Type", "application/json");
                    connection.setFixedLengthStreamingMode(payload.length);
                }
                tracked = wire.attach(connection);
                if (!tracked || !attempt.start(this, payload != null)) {
                    return OperatorLaunch.failure("command_not_sent");
                }
                if (payload != null) {
                    try (OutputStream output = connection.getOutputStream()) {
                        if (done()) return OperatorLaunch.failure("request_lost");
                        output.write(payload);
                    }
                }
                return OperatorLaunch.read(connection, id, project, vendor, launchEpoch, folder);
            } catch (IOException error) {
                if (PairingEndpoint.tlsFailure(error)) reportTlsFailure(attempt, generation, error);
                throw error;
            } finally {
                if (tracked) wire.finish(connection);
                else if (connection != null) connection.disconnect();
            }
        }

        synchronized boolean start(boolean write) {
            if (outcome != null) return false;
            mayHaveSent |= write;
            return true;
        }

        private synchronized boolean mayHaveSent() {
            return mayHaveSent;
        }

        private synchronized boolean done() {
            return outcome != null;
        }

        void cancel() {
            complete(null);
            wire.stop();
        }

        void retire() {
            cancel();
            deliver();
        }

        void complete(OperatorLaunch.Reply reply) {
            synchronized (this) {
                if (outcome != null) return;
                outcome = reply == null ? OperatorLaunch.failure(mayHaveSent ? "request_lost" : "command_not_sent")
                        : reply;
            }
            attempt.finished(this);
            main.post(this::deliver);
        }

        private void deliver() {
            if (delivered) return;
            delivered = true;
            main.removeCallbacks(timeout);
            if (pendingCatalog == this) pendingCatalog = null;
            if (pendingLaunch == this) pendingLaunch = null;
            if (wordsStale) main.post(OperatorClient.this::refreshWords);
            if (closed) return;
            OperatorLaunch.Reply reply;
            synchronized (this) {
                reply = outcome;
            }
            listener.onReply(reply.body, reply.failure);
            if ("unauthorized".equals(reply.failure) && visibleAttempt == attempt
                    && OperatorClient.this.generation == generation) unauthorized(attempt.source);
        }
    }

    /** Cancel off the main thread because disconnect can wait on a system socket lock. */
    final class Request {
        private HttpURLConnection connection;
        private boolean stopped;

        synchronized boolean attach(HttpURLConnection opening) {
            if (stopped) return false;
            connection = opening;
            return true;
        }

        void finish(HttpURLConnection finished) {
            synchronized (this) {
                if (connection != finished) return;
                connection = null;
            }
            finished.disconnect();
        }

        void stop() {
            HttpURLConnection closing;
            synchronized (this) {
                if (stopped) return;
                stopped = true;
                closing = connection;
            }
            if (closing != null) {
                try {
                    cleanup.execute(() -> finish(closing));
                } catch (RejectedExecutionException closed) {
                    // Its owning worker will close the canceled request on exit.
                }
            }
        }
    }
}
