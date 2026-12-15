package io.deskhelm.android;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public final class ReleaseChecks {
    private static final String ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";

    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Unexpected release policy result");
    }

    private static void rejected(String bytes, long length, String digest) throws Exception {
        try {
            copy(bytes, length, digest);
        } catch (IOException expected) {
            return;
        }
        throw new AssertionError("Invalid update accepted");
    }

    private static byte[] copy(String value, long length, String digest) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ReleaseApk.copyVerified(new ByteArrayInputStream(value.getBytes(StandardCharsets.UTF_8)), out, length, digest);
        return out.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        check(ReleaseApk.newer("0.10.0", "0.9.9"));
        check(ReleaseApk.newer("1.0.0", "0.99.9"));
        check(ReleaseApk.newer("0.8.1", "0.8.0"));
        for (String name : new String[]{"0.8.0", "0.7.99", "0.9.0-rc.1", "1", "2.0.1/other", "9999999999.0.0"}) {
            check(!ReleaseApk.newer(name, "0.8.0"));
        }
        check(ReleaseApk.releaseHost(new URL("https://release-assets.githubusercontent.com/file")));
        for (String url : new String[]{"http://release-assets.githubusercontent.com/file",
                "https://release-assets.githubusercontent.com.invalid/file", "https://example.org/file",
                "https://someone@release-assets.githubusercontent.com/file", "https://release-assets.githubusercontent.com:8000/"}) {
            check(!ReleaseApk.releaseHost(new URL(url)));
        }
        check("abc".equals(new String(copy("abc", 3, ABC_SHA256), StandardCharsets.UTF_8)));
        rejected("abc", 4, ABC_SHA256);
        rejected("abc", 2, ABC_SHA256);
        rejected("abc", ReleaseApk.MAX_BYTES + 1, ABC_SHA256);
        rejected("abd", 3, ABC_SHA256);
        rejected("abc", 3, "0".repeat(64));
        System.out.println("Android release update checks passed");
    }
}
