package io.deskhelm.android;

import static io.deskhelm.android.Language.text;
import static io.deskhelm.android.OperatorUi.array;
import static io.deskhelm.android.OperatorUi.first;
import static io.deskhelm.android.OperatorUi.string;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Map;
import java.util.Set;

/** What a session needs the user for, as notifications of the computer connected now (ADR 0076). */
final class SessionAlerts {
    static final int WATCH_ID = 1;
    private static final int ALERT_ID = 2;
    private static final int DETAIL_CHARS = 1000;
    private static final String WATCH = "watch";
    private static final String NEEDS = "needs_you";
    private static final String DONE = "turn_ended";

    private final Context context;
    private final NotificationManager manager;
    // Tag -> its session key, for the notifications this object raised.
    private final Map<String, String> posted = new HashMap<>();
    // What was announced, or was on screen, is not announced again.
    private final Set<String> known = new HashSet<>();
    // Session key -> its latest finished turn.
    private final Map<String, String> turns = new HashMap<>();
    private String scope = "";
    private String language = Language.code();
    // Set while notifications already shown are only worded again.
    private boolean rewording;

    SessionAlerts(Context context) {
        this.context = context.getApplicationContext();
        manager = context.getSystemService(NotificationManager.class);
        // Those of an earlier process can no longer be kept up to date.
        manager.cancelAll();
    }

    /** Channels made in another language take the new names; before the first use there are none. */
    static void renameChannels(Context context) {
        if (context.getSystemService(NotificationManager.class).getNotificationChannel(WATCH) != null) channels(context);
    }

