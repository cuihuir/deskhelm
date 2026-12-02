package io.deskhelm.android;

import java.io.IOException;
import java.net.URI;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Collection;
import java.util.List;
import java.util.regex.Pattern;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLException;
import javax.net.ssl.SSLHandshakeException;
import javax.net.ssl.SSLPeerUnverifiedException;
import javax.net.ssl.SSLSession;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** An invitation's HTTPS origin and the identity of its leaf certificate. */
final class LanHost {
    private static final Pattern OCTET = Pattern.compile("0|[1-9][0-9]{0,2}");
    private static final Pattern PIN = Pattern.compile("[0-9a-f]{64}");

    final String ip;
    final int port;
    final String pin;
    private final URI origin;
    private final byte[] fingerprint = new byte[32];

    LanHost(String ip, int port, String pin) {
        if (!privateIpv4(ip) || port < 1 || port > 65535 || !PIN.matcher(pin).matches()) {
            throw new IllegalArgumentException();
        }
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
        HttpsURLConnection connection = (HttpsURLConnection) OperatorWire.open(origin, path, readTimeoutMs);
        connection.setSSLSocketFactory(tls.getSocketFactory());
        connection.setHostnameVerifier(this::verifyPeer);
        return connection;
    }

    private boolean verifyPeer(String host, SSLSession session) {
        if (!ip.equals(host)) return false;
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

    static boolean untrusted(IOException failure) {
        return failure instanceof SSLHandshakeException || failure instanceof SSLPeerUnverifiedException;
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

    private static boolean privateIpv4(String ip) {
        String[] fields = ip.split("\\.", -1);
        if (fields.length != 4) return false;
        int[] octets = new int[4];
        for (int index = 0; index < octets.length; index++) {
            if (!OCTET.matcher(fields[index]).matches()) return false;
            octets[index] = Integer.parseInt(fields[index]);
            if (octets[index] > 255) return false;
        }
        return octets[0] == 10 || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                || (octets[0] == 192 && octets[1] == 168);
    }
}
