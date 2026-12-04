package io.deskhelm.android;

import java.io.IOException;
import java.net.InetAddress;
import java.net.Socket;
import java.net.URI;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;
import java.util.regex.Pattern;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLException;
import javax.net.ssl.SSLHandshakeException;
import javax.net.ssl.SSLPeerUnverifiedException;
import javax.net.ssl.SSLSession;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** An invitation's HTTPS origin and the identity of its leaf certificate. */
final class PairingEndpoint {
    private static final Pattern OCTET = Pattern.compile("0|[1-9][0-9]{0,2}");
    private static final Pattern PIN = Pattern.compile("[0-9a-f]{64}");
    private static final String TLS_13 = "TLSv1.3";

    enum Mode {
        LAN("1"), RELAY("2");

        final String version;

        Mode(String version) {
            this.version = version;
        }

        static Mode fromVersion(Object version) {
            for (Mode mode : values()) {
                if (mode.version.equals(version)) return mode;
            }
            throw new IllegalArgumentException();
        }
    }

    final Mode mode;
    final String ip;
    final int port;
    final String pin;
    private final URI origin;
    private final byte[] fingerprint = new byte[32];

    PairingEndpoint(Mode mode, String ip, int port, String pin) {
        int[] octets = parseIpv4(ip);
        boolean allowed = mode == Mode.LAN ? privateIpv4(octets) : mode == Mode.RELAY && publicIpv4(octets);
        int minimumPort = mode == Mode.RELAY ? 1024 : 1;
        if (!allowed || port < minimumPort || port > 65535 || !PIN.matcher(pin).matches()) {
            throw new IllegalArgumentException();
        }
        this.mode = mode;
        this.ip = ip;
        this.port = port;
        this.pin = pin;
        origin = URI.create("https://" + ip + ":" + port);
        for (int index = 0; index < fingerprint.length; index++) {
            fingerprint[index] = (byte) Integer.parseInt(pin.substring(2 * index, 2 * index + 2), 16);
        }
    }

    HttpsURLConnection open(String path, int readTimeoutMs) throws IOException {
        SSLContext tls;
        try {
            // A separate context also keeps TLS sessions out of other endpoints' caches.
            tls = SSLContext.getInstance("TLS");
            tls.init(null, new TrustManager[]{new PeerTrust()}, null);
        } catch (GeneralSecurityException error) {
            throw new SSLException("Cannot initialize paired TLS", error);
        }
        SSLSocketFactory factory = tls.getSocketFactory();
        if (mode == Mode.RELAY) {
            if (!Arrays.asList(tls.getSupportedSSLParameters().getProtocols()).contains(TLS_13)) {
                throw new TlsUnavailable();
            }
            // A TLSv1.3 context can still offer older versions. Restrict every socket explicitly.
            factory = new Tls13SocketFactory(factory);
        }
        HttpsURLConnection connection = (HttpsURLConnection) OperatorWire.open(origin, path, readTimeoutMs);
        connection.setSSLSocketFactory(factory);
        connection.setHostnameVerifier(this::verifyPeer);
        return connection;
    }

    private boolean verifyPeer(String host, SSLSession session) {
        if (!ip.equals(host) || (mode == Mode.RELAY && !TLS_13.equals(session.getProtocol()))) return false;
        try {
            Certificate[] chain = session.getPeerCertificates();
            if (chain.length == 0 || !(chain[0] instanceof X509Certificate)) return false;
            verifyLeaf((X509Certificate) chain[0]);
            return true;
        } catch (CertificateException | SSLPeerUnverifiedException error) {
            return false;
        }
    }