    static void channels(Context context) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        NotificationChannel watch = new NotificationChannel(WATCH, text(R.string.channel_watch), NotificationManager.IMPORTANCE_LOW);
        watch.setShowBadge(false);
        manager.createNotificationChannel(watch);
        manager.createNotificationChannel(
                new NotificationChannel(NEEDS, text(R.string.channel_needs), NotificationManager.IMPORTANCE_HIGH));
        manager.createNotificationChannel(
                new NotificationChannel(DONE, text(R.string.channel_done), NotificationManager.IMPORTANCE_DEFAULT));
    }

    static Notification watching(Context context, String text, Intent stop) {
        return new Notification.Builder(context, WATCH)
                .setSmallIcon(R.drawable.notification)
                .setContentTitle(text(R.string.watch_title))
                .setGroup(WATCH)
                .setContentText(text)
                .setOngoing(true)
                .setShowWhen(false)
                .setContentIntent(PendingIntent.getActivity(context, 0, open(context), PendingIntent.FLAG_IMMUTABLE))
                .addAction(new Notification.Action.Builder(null, text(R.string.watch_stop),
                        PendingIntent.getService(context, 0, stop, PendingIntent.FLAG_IMMUTABLE)).build())
                .build();
    }

    private static Intent open(Context context) {
        return new Intent(context, MainActivity.class).setAction(Intent.ACTION_MAIN)
                .addCategory(Intent.CATEGORY_LAUNCHER)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
    }

    void clear() {
        for (String tag : posted.keySet()) manager.cancel(tag, ALERT_ID);
        posted.clear();
        known.clear();
        turns.clear();
        scope = "";
    }

    /** Compares the connected computer's sessions with what was announced. */
    void update(String host, JSONObject snapshot, String visible) {
        String next = host + '\n' + string(snapshot, "epoch");
        if (!next.equals(scope)) {
            clear();
            scope = next;
        }
        rewording = !language.equals(Language.code());
        language = Language.code();
        Map<String, String> wanted = new HashMap<>();
        Set<String> present = new HashSet<>();
        Set<String> tickets = new HashSet<>();
        JSONArray sessions = array(snapshot, "sessions");
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.optJSONObject(index);
            String key = string(session, "key");
            if (key.isEmpty() || MainActivity.presenceOnly(session)) continue;
            present.add(key);
            boolean seen = key.equals(visible);
            boolean approval = false;
            for (JSONObject ticket : MainActivity.liveTickets(session)) {
                String id = string(ticket, "approval_id");
                approval |= !"input".equals(string(ticket, "kind"));
                tickets.add(id);
                if ((known.add(id) || again(id)) && !seen) ticket(host, snapshot, session, ticket);
                if (!seen) wanted.put(id, key);
            }
            String attention = "attention:" + key;
            if (session.optBoolean("attention") && !approval) {
                tickets.add(attention);
                if ((known.add(attention) || again(attention)) && !seen) {
                    post(attention, key, needs(host, session, attention, text(R.string.waiting_approval), text(R.string.alert_in_agent)).build());
                }
                if (!seen) wanted.put(attention, key);
            }
            JSONObject turn = lastTurn(snapshot, key);
            String last = string(turn, "id");
            String tag = "turn:" + key;
            String activity = string(session, "activity");
            boolean busy = "working".equals(activity) || activity.startsWith("waiting");
            // A turn's end arrives before the session is idle, so a busy one is looked at again.
            // A session met for the first time only sets where to start from.
            String before = turns.get(key);
            if (before == null || seen || !busy) turns.put(key, last);
            if ((before != null && !before.equals(last) || again(tag)) && !last.isEmpty() && !busy && !seen
                    && !"interrupted".equals(string(turn, "status"))) {
                boolean failed = "failed".equals(string(turn, "status"));
                post(tag, key, builder(host, DONE, session, tag, failed ? text(R.string.alert_turn_failed) : text(R.string.alert_turn_done),
                        string(session, "preview")).build());
            }
            if (posted.containsKey(tag) && !busy && !seen) wanted.put(tag, key);
        }
        turns.keySet().retainAll(present);
        known.retainAll(tickets);
        // Answered, expired, on screen or gone: it no longer needs a notification.
        for (Iterator<String> tags = posted.keySet().iterator(); tags.hasNext();) {
            String tag = tags.next();
            if (wanted.containsKey(tag)) continue;
            manager.cancel(tag, ALERT_ID);
            tags.remove();
        }
        rewording = false;
    }

    private boolean again(String tag) {
        return rewording && posted.containsKey(tag);
    }

    /** Says how a decision taken on a notification went, unless its request has already left. */
    void outcome(String host, JSONObject snapshot, String key, String approvalId, String text, boolean retry) {
        JSONObject session = MainActivity.findSession(snapshot, key);
        JSONObject ticket = MainActivity.liveTicket(session, approvalId);
        if (ticket == null || !posted.containsKey(approvalId)) return;
        Notification.Builder builder = needs(host, session, approvalId, text, MainActivity.ticketDetail(snapshot, session, ticket));
        if (retry) actions(builder, host, snapshot, session, ticket);
        post(approvalId, key, builder.setOnlyAlertOnce(true).build());
    }

    private void ticket(String host, JSONObject snapshot, JSONObject session, JSONObject ticket) {
        boolean input = "input".equals(string(ticket, "kind"));
        String id = string(ticket, "approval_id");
        Notification.Builder builder = needs(host, session, id, input ? text(R.string.question_open) : text(R.string.waiting_approval),
                MainActivity.ticketDetail(snapshot, session, ticket));
        if (!input) actions(builder, host, snapshot, session, ticket);
        post(id, string(session, "key"), builder.build());
    }

    private void actions(Notification.Builder builder, String host, JSONObject snapshot, JSONObject session, JSONObject ticket) {
        if (!ticket.optBoolean("answerable")) return;
        for (String kind : new String[] {"approve", "reject"}) {
            String id = string(ticket, "approval_id");
            Intent intent = new Intent(context, SessionWatch.Decision.class)
                    .setData(Uri.fromParts("deskhelm", kind + ':' + id, null))
                    .putExtra("kind", kind).putExtra("host", host).putExtra("epoch", string(snapshot, "epoch"))
                    .putExtra("key", string(session, "key")).putExtra("approval", id);
            Notification.Action.Builder action = new Notification.Action.Builder(null,
                    "approve".equals(kind) ? text(R.string.approve_once) : text(R.string.reject),
                    PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
            if (Build.VERSION.SDK_INT >= 31) action.setAuthenticationRequired(true);
            builder.addAction(action.build());
        }
    }

    private Notification.Builder needs(String host, JSONObject session, String tag, String state, String detail) {
        return builder(host, NEEDS, session, tag, state, detail).setCategory(Notification.CATEGORY_REMINDER);
    }

    private Notification.Builder builder(String host, String channel, JSONObject session, String tag, String state, String detail) {
        String key = string(session, "key");
        Intent tap = open(context).setData(Uri.fromParts("deskhelm", tag, null))
                .putExtra("host", host).putExtra("key", key).putExtra("ticket", tag);
        String text = detail.length() > DETAIL_CHARS ? detail.substring(0, DETAIL_CHARS) + "…" : detail;
        String title = state + " · " + MainActivity.sessionProject(session);
        // A locked phone says that something waits, never what.
        Notification hidden = new Notification.Builder(context, channel).setSmallIcon(R.drawable.notification)
                .setContentTitle(state).setContentText(MainActivity.sessionAgent(session)).build();
        return new Notification.Builder(context, channel)
                .setSmallIcon(R.drawable.notification)
                .setContentTitle(title)
                .setSubText(MainActivity.sessionAgent(session))
                // Android folds ungrouped ones together, which would hide the buttons.
                .setGroup(tag)
                .setContentText(first(text, text(R.string.alert_open)))
                .setStyle(new Notification.BigTextStyle().bigText(first(text, text(R.string.alert_open))))
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setPublicVersion(hidden)
                .setAutoCancel(true)
                .setOnlyAlertOnce(rewording)
                .setContentIntent(PendingIntent.getActivity(context, 0, tap,
                        PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
    }

    private void post(String tag, String key, Notification notification) {
        posted.put(tag, key);
        manager.notify(tag, ALERT_ID, notification);
    }

    private static JSONObject lastTurn(JSONObject snapshot, String key) {
        JSONArray items = array(snapshot.optJSONObject("transcripts"), key);
        for (int index = items.length() - 1; index >= 0; index--) {
            JSONObject item = items.optJSONObject(index);
            if ("turn".equals(string(item, "type"))) return item;
        }
        return null;
    }
}
