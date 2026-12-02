package io.deskhelm.android;

import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;
import static io.deskhelm.android.OperatorUi.array;
import static io.deskhelm.android.OperatorUi.first;
import static io.deskhelm.android.OperatorUi.put;
import static io.deskhelm.android.OperatorUi.string;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.text.method.PasswordTransformationMethod;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.TextView;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.json.JSONArray;
import org.json.JSONObject;

public final class MainActivity extends Activity implements TranscriptView.Actions {
    private static final int MAX_PROMPT_CHARS = 64 * 1024;
    private static final int MAX_LOCAL_DRAFTS = 64;
    private static final int MAX_UNKNOWN_PROMPTS = 64;
    private static final int CAMERA_PERMISSION = 1;
    private static final int QR_SCAN = 2;
    private static final int NO_LEARNING = EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
            | EditorInfo.IME_FLAG_NO_EXTRACT_UI;
    private static final String ID_SEPARATOR = "\u001f";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable expire = this::render;
    private State model;
    private OperatorUi ui;
    private boolean wide;
    private boolean signIn;
    private boolean started;
    private boolean updatingPrompt;
    private boolean enterPairCode;
    private String scanNotice = "";
    private LinearLayout root;
    private TextView connection;
    private Button scan;
    private Button pastePairCode;
    private Button openLink;
    private LinearLayout manualEntry;
    private EditText link;
    private Button connect;
    private Button reconnect;
    private Button forget;
    private Button connectionMenu;
    private LinearLayout sessionsPane;
    private LinearLayout sessionRows;
    private String sessionsSignature;
    private LinearLayout conversation;
    private Button back;
    private TextView title;
    private TextView subtitle;
    private TextView activity;
    private TextView notice;
    private LinearLayout noticeRow;
    private Button dismissNotice;
    private LinearLayout composer;
    private EditText prompt;
    private Button send;
    private Button interrupt;
    private TranscriptView transcript;
    private String displayedKey = "";

    private static final class Pending {
        final String key;
        final String kind;
        final String approvalId;
        final String prompt;
        final PromptReceipt receipt;

        Pending(String key, String kind, String approvalId, String prompt, String epoch) {
            this.key = key;
            this.kind = kind;
            this.approvalId = approvalId;
            this.prompt = prompt;
            receipt = prompt.isEmpty() ? null : new PromptReceipt(key, epoch);
        }
    }

    private static final class PromptReceipt {
        final String key;
        final String epoch;
        boolean confirmed;

        PromptReceipt(String key, String epoch) {
            this.key = key;
            this.epoch = epoch;
        }

        boolean matches(JSONObject snapshot, String commandId) {
            if (snapshot == null || !epoch.equals(string(snapshot, "epoch"))) return false;
            JSONArray items = array(snapshot.optJSONObject("transcripts"), key);
            String id = "m:" + commandId;
            String userId = "m:user:" + commandId;
            for (int index = 0; index < items.length(); index++) {
                JSONObject item = items.optJSONObject(index);
                String itemId = string(item, "id");
                if ((id.equals(itemId) || userId.equals(itemId)) && "message".equals(string(item, "type"))
                        && "user".equals(string(item, "role")) && !item.optBoolean("streaming", true)) return true;
            }
            return false;
        }
    }

    private static final class Notice {
        static final Notice UNKNOWN = new Notice("操作结果未知，请查看 Agent", true);
        final String text;
        final boolean unknown;

        Notice(String text, boolean unknown) {
            this.text = text;
            this.unknown = unknown;
        }
    }

    // Retain the stream and drafts through screen configuration changes in memory only.
    private static final class State implements OperatorClient.Listener {
        final OperatorClient client;
        final Map<String, String> drafts = new LinkedHashMap<>();
        final Map<String, Map<String, TranscriptView.AnswerDraft>> questionDrafts = new HashMap<>();
        final Map<String, TranscriptView.Position> positions = new HashMap<>();
        final Map<String, Pending> pending = new HashMap<>();
        final Map<String, Notice> notices = new HashMap<>();
        final Map<String, PromptReceipt> unknownPrompts = new LinkedHashMap<>();
        final Map<String, String> delivered = new HashMap<>();
        OperatorClient.View view;
        MainActivity activity;
        String selected = "";
        boolean browsing = true;

        State(Context context) {
            client = new OperatorClient(context, this);
        }