    private void verifyLeaf(X509Certificate leaf) throws CertificateException {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(leaf.getEncoded());
            if (!MessageDigest.isEqual(fingerprint, digest)) throw new CertificateException("Certificate pin");
        } catch (NoSuchAlgorithmException error) {
            throw new CertificateException(error);
        }
        leaf.checkValidity();
        Collection<List<?>> names = leaf.getSubjectAlternativeNames();
        if (names != null) {
            for (List<?> name : names) {
                if (name.size() == 2 && Integer.valueOf(7).equals(name.get(0)) && ip.equals(name.get(1))) return;
            }
        }
        throw new CertificateException("Certificate IP subject alternative name");
    }

    static boolean tlsFailure(IOException failure) {
        return failure instanceof TlsUnavailable || failure instanceof SSLHandshakeException
                || failure instanceof SSLPeerUnverifiedException;
    }

    private final class PeerTrust implements X509TrustManager {
        @Override public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            // Trust is established during TLS, before an HTTP request can carry credentials.
            if (chain == null || chain.length == 0 || chain[0] == null) throw new CertificateException("Missing leaf");
            verifyLeaf(chain[0]);
        }

        @Override public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            throw new CertificateException("Unexpected client certificate");
        }

        @Override public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }
    }

    static final class TlsUnavailable extends SSLException {
        TlsUnavailable() {
            super("TLS 1.3 unavailable");
        }
    }

    private static int[] parseIpv4(String ip) {
        String[] fields = ip.split("\\.", -1);
        if (fields.length != 4) throw new IllegalArgumentException();
        int[] octets = new int[4];
        for (int index = 0; index < octets.length; index++) {
            if (!OCTET.matcher(fields[index]).matches()) throw new IllegalArgumentException();
            octets[index] = Integer.parseInt(fields[index]);
            if (octets[index] > 255) throw new IllegalArgumentException();
        }
        return octets;
    }

    private static boolean privateIpv4(int[] octets) {
        return octets[0] == 10 || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                || (octets[0] == 192 && octets[1] == 168);
    }

    private static boolean publicIpv4(int[] octets) {
        int first = octets[0], second = octets[1], third = octets[2];
        // IANA special-purpose allocations and multicast are outside the relay address space.
        return !privateIpv4(octets)
                && first != 0 && first != 127 && first < 224
                && !(first == 100 && second >= 64 && second <= 127)
                && !(first == 169 && second == 254)
                && !(first == 192 && (
                        (second == 0 && (third == 0 || third == 2))
                        || (second == 31 && third == 196)
                        || (second == 52 && third == 193)
                        || (second == 88 && third == 99)
                        || (second == 175 && third == 48)))
                && !(first == 198 && (second == 18 || second == 19 || (second == 51 && third == 100)))
                && !(first == 203 && second == 0 && third == 113);
    }

    private static final class Tls13SocketFactory extends SSLSocketFactory {
        private final SSLSocketFactory delegate;

        Tls13SocketFactory(SSLSocketFactory delegate) {
            this.delegate = delegate;
        }

        private static Socket configure(Socket socket) throws IOException {
            try {
                ((SSLSocket) socket).setEnabledProtocols(new String[]{TLS_13});
                return socket;
            } catch (IllegalArgumentException | ClassCastException error) {
                TlsUnavailable failure = new TlsUnavailable();
                try {
                    socket.close();
                } catch (IOException cleanup) {
                    failure.addSuppressed(cleanup);
                }
                throw failure;
            }
        }

        @Override public String[] getDefaultCipherSuites() {
            return delegate.getDefaultCipherSuites();
        }

        @Override public String[] getSupportedCipherSuites() {
            return delegate.getSupportedCipherSuites();
        }

        @Override public Socket createSocket() throws IOException {
            return configure(delegate.createSocket());
        }

        @Override public Socket createSocket(Socket socket, String host, int port, boolean close) throws IOException {
            return configure(delegate.createSocket(socket, host, port, close));
        }

        @Override public Socket createSocket(String host, int port) throws IOException {
            return configure(delegate.createSocket(host, port));
        }

        @Override public Socket createSocket(String host, int port, InetAddress localHost, int localPort) throws IOException {
            return configure(delegate.createSocket(host, port, localHost, localPort));
        }

        @Override public Socket createSocket(InetAddress host, int port) throws IOException {
            return configure(delegate.createSocket(host, port));
        }

        @Override public Socket createSocket(InetAddress host, int port, InetAddress localHost, int localPort) throws IOException {
            return configure(delegate.createSocket(host, port, localHost, localPort));
        }
    }
}
