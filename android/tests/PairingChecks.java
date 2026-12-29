package io.deskhelm.android;

import java.util.Arrays;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLSocket;

import static io.deskhelm.android.PairingEndpoint.Mode.LAN;
import static io.deskhelm.android.PairingEndpoint.Mode.RELAY;
public final class PairingChecks {
    private static final String PIN = "0123456789abcdef".repeat(4);
    private static final String CODE = "x".repeat(32);

    public static void main(String[] args) throws Exception {
        pairingModes();
        invalidAddresses();
        invalidInvitations();
        savedRecordModes();
        hostProfiles();
        launchDirectoryPaths();
        sessionImages();
        requestLanguage();
        relayTlsPolicy();
        System.out.println("Android pairing contract checks passed");
    }

    private static String invitation(String version, String ip) {
        return "deskhelm://pair?v=" + version + "&host=" + ip + "&port=8767&pin=" + PIN + "&code=" + CODE;
    }

    private static void pairingModes() {
        for (String ip : new String[]{"10.1.2.3", "172.16.1.2", "172.31.1.2", "192.168.1.2"}) {
            check(PairingInvitation.parse(invitation("1", ip)).host.mode == LAN, "valid LAN address " + ip);
            expectInvalid(() -> PairingInvitation.parse(invitation("2", ip)), "relay address " + ip);
        }
        for (String ip : new String[]{"8.8.8.8", "100.63.3.4", "100.128.3.4", "172.32.3.4", "223.1.1.1"}) {
            check(PairingInvitation.parse(invitation("2", ip)).host.mode == RELAY, "valid relay address " + ip);
            expectInvalid(() -> PairingInvitation.parse(invitation("1", ip)), "LAN address " + ip);
        }
    }

    private static void invalidAddresses() {
        for (String ip : new String[]{
                "0.0.0.0", "100.64.1.1", "100.127.255.255", "127.0.0.1", "169.254.1.1",
                "192.0.0.9", "192.0.2.1", "192.31.196.1", "192.52.193.1", "192.88.99.1", "192.175.48.1",
                "198.18.1.1", "198.19.1.1", "198.51.100.1", "203.0.113.1", "224.0.0.1",
                "240.0.0.1", "255.255.255.255", "08.8.8.8", "8.8.8.256", "8.8.8", "8.8.8.8.",
                "8.8.8.%38", "dns.google", "[::ffff:8.8.8.8]"
        }) {
            expectInvalid(() -> PairingInvitation.parse(invitation("2", ip)), "relay address " + ip);
        }
    }

    private static void invalidInvitations() {
        String valid = invitation("2", "8.8.8.8");
        for (String malformed : new String[]{
                invitation("3", "8.8.8.8"), valid.replace("code=", "v="), valid + "&extra=yes",
                valid.replace("8767", "08767"), valid.replace("8767", "65536"), valid.replace("8767", "443"),
                valid.replace(PIN, PIN.toUpperCase(java.util.Locale.ROOT)), valid + "%20"
        }) {
            expectInvalid(() -> PairingInvitation.parse(malformed), "relay invitation");
        }
    }

    private static void savedRecordModes() {
        check(PairedHost.recordMode(null) == LAN, "legacy record defaults to LAN");
        check(PairedHost.recordMode(RELAY.version) == RELAY, "stored relay version restores relay mode");
        for (Object mode : new Object[]{"3", 2, new Object()}) {
            expectInvalid(() -> PairedHost.recordMode(mode), "saved pairing version");
        }
    }

    private static void hostProfiles() {
        String token = "t".repeat(43);
        String sameDeviceId = "d".repeat(16);
        PairedHost first = new PairedHost(new PairingEndpoint(LAN, "192.168.0.1", 8767, PIN), token, sameDeviceId);
        PairedHost second = new PairedHost(new PairingEndpoint(RELAY, "8.8.8.8", 8767, PIN), token, sameDeviceId);
        HostProfiles one = HostProfiles.EMPTY.add(first);
        String firstId = one.activeId;
        HostProfiles two = one.add(second);
        String secondId = two.activeId;
        check(!firstId.equals(secondId) && two.hosts.size() == 2, "device ids and pins can repeat across origins");
        check(two.select(firstId).activeId.equals(firstId), "switch by stable local id");

        PairedHost updated = new PairedHost(first.host, "u".repeat(43), "e".repeat(16));
        HostProfiles repaired = two.add(updated);
        check(repaired.activeId.equals(firstId) && repaired.hosts.size() == 2, "same origin and pin reuse the id");
        check(repaired.find(firstId).paired == updated, "re-pair updates credentials");
        check(two.find(firstId).paired == first && repaired.find(secondId).paired == second,
                "re-pair preserves other profiles and the prior immutable state");

        PairedHost rotated = new PairedHost(new PairingEndpoint(LAN, first.host.ip, first.host.port,
                "0".repeat(64)), token, sameDeviceId);
        HostProfiles three = repaired.add(rotated);
        String rotatedId = three.activeId;
        check(!rotatedId.equals(firstId) && three.hosts.size() == 3, "same origin with another pin gets a new id");
        HostProfiles afterForget = three.forget(secondId);
        check(afterForget.activeId.equals(rotatedId) && afterForget.find(secondId) == null,
                "forgetting an inactive host preserves the selected host");
        afterForget = afterForget.forget(rotatedId);
        check(afterForget.activeId.equals(firstId) && afterForget.hosts.size() == 1,
                "forgetting the active host selects a remaining profile");
        check(afterForget.find(firstId).paired == updated, "forgetting other hosts preserves existing credentials");
        check(afterForget.forget(firstId).activeId.isEmpty(), "forgetting the last profile clears selection");

        HostProfiles hosted = one;
        for (int index = 1; index < HostProfiles.MAX_HOSTS; index++) {
            hosted = hosted.add(new PairedHost(new PairingEndpoint(LAN, "192.168.0.1", 8767 + index, PIN),
                    token, sameDeviceId));
        }
        check(hosted.canAdd(first.host) && !hosted.canAdd(second.host), "profile limit still permits re-pairing");
    }

