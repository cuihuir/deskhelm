package io.deskhelm.android;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.HashSet;
import java.util.Iterator;
import java.util.Set;

/** Applies each wire revision once and copies only the branches that change. */
final class OperatorProjection {
    private static final int MAX_SESSIONS = 64;
    private static final int MAX_ITEMS = 200;
    private static final long MAX_REVISION = 9_007_199_254_740_991L;
    private static final String[] SESSION_FIELDS = {"epoch", "rev", "connected", "notice", "focus", "sessions"};

    /** The items of one subagent, from a stream with revisions of its own. */
    static final class Items {
        private JSONArray items;
        private long revision;

        JSONArray items() {
            return items;
        }

        boolean apply(OperatorWire.Event event) throws JSONException {
            JSONObject payload = event.payload;
            long next = revision(payload);
            if (items == null) {
                require(event.name.equals("snapshot"));
                JSONArray incoming = payload.getJSONArray("items");
                require(incoming.length() <= MAX_ITEMS && weight(incoming) <= OperatorWire.MAX_EVENT_BYTES);
                Set<String> ids = new HashSet<>();
                for (int index = 0; index < incoming.length(); index++) {
                    require(ids.add(itemId(incoming.getJSONObject(index))));
                }
                items = incoming;
                revision = next;
                return true;
            }
            if (next <= revision) return false;
            require(event.name.equals("patch") && next == revision + 1);
            String operation = text(payload, "op");
            JSONObject item = operation.equals("upsert") ? payload.getJSONObject("item") : null;
            int at = indexOf(items, "id", item == null ? itemId(payload) : itemId(item));
            if (operation.equals("append")) {
                item = append(at < 0 ? null : items.getJSONObject(at), payload);
                require(item != null);
            } else {
                require(operation.equals("upsert") || operation.equals("remove"));
            }
            JSONArray after = new JSONArray();
            for (int index = 0; index < items.length(); index++) {
                if (index != at) after.put(items.get(index));
                else if (item != null) after.put(item);
            }
            if (at == -1 && item != null) after.put(item);
            require(after.length() <= MAX_ITEMS + 1);
            items = after;
            revision = next;
            return true;
        }
    }

    private JSONObject view;
    private long transcriptWeight;
    private boolean opened;

    OperatorProjection(JSONObject baseline) {
        view = baseline;
    }

    JSONObject view() {
        return view;
    }

    boolean apply(OperatorWire.Event event) throws JSONException {
        JSONObject payload = event.payload;
        long revision = revision(payload);
        if (!opened) {
            require(event.name.equals("snapshot"));
            String epoch = epoch(payload);
            require(view == null || !epoch.equals(view.opt("epoch")) || revision >= revision(view));
            snapshot(payload);
            opened = true;
            return true;
        }

        long current = revision(view);
        // The server subscribes before taking a snapshot, so its queue can still
        // contain events already covered by the snapshot.
        if (revision <= current) return false;
        require(revision == current + 1);
        switch (event.name) {
            case "snapshot":
                snapshot(payload);
                break;
            case "sessions":
                require(epoch(payload).equals(view.opt("epoch")));
                sessions(payload);
                break;
            case "patch":
                require(!payload.has("epoch") || epoch(payload).equals(view.opt("epoch")));
                patch(payload, revision);
                break;
            default:
                throw invalid();
        }
        return true;
    }

    private void snapshot(JSONObject payload) throws JSONException {
        Set<String> keys = validateSessions(payload);
        JSONObject incoming = payload.getJSONObject("transcripts");
        require(incoming.length() <= MAX_SESSIONS);
        JSONObject transcripts = new JSONObject();
        Iterator<String> names = incoming.keys();
        while (names.hasNext()) {
            String key = names.next();
            JSONArray items = incoming.getJSONArray(key);
            require(items.length() <= MAX_ITEMS);
            Set<String> itemIds = new HashSet<>();
            for (int index = 0; index < items.length(); index++) {
                require(itemIds.add(itemId(items.getJSONObject(index))));
            }
            if (keys.contains(key)) transcripts.put(key, items);
        }
        JSONObject next = withSessionFields(new JSONObject(), payload);
        next.put("words", payload.getJSONObject("words"));
        next.put("transcripts", transcripts);
        save(next, weight(transcripts));
    }

