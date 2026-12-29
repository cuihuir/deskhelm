package io.deskhelm.android;

import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URI;
import java.net.URISyntaxException;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.regex.Pattern;

final class OperatorWire {
    private static final Pattern SESSION_CATALOG_PATH = Pattern.compile(
            "/api/catalog\\?agent_id=[^&#\\s]+&session_id=[^&#\\s]+&project_id=[^&#\\s]+");
    static final Pattern IMAGE_REF = Pattern.compile("[a-f0-9]{64}");
    private static final Pattern IMAGE_PATH = Pattern.compile(
            "/api/image\\?key=[a-zA-Z0-9_!~*'().%+-]{1,9222}&ref=" + IMAGE_REF + "&size=(?:thumb|original)");
    private static final Pattern AGENT_PATH = Pattern.compile(
            "/api/agent/events\\?key=[a-zA-Z0-9_!~*'().%+-]{1,9222}&agent=[a-zA-Z0-9_!~*'().%+-]{1,3074}");
    static final int MAX_CONTROL_BYTES = 256 * 1024;
    static final int MAX_ATTACHMENT_CONTROL_BYTES = 12 * 1024 * 1024;
    static final int MAX_EVENT_BYTES = 16 * 1024 * 1024;
    private static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{16,256}");
    private static final Pattern RESULT_CODE = Pattern.compile("[a-z][a-z0-9_]{0,63}");
    private static final Pattern LAUNCH_RECEIPT_PATH =
            Pattern.compile("/api/launch\\?epoch=[a-f0-9]{32}&command_id=[A-Za-z0-9_-]{8,64}");
    private static final Pattern LAUNCH_DIRECTORY_PATH =
            Pattern.compile("/api/launch/catalog\\?epoch=[a-f0-9]{32}&directory=[A-Za-z0-9][A-Za-z0-9_-]{0,63}&page=[0-9]{1,3}");

    /** The language the computer words its answers in: zh or en (ADR 0082). */
    static volatile String language = "en";

    static final class Endpoint {
        private final URI origin;
        private final String token;
        private final PairingEndpoint pairedEndpoint;

        private Endpoint(URI origin, String token) {
            this.origin = origin;
            this.token = token;
            pairedEndpoint = null;
        }

        Endpoint(PairedHost saved) {
            origin = null;
            token = saved.token;
            pairedEndpoint = saved.host;
        }

        boolean isPaired() {
            return pairedEndpoint != null;
        }

        HttpURLConnection open(String path, int readTimeoutMs) throws IOException {
            if (!path.equals("/api/events") && !path.equals("/api/control")
                    && !IMAGE_PATH.matcher(path).matches()
                    && !AGENT_PATH.matcher(path).matches()
                    && !SESSION_CATALOG_PATH.matcher(path).matches()
                    && !path.equals("/api/launch/catalog") && !path.equals("/api/launch")
                    && !LAUNCH_DIRECTORY_PATH.matcher(path).matches()
                    && !LAUNCH_RECEIPT_PATH.matcher(path).matches()) throw new IllegalArgumentException();
            HttpURLConnection connection = isPaired() ? pairedEndpoint.open(path, readTimeoutMs)
                    : OperatorWire.open(origin, path, readTimeoutMs);
            connection.setRequestProperty("Authorization", "Bearer " + token);
            return connection;
        }
    }

    static HttpURLConnection open(URI origin, String path, int readTimeoutMs) throws IOException {
        HttpURLConnection connection = (HttpURLConnection)
                origin.resolve(path).toURL().openConnection(Proxy.NO_PROXY);
        connection.setInstanceFollowRedirects(false);
        connection.setUseCaches(false);
        connection.setConnectTimeout(5_000);
        connection.setReadTimeout(readTimeoutMs);
        connection.setRequestProperty("Connection", "close");
        connection.setRequestProperty("Accept-Language", language);
        return connection;
    }

