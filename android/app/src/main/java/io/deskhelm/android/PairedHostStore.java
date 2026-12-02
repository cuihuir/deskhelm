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

/** One encrypted pairing record outside Android backup and transfer. */
final class PairedHostStore {
    private static final String KEYSTORE = "AndroidKeyStore";
    private static final String ALIAS = "io.deskhelm.android.paired-host.v1";
    private static final String CIPHER = "AES/GCM/NoPadding";
    private static final int IV_BYTES = 12;
    private static final int TAG_BITS = 128;
    private static final int MAX_RECORD_BYTES = 1024;
    private static final byte VERSION = 1;

    private final Context context;

    PairedHostStore(Context context) {
        this.context = context.getApplicationContext();
    }

    PairedHost load() throws IOException, GeneralSecurityException, JSONException {
        byte[] record = read(recordFile());
        if (record == null) return null;
        int offset = 1 + IV_BYTES;
        if (record.length <= offset + TAG_BITS / Byte.SIZE || record[0] != VERSION) throw new IOException();
        Cipher cipher = Cipher.getInstance(CIPHER);
        cipher.init(Cipher.DECRYPT_MODE, key(false), new GCMParameterSpec(TAG_BITS, record, 1, IV_BYTES));
        cipher.updateAAD(ALIAS.getBytes(StandardCharsets.UTF_8));
        byte[] plain = cipher.doFinal(record, offset, record.length - offset);
        try {
            JSONObject value = OperatorWire.object(new String(plain, StandardCharsets.UTF_8));
            LanHost host = new LanHost(value.getString("host"), value.getInt("port"), value.getString("pin"));
            return new PairedHost(host, value.opt("token"), value.opt("device_id"));
        } finally {
            Arrays.fill(plain, (byte) 0);
        }
    }

    void save(PairedHost paired) throws IOException, GeneralSecurityException, JSONException {
        Cipher cipher = Cipher.getInstance(CIPHER);
        cipher.init(Cipher.ENCRYPT_MODE, key(true));
        cipher.updateAAD(ALIAS.getBytes(StandardCharsets.UTF_8));
        byte[] iv = cipher.getIV();
        if (iv.length != IV_BYTES) throw new GeneralSecurityException();
        JSONObject value = new JSONObject().put("host", paired.host.ip).put("port", paired.host.port)
                .put("pin", paired.host.pin).put("token", paired.token).put("device_id", paired.deviceId);
        byte[] plain = value.toString().getBytes(StandardCharsets.UTF_8);
        byte[] encrypted;
        try {
            encrypted = cipher.doFinal(plain);
        } finally {
            Arrays.fill(plain, (byte) 0);
        }
        byte[] record = new byte[1 + iv.length + encrypted.length];
        record[0] = VERSION;
        System.arraycopy(iv, 0, record, 1, iv.length);
        System.arraycopy(encrypted, 0, record, 1 + iv.length, encrypted.length);

        AtomicFile file = recordFile();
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
        byte[] saved = read(file);
        if (saved == null || !MessageDigest.isEqual(record, saved)) throw new IOException();
    }

    void forget() throws IOException, GeneralSecurityException {
        AtomicFile file = recordFile();
        try {
            KeyStore keys = keyStore();
            keys.deleteEntry(ALIAS);
            if (keys.containsAlias(ALIAS)) throw new GeneralSecurityException();
        } finally {
            file.delete();
            if (recordExists(file)) throw new IOException();
        }
    }

    private AtomicFile recordFile() {
        return new AtomicFile(new File(context.getNoBackupFilesDir(), "paired-host"));
    }

    private static byte[] read(AtomicFile file) throws IOException {
        FileInputStream input;
        try {
            input = file.openRead();
        } catch (FileNotFoundException error) {
            if (recordExists(file)) throw error;
            return null;
        }
        try (FileInputStream opened = input) {
            return OperatorWire.readBytes(opened, MAX_RECORD_BYTES);
        }
    }

    private static boolean recordExists(AtomicFile file) {
        File base = file.getBaseFile();
        return base.exists() || new File(base + ".bak").exists() || new File(base + ".new").exists();
    }

    private static SecretKey key(boolean create) throws IOException, GeneralSecurityException {
        KeyStore keys = keyStore();
        Key existing = keys.getKey(ALIAS, null);
        if (existing instanceof SecretKey) return (SecretKey) existing;
        if (existing != null || !create) throw new GeneralSecurityException();
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE);
        generator.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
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
