package io.deskhelm.android;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;
import java.util.function.BooleanSupplier;
import java.util.regex.Pattern;

final class PairingInvitation {
    private static final String PREFIX = "deskhelm://pair?";
    private static final Pattern PORT = Pattern.compile("[1-9][0-9]{0,4}");
    private static final Pattern CODE = Pattern.compile("[A-Za-z0-9_-]{32}");

    final PairingEndpoint host;
    private final byte[] body;

    private PairingInvitation(PairingEndpoint host, String code) {
        this.host = host;
        // The validated code alphabet is safe in a JSON string literal.
        body = ("{\"code\":\"" + code + "\"}").getBytes(StandardCharsets.UTF_8);
    }

    static PairingInvitation parse(String qr) {
        if (qr == null || qr.length() > 256 || !qr.startsWith(PREFIX)) throw new IllegalArgumentException();
        String[] fields = qr.substring(PREFIX.length()).split("&", -1);
        if (fields.length != 5) throw new IllegalArgumentException();
        Map<String, String> values = new HashMap<>();
        for (String field : fields) {
            int separator = field.indexOf('=');
            if (separator <= 0 || values.put(field.substring(0, separator), field.substring(separator + 1)) != null) {
                throw new IllegalArgumentException();
            }
        }
        String ip = values.get("host");
        String port = values.get("port");
        String pin = values.get("pin");
        String code = values.get("code");
        if (ip == null || port == null || pin == null || code == null
                || !PORT.matcher(port).matches() || !CODE.matcher(code).matches()) {
            throw new IllegalArgumentException();
        }
        PairingEndpoint.Mode mode = PairingEndpoint.Mode.fromVersion(values.get("v"));
        return new PairingInvitation(new PairingEndpoint(mode, ip, Integer.parseInt(port), pin), code);
    }

    HttpURLConnection open(int timeoutMs) throws IOException {
        HttpURLConnection connection = host.open("/api/pair", timeoutMs);
        connection.setRequestMethod("POST");
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "application/json");
        connection.setRequestProperty("Accept", "application/json");
        // A one-use invitation must never be replayed by the HTTP client.
        connection.setFixedLengthStreamingMode(body.length);
        return connection;
    }

    PairedHost exchange(HttpURLConnection connection, BooleanSupplier canceled) throws IOException, JSONException {
        try (OutputStream output = connection.getOutputStream()) {
            if (canceled.getAsBoolean()) return null;
            output.write(body);
        }
        int status = connection.getResponseCode();
        if (status == 403) throw new Rejected();
        if (status != 201 || !OperatorWire.hasMediaType(connection, "application/json")) throw new IOException();
        JSONObject response = OperatorWire.readObject(connection.getInputStream(), 1024);
        if (response.length() != 2) throw new IOException();
        return new PairedHost(host, response.opt("token"), response.opt("device_id"));
    }

    static final class Rejected extends IOException {}
}
