package io.deskhelm.android;

import static io.deskhelm.android.Language.text;
import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ImageFormat;
import android.graphics.Paint;
import android.graphics.Path;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Size;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Map;

public final class PairingScannerActivity extends Activity implements SurfaceHolder.Callback {
    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(Appearance.forActivity(base));
    }

    static final String PAIRING_CODE = "io.deskhelm.android.PAIRING_CODE";
    static final int CAMERA_UNAVAILABLE = RESULT_FIRST_USER;
    private static final int MAX_FRAME_PIXELS = 1280 * 720;
    private static final int DECODE_INTERVAL_MS = 125;
    private static final Map<DecodeHintType, ?> DECODE_HINTS =
            Collections.singletonMap(DecodeHintType.TRY_HARDER, true);

    private final Handler main = new Handler(Looper.getMainLooper());
    private CameraManager manager;
    private CameraSpec spec;
    private SurfaceHolder holder;
    private TextView hint;
    private boolean resumed;
    private boolean surfaceReady;
    private Scan scan;

    private static final class CameraSpec {
        final String id;
        final Size size;
        final int orientation;
        final boolean continuousFocus;

        CameraSpec(String id, Size size, int orientation, boolean continuousFocus) {
            this.id = id;
            this.size = size;
            this.orientation = orientation;
            this.continuousFocus = continuousFocus;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            unavailable();
            return;
        }
        manager = getSystemService(CameraManager.class);
        try {
            spec = findCamera();
        } catch (CameraAccessException | SecurityException exception) {
            unavailable();
            return;
        }
        if (spec == null) {
            unavailable();
            return;
        }
        buildScreen();
    }

    private CameraSpec findCamera() throws CameraAccessException {
        if (manager == null) return null;
        CameraSpec fallback = null;
        for (String id : manager.getCameraIdList()) {
            CameraCharacteristics info = manager.getCameraCharacteristics(id);
            StreamConfigurationMap streams = info.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            if (streams == null) continue;
            Size[] preview = streams.getOutputSizes(SurfaceHolder.class);
            Size[] frames = streams.getOutputSizes(ImageFormat.YUV_420_888);
            if (preview == null || frames == null) continue;
            List<Size> previewSizes = Arrays.asList(preview);
            Size chosen = null;
            int pixels = 0;
            for (Size size : frames) {
                int area = size.getWidth() * size.getHeight();
                if (area <= MAX_FRAME_PIXELS && area > pixels && previewSizes.contains(size)) {
                    chosen = size;
                    pixels = area;
                }
            }
            if (chosen == null) continue;
            Integer orientation = info.get(CameraCharacteristics.SENSOR_ORIENTATION);
            int[] focus = info.get(CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES);
            boolean continuousFocus = focus != null && Arrays.stream(focus)
                    .anyMatch(mode -> mode == CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
            CameraSpec candidate = new CameraSpec(id, chosen, orientation == null ? 0 : orientation, continuousFocus);
            Integer facing = info.get(CameraCharacteristics.LENS_FACING);
            if (facing != null && facing == CameraCharacteristics.LENS_FACING_BACK) return candidate;
            if (fallback == null) fallback = candidate;
        }
        return fallback;
    }

    private void buildScreen() {
        OperatorUi ui = new OperatorUi(this);
        getWindow().setStatusBarColor(ui.background);
        getWindow().setNavigationBarColor(ui.background);
        getWindow().getDecorView().setSystemUiVisibility(ui.dark ? 0
                : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        LinearLayout root = ui.column();
        root.setBackgroundColor(ui.background);
        LinearLayout toolbar = ui.row();
        ui.pad(toolbar, 16, 6, 12, 6);
        toolbar.addView(ui.heading(text(R.string.scan_pairing_code), 20), new LinearLayout.LayoutParams(0, WRAP, 1));
        Button cancel = ui.button(text(R.string.cancel), false);
        cancel.setOnClickListener(view -> {
            stopCamera();
            finish();
        });
        ui.action(toolbar, cancel, 8);
        ui.add(root, toolbar, 0);

        FrameLayout area = new FrameLayout(this);
        area.setBackgroundColor(Color.BLACK);
        root.addView(area, new LinearLayout.LayoutParams(MATCH, 0, 1));
        FrameLayout previewFrame = new FrameLayout(this);
        area.addView(previewFrame, new FrameLayout.LayoutParams(0, 0, Gravity.CENTER));
        SurfaceView preview = new SurfaceView(this);
        preview.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        holder = preview.getHolder();
        holder.addCallback(this);
        holder.setFixedSize(spec.size.getWidth(), spec.size.getHeight());
        previewFrame.addView(preview, new FrameLayout.LayoutParams(MATCH, MATCH));
        previewFrame.addView(new Guide(ui), new FrameLayout.LayoutParams(MATCH, MATCH));
        area.addOnLayoutChangeListener((view, left, top, right, bottom, oldLeft, oldTop, oldRight, oldBottom) ->
                fitPreview(previewFrame, right - left, bottom - top));

        hint = ui.label(text(R.string.scanner_hint), 15, ui.secondary);
        hint.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.pad(hint, 16, 12, 16, 12);
        ui.add(root, hint, 0);
        setContentView(root);
    }

    private void fitPreview(FrameLayout preview, int width, int height) {
        int rotation = getWindowManager().getDefaultDisplay().getRotation();
        boolean sideways = (spec.orientation % 180 == 90)
                != (rotation == Surface.ROTATION_90 || rotation == Surface.ROTATION_270);
        int naturalWidth = sideways ? spec.size.getHeight() : spec.size.getWidth();
        int naturalHeight = sideways ? spec.size.getWidth() : spec.size.getHeight();
        float scale = Math.min((float) width / naturalWidth, (float) height / naturalHeight);
        int fitWidth = Math.round(naturalWidth * scale);
        int fitHeight = Math.round(naturalHeight * scale);
        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams) preview.getLayoutParams();
        if (params.width == fitWidth && params.height == fitHeight) return;
        params.width = fitWidth;
        params.height = fitHeight;
        preview.setLayoutParams(params);
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        startCamera();
    }

    @Override
    protected void onPause() {
        resumed = false;
        stopCamera();
        super.onPause();
    }

    @Override
    public void surfaceCreated(SurfaceHolder surface) {}

    @Override
    public void surfaceChanged(SurfaceHolder surface, int format, int width, int height) {
        surfaceReady = width == spec.size.getWidth() && height == spec.size.getHeight();
        if (surfaceReady) startCamera();
        else stopCamera();
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder surface) {
        surfaceReady = false;
        stopCamera();
    }

    private void startCamera() {
        if (!resumed || !surfaceReady || scan != null || isFinishing()) return;
        try {
            scan = new Scan();
            manager.openCamera(spec.id, scan, main);
        } catch (CameraAccessException | IllegalStateException | SecurityException exception) {
            unavailable();
        }
    }

    private void stopCamera() {
        Scan previous = scan;
        scan = null;
        if (previous != null) previous.close();
    }

    private void unavailable() {
        stopCamera();
        setResult(CAMERA_UNAVAILABLE);
        finish();
    }

    private final class Scan extends CameraDevice.StateCallback {
        private final HandlerThread worker = new HandlerThread("deskhelm-qr");
        private final Handler frames;
        private final ImageReader reader;
        private final QRCodeReader decoder = new QRCodeReader();
        private final byte[] luminance = new byte[spec.size.getWidth() * spec.size.getHeight()];
        private CameraDevice camera;
        private CameraCaptureSession session;
        private volatile boolean closed;
        private long nextDecode;
        private boolean invalidShown;
        private boolean found;

        Scan() {
            reader = ImageReader.newInstance(spec.size.getWidth(), spec.size.getHeight(), ImageFormat.YUV_420_888, 2);
            worker.start();
            frames = new Handler(worker.getLooper());
            reader.setOnImageAvailableListener(this::readFrame, frames);
        }

        @Override
        public void onOpened(CameraDevice device) {
            if (scan != this) {
                device.close();
                return;
            }
            camera = device;
            Surface preview = holder.getSurface();
            Surface image = reader.getSurface();
            try {
                CaptureRequest.Builder request = device.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
                request.addTarget(preview);
                request.addTarget(image);
                if (spec.continuousFocus) {
                    request.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
                }
                device.createCaptureSession(Arrays.asList(preview, image), new CameraCaptureSession.StateCallback() {
                    @Override
                    public void onConfigured(CameraCaptureSession ready) {
                        if (scan != Scan.this) {
                            ready.close();
                            return;
                        }
                        session = ready;
                        try {
                            ready.setRepeatingRequest(request.build(), null, main);
                        } catch (CameraAccessException | IllegalStateException exception) {
                            unavailable();
                        }
                    }

                    @Override
                    public void onConfigureFailed(CameraCaptureSession failed) {
                        failed.close();
                        if (scan == Scan.this) unavailable();
                    }
                }, main);
            } catch (CameraAccessException | IllegalArgumentException | IllegalStateException exception) {
                unavailable();
            }
        }

        @Override
        public void onDisconnected(CameraDevice device) {
            device.close();
            if (scan == this) unavailable();
        }

        @Override
        public void onError(CameraDevice device, int error) {
            onDisconnected(device);
        }

        void close() {
            closed = true;
            if (session != null) session.close();
            if (camera != null) camera.close();
            reader.setOnImageAvailableListener(null, null);
            frames.post(() -> {
                reader.close();
                worker.quitSafely();
            });
        }

        private void readFrame(ImageReader source) {
            try (Image image = source.acquireLatestImage()) {
                long now = SystemClock.elapsedRealtime();
                if (image == null || closed || found || now < nextDecode) return;
                nextDecode = now + DECODE_INTERVAL_MS;
                Image.Plane y = image.getPlanes()[0];
                ByteBuffer buffer = y.getBuffer();
                int stride = y.getRowStride();
                int width = image.getWidth();
                int height = image.getHeight();
                if (y.getPixelStride() != 1 || stride < width || buffer.remaining() < (height - 1) * stride + width) {
                    return;
                }
                int offset = buffer.position();
                for (int row = 0; row < height; row++) {
                    buffer.position(offset + row * stride);
                    buffer.get(luminance, row * width, width);
                }
                PlanarYUVLuminanceSource plane = new PlanarYUVLuminanceSource(
                        luminance, width, height, 0, 0, width, height, false);
                String code = decoder.decode(new BinaryBitmap(new HybridBinarizer(plane)), DECODE_HINTS).getText();
                if (OperatorClient.isPairingCode(code)) {
                    found = true;
                    main.post(() -> {
                        if (scan != this || isFinishing()) return;
                        stopCamera();
                        setResult(RESULT_OK, new Intent().putExtra(PAIRING_CODE, code));
                        finish();
                    });
                } else if (!invalidShown) {
                    invalidShown = true;
                    main.post(() -> {
                        if (scan == this) hint.setText(text(R.string.scanner_wrong_code));
                    });
                }
            } catch (ReaderException ignored) {
                // A frame with no decodable QR code is normal while aiming the camera.
            }
        }
    }

    private static final class Guide extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();
        private final int lineWidth;

        Guide(OperatorUi ui) {
            super(ui.context);
            lineWidth = ui.dp(2);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeJoin(Paint.Join.ROUND);
            setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        }

        @Override
        protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
            float side = 0.64f * Math.min(width, height);
            float corner = 0.14f * side;
            float left = (width - side) / 2;
            float top = (height - side) / 2;
            float right = left + side;
            float bottom = top + side;
            path.reset();
            path.moveTo(left, top + corner);
            path.lineTo(left, top);
            path.lineTo(left + corner, top);
            path.moveTo(right - corner, top);
            path.lineTo(right, top);
            path.lineTo(right, top + corner);
            path.moveTo(right, bottom - corner);
            path.lineTo(right, bottom);
            path.lineTo(right - corner, bottom);
            path.moveTo(left + corner, bottom);
            path.lineTo(left, bottom);
            path.lineTo(left, bottom - corner);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            paint.setStrokeWidth(2 * lineWidth);
            paint.setColor(Color.BLACK);
            canvas.drawPath(path, paint);
            paint.setStrokeWidth(lineWidth);
            paint.setColor(Color.WHITE);
            canvas.drawPath(path, paint);
        }
    }
}