        @Override
        public void onState(OperatorClient.View view) {
            this.view = view;
            if (view.snapshot != null) {
                // The host's complete user message can arrive before or after the POST result.
                for (Map.Entry<String, Pending> entry : pending.entrySet()) {
                    PromptReceipt receipt = entry.getValue().receipt;
                    if (receipt != null && !receipt.confirmed) {
                        receipt.confirmed = receipt.matches(view.snapshot, entry.getKey());
                    }
                }
                unknownPrompts.entrySet().removeIf(entry -> entry.getValue().matches(view.snapshot, entry.getKey()));
                delivered.entrySet().removeIf(entry -> {
                    JSONObject session = findSession(view.snapshot, entry.getValue());
                    return liveTicket(session, entry.getKey()) == null;
                });
                if (view.ready) prune(view.snapshot);
            } else if ("signed_out".equals(view.status) || "unauthorized".equals(view.status)
                    || "connection_untrusted".equals(view.status)) {
                clearSessionData();
            }
            repaint();
        }

        @Override
        public void onResult(String commandId, String code) {
            Pending command = pending.remove(commandId);
            if (command == null) return;
            boolean unknown = "request_lost".equals(code) || "dispatch_failed".equals(code)
                    || "timeout".equals(code) || "connection_lost".equals(code);
            if (unknown && command.receipt != null && command.receipt.confirmed) {
                code = "dispatched";
                unknown = false;
            }
            boolean dispatched = "dispatched".equals(code);
            if (!unknown && !dispatched && !command.prompt.isEmpty()) {
                if (!drafts.containsKey(command.key)) saveDraft(command.key, command.prompt);
            }
            if (dispatched && !command.approvalId.isEmpty()
                    && liveTicket(findSession(snapshot(), command.key), command.approvalId) != null) {
                delivered.put(command.approvalId, command.key);
            }
            Notice previous = notices.get(command.key);
            if (unknown && command.receipt != null) {
                if (previous != null && !previous.unknown) notices.remove(command.key);
                unknownPrompts.put(commandId, command.receipt);
                if (unknownPrompts.size() > MAX_UNKNOWN_PROMPTS) {
                    String oldest = unknownPrompts.keySet().iterator().next();
                    notices.put(unknownPrompts.remove(oldest).key, Notice.UNKNOWN);
                }
            } else if (previous == null || !previous.unknown) {
                notices.put(command.key, unknown ? Notice.UNKNOWN
                        : new Notice(word(snapshot(), "result", code, resultFallback(code)), false));
            }
            if (activity != null && command.key.equals(activity.displayedKey)) {
                activity.syncPrompt(command.key);
            }
            repaint();
        }

        JSONObject snapshot() {
            return view == null ? null : view.snapshot;
        }

        void clearSessionData() {
            selected = "";
            browsing = true;
            drafts.clear();
            questionDrafts.clear();
            positions.clear();
            pending.clear();
            notices.clear();
            unknownPrompts.clear();
            delivered.clear();
        }

        Notice notice(String key) {
            for (PromptReceipt receipt : unknownPrompts.values()) {
                if (key.equals(receipt.key)) return Notice.UNKNOWN;
            }
            return notices.get(key);
        }

        void dismissNotice(String key) {
            notices.remove(key);
            unknownPrompts.values().removeIf(receipt -> key.equals(receipt.key));
        }

        void prune(JSONObject snapshot) {
            positions.keySet().removeIf(key -> findSession(snapshot, key) == null);
            notices.keySet().removeIf(key -> findSession(snapshot, key) == null && !selected.equals(key));
            questionDrafts.entrySet().removeIf(entry -> {
                JSONObject session = findSession(snapshot, entry.getKey());
                entry.getValue().entrySet().removeIf(draft -> {
                    int separator = draft.getKey().indexOf(ID_SEPARATOR);
                    return separator < 0 || liveTicket(session, draft.getKey().substring(0, separator)) == null;
                });
                return entry.getValue().isEmpty();
            });
        }

        void saveDraft(String key, String text) {
            drafts.remove(key);
            if (text.isEmpty()) return;
            drafts.put(key, text);
            if (drafts.size() > MAX_LOCAL_DRAFTS) drafts.remove(drafts.keySet().iterator().next());
        }

