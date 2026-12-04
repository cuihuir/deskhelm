package io.deskhelm.android;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.AtomicFile;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.Key;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Atomic, authenticated profile records outside Android backup and transfer. */
final class PairedHostStore {
    private static final String KEYSTORE = "AndroidKeyStore";
    private static final String LEGACY_ALIAS = "io.deskhelm.android.paired-host.v1";
    private static final String ALIAS = "io.deskhelm.android.paired-hosts.v2";
    private static final String CIPHER = "AES/GCM/NoPadding";
    private static final int IV_BYTES = 12;
    private static final int TAG_BITS = 128;
    private static final int MAX_RECORD_BYTES = 32 * 1024;
    private static final int MAX_LEGACY_BYTES = 1024;
    private static final byte VERSION = 2;

    private final Context context;

    PairedHostStore(Context context) {
        this.context = context.getApplicationContext();
    }

    HostProfiles load() throws IOException, GeneralSecurityException, JSONException {
        AtomicFile legacy = recordFile("paired-host");
        JSONObject saved = load(recordFile("paired-hosts"), ALIAS, VERSION, MAX_RECORD_BYTES);
        if (saved != null) {
            HostProfiles profiles = HostProfiles.fromRecord(saved);
            if (recordExists(legacy)) removeLegacy(legacy);
            return profiles;
        }
        JSONObject previous = load(legacy, LEGACY_ALIAS, (byte) 1, MAX_LEGACY_BYTES);
        if (previous == null) return HostProfiles.EMPTY;
        HostProfiles migrated = write(HostProfiles.EMPTY.add(PairedHost.fromRecord(previous)));
        removeLegacy(legacy);
        return migrated;
    }

    HostProfiles add(PairedHost paired) throws IOException, GeneralSecurityException, JSONException {
        return write(load().add(paired));
    }

    HostProfiles select(String id) throws IOException, GeneralSecurityException, JSONException {
        HostProfiles before = load();
        HostProfiles after = before.select(id);
        return before == after ? before : write(after);
    }

    HostProfiles forget(String id) throws IOException, GeneralSecurityException, JSONException {
        HostProfiles before = load();
        HostProfiles after = before.forget(id);
        return before == after ? before : write(after);
    }

    private static JSONObject load(AtomicFile file, String alias, byte version, int limit)
            throws IOException, GeneralSecurityException, JSONException {
        byte[] record = read(file, limit);
        if (record == null) return null;
        int offset = 1 + IV_BYTES;
        if (record.length <= offset + TAG_BITS / Byte.SIZE || record[0] != version) throw new IOException();
        Cipher cipher = Cipher.getInstance(CIPHER);
        cipher.init(Cipher.DECRYPT_MODE, key(alias, false), new GCMParameterSpec(TAG_BITS, record, 1, IV_BYTES));
        cipher.updateAAD(alias.getBytes(StandardCharsets.UTF_8));
        byte[] plain = cipher.doFinal(record, offset, record.length - offset);
        try {
            return OperatorWire.object(new String(plain, StandardCharsets.UTF_8));
        } finally {
            Arrays.fill(plain, (byte) 0);
        }
    }

    private HostProfiles write(HostProfiles profiles) throws IOException, GeneralSecurityException, JSONException {
        Cipher cipher = Cipher.getInstance(CIPHER);
        cipher.init(Cipher.ENCRYPT_MODE, key(ALIAS, true));
        cipher.updateAAD(ALIAS.getBytes(StandardCharsets.UTF_8));
        byte[] iv = cipher.getIV();
        if (iv.length != IV_BYTES) throw new GeneralSecurityException();
        byte[] plain = profiles.toRecord().toString().getBytes(StandardCharsets.UTF_8);
        byte[] encrypted;
        try {
            encrypted = cipher.doFinal(plain);
        } finally {
            Arrays.fill(plain, (byte) 0);
        }
        byte[] record = new byte[1 + iv.length + encrypted.length];
        if (record.length > MAX_RECORD_BYTES) throw new IOException();
        record[0] = VERSION;
        System.arraycopy(iv, 0, record, 1, iv.length);
        System.arraycopy(encrypted, 0, record, 1 + iv.length, encrypted.length);

        AtomicFile file = recordFile("paired-hosts");
        FileOutputStream output = file.startWrite();
        try {
            output.write(record);
            output.getFD().sync();
            file.finishWrite(output);
        } catch (IOException | RuntimeException error) {
            file.failWrite(output);
            throw error;
        }
        // AtomicFile can log a failed commit without throwing an exception.
        byte[] saved = read(file, MAX_RECORD_BYTES);
        if (saved == null || !MessageDigest.isEqual(record, saved)) throw new IOException();
        // Check the new format is readable before migration removes the only old copy.
        return HostProfiles.fromRecord(load(file, ALIAS, VERSION, MAX_RECORD_BYTES));
    }

    private static void removeLegacy(AtomicFile file) throws IOException, GeneralSecurityException {
        KeyStore keys = keyStore();
        keys.deleteEntry(LEGACY_ALIAS);
        if (keys.containsAlias(LEGACY_ALIAS)) throw new GeneralSecurityException();
        file.delete();
        if (recordExists(file)) throw new IOException();
    }

    private AtomicFile recordFile(String name) {
        return new AtomicFile(new File(context.getNoBackupFilesDir(), name));
    }

    private static byte[] read(AtomicFile file, int limit) throws IOException {
        FileInputStream input;
        try {
            input = file.openRead();
        } catch (FileNotFoundException error) {
            File base = file.getBaseFile();
            // A .new file without a base is an interrupted first write, not a committed record.
            if (base.exists() || new File(base + ".bak").exists()) throw error;
            return null;
        }
        try (FileInputStream opened = input) {
            return OperatorWire.readBytes(opened, limit);
        }
    }

    private static boolean recordExists(AtomicFile file) {
        File base = file.getBaseFile();
        return base.exists() || new File(base + ".bak").exists() || new File(base + ".new").exists();
    }

    private static SecretKey key(String alias, boolean create) throws IOException, GeneralSecurityException {
        KeyStore keys = keyStore();
        Key existing = keys.getKey(alias, null);
        if (existing instanceof SecretKey) return (SecretKey) existing;
        if (existing != null || !create) throw new GeneralSecurityException();
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE);
        generator.init(new KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build());
        return generator.generateKey();
    }

    private static KeyStore keyStore() throws IOException, GeneralSecurityException {
        KeyStore keys = KeyStore.getInstance(KEYSTORE);
        keys.load(null);
        return keys;
    }
}