    static Endpoint parseEntry(String link) {
        if (link == null || link.length() > 2048) throw new IllegalArgumentException();
        try {
            URI uri = new URI(link.trim());
            String host = uri.getHost();
            String scheme = uri.getScheme();
            int port = uri.getPort();
            String query = uri.getRawQuery();
            String path = uri.getRawPath();
            if (host == null || scheme == null || port == 0 || port > 65535
                    || uri.getRawUserInfo() != null || uri.getRawFragment() != null
                    || path == null || (!path.isEmpty() && !path.equals("/"))
                    || query == null || !query.startsWith("token=")) {
                throw new IllegalArgumentException();
            }
            String authority = port == -1 ? host : host + ":" + port;
            if (!authority.equalsIgnoreCase(uri.getRawAuthority())) throw new IllegalArgumentException();
            host = host.toLowerCase(Locale.ROOT);
            scheme = scheme.toLowerCase(Locale.ROOT);
            boolean local = host.equals("127.0.0.1") || host.equals("localhost");
            if (!scheme.equals("https") && !(local && scheme.equals("http"))) {
                throw new IllegalArgumentException();
            }
            String token = query.substring("token=".length());
            if (!TOKEN.matcher(token).matches()) throw new IllegalArgumentException();
            return new Endpoint(new URI(scheme, null, host, port, null, null, null), token);
        } catch (URISyntaxException error) {
            // Parser exceptions can quote the original credential-bearing input.
            throw new IllegalArgumentException();
        }
    }

    static String imageType(HttpURLConnection connection) throws IOException {
        String encoding = connection.getContentEncoding();
        if (encoding != null && !"identity".equalsIgnoreCase(encoding)) throw new IOException();
        for (String type : new String[]{"image/jpeg", "image/png", "image/webp", "image/gif"}) {
            if (hasMediaType(connection, type)) return type;
        }
        throw new IOException();
    }

    static boolean hasMediaType(HttpURLConnection connection, String mediaType) {
        String raw = connection.getContentType();
        if (raw == null) return false;
        int end = raw.indexOf(';');
        return mediaType.equalsIgnoreCase((end == -1 ? raw : raw.substring(0, end)).trim());
    }

    static String receipt(HttpURLConnection connection, String id, boolean attachment) throws IOException, JSONException {
        int status = connection.getResponseCode();
        if (status == 401) return "unauthorized";
        if (status != 200 && status != 400 && status != 503
                && !(attachment && (status == 408 || status == 413 || status == 507))) {
            return "request_lost";
        }
        if (!hasMediaType(connection, "application/json")) return "request_lost";
        InputStream response = status == 200 ? connection.getInputStream() : connection.getErrorStream();
        if (response == null) return "request_lost";
        JSONObject payload = readObject(response, 16 * 1024);
        if (status == 400 && "invalid_control_request".equals(payload.opt("error"))) {
            return "invalid_control_request";
        }
        if (status == 503 && "bridge_unavailable".equals(payload.opt("error"))) {
            return "bridge_unavailable";
        }
        if (attachment) {
            Object error = payload.opt("error");
            if (status == 400 && "invalid_attachment".equals(error)
                    || status == 408 && "upload_timeout".equals(error)
                    || status == 413 && "attachment_too_large".equals(error)
                    || status == 507 && "attachment_storage_full".equals(error)
                    || status == 503 && ("upload_busy".equals(error) || "attachment_unavailable".equals(error))) {
                return (String) error;
            }
        }
        Object code = payload.opt("code");
        Object resultStatus = payload.opt("status");
        if (status != 200 || !id.equals(payload.opt("command_id")) || !(code instanceof String)
                || !RESULT_CODE.matcher((String) code).matches()
                || !(payload.opt("duplicate") instanceof Boolean)) return "request_lost";
        boolean accepted = code.equals("focused") || code.equals("dispatched") || code.equals("queued")
                || code.equals("withdrawn") || code.equals("dismissed");
        if (!(accepted ? "accepted" : "rejected").equals(resultStatus)) return "request_lost";
        return (String) code;
    }

    static JSONObject readObject(InputStream response, int limit) throws IOException, JSONException {
        try (InputStream input = response) {
            return object(decode(readBytes(input, limit)));
        }
    }