    private void sessions(JSONObject payload) throws JSONException {
        Set<String> keys = validateSessions(payload);
        JSONObject transcripts = copy(view.getJSONObject("transcripts"));
        long nextWeight = transcriptWeight;
        Iterator<String> names = view.getJSONObject("transcripts").keys();
        while (names.hasNext()) {
            String key = names.next();
            if (!keys.contains(key)) nextWeight -= key.length() + weight(transcripts.remove(key));
        }
        JSONObject next = withSessionFields(copy(view), payload);
        next.put("transcripts", transcripts);
        save(next, nextWeight);
    }

    private void patch(JSONObject payload, long revision) throws JSONException {
        String key = targetKey(text(payload, "key"));
        String operation = text(payload, "op");
        JSONObject timelines = view.getJSONObject("transcripts");
        JSONArray before = timelines.optJSONArray(key);
        JSONArray sessions = view.getJSONArray("sessions");
        int sessionIndex = indexOf(sessions, "key", key);
        JSONObject item = operation.equals("upsert") ? payload.getJSONObject("item") : null;
        String id = item == null ? itemId(payload) : itemId(item);
        int itemIndex = before == null ? -1 : indexOf(before, "id", id);
        JSONObject previous = itemIndex < 0 ? null : before.getJSONObject(itemIndex);
        if (operation.equals("append")) {
            item = append(previous, payload);
            require(item != null || sessionIndex == -1);
        } else {
            require(operation.equals("upsert") || operation.equals("remove"));
        }

        JSONObject next = copy(view);
        long nextWeight = transcriptWeight;
        if (item != null || previous != null) {
            JSONArray after = new JSONArray();
            int size = before == null ? 0 : before.length();
            for (int index = 0; index < size; index++) {
                if (index != itemIndex) after.put(before.get(index));
                else if (item != null) after.put(item);
            }
            if (itemIndex == -1) after.put(item);
            // The server can send an upsert just before the matching eviction.
            require(after.length() <= MAX_ITEMS + 1);
            JSONObject nextTimelines = copy(timelines);
            nextTimelines.put(key, after);
            require(nextTimelines.length() <= MAX_SESSIONS);
            next.put("transcripts", nextTimelines);
            if (before == null) nextWeight += key.length() + weight(after);
            else nextWeight += weight(item) - weight(previous);
        }

        next.put("rev", revision);
        if (sessionIndex >= 0 && (payload.has("preview") || payload.has("updated_at"))) {
            JSONArray nextSessions = new JSONArray();
            for (int index = 0; index < sessions.length(); index++) {
                JSONObject session = sessions.getJSONObject(index);
                if (index == sessionIndex) {
                    session = copy(session);
                    if (payload.has("preview")) session.put("preview", text(payload, "preview"));
                    if (payload.has("updated_at")) session.put("updated_at", number(payload, "updated_at"));
                }
                nextSessions.put(session);
            }
            next.put("sessions", nextSessions);
        }
        save(next, nextWeight);
    }

    private void save(JSONObject next, long nextWeight) throws JSONException {
        require(nextWeight + weight(next.getJSONArray("sessions")) + weight(next.getJSONObject("words"))
                <= OperatorWire.MAX_EVENT_BYTES);
        view = next;
        transcriptWeight = nextWeight;
    }

    private static JSONObject append(JSONObject previous, JSONObject payload) throws JSONException {
        String field = text(payload, "field");
        require(field.equals("text") || field.equals("output"));
        String chunk = text(payload, "text");
        long trim = payload.has("trim") ? number(payload, "trim") : 0;
        if (previous == null) return null;
        String before = text(previous, field);
        int codePoints = before.codePointCount(0, before.length());
        require(trim <= codePoints);
        int limit = field.equals("text") ? 64 * 1024 : 32 * 1024;
        require(codePoints - trim + chunk.codePointCount(0, chunk.length()) <= limit);
        JSONObject next = copy(previous);
        next.put(field, before.substring(before.offsetByCodePoints(0, (int) trim)) + chunk);
        return next;
    }

