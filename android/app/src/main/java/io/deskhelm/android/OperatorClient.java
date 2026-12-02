package io.deskhelm.android;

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
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;

/** Foreground operator connection. Its public methods and callbacks run on the main thread. */
public final class OperatorClient {
    private static final int COMMAND_TIMEOUT_MS = 15_000;
    private static final int STREAM_TIMEOUT_MS = 25_000;
    private static final Pattern COMMAND_ID = Pattern.compile("[A-Za-z0-9_-]{8,64}");

    public interface Listener {
        void onState(View state);
        void onResult(String commandId, String code);
    }

    public static final class View {
        public final String status;
        public final boolean ready;
        public final boolean reconnectable;
        /** Read-only, possibly null before the first snapshot. */
        public final JSONObject snapshot;

        private View(String status, boolean ready, boolean reconnectable, JSONObject snapshot) {
            this.status = status;
            this.ready = ready;
            this.reconnectable = reconnectable;
            this.snapshot = snapshot;
        }
    }

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Listener listener;
    private final ThreadPoolExecutor reads = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(1), task -> new Thread(task, "DeskHelm events"));
    private final ExecutorService writes = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS,
            new SynchronousQueue<>(), task -> new Thread(task, "DeskHelm control"));
    private final ExecutorService cleanup = new ThreadPoolExecutor(2, 2, 0, TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(2), task -> new Thread(task, "DeskHelm disconnect"));
    private OperatorWire.Endpoint endpoint;
    private Stream stream;
    private Attempt visibleAttempt;
    private Send pending;
    private View view = new View("signed_out", false, false, null);
    private boolean suspended;
    private boolean closed;

    public OperatorClient(Listener listener) {
        this.listener = listener;
    }

    public void connect(String entryLink) {
        if (closed) return;
        stopStream();
        try {
            endpoint = OperatorWire.parseEntry(entryLink);
        } catch (IllegalArgumentException error) {
            endpoint = null;
            publish("invalid_link", null, null);
            return;
        }
        startStream("connecting", null);
    }

    public void reconnect() {
        if (endpoint != null && !suspended && !closed) startStream("reconnecting", view.snapshot);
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
        reconnect();
    }

    public void disconnect() {
        if (closed) return;
        stopStream();
        endpoint = null;
        publish("signed_out", null, null);
    }

    public void close() {
        if (closed) return;
        closed = true;
        stopStream();
        endpoint = null;
        visibleAttempt = null;
        view = new View("signed_out", false, false, null);
        reads.shutdownNow();
        writes.shutdownNow();
        cleanup.shutdown();
    }

    public void send(JSONObject body) {
        if (closed) return;
        Object id = body == null ? null : body.opt("command_id");
        if (!(id instanceof String) || !COMMAND_ID.matcher((String) id).matches()) {
            deliverResult("", "invalid_control_request");
            return;
        }
        Attempt attempt = visibleAttempt;
        if (!view.ready || attempt == null) {
            deliverResult((String) id, "command_not_sent");
            return;
        }
        if (pending != null) {
            deliverResult((String) id, "client_busy");
            return;
        }
        Send request;
        try {
            request = new Send(attempt, body, (String) id, view.snapshot.getString("epoch"));
        } catch (JSONException error) {
            deliverResult((String) id, "invalid_control_request");
            return;
        }
        String rejected = attempt.reserve(request, false);
        if (rejected != null) {
            deliverResult(request.id, rejected);
            return;
        }
        pending = request;
        main.postDelayed(request.timeout, COMMAND_TIMEOUT_MS);
        try {
            writes.execute(() -> post(request));
        } catch (RejectedExecutionException error) {
            request.complete("client_busy");
        }
    }

    private void startStream(String status, JSONObject snapshot) {
        stopStream();
        if (!suspended) {
            stream = new Stream(endpoint, snapshot);
            reads.execute(stream);
        }
        publish(status, snapshot, null);
    }

    private void stopStream() {
        if (stream == null) return;
        Stream previous = stream;
        stream = null;
        previous.stop();
        reads.remove(previous);
    }

    private void publish(String status, JSONObject snapshot, Attempt attempt) {
        visibleAttempt = attempt;
        view = new View(status, status.equals("connected"), endpoint != null, snapshot);
        listener.onState(view);
    }

    private void unauthorized(Stream source) {
        if (stream != source) return;
        stopStream();
        endpoint = null;
        publish("unauthorized", null, null);
    }

    private void deliverResult(String id, String code) {
        main.post(() -> {
            if (!closed) listener.onResult(id, code);
        });
    }

    private void post(Send send) {
        HttpURLConnection connection = null;
        boolean tracked = false;
        String result = "command_not_sent";
        try {
            connection = send.attempt.source.endpoint.open("/api/control", COMMAND_TIMEOUT_MS);
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Accept", "application/json");
            // The system HTTP client cannot replay a streamed request body.
            connection.setFixedLengthStreamingMode(send.bytes.length);
            tracked = send.wire.attach(connection);
            if (tracked) {
                result = send.attempt.reserve(send, true);
                if (result == null) {
                    try (OutputStream output = connection.getOutputStream()) {
                        if (send.done()) return;
                        output.write(send.bytes);
                    }
                    result = OperatorWire.receipt(connection, send.id);
                }
            }
        } catch (IOException | JSONException | SecurityException error) {
            result = send.started ? "request_lost" : "command_not_sent";
        } finally {
            send.complete(result == null ? "request_lost" : result);
            if (tracked) send.wire.finish(connection);
            else if (connection != null) connection.disconnect();
        }
    }

    private final class Stream implements Runnable {
        final OperatorWire.Endpoint endpoint;
        private JSONObject snapshot;
        private Attempt attempt;
        private Thread worker;
        private boolean stopped;
        private Runnable delivery;
        private String nextStatus;
        private JSONObject nextSnapshot;
        private Attempt nextAttempt;

        Stream(OperatorWire.Endpoint endpoint, JSONObject snapshot) {
            this.endpoint = endpoint;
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
                    } catch (IOException | JSONException | SecurityException error) {
                        // A fresh read is safe after a transport error or revision gap.
                    } finally {
                        opening.end();
                    }
                    enqueue("connection_error", snapshot, null);
                    if (opening.receivedSnapshot) delay = 1_000;
                    Thread.sleep(delay);
                    delay = Math.min(delay * 2, 30_000);
                    enqueue("reconnecting", snapshot, null);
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
                    enqueue(connected ? "connected" : "bridge_unavailable", snapshot, connected ? opening : null);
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

        private synchronized void enqueue(String status, JSONObject snapshot, Attempt present) {
            if (stopped) return;
            nextStatus = status;
            nextSnapshot = snapshot;
            nextAttempt = present;
            if (delivery == null) {
                delivery = this::flush;
                main.post(delivery);
            }
        }

        private void flush() {
            String status;
            JSONObject snapshot;
            Attempt present;
            synchronized (this) {
                delivery = null;
                if (stopped) return;
                status = nextStatus;
                snapshot = nextSnapshot;
                present = nextAttempt;
            }
            if (stream == this) publish(status, snapshot, present);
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
        final Request wire = new Request();
        private JSONObject snapshot;
        private Send reserved;
        private boolean ended;
        boolean receivedSnapshot;

        Attempt(Stream source) {
            this.source = source;
        }

        synchronized boolean active() {
            return !ended;
        }

        void update(JSONObject next) {
            Send displaced = null;
            synchronized (this) {
                if (ended) return;
                if (snapshot != null && !snapshot.opt("epoch").equals(next.opt("epoch"))) {
                    displaced = reserved;
                    reserved = null;
                }
                snapshot = next;
                receivedSnapshot = true;
            }
            if (displaced != null) displaced.cancel();
        }

        synchronized String reserve(Send send, boolean begin) {
            if (ended || snapshot == null || !snapshot.optBoolean("connected")
                    || !send.epoch.equals(snapshot.opt("epoch"))) return "command_not_sent";
            JSONObject session = OperatorProjection.session(snapshot, send.key);
            if (session == null || !"active".equals(session.opt("lifecycle"))) return "target_inactive";
            if (send.approvalId != null) {
                JSONObject ticket = ticket(session, send.approvalId);
                if (ticket == null) return "approval_not_found";
                String expectedKind = send.kind.equals("answer") ? "input" : "approval";
                if (!ticket.optBoolean("answerable") || !expectedKind.equals(ticket.opt("kind"))) return "unsupported";
                if (ticket.optLong("expires_at") <= System.currentTimeMillis()) return "expired";
            }
            if (begin) return reserved == send && send.start() ? null : "command_not_sent";
            reserved = send;
            return null;
        }

        synchronized void finished(Send send) {
            if (reserved == send) reserved = null;
        }

        void end() {
            Send abandoned;
            synchronized (this) {
                if (ended) return;
                ended = true;
                abandoned = reserved;
                reserved = null;
            }
            if (abandoned != null) abandoned.cancel();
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

    private final class Send {
        final Attempt attempt;
        final String id;
        final String epoch;
        final String key;
        final String kind;
        final String approvalId;
        final byte[] bytes;
        final Request wire = new Request();
        final Runnable timeout = this::cancel;
        boolean started;
        private boolean completed;

        Send(Attempt attempt, JSONObject value, String id, String epoch) throws JSONException {
            this.attempt = attempt;
            this.id = id;
            this.epoch = epoch;
            key = OperatorProjection.target(value);
            kind = OperatorProjection.text(value, "kind");
            switch (kind) {
                case "approve":
                case "reject":
                case "answer":
                    approvalId = OperatorProjection.identity(OperatorProjection.text(value, "approval_id"));
                    break;
                case "focus":
                case "interrupt":
                case "submit_prompt":
                    approvalId = null;
                    break;
                default:
                    throw new JSONException("Invalid command kind");
            }
            String json = value.toString();
            if (json == null || json.length() > OperatorWire.MAX_CONTROL_BYTES) throw new JSONException("Invalid command body");
            bytes = json.getBytes(StandardCharsets.UTF_8);
            if (bytes.length > OperatorWire.MAX_CONTROL_BYTES) throw new JSONException("Invalid command body");
        }

        synchronized boolean start() {
            if (completed) return false;
            started = true;
            return true;
        }

        synchronized boolean done() {
            return completed;
        }

        void cancel() {
            complete(null);
            wire.stop();
        }

        void complete(String result) {
            String code;
            synchronized (this) {
                if (completed) return;
                completed = true;
                code = result == null ? (started ? "request_lost" : "command_not_sent") : result;
            }
            attempt.finished(this);
            main.post(() -> {
                main.removeCallbacks(timeout);
                if (pending == this) pending = null;
                if (closed) return;
                if (code.equals("unauthorized")) unauthorized(attempt.source);
                listener.onResult(id, code);
            });
        }
    }

    /** Cancel off the main thread because disconnect can wait on a system socket lock. */
    private final class Request {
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