    static byte[] readBytes(InputStream input, int limit) throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        byte[] chunk = new byte[Math.min(4096, limit)];
        int size;
        while ((size = input.read(chunk)) != -1) {
            if (bytes.size() + size > limit) throw new IOException();
            bytes.write(chunk, 0, size);
        }
        return bytes.toByteArray();
    }

    private static String decode(byte[] bytes) throws IOException {
        return StandardCharsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes)).toString();
    }

    static JSONObject object(String data) throws JSONException {
        // org.json uses recursion to parse nested input.
        int depth = 0;
        int fields = 0;
        boolean quoted = false;
        for (int index = 0; index < data.length(); index++) {
            char next = data.charAt(index);
            if (quoted && next == '\\') index++;
            else if (next == '"') quoted = !quoted;
            else if (!quoted) {
                if ((next == '{' || next == '[') && ++depth > 32) throw new JSONException("JSON nesting");
                if ((next == '}' || next == ']') && --depth < 0) throw new JSONException("JSON nesting");
                if ((next == ',' || next == ':') && ++fields > 350_000) throw new JSONException("JSON field limit");
            }
        }
        if (depth != 0 || quoted) throw new JSONException("Incomplete JSON");
        JSONTokener parser = new JSONTokener(data);
        Object value = parser.nextValue();
        if (!(value instanceof JSONObject) || parser.nextClean() != 0) throw new JSONException("Expected JSON object");
        return (JSONObject) value;
    }

    static final class Event {
        final String name;
        final JSONObject payload;

        Event(String name, JSONObject payload) {
            this.name = name;
            this.payload = payload;
        }
    }

    static final Event HEARTBEAT = new Event("", null);

    static final class Events {
        private final InputStream input;
        private final byte[] buffer = new byte[8192];
        private int cursor;
        private int count;

        Events(InputStream input) {
            this.input = input;
        }

        Event next(long deadlineNanos, boolean opened) throws IOException, JSONException {
            String name = null;
            String data = null;
            int bytes = 0;
            boolean comment = false;
            while (true) {
                byte[] line = line(MAX_EVENT_BYTES - bytes, deadlineNanos);
                if (line == null) return null;
                bytes += line.length + 1;
                if (line.length == 0 || (line.length == 1 && line[0] == '\r')) {
                    if (name != null || data != null) {
                        if (name == null || data == null) throw new IOException();
                        return new Event(name, object(data));
                    }
                    if (opened && comment) return HEARTBEAT;
                    comment = false;
                    bytes = 0;
                    continue;
                }
                if (line[0] == ':') {
                    comment = true;
                    continue;
                }
                String field = decode(line);
                if (field.endsWith("\r")) field = field.substring(0, field.length() - 1);
                if (field.startsWith("event:")) {
                    if (name != null || field.length() > 24) throw new IOException();
                    name = value(field, 6);
                } else if (field.startsWith("data:")) {
                    // The DeskHelm server emits exactly one JSON data field per event.
                    if (data != null) throw new IOException();
                    data = value(field, 5);
                }
            }
        }

        private byte[] line(int limit, long deadlineNanos) throws IOException {
            ByteArrayOutputStream collected = new ByteArrayOutputStream(128);
            while (true) {
                if (deadlineNanos != 0 && System.nanoTime() - deadlineNanos >= 0) throw new IOException();
                if (cursor == count) {
                    count = input.read(buffer);
                    cursor = 0;
                    if (count < 0) return null;
                }
                int end = cursor;
                while (end < count && buffer[end] != '\n') end++;
                int length = end - cursor;
                if (collected.size() + length >= limit) throw new IOException();
                collected.write(buffer, cursor, length);
                cursor = end;
                if (cursor < count) {
                    cursor++;
                    return collected.toByteArray();
                }
            }
        }

        private static String value(String line, int start) {
            return line.substring(line.length() > start && line.charAt(start) == ' ' ? start + 1 : start);
        }
    }

    private OperatorWire() {}
}