        void repaint() {
            if (activity != null) activity.render();
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Object retained = getLastNonConfigurationInstance();
        model = retained instanceof State ? (State) retained : new State(getApplicationContext());
        model.activity = this;
        ui = new OperatorUi(this);
        wide = getResources().getConfiguration().screenWidthDp >= 720;
        getWindow().setStatusBarColor(ui.background);
        getWindow().setNavigationBarColor(ui.background);
        getWindow().getDecorView().setSystemUiVisibility(ui.dark ? 0
                : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                | WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
        if (!(retained instanceof State)) model.client.restore();
        render();
    }

    @Override
    public Object onRetainNonConfigurationInstance() {
        rememberPosition();
        return model;
    }

    @Override
    protected void onStart() {
        super.onStart();
        started = true;
        model.client.resume();
        render();
    }

    @Override
    protected void onStop() {
        started = false;
        rememberPosition();
        handler.removeCallbacks(expire);
        if (!isChangingConfigurations()) model.client.suspend();
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacks(expire);
        if (model.activity == this) model.activity = null;
        if (!isChangingConfigurations()) model.client.close();
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (!signIn && !model.browsing) {
            browse();
        } else {
            super.onBackPressed();
        }
    }

    private void render() {
        if (isDestroyed()) return;
        boolean entry = model.snapshot() == null;
        if (root == null || signIn != entry) {
            signIn = entry;
            if (entry) buildSignIn();
            else buildOperator();
        }
        if (entry) renderSignIn();
        else renderOperator();
    }

    private void resetRoot() {
        root = ui.column();
        root.setBackgroundColor(ui.background);
        root.setFocusableInTouchMode(true);
        setContentView(root);
        root.requestFocus();
        displayedKey = "";
        sessionsSignature = null;
    }

    private void buildSignIn() {
        resetRoot();
        LinearLayout canvas = ui.column();
        canvas.setGravity(Gravity.CENTER);
        ui.pad(canvas, 24, 20, 24, 24);
        root.addView(ui.scroll(canvas), new LinearLayout.LayoutParams(MATCH, MATCH));

        LinearLayout form = ui.column();
        int width = Math.min(440, getResources().getConfiguration().screenWidthDp - 48);
        canvas.addView(form, new LinearLayout.LayoutParams(ui.dp(width), WRAP));
        ui.add(form, ui.heading("DeskHelm", 32), 0);
        ui.add(form, ui.label("连接主机", 20, ui.text), 16);
        ui.add(form, ui.label("将手机和主机连到同一局域网，再扫描主机显示的配对二维码。", 15, ui.secondary), 6);

        scan = ui.button("扫描配对二维码", true);
        scan.setOnClickListener(view -> startScan());
        ui.add(form, scan, 20);

        connection = ui.label("", 14, ui.secondary);
        connection.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(form, connection, 10);

        reconnect = ui.button("重新连接", false);
        reconnect.setOnClickListener(view -> {
            scanNotice = "";
            model.client.reconnect();
        });
        ui.add(form, reconnect, 8);
        forget = ui.button("忘记主机", false);
        forget.setOnClickListener(view -> {
            scanNotice = "";
            model.client.forget();
        });
        ui.add(form, forget, 8);

        pastePairCode = ui.button("粘贴配对码", false);
        pastePairCode.setOnClickListener(view -> openManualEntry(true));
        ui.add(form, pastePairCode, 8);
        openLink = ui.button("使用连接链接", false);
        openLink.setOnClickListener(view -> openManualEntry(false));
        ui.add(form, openLink, 8);

        manualEntry = ui.column();
        manualEntry.setVisibility(View.GONE);
        link = ui.editor("", 4096);
        link.setSingleLine(true);
        link.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        link.setTransformationMethod(PasswordTransformationMethod.getInstance());
        link.setImeOptions(EditorInfo.IME_ACTION_GO | NO_LEARNING);
        link.setOnEditorActionListener((field, action, event) -> {
            if (action != EditorInfo.IME_ACTION_GO) return false;
            startConnection();
            return true;
        });
        watch(link, this::renderSignIn);
        ui.add(manualEntry, link, 0);
        connect = ui.button("连接", false);
        connect.setOnClickListener(view -> startConnection());
        ui.add(manualEntry, connect, 8);
        ui.add(form, manualEntry, 8);
    }

    private void renderSignIn() {
        if (!signIn || link == null) return;
        String status = status();
        boolean connecting = "connecting".equals(status) || "restoring".equals(status)
                || "pairing".equals(status) || "forgetting".equals(status);
        boolean paired = model.view != null && model.view.paired;
        ui.enable(scan, !connecting);
        ui.enable(pastePairCode, !connecting);
        ui.enable(openLink, !connecting);
        ui.enable(reconnect, !connecting);
        ui.enable(forget, !connecting);
        ui.enable(link, !connecting);
        ui.enable(connect, !connecting && hasText(link.getText().toString()));
        reconnect.setVisibility(model.view != null && model.view.reconnectable
                ? View.VISIBLE : View.GONE);
        forget.setVisibility(paired ? View.VISIBLE : View.GONE);
        String message = scanNotice;
        if (message.isEmpty()) {
            if (!"signed_out".equals(status)) message = connectionText(status, paired);
            else if (paired) message = "已保存主机";
        }
        setText(connection, message);
        connection.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void openManualEntry(boolean pairing) {
        boolean open = manualEntry.getVisibility() == View.VISIBLE;
        boolean close = open && enterPairCode == pairing;
        enterPairCode = pairing;
        link.getText().clear();
        scanNotice = "";
        manualEntry.setVisibility(close ? View.GONE : View.VISIBLE);
        if (close) {
            hideKeyboard();
        } else {
            String label = pairing ? "配对码" : "连接链接";
            link.setHint(pairing ? "主机二维码中的配对码" : "deskhelm web 打印的连接链接");
            link.setContentDescription(label);
            connect.setText(pairing ? "配对" : "连接");
            link.requestFocus();
        }
        renderSignIn();
    }

    private void startConnection() {
        if (!signIn || !connect.isEnabled()) return;
        String entry = link.getText().toString();
        if (!hasText(entry)) return;
        link.getText().clear();
        hideKeyboard();
        scanNotice = "";
        if (enterPairCode) {
            model.client.pair(entry);
        } else {
            model.clearSessionData();
            model.client.connect(entry);
        }
    }

    private void startScan() {
        scanNotice = "";
        link.getText().clear();
        hideKeyboard();
        if (!getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
            scanNotice = "相机不可用，请粘贴配对码。";
            render();
        } else if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            launchScanner();
        } else {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA_PERMISSION);
        }
    }