    private static void launchDirectoryPaths() throws Exception {
        String base = "/api/launch/catalog?epoch=" + "a".repeat(32) + "&directory=";
        OperatorWire.Endpoint direct = OperatorWire.parseEntry("http://127.0.0.1:8766/?token=" + "t".repeat(32));
        OperatorWire.Endpoint paired = new OperatorWire.Endpoint(new PairedHost(
                new PairingEndpoint(LAN, "192.168.0.1", 8767, PIN), "t".repeat(43), "d".repeat(16)));
        for (OperatorWire.Endpoint endpoint : new OperatorWire.Endpoint[]{direct, paired}) {
            endpoint.open(base + "work&page=0", 5000).disconnect();
            for (String invalid : new String[]{"..", "/home", "a%2fb", "x&extra=1", "x".repeat(65)}) {
                try {
                    endpoint.open(base + invalid + "&page=0", 5000).disconnect();
                    throw new AssertionError("Invalid directory handle was accepted");
                } catch (IllegalArgumentException expected) {
                    // Rejected before opening a connection.
                }
            }
        }
    }

    private static void sessionImages() throws Exception {
        String base = "/api/image?key=claude%1Fsession%1F%E9%A1%B9%E7%9B%AE&ref=";
        OperatorWire.Endpoint direct = OperatorWire.parseEntry("http://127.0.0.1:8766/?token=" + CODE);
        OperatorWire.Endpoint paired = new OperatorWire.Endpoint(new PairedHost(
                new PairingEndpoint(RELAY, "8.8.8.8", 8767, PIN), "t".repeat(43), "d".repeat(16)));
        for (OperatorWire.Endpoint endpoint : new OperatorWire.Endpoint[]{direct, paired}) {
            for (String size : new String[]{"thumb", "original"}) {
                var connection = endpoint.open(base + PIN + "&size=" + size, 5000);
                check(!connection.getInstanceFollowRedirects() && !connection.getUseCaches(), "图片禁用重定向和缓存");
                check(connection.getURL().getPath().equals("/api/image"), "只使用工作站图片端点");
                connection.disconnect();
            }
            for (String invalid : new String[]{"../test", PIN.toUpperCase(java.util.Locale.ROOT), PIN + "a",
                    "a".repeat(63), PIN + "&path=foo", PIN + "&size=thumb"}) {
                try {
                    endpoint.open(base + invalid + "&size=original", 5000).disconnect();
                    throw new AssertionError("接受了无效图片引用");
                } catch (IllegalArgumentException expected) {
                    // 未发送网络请求。
                }
            }
        }
        for (String mime : new String[]{"image/png", "image/jpeg", "image/webp", "image/gif", "image/svg+xml",
                "text/html", "application/json", "image/png-extra"}) {
            var connection = new java.net.HttpURLConnection(null) {
                public String getContentType() { return mime + "; charset=binary"; }
                public String getContentEncoding() { return null; }
                public void connect() { throw new AssertionError(); }
                public void disconnect() { }
                public boolean usingProxy() { return false; }
            };
            boolean accepted = Arrays.asList("image/png", "image/jpeg", "image/webp", "image/gif").contains(mime);
            try {
                check(OperatorWire.imageType(connection).equals(mime) && accepted, "图片类型：" + mime);
            } catch (java.io.IOException invalid) {
                check(!accepted, "图片类型：" + mime);
            }
        }
    }

    private static void requestLanguage() throws Exception {
        OperatorWire.Endpoint direct = OperatorWire.parseEntry("http://127.0.0.1:8766/?token=" + CODE);
        PairingEndpoint paired = new PairingEndpoint(LAN, "192.168.0.1", 8767, PIN);
        for (String language : new String[]{"zh", "en"}) {
            OperatorWire.language = language;
            for (var connection : new java.net.HttpURLConnection[]{direct.open("/api/events", 5000),
                    direct.open("/api/control", 5000), paired.open("/api/pair", 5000)}) {
                check(language.equals(connection.getRequestProperty("Accept-Language")), "request language " + language);
                connection.disconnect();
            }
        }
    }

    private static void relayTlsPolicy() throws Exception {
        PairingEndpoint relay = PairingInvitation.parse(invitation("2", "8.8.8.8")).host;
        HttpsURLConnection connection = relay.open("/api/pair", 15000);
        try (SSLSocket socket = (SSLSocket) connection.getSSLSocketFactory().createSocket()) {
            check(Arrays.equals(new String[]{"TLSv1.3"}, socket.getEnabledProtocols()), "relay offers only TLS 1.3");
            check(!connection.getInstanceFollowRedirects(), "redirects disabled");
        } finally {
            connection.disconnect();
        }
    }

    private static void check(boolean condition, String expectation) {
        if (!condition) throw new AssertionError(expectation);
    }

    private static void expectInvalid(Runnable operation, String subject) {
        try {
            operation.run();
        } catch (IllegalArgumentException expected) {
            return;
        }
        throw new AssertionError("Unexpectedly accepted " + subject);
    }
}
