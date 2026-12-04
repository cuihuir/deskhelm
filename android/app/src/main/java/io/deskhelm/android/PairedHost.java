package io.deskhelm.android;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.regex.Pattern;

final class PairedHost {
    private static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{43}");
    private static final Pattern DEVICE_ID = Pattern.compile("[A-Za-z0-9_-]{16}");

    final PairingEndpoint host;
    final String token;
    final String deviceId;

    PairedHost(PairingEndpoint host, Object token, Object deviceId) {
        if (!(token instanceof String) || !TOKEN.matcher((String) token).matches()
                || !(deviceId instanceof String) || !DEVICE_ID.matcher((String) deviceId).matches()) {
            throw new IllegalArgumentException();
        }
        this.host = host;
        this.token = (String) token;
        this.deviceId = (String) deviceId;
    }

    static PairedHost fromRecord(JSONObject value) throws JSONException {
        PairingEndpoint.Mode mode = recordMode(value.opt("v"));
        PairingEndpoint host = new PairingEndpoint(mode, value.getString("host"), value.getInt("port"),
                value.getString("pin"));
        return new PairedHost(host, value.opt("token"), value.opt("device_id"));
    }

    static PairingEndpoint.Mode recordMode(Object version) {
        // A missing version identifies records written before relay pairing was introduced.
        return version == null ? PairingEndpoint.Mode.LAN : PairingEndpoint.Mode.fromVersion(version);
    }

    JSONObject toRecord() throws JSONException {
        JSONObject value = new JSONObject().put("host", host.ip).put("port", host.port).put("pin", host.pin)
                .put("token", token).put("device_id", deviceId);
        if (host.mode == PairingEndpoint.Mode.RELAY) value.put("v", host.mode.version);
        return value;
    }

    boolean sameIdentity(PairingEndpoint other) {
        return host.ip.equals(other.ip) && host.port == other.port && host.pin.equals(other.pin);
    }
}
