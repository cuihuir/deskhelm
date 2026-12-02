package io.deskhelm.android;

import java.util.regex.Pattern;

final class PairedHost {
    private static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{43}");
    private static final Pattern DEVICE_ID = Pattern.compile("[A-Za-z0-9_-]{16}");

    final LanHost host;
    final String token;
    final String deviceId;

    PairedHost(LanHost host, Object token, Object deviceId) {
        if (!(token instanceof String) || !TOKEN.matcher((String) token).matches()
                || !(deviceId instanceof String) || !DEVICE_ID.matcher((String) deviceId).matches()) {
            throw new IllegalArgumentException();
        }
        this.host = host;
        this.token = (String) token;
        this.deviceId = (String) deviceId;
    }
}