    private static JSONObject withSessionFields(JSONObject into, JSONObject payload) throws JSONException {
        for (String field : SESSION_FIELDS) into.put(field, payload.get(field));
        return into;
    }

    private static Set<String> validateSessions(JSONObject payload) throws JSONException {
        epoch(payload);
        require(payload.opt("connected") instanceof Boolean);
        require(payload.get("focus") == JSONObject.NULL || payload.opt("focus") instanceof String);
        text(payload, "notice");
        JSONArray sessions = payload.getJSONArray("sessions");
        require(sessions.length() <= MAX_SESSIONS);
        Set<String> keys = new HashSet<>();
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.getJSONObject(index);
            String key = text(session, "key");
            require(key.equals(target(session)) && keys.add(key));
        }
        return keys;
    }

    static String target(JSONObject value) throws JSONException {
        return identity(text(value, "agent_id")) + '\u001f' + identity(text(value, "session_id"))
                + '\u001f' + identity(text(value, "project_id"));
    }

    static JSONObject session(JSONObject view, String key) {
        if (view == null) return null;
        JSONArray sessions = view.optJSONArray("sessions");
        int index = indexOf(sessions, "key", key);
        return index < 0 ? null : sessions.optJSONObject(index);
    }

    private static int indexOf(JSONArray items, String field, String value) {
        if (items != null) {
            for (int index = 0; index < items.length(); index++) {
                JSONObject item = items.optJSONObject(index);
                if (item != null && value.equals(item.opt(field))) return index;
            }
        }
        return -1;
    }

    private static String targetKey(String key) throws JSONException {
        String[] parts = key.split("\u001f", -1);
        require(parts.length == 3);
        for (String part : parts) identity(part);
        return key;
    }

    static String identity(String value) throws JSONException {
        require(!value.isEmpty() && value.equals(value.trim()) && value.codePointCount(0, value.length()) <= 256);
        for (int index = 0; index < value.length(); index++) require(value.charAt(index) >= ' ');
        return value;
    }

    private static String itemId(JSONObject object) throws JSONException {
        String id = text(object, "id");
        require(!id.isEmpty() && id.length() <= 1024);
        return id;
    }

    private static String epoch(JSONObject payload) throws JSONException {
        String epoch = text(payload, "epoch");
        require(!epoch.isEmpty() && epoch.length() <= 128);
        return epoch;
    }

    private static long revision(JSONObject value) throws JSONException {
        long revision = number(value, "rev");
        require(revision <= MAX_REVISION);
        return revision;
    }

    static long number(JSONObject object, String name) throws JSONException {
        Object value = object.get(name);
        require(value instanceof Integer || value instanceof Long);
        long number = ((Number) value).longValue();
        require(number >= 0);
        return number;
    }

    static String text(JSONObject object, String name) throws JSONException {
        Object value = object.get(name);
        require(value instanceof String);
        return (String) value;
    }

    private static JSONObject copy(JSONObject object) throws JSONException {
        JSONObject copy = new JSONObject();
        Iterator<String> keys = object.keys();
        while (keys.hasNext()) {
            String key = keys.next();
            copy.put(key, object.get(key));
        }
        return copy;
    }

    private static long weight(Object value) {
        if (value == null) return 0;
        if (value instanceof String) return 16L + ((String) value).length();
        long weight = 16;
        if (value instanceof JSONObject) {
            JSONObject object = (JSONObject) value;
            Iterator<String> keys = object.keys();
            while (keys.hasNext()) {
                String key = keys.next();
                weight += key.length() + weight(object.opt(key));
            }
        } else if (value instanceof JSONArray) {
            JSONArray array = (JSONArray) value;
            for (int index = 0; index < array.length(); index++) weight += weight(array.opt(index));
        }
        return weight;
    }

    private static void require(boolean valid) throws JSONException {
        if (!valid) throw invalid();
    }

    private static JSONException invalid() {
        return new JSONException("Invalid operator state revision");
    }
}
