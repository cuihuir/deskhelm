package io.deskhelm.android;

import android.net.Uri;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.util.concurrent.TimeUnit;

/** One subagent's transcript, read only while its page is open (ADR 0074). */
final class AgentFeed implements Runnable {
    interface Listener {
        /** Items are null until the first snapshot; a message says why nothing arrives. */
        void onFeed(AgentFeed feed, JSONArray items, String message);
    }

    private static final int TIMEOUT_MS = 45_000;
    private static final int RETRY_MS = 2_000;

    final String key;
    final String ref;
    final long generation;
    private final OperatorWire.Endpoint endpoint;
    private final OperatorClient.Request wire;
    private final Listener listener;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Thread worker = new Thread(this, "DeskHelm subagent");
    private final Runnable delivery = this::deliver;
    private volatile boolean stopped;
    private JSONArray items;
    private String message = "";
    private boolean queued;

    AgentFeed(OperatorWire.Endpoint endpoint, OperatorClient.Request wire, long generation, String key, String ref,
              Listener listener) {
        this.endpoint = endpoint;
        this.wire = wire;
        this.generation = generation;
        this.key = key;
        this.ref = ref;
        this.listener = listener;
    }

    void start() {
        worker.start();
    }

    void stop() {
        stopped = true;
        main.removeCallbacks(delivery);
        worker.interrupt();
        wire.stop();
    }

    @Override public void run() {
        while (!stopped) {
            try {
                if (!read()) return;
            } catch (IOException | JSONException | SecurityException error) {
                // Reading again is safe: it starts from a snapshot.
            }
            if (stopped) return;
            publish(null, "暂时读不到这个子代理的记录，正在重试…");
            try {
                Thread.sleep(RETRY_MS);
            } catch (InterruptedException interrupted) {
                return;
            }
        }
    }

    private boolean read() throws IOException, JSONException {
        HttpURLConnection connection = endpoint.open(
                "/api/agent/events?key=" + Uri.encode(key) + "&agent=" + Uri.encode(ref), TIMEOUT_MS);
        connection.setRequestProperty("Accept", "text/event-stream");
        if (!wire.attach(connection)) {
            connection.disconnect();
            return false;
        }
        try {
            if (connection.getResponseCode() != 200 || !OperatorWire.hasMediaType(connection, "text/event-stream")) {
                throw new IOException();
            }
            try (InputStream input = connection.getInputStream()) {
                OperatorWire.Events events = new OperatorWire.Events(input);
                OperatorProjection.Items projection = new OperatorProjection.Items();
                boolean opened = false;
                OperatorWire.Event event;
                while ((event = events.next(System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(TIMEOUT_MS), opened)) != null) {
                    if (stopped) return false;
                    if (event == OperatorWire.HEARTBEAT || !projection.apply(event)) continue;
                    opened = true;
                    publish(projection.items(), "");
                }
            }
            return true;
        } finally {
            wire.finish(connection);
        }
    }

    private synchronized void publish(JSONArray next, String text) {
        if (next != null) items = next;
        message = text;
        if (queued) return;
        queued = true;
        main.post(delivery);
    }

    private void deliver() {
        JSONArray current;
        String text;
        synchronized (this) {
            queued = false;
            current = items;
            text = message;
        }
        if (!stopped) listener.onFeed(this, current, text);
    }
}