    private void launchScanner() {
        startActivityForResult(new Intent(this, PairingScannerActivity.class), QR_SCAN);
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request != CAMERA_PERMISSION) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            launchScanner();
        } else {
            scanNotice = "未获得相机权限。你可以粘贴配对码，或在系统设置中允许使用相机。";
            render();
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != QR_SCAN) return;
        if (result == RESULT_OK && data != null) {
            String code = data.getStringExtra(PairingScannerActivity.PAIRING_CODE);
            if (code != null) {
                scanNotice = "";
                model.client.pair(code);
            }
        } else if (result == PairingScannerActivity.CAMERA_UNAVAILABLE) {
            scanNotice = "无法打开相机，请重试或粘贴配对码。";
            render();
        }
    }

    private void buildOperator() {
        resetRoot();
        LinearLayout appBar = ui.row();
        appBar.setMinimumHeight(ui.dp(56));
        ui.pad(appBar, 16, 6, 12, 6);
        TextView brand = ui.heading("DeskHelm", 20);
        appBar.addView(brand, new LinearLayout.LayoutParams(0, WRAP, 1));
        connectionMenu = ui.button("连接", false);
        connectionMenu.setOnClickListener(this::openConnectionMenu);
        ui.action(appBar, connectionMenu, 8);
        ui.add(root, appBar, 0);
        root.addView(ui.divider());

        connection = ui.label("", 14, ui.secondary);
        ui.pad(connection, 16, 7, 16, 7);
        connection.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(root, connection, 0);

        LinearLayout main = wide ? ui.row() : ui.column();
        main.setGravity(Gravity.TOP);
        root.addView(main, new LinearLayout.LayoutParams(MATCH, 0, 1));
        sessionsPane = ui.column();
        sessionsPane.setBackgroundColor(ui.surface);
        TextView sessionHeading = ui.heading("会话", 20);
        ui.pad(sessionHeading, 16, 12, 16, 8);
        ui.add(sessionsPane, sessionHeading, 0);
        sessionRows = ui.column();
        ui.pad(sessionRows, 10, 0, 10, 12);
        sessionsPane.addView(ui.scroll(sessionRows), new LinearLayout.LayoutParams(MATCH, 0, 1));

        conversation = ui.column();
        if (wide) {
            main.addView(sessionsPane, new LinearLayout.LayoutParams(ui.dp(272), MATCH));
            View boundary = new View(this);
            boundary.setBackgroundColor(ui.outline);
            main.addView(boundary, new LinearLayout.LayoutParams(ui.dp(1), MATCH));
            main.addView(conversation, new LinearLayout.LayoutParams(0, MATCH, 1));
        } else {
            main.addView(sessionsPane, new LinearLayout.LayoutParams(MATCH, 0, 1));
            main.addView(conversation, new LinearLayout.LayoutParams(MATCH, 0, 1));
        }

        LinearLayout header = ui.row();
        ui.pad(header, 16, 8, 16, 8);
        back = ui.button("会话", false);
        back.setContentDescription("返回会话列表");
        back.setOnClickListener(view -> browse());
        if (!wide) {
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(WRAP, WRAP);
            params.setMarginEnd(ui.dp(12));
            header.addView(back, params);
        }
        LinearLayout identity = ui.column();
        title = ui.heading("", 20);
        subtitle = ui.label("", 13, ui.secondary);
        subtitle.setMaxLines(1);
        subtitle.setEllipsize(TextUtils.TruncateAt.END);
        identity.addView(title);
        identity.addView(subtitle);
        header.addView(identity, new LinearLayout.LayoutParams(0, WRAP, 1));
        activity = ui.label("", 13, ui.secondary);
        ui.action(header, activity, 8);
        conversation.addView(header);
        conversation.addView(ui.divider());

        transcript = new TranscriptView(ui, this);
        conversation.addView(transcript.scroll, new LinearLayout.LayoutParams(MATCH, 0, 1));

        noticeRow = ui.row();
        noticeRow.setBackgroundColor(ui.tinted);
        ui.pad(noticeRow, 16, 0, 12, 0);
        notice = ui.label("", 14, ui.text);
        notice.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        noticeRow.addView(notice, new LinearLayout.LayoutParams(0, WRAP, 1));
        dismissNotice = ui.button("关闭", false);
        dismissNotice.setContentDescription("关闭操作提示");
        dismissNotice.setOnClickListener(view -> {
            model.dismissNotice(displayedKey);
            render();
        });
        ui.action(noticeRow, dismissNotice, 8);
        ui.add(conversation, noticeRow, 0);

        composer = ui.row();
        composer.setBackgroundColor(ui.surface);
        composer.setGravity(Gravity.BOTTOM);
        ui.pad(composer, 12, 8, 12, 8);
        prompt = ui.editor("输入指令", 2 * MAX_PROMPT_CHARS);
        prompt.setContentDescription("指令");
        prompt.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        prompt.setImeOptions(NO_LEARNING | EditorInfo.IME_ACTION_NONE);
        prompt.setMaxLines(3);
        prompt.setMinHeight(ui.dp(48));
        composer.addView(prompt, new LinearLayout.LayoutParams(0, WRAP, 1));
        interrupt = ui.button("中断", false);
        interrupt.setOnClickListener(view -> command("interrupt", displayedKey, epoch(), "", null, ""));
        ui.action(composer, interrupt, 8);
        send = ui.button("发送", true);
        send.setOnClickListener(view -> command("submit_prompt", displayedKey, epoch(),
                "", null, prompt.getText().toString()));
        ui.action(composer, send, 8);
        watch(prompt, () -> {
            if (updatingPrompt || displayedKey.isEmpty()) return;
            model.saveDraft(displayedKey, prompt.getText().toString());
            updateComposer(findSession(model.snapshot(), displayedKey));
        });
        ui.add(conversation, composer, 0);
    }

    private void renderOperator() {
        JSONObject snapshot = model.snapshot();
        JSONObject session = findSession(snapshot, model.selected);
        boolean showConversation = !model.browsing;
        sessionsPane.setVisibility(wide || !showConversation ? View.VISIBLE : View.GONE);
        conversation.setVisibility(wide || showConversation ? View.VISIBLE : View.GONE);
        String status = status();
        boolean paired = model.view != null && model.view.paired;
        String message = "connected".equals(status) ? "" : connectionText(status, paired);
        if (message.isEmpty() && "bridge_restarted".equals(string(snapshot, "notice"))) {
            message = "Bridge 已重启，之前的活动不会补上。";
        }
        setText(connection, message);
        connection.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
        connectionMenu.setContentDescription("连接设置，" + connectionText(status, paired));
        renderSessions(array(snapshot, "sessions"));

        String key = showConversation ? model.selected : "";
        if (!key.equals(displayedKey)) {
            rememberPosition();
            displayedKey = key;
            syncPrompt(key);
        }
        setText(title, session == null ? "会话" : string(session, "label"));
        setText(subtitle, session == null ? "" : sessionSubtitle(session));
        subtitle.setVisibility(session == null ? View.GONE : View.VISIBLE);
        setText(activity, session == null ? "" : sessionActivity(session));
        activity.setTextColor(activityColor(session));
        composer.setVisibility(session == null ? View.GONE : View.VISIBLE);
        updateComposer(session);
        Notice result = model.notice(displayedKey);
        noticeRow.setVisibility(result == null ? View.GONE : View.VISIBLE);
        setText(notice, result == null ? "" : result.text);
        notice.setTextColor(result != null && result.unknown ? ui.warning : ui.text);

        JSONArray items = array(snapshot.optJSONObject("transcripts"), key);
        transcript.render(key, epoch(), showConversation ? session : null, items, snapshot,
                model.positions.get(key), showConversation);
        scheduleExpiry(showConversation ? session : null);
    }

    private void renderSessions(JSONArray sessions) {
        String signature = sessions.toString() + "\n" + displayedSelection();
        if (signature.equals(sessionsSignature)) return;
        sessionsSignature = signature;
        sessionRows.removeAllViews();
        if (sessions.length() == 0) {
            TextView empty = ui.label("还没有会话。请在主机的项目目录启动 Agent。", 15, ui.secondary);
            ui.pad(empty, 6, 10, 6, 0);
            ui.add(sessionRows, empty, 0);
        }
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.optJSONObject(index);
            String key = string(session, "key");
            if (key.isEmpty()) continue;
            String label = first(string(session, "label"), string(session, "agent_id"));
            LinearLayout row = ui.column();
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setMinimumHeight(ui.dp(62));
            row.setFocusable(true);
            row.setClickable(true);
            boolean selected = key.equals(displayedSelection());
            row.setSelected(selected);
            row.setBackground(ui.touch(selected ? ui.tinted : ui.surface, 0, 12));
            ui.pad(row, 10, 8, 10, 8);
            LinearLayout top = ui.row();
            TextView name = ui.heading(label, 16);
            top.addView(name, new LinearLayout.LayoutParams(0, WRAP, 1));
            String state = sessionActivity(session);
            ui.action(top, ui.label(state, 13, activityColor(session)), 8);
            row.addView(top);
            String project = string(session, "project_id");
            String preview = string(session, "preview");
            if (!project.isEmpty()) ui.add(row, ui.label(project, 13, ui.secondary), 2);
            if (!preview.isEmpty()) {
                TextView excerpt = ui.label(preview, 13, ui.secondary);
                excerpt.setMaxLines(2);
                excerpt.setEllipsize(TextUtils.TruncateAt.END);
                ui.add(row, excerpt, 2);
            }
            row.setOnClickListener(view -> select(key));
            ui.add(sessionRows, row, 4);
        }
    }

    private String displayedSelection() {
        return model.browsing ? "" : model.selected;
    }

    private void select(String key) {
        if (findSession(model.snapshot(), key) == null) return;
        rememberPosition();
        model.selected = key;
        model.browsing = false;
        render();
    }

    private void browse() {
        hideKeyboard();
        rememberPosition();
        model.browsing = true;
        render();
    }

    private void rememberPosition() {
        if (!displayedKey.isEmpty() && transcript != null) {
            model.positions.put(displayedKey, transcript.position());
        }
    }

    private void openConnectionMenu(View anchor) {
        PopupMenu menu = new PopupMenu(this, anchor);
        menu.getMenu().add(0, 1, 0, "重连").setEnabled(model.view != null && model.view.reconnectable);
        menu.getMenu().add(0, 2, 1, "断开连接");
        if (model.view != null && model.view.paired) menu.getMenu().add(0, 3, 2, "忘记主机");
        menu.setOnMenuItemClickListener(item -> {
            if (item.getItemId() == 1) model.client.reconnect();
            else if (item.getItemId() == 2) {
                hideKeyboard();
                model.client.disconnect();
            } else if (item.getItemId() == 3) {
                hideKeyboard();
                model.client.forget();
            }
            return true;
        });
        menu.show();
    }

    private void syncPrompt(String key) {
        String draft = model.drafts.getOrDefault(key, "");
        if (draft.contentEquals(prompt.getText())) return;
        updatingPrompt = true;
        prompt.setText(draft);
        prompt.setSelection(draft.length());
        updatingPrompt = false;
    }

    private void updateComposer(JSONObject session) {
        boolean ready = canControl(session);
        boolean busy = busy(session);
        boolean submit = ready && canSubmit(session) && !pending(displayedKey, "submit_prompt", "");
        String text = prompt.getText().toString();
        ui.enable(send, submit && validPrompt(text));
        interrupt.setVisibility(session != null && capability(session, "interrupt").equals("true")
                && busy ? View.VISIBLE : View.GONE);
        ui.enable(interrupt, ready && busy && !pending(displayedKey, "interrupt", ""));
    }

    private void command(String kind, String key, String epoch, String approvalId, JSONObject answers, String text) {
        JSONObject session = findSession(model.snapshot(), key);
        if (!key.equals(displayedKey) || !epoch.equals(epoch()) || !canControl(session)
                || pending(key, kind, approvalId)) return;
        if ("submit_prompt".equals(kind) && (!canSubmit(session) || !validPrompt(text))) return;
        if ("interrupt".equals(kind) && (!busy(session) || !capability(session, "interrupt").equals("true"))) return;
        if (!approvalId.isEmpty() && !canRespond(key, epoch, approvalId, "answer".equals(kind))) return;

        String commandId = UUID.randomUUID().toString();
        JSONObject body = put(new JSONObject(), "kind", kind);
        for (String field : new String[]{"agent_id", "session_id", "project_id"}) {
            put(body, field, string(session, field));
        }
        put(body, "command_id", commandId);
        if (!approvalId.isEmpty()) put(body, "approval_id", approvalId);
        if (answers != null) put(body, "answers", answers);
        if (!text.isEmpty()) {
            put(body, "text", text);
            model.drafts.remove(key);
            syncPrompt(key);
        }
        model.pending.put(commandId, new Pending(key, kind, approvalId, text, epoch));
        model.client.send(body);
        render();
    }

    private boolean pending(String key, String kind, String approvalId) {
        for (Pending entry : model.pending.values()) {
            if (!key.equals(entry.key)) continue;
            if (!approvalId.isEmpty() ? approvalId.equals(entry.approvalId) : kind.equals(entry.kind)) return true;
        }
        return false;
    }

    @Override
    public boolean canRespond(String key, String epoch, String approvalId, boolean question) {
        JSONObject session = findSession(model.snapshot(), key);
        if (!key.equals(displayedKey) || !epoch.equals(epoch()) || !canControl(session)
                || pending(key, "", approvalId) || model.delivered.containsKey(approvalId)) return false;
        JSONObject ticket = liveTicket(session, approvalId);
        return ticket != null && ticket.optBoolean("answerable")
                && (question ? "input" : "approval").equals(string(ticket, "kind"))
                && "answerable".equals(capability(session, question ? "user_input" : "approvals"));
    }

    @Override
    public void respond(String kind, String key, String epoch, String approvalId, JSONObject answers) {
        command(kind, key, epoch, approvalId, answers, "");
    }

    @Override
    public TranscriptView.AnswerDraft draft(String sessionKey, String questionKey, int defaultChoice) {
        return model.questionDrafts.computeIfAbsent(sessionKey, key -> new HashMap<>())
                .computeIfAbsent(questionKey, key -> new TranscriptView.AnswerDraft(defaultChoice));
    }

    private String status() {
        return model.view == null ? "signed_out" : model.view.status;
    }

    private String epoch() {
        return string(model.snapshot(), "epoch");
    }

    private boolean canControl(JSONObject session) {
        if (model.view == null || !model.view.ready || session == null
                || !"active".equals(string(session, "lifecycle"))) return false;
        String agent = string(session, "agent_id");
        String id = string(session, "session_id");
        String project = string(session, "project_id");
        return !agent.isEmpty() && !id.isEmpty() && !project.isEmpty()
                && (agent + ID_SEPARATOR + id + ID_SEPARATOR + project).equals(string(session, "key"));
    }

    private static boolean canSubmit(JSONObject session) {
        String policy = capability(session, "prompt_while_busy");
        return "steer".equals(policy) || "queue".equals(policy) || "reject".equals(policy) && !busy(session);
    }

    static boolean busy(JSONObject session) {
        String activity = string(session, "activity");
        return "working".equals(activity) || "starting".equals(activity)
                || "waiting_approval".equals(activity) || "waiting_input".equals(activity);
    }

    static String capability(JSONObject session, String name) {
        JSONObject flags = session == null ? null : session.optJSONObject("capabilities");
        Object value = flags == null ? null : flags.opt(name);
        return value instanceof Boolean || value instanceof String ? value.toString() : "";
    }

    static JSONObject findSession(JSONObject snapshot, String key) {
        if (key.isEmpty()) return null;
        JSONArray sessions = array(snapshot, "sessions");
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.optJSONObject(index);
            if (key.equals(string(session, "key"))) return session;
        }
        return null;
    }

    static JSONObject findTicket(JSONObject session, String id) {
        JSONArray tickets = array(session, "approvals");
        for (int index = 0; index < tickets.length(); index++) {
            JSONObject ticket = tickets.optJSONObject(index);
            if (id.equals(string(ticket, "approval_id"))) return ticket;
        }
        return null;
    }

    static JSONObject liveTicket(JSONObject session, String id) {
        JSONObject ticket = findTicket(session, id);
        return ticket != null && ticket.optLong("expires_at") > System.currentTimeMillis() ? ticket : null;
    }

    private void scheduleExpiry(JSONObject session) {
        handler.removeCallbacks(expire);
        if (!started) return;
        long now = System.currentTimeMillis();
        long at = Long.MAX_VALUE;
        JSONArray tickets = array(session, "approvals");
        for (int index = 0; index < tickets.length(); index++) {
            JSONObject ticket = tickets.optJSONObject(index);
            long time = ticket == null ? 0 : ticket.optLong("expires_at");
            if (time > now) at = Math.min(at, time);
        }
        if (at != Long.MAX_VALUE) handler.postDelayed(expire, at - now + 1);
    }

    private String sessionActivity(JSONObject session) {
        if ("disconnected".equals(string(session, "lifecycle"))) return "已断开";
        String activity = string(session, "activity");
        return word(model.snapshot(), "activity", activity, activity);
    }

    private int activityColor(JSONObject session) {
        if (session == null) return ui.secondary;
        if ("disconnected".equals(string(session, "lifecycle"))) return ui.secondary;
        if (array(session, "approvals").length() > 0) return ui.warning;
        return busy(session) ? ui.accent : ui.success;
    }

    private static String sessionSubtitle(JSONObject session) {
        String project = string(session, "project_id");
        JSONObject runtime = session.optJSONObject("runtime");
        String version = string(runtime, "version");
        return version.isEmpty() ? project : project + " · " + version;
    }

    private static String connectionText(String status, boolean paired) {
        switch (status) {
            case "invalid_link": return "连接链接无效，请粘贴主机打印的完整链接。";
            case "invalid_pairing": return "配对码无效，请扫描主机显示的二维码。";
            case "restoring": return "正在读取已保存的主机…";
            case "pairing": return "正在与主机配对…";
            case "pairing_rejected": return "配对码已失效或已使用，请在主机上生成新的二维码。";
            case "pairing_error": return "配对失败，请确认手机和主机在同一局域网后重试。";
            case "pairing_storage_error": return "无法保存配对，请重试。";
            case "pairing_untrusted": return "主机证书与配对码不符，请核对主机上当前显示的二维码。";
            case "connection_untrusted": return "主机证书已变更，请核对主机后重新配对。";
            case "forgetting": return "正在移除已保存的主机…";
            case "connecting": return "正在连接主机…";
            case "reconnecting": return "连接中断，正在重新同步…";
            case "connected": return "已连接";
            case "bridge_unavailable": return "Bridge 暂时不可用，正在等待同步。";
            case "unauthorized": return paired ? "主机已拒绝连接，请重新配对或检查连接链接。"
                    : "连接已失效，请使用主机当前的链接。";
            case "connection_error": return "无法连接主机，请检查连接后重试。";
            default: return "已断开";
        }
    }

    private static String resultFallback(String code) {
        switch (code) {
            case "dispatched": return "已交给 Agent";
            case "command_not_sent": return "连接不可用，操作未发送";
            case "unauthorized": return "连接已失效，操作未发送";
            default: return "操作没有完成";
        }
    }

    static String word(JSONObject snapshot, String group, String code, String fallback) {
        JSONObject words = snapshot == null ? null : snapshot.optJSONObject("words");
        return first(string(words == null ? null : words.optJSONObject(group), code), fallback);
    }

    private static boolean validPrompt(String text) {
        return text.codePointCount(0, text.length()) <= MAX_PROMPT_CHARS && hasText(text);
    }

    static boolean hasText(String text) {
        return text.codePoints().anyMatch(codePoint -> !Character.isWhitespace(codePoint)
                && !Character.isSpaceChar(codePoint) && codePoint != 0x85);
    }

    static void watch(EditText field, Runnable changed) {
        field.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence text, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence text, int start, int before, int count) {
                changed.run();
            }

            @Override
            public void afterTextChanged(Editable text) {}
        });
    }

    private static void setText(TextView view, String value) {
        if (!value.contentEquals(view.getText())) view.setText(value);
    }

    private void hideKeyboard() {
        InputMethodManager keyboard = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        if (keyboard != null) keyboard.hideSoftInputFromWindow(root.getWindowToken(), 0);
        root.requestFocus();
    }
}
