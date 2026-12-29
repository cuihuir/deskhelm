package io.deskhelm.android;

import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;
import static io.deskhelm.android.OperatorUi.array;
import static io.deskhelm.android.OperatorUi.first;
import static io.deskhelm.android.OperatorUi.put;
import static io.deskhelm.android.OperatorUi.string;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.InsetDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.text.method.PasswordTransformationMethod;
import android.text.format.Formatter;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageButton;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.ProgressBar;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.window.BackEvent;
import android.window.OnBackAnimationCallback;
import android.window.OnBackInvokedCallback;
import android.window.OnBackInvokedDispatcher;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    private static final int MAX_PROMPT_CHARS = 64 * 1024;
    private static final int MAX_LOCAL_DRAFTS = 64;
    private static final int MAX_UNKNOWN_PROMPTS = 64;
    private static final long LAUNCH_VISIBILITY_MS = 30_000;
    private static final int CAMERA_PERMISSION = 1;
    private static final int QR_SCAN = 2;
    private static final int ATTACHMENT_PICK = 3;
    private static final int NOTIFICATION_PERMISSION = 4;
    private static final int NO_LEARNING = EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
            | EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_FULLSCREEN;
    private static final String ID_SEPARATOR = "\u001f";
    private static final String DISCOVERED_LABEL = "仅发现";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable expire = this::render;
    private State model;
    private OperatorUi ui;
    private boolean signIn;
    private boolean started;
    private boolean updatingPrompt;
    private boolean enterPairCode;
    private String scanNotice = "";
    private LinearLayout root;
    private TextView connection;
    private TextView pairConnection;
    private AppUpdates updates;
    private TextView updateStatus;
    private Switch notifySwitch;
    private TextView notifyHint;
    private static final String NOTIFY_HINT = "等待批准、有提问或一轮结束时提醒，可在通知上批准或拒绝。"
            + "应用会在后台保持连接，并显示一条常驻通知，会多耗一些电。锁屏时不显示具体内容。";
    private static final String NOTIFY_OFF = "关闭时，应用退到后台就会断开。" + NOTIFY_HINT;
    private static final String NOTIFY_DENIED = "系统未允许通知。在系统设置中允许后回到这里，会自动开启。";
    private static final String NOTIFY_BLOCKED = "系统没有让后台连接启动。请在系统的应用信息中允许 DeskHelm 自启动和后台运行，再重新打开应用。";
    private Button notifySettings;
    private Button notifyGuide;
    private AlertDialog guide;
    private Button checkUpdates;
    private AlertDialog updateDialog;
    private AlertDialog progressDialog;
    private ProgressBar downloadBar;
    private TextView downloadStage;
    private TextView downloadSize;
    private TextView downloadPercent;
    private Button scan;
    private Button pastePairCode;
    private Button openLink;
    private LinearLayout manualEntry;
    private EditText link;
    private Button connect;
    private DrawerLayout workspace;
    private LinearLayout secondary;
    private LinearLayout secondaryBody;
    private View secondaryBack;
    private LinearLayout coveredHostChooser;
    private LinearLayout coveredHostBody;
    private View coveredHostBack;
    private String coveredHostSignature;
    private String secondarySignature;
    private Screen displayedScreen;
    private LinearLayout sessionsPane;
    private LinearLayout sessionRows;
    private Button observedToggle;
    private LinearLayout observedRows;
    private LinearLayout drawerNotice;
    private TextView drawerNoticeText;
    private Button drawerHandoffToggle;
    private boolean drawerHandoffExpanded;
    private TextView drawerCommand;
    private Button copyDrawerCommand;
    private String drawerNoticeKey = "";
    private ScrollView sessionsScroll;
    private String sessionsSignature;
    private final Map<String, TextView> sessionPreviews = new HashMap<>();
    private LinearLayout conversation;
    private FrameLayout conversationBody;
    private View menu;
    private View closeDrawer;
    private Button drawerNew;
    private LinearLayout drawerHost;
    private TextView drawerHostName;
    private TextView drawerHostStatus;
    private TextView emptyConversation;
    private View emptyArea;
    private TextView title;
    private TextView subtitle;
    private TextView activityStatus;
    private ActivityIndicator activityIndicator;
    private TextView notice;
    private LinearLayout noticeRow;
    private String noticeIdentity = "";
    private OnBackInvokedCallback overlayBack;
    private LinearLayout composerPanel;
    private TextView statusLine;
    private Button agentCount;
    private LinearLayout agentTabs;
    private HorizontalScrollView agentTabScroll;
    private TextView agentAbout;
    private TextView agentNotice;
    private TranscriptView agentTranscript;
    private AgentFeed agentFeed;
    private JSONArray agentItems;
    private String agentMessage = "";
    private ImageButton attach;
    private LinearLayout attachmentRow;
    private TextView attachmentName;
    private TextView attachmentStatus;
    private ImageButton removeAttachment;
    private EditText prompt;
    private ImageButton send;
    private Button sendNow;
    private ImageButton interrupt;
    private Button modelSettings;
    private Button accessSettings;
    private LinearLayout modelSettingsBar;
    private ModelPicker settingsPicker;
    private SettingsLookup pickerLookup;
    private TranscriptView transcript;
    private String displayedKey = "";
    private String displayedHost = "";
    private long displayedGeneration = -1;

    private static final class AttachmentScope {
        final String host;
        final String key;
        final String epoch;

        AttachmentScope(String host, String key, String epoch) {
            this.host = host;
            this.key = key;
            this.epoch = epoch;
        }

        @Override
        public boolean equals(Object other) {
            if (!(other instanceof AttachmentScope)) return false;
            AttachmentScope scope = (AttachmentScope) other;
            return host.equals(scope.host) && key.equals(scope.key) && epoch.equals(scope.epoch);
        }

        @Override
        public int hashCode() { return Objects.hash(host, key, epoch); }
    }

    private static final class AttachmentWork {
        final AttachmentScope scope;
        final long sendGeneration;
        boolean invalid;

        AttachmentWork(AttachmentScope scope, long sendGeneration) {
            this.scope = scope;
            this.sendGeneration = sendGeneration;
        }
    }

    private static final class Pending {
        final String key;
        final String kind;
        final String approvalId;
        final String prompt;
        final PromptReceipt receipt;
        final long generation;
        final PromptAttachment attachment;
        // The queued prompt a withdrawal or a send-now names (ADR 0059).
        String promptId = "";

        Pending(String key, String kind, String approvalId, String prompt, String epoch, long generation,
                PromptAttachment attachment) {
            this.key = key;
            this.kind = kind;
            this.approvalId = approvalId;
            this.prompt = prompt;
            this.generation = generation;
            this.attachment = attachment;
            receipt = "submit_prompt".equals(kind) ? new PromptReceipt(key, epoch) : null;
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
                // The Bridge holds a prompt it queued until the turn ends.
                if (("q:" + commandId).equals(itemId)) return true;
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

    private enum Screen { CONVERSATION, HOSTS, PAIR, SETTINGS, NEW_SESSION, AGENTS }

    private static final class SettingsLookup {
        final String key;
        final String epoch;
        final long generation;
        final long revision;
        boolean loading = true;
        SessionSettings settings;

        SettingsLookup(String key, String epoch, long generation, long revision) {
            this.key = key;
            this.epoch = epoch;
            this.generation = generation;
            this.revision = revision;
        }

        boolean matches(String key, String epoch, long generation, long revision) {
            return this.key.equals(key) && this.epoch.equals(epoch) && this.generation == generation
                    && this.revision == revision;
        }
    }

    // Keep UI state scoped to the phone's local pairing ID. Wire keys remain host-relative.
    private static final class HostState {
        final String id;
        final Map<String, String> drafts;
        final Map<AttachmentScope, PromptAttachment> attachments;
        final Map<String, Map<String, TranscriptView.AnswerDraft>> questionDrafts = new HashMap<>();
        // Session key -> ids of unsent queued prompts cleared from view.
        final Map<String, Set<String>> clearedUnsent = new HashMap<>();
        final Map<String, TranscriptView.Position> positions = new HashMap<>();
        final Map<String, Pending> pending = new HashMap<>();
        final Map<String, Notice> notices = new HashMap<>();
        final Map<String, PromptReceipt> unknownPrompts = new LinkedHashMap<>();
        final Map<String, String> delivered = new HashMap<>();
        String selected = "";
        SettingsLookup settingsLookup;
        JSONObject launchCatalog;
        OperatorLaunch.Folder launchFolder;
        long catalogRequest;
        long catalogGeneration = -1;
        String catalogFailure = "";
        String launchProject = "";
        String launchAgent = "";
        boolean launchFullAccess;
        String pendingLaunch = "";
        String launchNotice = "";
        boolean launchUnknown;
        String expectedSession = "";
        String expectedSessionEpoch = "";
        long expectedSessionDeadline;
        boolean followLaunch;

        HostState(String id, Map<String, String> drafts, Map<AttachmentScope, PromptAttachment> attachments) {
            this.id = id;
            this.drafts = drafts;
            this.attachments = attachments;
        }

        void apply(OperatorClient.View view) {
            if (view.snapshot == null) return;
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
        }

        void settle(JSONObject snapshot, String commandId, String code, Pending command) {
            boolean unknown = "request_lost".equals(code) || "dispatch_failed".equals(code)
                    || "timeout".equals(code) || "connection_lost".equals(code);
            if (unknown && command.receipt != null && command.receipt.confirmed) {
                code = "dispatched";
                unknown = false;
            }
            boolean dispatched = "dispatched".equals(code);
            // A queued prompt is the Bridge's to send once the turn ends (ADR 0059).
            boolean accepted = dispatched || "queued".equals(code);
            boolean submit = "submit_prompt".equals(command.kind);
            if (command.attachment != null) {
                AttachmentScope scope = new AttachmentScope(id, command.key, command.receipt.epoch);
                if ((accepted || unknown) && attachments.get(scope) == command.attachment) {
                    attachments.remove(scope);
                    if (draft(command.key).equals(command.prompt)) saveDraft(command.key, "");
                }
            } else if (submit && !unknown && !accepted && !command.prompt.isEmpty() && draft(command.key).isEmpty()) {
                saveDraft(command.key, command.prompt);
            } else if ("withdraw_prompt".equals(command.kind) && "withdrawn".equals(code)) {
                // A withdrawn prompt goes back to the composer, so it can be changed and sent again.
                restoreDraft(command.key, command.prompt);
            }
            if (dispatched && !command.approvalId.isEmpty()
                    && (snapshot == null || liveTicket(findSession(snapshot, command.key), command.approvalId) != null)) {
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
                        : new Notice(word(snapshot, "result", code, resultFallback(code)), false));
            }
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
            attachments.keySet().removeIf(scope -> id.equals(scope.host)
                    && (!scope.epoch.equals(string(snapshot, "epoch"))
                        || !supportsAttachment(findSession(snapshot, scope.key))));
            notices.keySet().removeIf(key -> findSession(snapshot, key) == null && !selected.equals(key));
            clearedUnsent.entrySet().removeIf(entry -> {
                Set<String> present = new HashSet<>();
                JSONArray items = array(snapshot.optJSONObject("transcripts"), entry.getKey());
                for (int index = 0; index < items.length(); index++) present.add(string(items.optJSONObject(index), "id"));
                entry.getValue().retainAll(present);
                return entry.getValue().isEmpty();
            });
            questionDrafts.entrySet().removeIf(entry -> {
                JSONObject session = findSession(snapshot, entry.getKey());
                entry.getValue().entrySet().removeIf(draft -> {
                    int separator = draft.getKey().indexOf(ID_SEPARATOR);
                    return separator < 0 || liveTicket(session, draft.getKey().substring(0, separator)) == null;
                });
                return entry.getValue().isEmpty();
            });
        }

        String draft(String key) {
            return drafts.getOrDefault(id + ID_SEPARATOR + key, "");
        }

        void saveDraft(String key, String text) {
            String scopedKey = id + ID_SEPARATOR + key;
            drafts.remove(scopedKey);
            if (text.isEmpty()) return;
            drafts.put(scopedKey, text);
            if (drafts.size() > MAX_LOCAL_DRAFTS) drafts.remove(drafts.keySet().iterator().next());
        }

        // Give a prompt back to its session's draft, after whatever is typed there.
        void restoreDraft(String key, String text) {
            String draft = draft(key);
            saveDraft(key, draft.isEmpty() ? text : draft + (draft.endsWith("\n") ? "" : "\n") + text);
        }
    }

    // Retain the client and local state in memory only: through configuration changes, and
    // without an Activity while SessionWatch runs.
    static final class State implements OperatorClient.Listener {
        final OperatorClient client;
        final Map<String, HostState> workspaces = new HashMap<>();
        final Map<String, String> drafts = new LinkedHashMap<>();
        final Map<AttachmentScope, PromptAttachment> attachments = new HashMap<>();
        final HostState noHost = new HostState("", drafts, attachments);
        final ExecutorService attachmentReader = Executors.newSingleThreadExecutor();
        AttachmentWork attachmentPicker;
        AttachmentWork attachmentRead;
        AttachmentScope attachmentNoticeScope;
        String attachmentNotice = "";
        OperatorClient.View view;
        MainActivity activity;
        boolean drawerOpen;
        boolean observedExpanded;
        Screen screen = Screen.CONVERSATION;
        String agent = "";
        // A tapped notification waits here until its session is in view: host, session key, ticket.
        String[] opening;
        private static State current;
        private final Context context;
        private SessionWatch watcher;
        private SessionAlerts alerts;

        private State(Context context) {
            this.context = context;
            client = new OperatorClient(context, this);
        }

        static State shared(Context context) {
            if (current == null) {
                current = new State(context.getApplicationContext());
                current.client.restore();
            }
            return current;
        }

        boolean onScreen() {
            return activity != null && activity.started;
        }

        void watch(SessionWatch service) {
            watcher = service;
            if (alerts == null) alerts = new SessionAlerts(context);
            client.resume();
            announce();
        }

        void unwatch(SessionWatch service) {
            if (watcher != service) return;
            watcher = null;
            if (alerts != null) alerts.clear();
            alerts = null;
            // It can also be turned off from its own notification.
            if (activity != null && activity.notifySwitch != null) activity.notifySwitch.setChecked(false);
            release();
        }

        /** Lets go of the connection once neither the app nor SessionWatch needs it. */
        void release() {
            if (watcher != null || onScreen()) return;
            client.suspend();
            if (activity != null) return;
            attachmentReader.shutdownNow();
            client.close();
            if (current == this) current = null;
        }

        String watchStatus() {
            if (view == null) return "正在连接…";
            String name = "";
            for (OperatorClient.Host host : view.hosts) if (host.id.equals(view.hostId)) name = host.label;
            if (view.ready) return name.isEmpty() ? "已连接" : "已连接 " + name;
            if (view.hostId.isEmpty() && view.hosts.isEmpty() && !"restoring".equals(view.status)) return "还没有配对电脑";
            switch (view.status) {
                case "unauthorized":
                case "connection_untrusted": return "连接已失效，请打开应用重新配对";
                case "bridge_unavailable": return "电脑上的 Bridge 未运行";
                default: return "正在重新连接…";
            }
        }

        void announce() {
            if (watcher == null) return;
            watcher.update();
            // While the connection is away the last notifications stay as they are.
            if (view == null || !view.ready) return;
            boolean reading = onScreen() && screen == Screen.CONVERSATION && !drawerOpen
                    && view.hostId.equals(activity.displayedHost);
            alerts.update(view.hostId, view.snapshot, reading ? activity.displayedKey : "");
        }

        static void decide(Context context, Intent intent) {
            State state = current;
            if (state == null || state.alerts == null) return;
            String key = String.valueOf(intent.getStringExtra("key"));
            String approval = String.valueOf(intent.getStringExtra("approval"));
            String kind = String.valueOf(intent.getStringExtra("kind"));
            String host = String.valueOf(intent.getStringExtra("host"));
            if (!state.hostId().equals(host) || !"approve".equals(kind) && !"reject".equals(kind)) return;
            String refused = "";
            JSONObject session = findSession(state.snapshot(), key);
            JSONObject ticket = liveTicket(session, approval);
            if (context.getSystemService(android.app.KeyguardManager.class).isDeviceLocked()) refused = "请先解锁手机";
            else if (!state.view.ready || !"active".equals(string(session, "lifecycle"))) refused = resultFallback("command_not_sent");
            else if (ticket == null || !ticket.optBoolean("answerable") || "input".equals(string(ticket, "kind"))
                    || !string(state.snapshot(), "epoch").equals(intent.getStringExtra("epoch"))) return;
            if (!refused.isEmpty()) {
                state.alerts.outcome(host, state.snapshot(), key, approval, refused, true);
                return;
            }
            HostState workspace = state.host();
            if (workspace.delivered.containsKey(approval)
                    || workspace.pending.values().stream().anyMatch(entry -> approval.equals(entry.approvalId))) return;
            String commandId = UUID.randomUUID().toString();
            JSONObject body = put(new JSONObject(), "kind", kind);
            for (String field : new String[]{"agent_id", "session_id", "project_id"}) put(body, field, string(session, field));
            put(body, "command_id", commandId);
            put(body, "approval_id", approval);
            workspace.pending.put(commandId, new Pending(key, kind, approval, "", string(state.snapshot(), "epoch"),
                    state.view.generation, null));
            state.alerts.outcome(host, state.snapshot(), key, approval, "正在提交", false);
            state.client.send(body, host, state.view.generation);
            state.repaint();
        }

        /** Shows the session a tapped notification is about, once it is known. */
        void openTapped() {
            if (opening == null || view == null || !view.ready) return;
            String[] target = opening;
            opening = null;
            if (!target[0].equals(hostId())) return;
            JSONObject session = findSession(snapshot(), target[1]);
            if (session == null || presenceOnly(session)) return;
            host().selected = target[1];
            screen = Screen.CONVERSATION;
            drawerOpen = false;
            if (activity == null) return;
            activity.render();
            if (liveTicket(session, target[2]) != null && activity.transcript != null) activity.transcript.revealTicket(target[2]);
        }

        String hostId() {
            return view == null ? "" : view.hostId;
        }

        HostState host() {
            String id = hostId();
            return id.isEmpty() ? noHost : workspaces.computeIfAbsent(id, key -> new HostState(key, drafts, attachments));
        }

        JSONObject snapshot() {
            return view == null ? null : view.snapshot;
        }

        @Override
        public void onState(OperatorClient.View next) {
            String previousHost = hostId();
            if (view != null) {
                for (OperatorClient.Host profile : view.hosts) {
                    if (next.hosts.stream().noneMatch(host -> host.id.equals(profile.id))) {
                        clearHost(profile.id);
                    }
                }
                if (!previousHost.equals(next.hostId)
                        && view.hosts.stream().noneMatch(host -> host.id.equals(previousHost))) {
                    clearHost(previousHost);
                }
            }
            OperatorClient.View previous = view;
            view = next;
            if (!previousHost.equals(hostId())) {
                if (attachmentPicker != null) attachmentPicker.invalid = true;
                if (attachmentRead != null) attachmentRead.invalid = true;
                observedExpanded = false;
                HostState prior = workspaces.get(previousHost);
                if (prior != null) prior.followLaunch = false;
                if ((screen == Screen.PAIR && !hostId().isEmpty()) || screen == Screen.NEW_SESSION) {
                    screen = Screen.CONVERSATION;
                }
            } else if (screen == Screen.PAIR && previous != null
                    && "pairing".equals(previous.pairingStatus) && next.pairingStatus == null
                    && previous.generation != next.generation) {
                screen = Screen.CONVERSATION;
            }
            if ((previous == null || !next.status.equals(previous.status))
                    && (next.status.equals("unauthorized") || next.status.equals("connection_untrusted"))
                    && screen != Screen.PAIR && !hostId().isEmpty()) {
                screen = Screen.HOSTS;
            }
            host().apply(next);
            repaint();
            openTapped();
            announce();
        }

        @Override
        public void onResult(String hostId, long generation, String commandId, String code) {
            HostState workspace = workspaces.get(hostId);
            if (workspace == null) return;
            Pending command = workspace.pending.get(commandId);
            if (command == null || generation != command.generation) return;
            workspace.pending.remove(commandId);
            boolean visible = hostId.equals(hostId());
            if ("configure_session".equals(command.kind)
                    && (!visible || generation != view.generation)) {
                if (visible) repaint();
                return;
            }
            workspace.settle(visible ? snapshot() : null, commandId, code, command);
            if (visible && alerts != null && !command.approvalId.isEmpty()) {
                Notice result = workspace.notice(command.key);
                boolean unsent = "command_not_sent".equals(code) || "client_busy".equals(code) || "undelivered".equals(code);
                alerts.outcome(hostId, snapshot(), command.key, command.approvalId,
                        result == null ? "已交给 Agent" : result.text, unsent);
            }
            if (visible && activity != null && hostId.equals(activity.displayedHost)
                    && command.key.equals(activity.displayedKey)) {
                activity.syncPrompt(command.key);
            }
            if (visible) repaint();
        }

        private void clearHost(String id) {
            workspaces.remove(id);
            drafts.keySet().removeIf(key -> key.startsWith(id + ID_SEPARATOR));
            attachments.keySet().removeIf(scope -> scope.host.equals(id));
        }

        void repaint() {
            // While only SessionWatch listens, drawing a hidden page would cost for nothing.
            if (activity != null && (activity.started || watcher == null)) activity.render();
        }

        MainActivity finishAttachmentRead(AttachmentWork work) {
            if (attachmentRead != work) return null;
            attachmentRead = null;
            if (activity != null && activity.canFinishAttachmentRead(work)) return activity;
            if (work.scope.equals(attachmentNoticeScope)) attachmentNotice = "";
            repaint();
            return null;
        }
    }

    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(Appearance.forActivity(base));
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Object retained = getLastNonConfigurationInstance();
        model = retained instanceof State ? (State) retained : State.shared(this);
        model.activity = this;
        updates = AppUpdates.get(this);
        ui = new OperatorUi(this);
        getWindow().setStatusBarColor(ui.background);
        getWindow().setNavigationBarColor(ui.background);
        getWindow().getDecorView().setSystemUiVisibility(ui.dark ? 0
                : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                | WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
        render();
        if (savedInstanceState == null) openFromNotification(getIntent());
    }

    @Override
    public Object onRetainNonConfigurationInstance() {
        rememberPosition();
        return model;
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        openFromNotification(intent);
    }

    private void openFromNotification(Intent intent) {
        String host = intent.getStringExtra("host");
        String key = intent.getStringExtra("key");
        if (host == null || key == null) return;
        String ticket = intent.getStringExtra("ticket");
        model.opening = new String[] {host, key, ticket == null ? "" : ticket};
        model.openTapped();
    }

    @Override
    protected void onStart() {
        super.onStart();
        started = true;
        model.activity = this;
        boolean watched = SessionWatch.enabled(this);
        SessionWatch.resume(this);
        if (!watched && SessionWatch.enabled(this)) showBackgroundGuide();
        model.client.resume();
        render();
        model.announce();
    }

    @Override
    protected void onResume() {
        super.onResume();
        updates.resume(this);
    }

    @Override
    protected void onPause() {
        updates.pause(this);
        super.onPause();
    }

    @Override
    protected void onStop() {
        started = false;
        AttachmentWork reading = model.attachmentRead;
        if (reading != null && reading.sendGeneration >= 0) reading.invalid = true;
        dismissSettings();
        closeAgentFeed();
        rememberPosition();
        handler.removeCallbacks(expire);
        if (!isChangingConfigurations() && model.activity == this) model.release();
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        if (guide != null) guide.dismiss();
        handler.removeCallbacks(expire);
        if (updateDialog != null) updateDialog.dismiss();
        if (progressDialog != null) progressDialog.dismiss();
        closeAgentFeed();
        boolean last = model.activity == this;
        if (last) model.activity = null;
        clearOverlayBack();
        if (last && !isChangingConfigurations()) model.release();
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        Screen screen = model.screen;
        if ("pairing".equals(pairingStatus()) && (signIn || screen == Screen.PAIR)) {
            if (!model.client.cancelPair() || signIn) {
                if (!signIn) workspace.cancelBackProgress();
                return;
            }
            if (model.screen != screen) return;
        }
        if (screen != Screen.CONVERSATION && !signIn) {
            hideKeyboard();
            if (screen == Screen.NEW_SESSION) model.host().followLaunch = false;
            Screen source = screen == Screen.PAIR ? Screen.HOSTS : Screen.CONVERSATION;
            workspace.dismissSecondary(() -> {
                if (model.screen == screen) openScreen(source);
            });
        } else if (!signIn && model.drawerOpen) {
            setDrawer(false);
        } else {
            super.onBackPressed();
        }
    }

    private void render() {
        if (isDestroyed()) return;
        boolean entry = model.view == null || model.hostId().isEmpty()
                && model.view.hosts.isEmpty() && model.snapshot() == null && !model.view.reconnectable;
        if (root == null || signIn != entry) {
            signIn = entry;
            if (entry) buildSignIn();
            else buildOperator();
        }
        if (entry) {
            renderSignIn();
        } else {
            renderOperator();
            renderSecondary();
        }
        syncOverlayBack();
        // Reading a session settles its notifications.
        if (started) model.announce();
    }

    private void syncOverlayBack() {
        if (Build.VERSION.SDK_INT < 33) return;
        boolean overlay = signIn ? "pairing".equals(pairingStatus())
                : model.screen != Screen.CONVERSATION || model.drawerOpen;
        if (!overlay) {
            clearOverlayBack();
            return;
        }
        if (overlayBack != null) return;
        if (Build.VERSION.SDK_INT >= 34) {
            overlayBack = new OnBackAnimationCallback() {
                @Override
                public void onBackProgressed(BackEvent event) {
                    if (!signIn && workspace != null) {
                        workspace.backProgress(event.getProgress());
                    }
                }

                @Override
                public void onBackCancelled() {
                    if (workspace != null) workspace.cancelBackProgress();
                }

                @Override
                public void onBackInvoked() {
                    onBackPressed();
                }
            };
        } else {
            overlayBack = this::onBackPressed;
        }
        getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT, overlayBack);
    }

    private void clearOverlayBack() {
        if (Build.VERSION.SDK_INT >= 33 && overlayBack != null) {
            getOnBackInvokedDispatcher().unregisterOnBackInvokedCallback(overlayBack);
            overlayBack = null;
        }
    }

    private void resetRoot() {
        dismissSettings();
        closeAgentFeed();
        root = ui.column();
        root.setBackgroundColor(ui.background);
        root.setFocusableInTouchMode(true);
        setContentView(root);
        root.requestFocus();
        displayedKey = "";
        displayedHost = "";
        displayedGeneration = -1;
        sessionsSignature = null;
        sessionPreviews.clear();
        noticeIdentity = "";
        secondarySignature = null;
        displayedScreen = null;
        secondary = null;
        secondaryBack = null;
        clearCoveredHost();
        link = null;
    }

    private void buildSignIn() {
        resetRoot();
        LinearLayout canvas = ui.column();
        canvas.setGravity(Gravity.CENTER);
        ui.pad(canvas, 24, 20, 24, 24);
        root.addView(ui.scroll(canvas), new LinearLayout.LayoutParams(MATCH, MATCH));
        LinearLayout form = ui.column();
        canvas.addView(form, new LinearLayout.LayoutParams(ui.dp(contentWidth(440, 48)), WRAP));
        ui.add(form, ui.heading("DeskHelm", 32), 0);
        ui.add(form, ui.label("连接主机", 20, ui.text), 16);
        buildPairingForm(form, true);
    }

    private void buildPairingForm(LinearLayout form, boolean firstPairing) {
        ui.add(form, ui.label("在电脑终端运行以下命令，打开连接管理。", 16, ui.secondary), 16);
        TextView terminal = ui.label("deskhelm", 16, ui.text);
        terminal.setTypeface(android.graphics.Typeface.MONOSPACE);
        terminal.setBackground(ui.shape(ui.code, ui.outline, 12));
        terminal.setTextIsSelectable(true);
        ui.pad(terminal, 16, 12, 16, 12);
        ui.add(form, terminal, 8);
        ui.add(form, ui.label("同一局域网输入 2，已配置公网中继输入 3。按回车后用手机扫码。", 14, ui.secondary), 8);

        scan = ui.button("扫描配对二维码", true);
        scan.setOnClickListener(view -> startScan());
        ui.add(form, scan, 20);

        pairConnection = ui.label("", 14, ui.secondary);
        pairConnection.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(form, pairConnection, 10);

        pastePairCode = ui.button("粘贴配对码", false);
        pastePairCode.setOnClickListener(view -> openManualEntry(true));
        ui.add(form, pastePairCode, 8);
        openLink = ui.button("使用连接链接", false);
        openLink.setOnClickListener(view -> openManualEntry(false));
        if (firstPairing) ui.add(form, openLink, 8);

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
        if (link == null || (!signIn && model.screen != Screen.PAIR)) return;
        String status = pairingStatus();
        if (status.isEmpty() && signIn) status = status();
        boolean connecting = "connecting".equals(status) || "restoring".equals(status)
                || "pairing".equals(status) || "forgetting".equals(status);
        ui.enable(scan, !connecting);
        ui.enable(pastePairCode, !connecting);
        ui.enable(openLink, !connecting);
        ui.enable(link, !connecting);
        ui.enable(connect, !connecting && hasText(link.getText().toString()));
        String message = scanNotice;
        if (message.isEmpty() && !status.isEmpty() && !"signed_out".equals(status)) {
            message = connectionText(status, model.view != null && model.view.paired);
        }
        setText(pairConnection, message);
        pairConnection.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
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
            link.setHint(pairing ? "主机二维码中的配对码" : "电脑上显示的 Web 登录链接");
            link.setContentDescription(label);
            connect.setText(pairing ? "配对" : "连接");
            link.requestFocus();
        }
        renderSignIn();
    }

    private void startConnection() {
        if ((!signIn && model.screen != Screen.PAIR) || !connect.isEnabled()) return;
        String entry = link.getText().toString();
        if (!hasText(entry)) return;
        link.getText().clear();
        hideKeyboard();
        scanNotice = "";
        if (enterPairCode) {
            model.client.pair(entry);
        } else {
            model.client.connect(entry);
        }
    }

    private void startScan() {
        scanNotice = "";
        if (link != null) link.getText().clear();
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
        if (request == NOTIFICATION_PERMISSION) {
            boolean granted = SessionWatch.allowed(this);
            if (granted) {
                SessionWatch.setEnabled(this, true);
                showBackgroundGuide();
            }
            if (notifySwitch != null) {
                notifySwitch.setChecked(granted);
                notifyHint.setText(granted ? NOTIFY_HINT : NOTIFY_DENIED);
                notifySettings.setVisibility(granted ? View.GONE : View.VISIBLE);
                notifyGuide.setVisibility(granted ? View.VISIBLE : View.GONE);
            }
            return;
        }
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
        if (request == ATTACHMENT_PICK) {
            receiveAttachment(result == RESULT_OK && data != null ? data.getData() : null);
            return;
        }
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
        workspace = new DrawerLayout(this, ui, new DrawerLayout.Actions() {
            @Override
            public void prepareOpen() {
                renderSessions(array(model.snapshot(), "sessions"));
            }

            @Override
            public void setOpen(boolean open) {
                setDrawer(open);
            }

            @Override
            public void goBack() {
                onBackPressed();
            }

            @Override
            public boolean canGoForward() {
                return agents(findSession(model.snapshot(), displayedKey)).length() > 0;
            }

            @Override
            public void goForward() {
                openAgents();
            }
        });
        root.addView(workspace, new LinearLayout.LayoutParams(MATCH, MATCH));
        conversation = ui.column();
        workspace.addView(conversation, new FrameLayout.LayoutParams(
                ui.dp(contentWidth(780, 0)), MATCH, Gravity.CENTER_HORIZONTAL));

        LinearLayout header = ui.row();
        header.setBackgroundColor(ui.background);
        ui.pad(header, 4, 0, 4, 0);
        menu = ui.iconButton(OperatorUi.Icon.MENU, "打开会话菜单", 0, ui.text);
        menu.setOnClickListener(view -> setDrawer(true));
        header.addView(menu, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        LinearLayout identity = ui.column();
        ui.pad(identity, 4, 0, 4, 0);
        title = ui.heading("", 17);
        title.setSingleLine();
        title.setIncludeFontPadding(false);
        title.setEllipsize(TextUtils.TruncateAt.END);
        subtitle = ui.label("", 12, ui.secondary);
        subtitle.setSingleLine();
        subtitle.setIncludeFontPadding(false);
        subtitle.setEllipsize(TextUtils.TruncateAt.END);
        ui.add(identity, title, 0);
        ui.add(identity, subtitle, 2);
        header.addView(identity, new LinearLayout.LayoutParams(0, WRAP, 1));
        modelSettings = ui.button("模型", false);
        modelSettings.setBackground(ui.touch(0, 0, 8));
        modelSettings.setTextSize(13);
        modelSettings.setSingleLine();
        boolean landscape = getResources().getConfiguration().orientation
                == android.content.res.Configuration.ORIENTATION_LANDSCAPE;
        modelSettings.setMaxWidth(ui.dp(landscape ? 144 : contentWidth(480, 100)));
        modelSettings.setEllipsize(TextUtils.TruncateAt.END);
        modelSettings.setTextColor(ui.secondary);
        ui.pad(modelSettings, 8, 0, 4, 0);
        ui.endIcon(modelSettings, OperatorUi.Icon.CHEVRON_DOWN, ui.secondary);
        modelSettings.setCompoundDrawablePadding(ui.dp(2));
        modelSettings.setOnClickListener(view -> openModelSettings());
        accessSettings = ui.button("权限", false);
        accessSettings.setSingleLine();
        accessSettings.setTextSize(13);
        accessSettings.setBackground(ui.touch(0, 0, 8));
        ui.pad(accessSettings, 6, 0, 6, 0);
        accessSettings.setOnClickListener(view -> openAccessSettings());
        modelSettingsBar = ui.row();
        modelSettingsBar.addView(modelSettings, new LinearLayout.LayoutParams(WRAP, WRAP, 1));
        modelSettingsBar.addView(accessSettings, new LinearLayout.LayoutParams(WRAP, WRAP));
        ImageButton newSession = ui.iconButton(OperatorUi.Icon.COMPOSE, "新建会话", 0, ui.text);
        newSession.setTooltipText("新建会话");
        newSession.setOnClickListener(view -> openNewSession());
        ui.action(header, newSession, 0);
        conversation.addView(header);
        conversation.addView(ui.divider());

        connection = ui.label("", 14, ui.secondary);
        connection.setBackgroundColor(ui.warningSurface);
        ui.pad(connection, 12, 3, 12, 3);
        connection.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(conversation, connection, 0);

        LinearLayout readingArea = ui.column();
        conversation.addView(readingArea, new LinearLayout.LayoutParams(MATCH, 0, 1));
        conversationBody = new FrameLayout(this);
        readingArea.addView(conversationBody, new LinearLayout.LayoutParams(MATCH, 0, 1));
        LinearLayout dock = ui.column();
        emptyConversation = ui.label("", 16, ui.secondary);
        emptyConversation.setLineSpacing(ui.dp(4), 1);
        LinearLayout blank = ui.column();
        blank.setGravity(Gravity.CENTER);
        ui.pad(blank, 28, 24, 28, 24);
        blank.addView(ui.icon(OperatorUi.Icon.TERMINAL, ui.accent, ui.tinted, 56));
        ui.add(blank, emptyConversation, 16);
        emptyArea = ui.scroll(blank);
        conversationBody.addView(emptyArea, new FrameLayout.LayoutParams(MATCH, MATCH));
        emptyConversation.setGravity(Gravity.CENTER);
        transcript = null;

        noticeRow = ui.row();
        noticeRow.setVisibility(View.GONE);
        ui.pad(noticeRow, 10, 0, 4, 0);
        noticeRow.addView(ui.icon(OperatorUi.Icon.NOTICE, ui.accent, 0, 32));
        notice = ui.label("", 14, ui.text);
        notice.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        LinearLayout.LayoutParams noticeLabel = new LinearLayout.LayoutParams(0, WRAP, 1);
        noticeLabel.setMarginStart(ui.dp(6));
        noticeRow.addView(notice, noticeLabel);
        View dismissNotice = ui.iconButton(OperatorUi.Icon.CLOSE, "关闭操作提示", 0, ui.text);
        dismissNotice.setContentDescription("关闭操作提示");
        dismissNotice.setOnClickListener(view -> {
            HostState host = model.host();
            if (host.notice(displayedKey) != null) host.dismissNotice(displayedKey);
            else host.launchNotice = "";
            render();
        });
        ui.action(noticeRow, dismissNotice, 8);
        LinearLayout.LayoutParams noticeMargins = new LinearLayout.LayoutParams(MATCH, WRAP);
        noticeMargins.setMargins(ui.dp(12), ui.dp(4), ui.dp(12), ui.dp(8));
        dock.addView(noticeRow, noticeMargins);

        composerPanel = ui.column();
        composerPanel.setBackgroundColor(ui.background);
        LinearLayout activityLine = ui.row();
        ui.pad(activityLine, landscape ? 10 : 16, 1, 12, 2);
        activityIndicator = new ActivityIndicator(ui);
        activityLine.addView(activityIndicator, new LinearLayout.LayoutParams(ui.dp(20), ui.dp(14)));
        activityStatus = ui.label("", 12, ui.secondary);
        activityStatus.setMaxLines(2);
        activityStatus.setEllipsize(TextUtils.TruncateAt.END);
        activityStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        LinearLayout.LayoutParams activityWidth = new LinearLayout.LayoutParams(0, WRAP, 1);
        activityWidth.setMarginStart(ui.dp(5));
        activityLine.addView(activityStatus, activityWidth);
        agentCount = ui.button("", false);
        agentCount.setTextSize(13);
        agentCount.setTextColor(ui.accent);
        agentCount.setBackground(ui.touch(0, 0, 8));
        agentCount.setMinHeight(0);
        agentCount.setMinimumHeight(ui.dp(landscape ? 28 : 40));
        ui.pad(agentCount, 8, 0, 2, 0);
        ui.endIcon(agentCount, OperatorUi.Icon.CHEVRON, ui.accent);
        agentCount.setOnClickListener(view -> openAgents());
        activityLine.addView(agentCount, new LinearLayout.LayoutParams(WRAP, WRAP));
        ui.add(composerPanel, activityLine, 0);
        attachmentRow = ui.row();
        ui.pad(attachmentRow, 16, 0, 12, 0);
        attachmentName = ui.label("", 14, ui.secondary);
        attachmentName.setSingleLine();
        attachmentName.setEllipsize(TextUtils.TruncateAt.MIDDLE);
        attachmentRow.addView(attachmentName, new LinearLayout.LayoutParams(0, WRAP, 1));
        removeAttachment = ui.iconButton(OperatorUi.Icon.CLOSE, "移除附件", 0, ui.secondary);
        removeAttachment.setTooltipText("移除附件");
        removeAttachment.setOnClickListener(view -> {
            AttachmentScope scope = currentAttachmentScope();
            model.attachments.remove(scope);
            showAttachmentStatus(scope, "");
        });
        ui.action(attachmentRow, removeAttachment, 8);
        ui.add(composerPanel, attachmentRow, 0);
        attachmentStatus = ui.label("", 13, ui.secondary);
        ui.pad(attachmentStatus, 16, 4, 16, 0);
        attachmentStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(composerPanel, attachmentStatus, 0);
        LinearLayout editorSurface = ui.column();
        editorSurface.setBackground(ui.shape(ui.surface, 0, landscape ? 14 : 19));
        ui.pad(editorSurface, 4, 0, 2, 0);
        LinearLayout controls = ui.row();
        prompt = ui.editor("输入指令", 2 * MAX_PROMPT_CHARS);
        prompt.setContentDescription("指令");
        prompt.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        prompt.setImeOptions(NO_LEARNING | EditorInfo.IME_ACTION_NONE);
        prompt.setBackgroundColor(android.graphics.Color.TRANSPARENT);
        ui.pad(prompt, landscape ? 4 : 10, 8, 10, landscape ? 8 : 2);
        prompt.setMaxLines(3);
        prompt.setMinHeight(ui.dp(48));
        if (landscape) {
            controls.addView(modelSettingsBar, new LinearLayout.LayoutParams(WRAP, WRAP));
            controls.addView(prompt, new LinearLayout.LayoutParams(0, WRAP, 1));
        } else {
            ui.add(editorSurface, prompt, 0);
            LinearLayout modelSlot = ui.row();
            modelSlot.addView(modelSettingsBar, new LinearLayout.LayoutParams(WRAP, WRAP));
            controls.addView(modelSlot, new LinearLayout.LayoutParams(0, WRAP, 1));
        }
        // A prompt sent now joins the running turn; one sent with send waits for it (ADR 0059).
        sendNow = ui.button("立即发送", false);
        sendNow.setTextSize(13);
        sendNow.setBackground(new InsetDrawable(ui.touch(ui.raised, 0, 18), 0, ui.dp(6), 0, ui.dp(6)));
        ui.pad(sendNow, 12, 0, 12, 0);
        sendNow.setContentDescription("立即发送，加入正在进行的这一轮");
        sendNow.setOnClickListener(view -> sendPrompt(true));
        controls.addView(sendNow, new LinearLayout.LayoutParams(WRAP, ui.dp(48)));
        interrupt = ui.composerAction(OperatorUi.Icon.STOP, "中断", 0, ui.secondary);
        interrupt.setOnClickListener(view -> command("interrupt", displayedKey, epoch(), "", null, ""));
        controls.addView(interrupt, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        send = ui.composerAction(OperatorUi.Icon.SEND, "发送", ui.accent, ui.onAccent);
        send.setOnClickListener(view -> sendPrompt(false));
        controls.addView(send, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        attach = ui.composerAction(OperatorUi.Icon.ADD, "添加图片或文件", ui.raised, ui.text);
        attach.setOnClickListener(view -> openAttachments());
        controls.addView(attach, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        watch(prompt, () -> {
            if (updatingPrompt || displayedKey.isEmpty()) return;
            model.host().saveDraft(displayedKey, prompt.getText().toString());
            updateComposer(findSession(model.snapshot(), displayedKey));
        });
        ui.add(editorSurface, controls, 0);
        LinearLayout.LayoutParams editorMargins = new LinearLayout.LayoutParams(MATCH, WRAP);
        editorMargins.setMargins(ui.dp(landscape ? 6 : 12), 0, ui.dp(landscape ? 6 : 12), ui.dp(landscape ? 2 : 8));
        composerPanel.addView(editorSurface, editorMargins);
        statusLine = ui.label("", 11, ui.secondary);
        statusLine.setMaxLines(landscape ? 1 : 3);
        statusLine.setEllipsize(TextUtils.TruncateAt.END);
        ui.pad(statusLine, 16, 0, 16, landscape ? 2 : 6);
        ui.add(composerPanel, statusLine, 0);
        ui.add(dock, composerPanel, 0);
        ScrollView dockScroll = new ScrollView(this);
        dockScroll.setVerticalScrollBarEnabled(false);
        dockScroll.addView(dock);
        readingArea.addView(dockScroll, new LinearLayout.LayoutParams(MATCH, WRAP));
        conversation.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            int height = b - t;
            boolean typingInShortWindow = landscape && height < ui.dp(220) && keyboardVisible();
            header.setVisibility(typingInShortWindow ? View.GONE : View.VISIBLE);
            // Some landscape keyboards leave only 76dp above the IME. Give that strip to both panes.
            boolean sideBySide = typingInShortWindow && height < ui.dp(155) && r - l >= ui.dp(600);
            if (sideBySide != (readingArea.getOrientation() == LinearLayout.HORIZONTAL)) {
                readingArea.setOrientation(sideBySide ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
                conversationBody.setLayoutParams(sideBySide ? new LinearLayout.LayoutParams(0, MATCH, 1)
                        : new LinearLayout.LayoutParams(MATCH, 0, 1));
                dockScroll.setLayoutParams(sideBySide ? new LinearLayout.LayoutParams(0, MATCH, 1)
                        : new LinearLayout.LayoutParams(MATCH, WRAP));
                dockScroll.scrollTo(0, 0);
            }
            int lines = height < ui.dp(320) ? 1 : 3;
            if (prompt.getMaxLines() != lines) prompt.setMaxLines(lines);
        });
        buildDrawer();
    }

    private void buildDrawer() {
        View scrim = new View(this);
        scrim.setBackgroundColor(0x66000000);
        scrim.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        scrim.setOnClickListener(view -> setDrawer(false));
        workspace.addView(scrim, new FrameLayout.LayoutParams(MATCH, MATCH));

        sessionsPane = ui.column();
        sessionsPane.setBackgroundColor(ui.surface);
        sessionsPane.setElevation(ui.dp(8));
        sessionsPane.setClickable(true);
        if (android.os.Build.VERSION.SDK_INT >= 28) sessionsPane.setAccessibilityPaneTitle("会话菜单");
        workspace.addView(sessionsPane, new FrameLayout.LayoutParams(
                ui.dp(contentWidth(352, 40)), MATCH, Gravity.LEFT));
        LinearLayout drawerHeader = ui.column();
        ui.pad(drawerHeader, 16, 4, 12, 6);
        LinearLayout drawerTitle = ui.row();
        drawerTitle.addView(ui.heading("会话菜单", 22), new LinearLayout.LayoutParams(0, WRAP, 1));
        closeDrawer = ui.iconButton(OperatorUi.Icon.CLOSE, "关闭会话菜单");
        closeDrawer.setOnClickListener(view -> setDrawer(false));
        drawerTitle.addView(closeDrawer, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        ui.add(drawerHeader, drawerTitle, 0);
        drawerNew = ui.button("新建会话", false);
        drawerNew.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        drawerNew.setBackground(ui.touch(0, 0, 10));
        ui.pad(drawerNew, 0, 0, 8, 0);
        ui.startIcon(drawerNew, OperatorUi.Icon.COMPOSE, ui.accent);
        drawerNew.setOnClickListener(view -> openNewSession());
        ui.add(drawerHeader, drawerNew, 4);
        ui.add(sessionsPane, drawerHeader, 0);
        sessionsPane.addView(ui.divider());

        LinearLayout sessionList = ui.column();
        ui.pad(sessionList, 12, 4, 12, 12);
        sessionRows = ui.column();
        ui.add(sessionList, sessionRows, 0);
        observedToggle = ui.button("", false);
        observedToggle.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        observedToggle.setTextColor(ui.secondary);
        observedToggle.setBackground(ui.touch(0, 0, 12));
        observedToggle.setOnClickListener(view -> {
            model.observedExpanded = !model.observedExpanded;
            renderSessions(array(model.snapshot(), "sessions"));
        });
        ui.add(sessionList, observedToggle, 12);
        observedRows = ui.column();
        ui.add(sessionList, observedRows, 0);
        sessionsScroll = ui.scroll(sessionList);
        sessionsPane.addView(sessionsScroll, new LinearLayout.LayoutParams(MATCH, 0, 1));
        drawerNotice = ui.column();
        drawerNotice.setBackgroundColor(ui.raised);
        drawerNotice.setVisibility(View.GONE);
        ui.pad(drawerNotice, 16, 8, 16, 8);
        drawerNoticeText = ui.label("", 14, ui.text);
        drawerNoticeText.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(drawerNotice, drawerNoticeText, 0);
        drawerCommand = ui.label("", 13, ui.text);
        drawerCommand.setTypeface(Typeface.MONOSPACE);
        drawerCommand.setTextIsSelectable(true);
        ui.add(drawerNotice, drawerCommand, 4);
        copyDrawerCommand = ui.button("复制命令", false);
        copyDrawerCommand.setOnClickListener(view -> {
            ClipboardManager clipboard = getSystemService(ClipboardManager.class);
            if (clipboard != null && drawerCommand.length() > 0) {
                clipboard.setPrimaryClip(ClipData.newPlainText("DeskHelm", drawerCommand.getText()));
                copyDrawerCommand.announceForAccessibility("已复制命令");
            }
        });
        ui.add(drawerNotice, copyDrawerCommand, 4);
        drawerHandoffToggle = ui.button("", false);
        drawerHandoffToggle.setOnClickListener(view -> {
            drawerHandoffExpanded = !drawerHandoffExpanded;
            setDrawerNotice(findSession(model.snapshot(), drawerNoticeKey));
        });
        ui.add(drawerNotice, drawerHandoffToggle, 0);
        ui.add(sessionsPane, drawerNotice, 0);
        sessionsPane.addView(ui.divider());

        LinearLayout footer = ui.row();
        ui.pad(footer, 12, 8, 12, 8);
        drawerHost = ui.row();
        drawerHost.setMinimumHeight(ui.dp(56));
        drawerHost.setFocusable(true);
        drawerHost.setBackground(ui.touch(0, 0, 10));
        ui.pad(drawerHost, 8, 4, 6, 4);
        drawerHost.addView(ui.icon(OperatorUi.Icon.COMPUTER, ui.accent, ui.tinted, 36));
        LinearLayout identity = ui.column();
        ui.pad(identity, 8, 0, 0, 0);
        drawerHostName = ui.heading("", 14);
        drawerHostName.setMaxLines(2);
        drawerHostName.setEllipsize(TextUtils.TruncateAt.END);
        drawerHostStatus = ui.label("", 12, ui.secondary);
        ui.add(identity, drawerHostName, 0);
        ui.add(identity, drawerHostStatus, 1);
        identity.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        drawerHost.addView(identity, new LinearLayout.LayoutParams(0, WRAP, 1));
        drawerHost.addView(ui.icon(OperatorUi.Icon.CHEVRON, ui.secondary, 0, 28));
        drawerHost.setOnClickListener(view -> openScreen(Screen.HOSTS));
        footer.addView(drawerHost, new LinearLayout.LayoutParams(0, WRAP, 1));
        View settings = ui.iconButton(OperatorUi.Icon.SETTINGS, "设置", 0, ui.text);
        settings.setTooltipText("设置");
        settings.setOnClickListener(view -> openScreen(Screen.SETTINGS));
        ui.action(footer, settings, 8);
        sessionsPane.addView(footer);
        workspace.surfaces(conversation, conversationBody, sessionsPane, scrim);
    }

    private void resetTranscript() {
        if (transcript != null) conversationBody.removeView(transcript);
        String hostId = displayedHost;
        long generation = displayedGeneration;
        HostState host = model.host();
        transcript = new TranscriptView(ui, new TranscriptView.Actions() {
            private boolean current() {
                return hostId.equals(model.hostId()) && generation == model.view.generation && host == model.host();
            }

            @Override
            public OperatorClient.SessionImages images(String key, String epoch) {
                return model.client.sessionImages(hostId, generation, key, epoch);
            }

            @Override
            public boolean canRespond(String key, String epoch, String approvalId, boolean question) {
                return current() && MainActivity.this.canRespond(key, epoch, approvalId, question);
            }

            @Override
            public boolean canDismiss(String key, String epoch, String approvalId) {
                if (!current() || !epoch.equals(epoch()) || !key.equals(displayedKey) || model.drawerOpen) return false;
                JSONObject session = findSession(model.snapshot(), key);
                return session != null && MainActivity.this.canDismiss(session, liveTicket(session, approvalId));
            }

            @Override
            public String responseState(String key, String epoch, String approvalId) {
                if (!current() || !epoch.equals(epoch())) return "";
                if (pending(key, "", approvalId)) return "正在提交…";
                if (key.equals(host.delivered.get(approvalId))) return "已交给 Agent，等待状态更新。";
                return "";
            }

            @Override
            public void respond(String kind, String key, String epoch, String approvalId, JSONObject answers) {
                if (current()) MainActivity.this.respond(kind, key, epoch, approvalId, answers);
            }

            @Override
            public TranscriptView.AnswerDraft draft(String sessionKey, String questionKey, int defaultChoice) {
                return host.questionDrafts.computeIfAbsent(sessionKey, key -> new HashMap<>())
                        .computeIfAbsent(questionKey, key -> new TranscriptView.AnswerDraft(defaultChoice));
            }

            @Override
            public boolean canChangeQueued(String key, String epoch, String promptId) {
                return current() && MainActivity.this.canChangeQueued(key, epoch, promptId);
            }

            @Override
            public void changeQueued(String kind, String key, String epoch, String promptId, String text) {
                if (current()) MainActivity.this.changeQueued(kind, key, epoch, promptId, text);
            }

            @Override
            public boolean cleared(String key, String itemId) {
                Set<String> ids = host.clearedUnsent.get(key);
                return ids != null && ids.contains(itemId);
            }

            @Override
            public void clearUnsent(String key, String epoch, String itemId, String putBack) {
                if (!current() || !key.equals(displayedKey) || !epoch.equals(epoch())) return;
                host.clearedUnsent.computeIfAbsent(key, ignored -> new HashSet<>()).add(itemId);
                if (!putBack.isEmpty()) {
                    host.restoreDraft(key, putBack);
                    syncPrompt(key);
                }
                render();
            }
        });
        conversationBody.addView(transcript, 0, new FrameLayout.LayoutParams(MATCH, MATCH));
    }

    private void renderOperator() {
        JSONObject snapshot = model.snapshot();
        JSONArray sessions = array(snapshot, "sessions");
        HostState host = model.host();
        applyLaunchedSession(sessions);
        JSONObject session = findSession(snapshot, host.selected);
        if (session == null || presenceOnly(session)) {
            session = model.view.ready ? defaultSession(sessions) : null;
            if (model.view.ready) host.selected = string(session, "key");
        }

        boolean hostChanged = !model.hostId().equals(displayedHost);
        boolean generationChanged = model.view.generation != displayedGeneration;
        String key = session == null ? "" : host.selected;
        boolean sessionChanged = !key.equals(displayedKey);
        boolean animateSession = sessionChanged && !hostChanged && !generationChanged
                && model.screen == Screen.CONVERSATION && !model.drawerOpen && transcript != null;
        if (hostChanged || generationChanged || sessionChanged || transcript == null) {
            rememberPosition();
            if (hostChanged || generationChanged || transcript == null) {
                displayedHost = model.hostId();
                displayedGeneration = model.view.generation;
                resetTranscript();
            }
            if (hostChanged) {
                sessionsSignature = null;
                sessionsScroll.scrollTo(0, 0);
            }
            displayedKey = key;
            syncPrompt(key);
        }

        String name = hostLabel();
        setText(title, session == null ? "会话" : sessionProject(session));
        setText(subtitle, session == null ? "" : sessionAgent(session));
        subtitle.setVisibility(session == null ? View.GONE : View.VISIBLE);
        updateActivityStatus(session);
        String line = string(session, "status_line");
        setText(statusLine, line);
        statusLine.setVisibility(line.isEmpty() ? View.GONE : View.VISIBLE);
        String count = agentCount(agents(session));
        setText(agentCount, count);
        agentCount.setVisibility(count.isEmpty() ? View.GONE : View.VISIBLE);
        String status = status();
        String message = "connected".equals(status) ? "" : connectionText(status, model.view.paired);
        if (message.isEmpty() && "bridge_restarted".equals(string(snapshot, "notice"))) {
            message = "Bridge 已重启，之前的活动不会补上。";
        }
        setText(connection, message);
        connection.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
        updateDrawerHost(name, status);

        boolean showSecondary = model.screen != Screen.CONVERSATION;
        boolean showDrawer = model.drawerOpen;
        if (hostChanged || !showDrawer || showSecondary) setDrawerNotice(null);
        if (showDrawer) renderSessions(sessions);
        workspace.navigation(!showSecondary, showDrawer);
        composerPanel.setVisibility(session == null || presenceOnly(session) ? View.GONE : View.VISIBLE);
        updateComposer(session);
        updateModelSettings(session);
        Notice result = host.notice(displayedKey);
        if (result == null && !host.launchNotice.isEmpty() && model.screen != Screen.NEW_SESSION) {
            result = new Notice(host.launchNotice, host.launchUnknown);
        }
        renderNotice(result, !showDrawer && !showSecondary);

        emptyArea.setVisibility(session == null ? View.VISIBLE : View.GONE);
        transcript.setVisibility(session == null ? View.GONE : View.VISIBLE);
        String emptyMessage = "连接并同步主机后，这里会显示会话。";
        if (model.view.ready) {
            emptyMessage = sessions.length() == 0
                    ? "还没有会话。可以新建会话，或在电脑的项目目录启动 Agent。"
                    : "当前电脑没有可交互的会话。打开会话菜单，点「仅发现」了解接入方式，或点「新建会话」。";
        }
        setText(emptyConversation, emptyMessage);
        JSONArray items = array(snapshot == null ? null : snapshot.optJSONObject("transcripts"), key);
        transcript.render(key, epoch(), session, items, snapshot, host.positions.get(key), session != null,
                !showDrawer && !showSecondary);
        if (animateSession) ui.enter(conversationBody, 0, 8, 0.65f, 200);
        scheduleExpiry(sessions);
    }

    private void renderNotice(Notice result, boolean foreground) {
        String identity = result == null ? "" : displayedHost + '\n' + displayedKey + '\n'
                + result.unknown + '\n' + result.text;
        if (identity.equals(noticeIdentity)) return;
        noticeIdentity = identity;
        noticeRow.animate().cancel();
        noticeRow.setTranslationY(0);
        noticeRow.setAlpha(1);
        noticeRow.setVisibility(result == null ? View.GONE : View.VISIBLE);
        if (result == null) return;
        noticeRow.setBackground(ui.shape(result.unknown ? ui.warningSurface : ui.tinted, 0, 14));
        notice.setTextColor(result.unknown ? ui.warning : ui.text);
        setText(notice, result.text);
        if (foreground) ui.enter(noticeRow, 0, 8, 0.7f, 180);
    }

    private void updateDrawerHost(String name, String status) {
        String state = shortConnection(status);
        boolean changed = !name.contentEquals(drawerHostName.getText())
                || !state.contentEquals(drawerHostStatus.getText());
        if (!changed) return;
        setText(drawerHostName, name);
        setText(drawerHostStatus, state);
        drawerHostStatus.setTextColor("connected".equals(status) ? ui.success : ui.secondary);
        drawerHost.setContentDescription("切换电脑，" + name + "，" + state);
    }

    private static JSONObject defaultSession(JSONArray sessions) {
        JSONObject firstManaged = null;
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.optJSONObject(index);
            if (session == null || presenceOnly(session)) continue;
            if ("active".equals(string(session, "lifecycle"))) return session;
            if (firstManaged == null) firstManaged = session;
        }
        return firstManaged;
    }

    private void renderSessions(JSONArray sessions) {
        List<JSONObject> attention = new ArrayList<>();
        List<JSONObject> other = new ArrayList<>();
        List<JSONObject> observed = new ArrayList<>();
        JSONObject noticeSession = null;
        JSONArray signature = new JSONArray().put(model.host().selected).put(model.view.ready)
                .put(model.observedExpanded).put(epoch()).put(displayedGeneration);
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.optJSONObject(index);
            String key = string(session, "key");
            if (key.isEmpty()) continue;
            boolean readOnly = presenceOnly(session);
            if (readOnly && key.equals(drawerNoticeKey)) noticeSession = session;
            TextView excerpt = sessionPreviews.get(key);
            if (excerpt != null) updatePreview(excerpt, readOnly ? "" : string(session, "preview"));
            List<JSONObject> tickets = liveTickets(session);
            boolean needsAttention = !readOnly && (!tickets.isEmpty() || session.optBoolean("attention"));
            (readOnly ? observed : needsAttention ? attention : other).add(session);
            JSONArray row = new JSONArray().put(key).put(sessionProject(session)).put(sessionAgent(session))
                    .put(sessionActivity(session)).put(readOnly).put(needsAttention);
            for (JSONObject ticket : tickets) {
                row.put(new JSONArray().put(string(ticket, "approval_id"))
                        .put(string(ticket, "kind")).put(ticketDetail(session, ticket))
                        .put(dismissible(ticket)).put(canDismiss(session, ticket)));
            }
            signature.put(row);
        }
        if (!drawerNoticeKey.isEmpty()) setDrawerNotice(noticeSession);
        String rows = signature.toString();
        if (rows.equals(sessionsSignature)) return;
        sessionsSignature = rows;
        sessionRows.removeAllViews();
        observedRows.removeAllViews();
        sessionPreviews.clear();
        if (attention.isEmpty() && other.isEmpty()) {
            String message = !model.view.ready ? "连接并同步后将显示会话。"
                    : observed.isEmpty() ? "当前电脑没有会话。" : "当前电脑没有可交互的会话。";
            TextView empty = ui.label(message, 15, ui.secondary);
            ui.pad(empty, 6, 12, 6, 0);
            ui.add(sessionRows, empty, 0);
        }
        addSessionGroup("需要处理", attention, sessions, true);
        addSessionGroup("会话", other, sessions, false);
        renderObserved(observed, sessions);
    }

    private void updatePreview(TextView view, String preview) {
        setText(view, preview);
        view.setVisibility(preview.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void renderObserved(List<JSONObject> observed, JSONArray all) {
        boolean available = !observed.isEmpty();
        boolean expanded = available && model.observedExpanded;
        observedToggle.setVisibility(available ? View.VISIBLE : View.GONE);
        observedRows.setVisibility(expanded ? View.VISIBLE : View.GONE);
        if (!expanded) setDrawerNotice(null);
        if (!available) return;
        String label = DISCOVERED_LABEL + "（" + observed.size() + "）";
        String state = expanded ? "已展开" : "已折叠";
        setText(observedToggle, label);
        if (Build.VERSION.SDK_INT >= 30) observedToggle.setStateDescription(state);
        else observedToggle.setContentDescription(label + "，" + state);
        ui.endIcon(observedToggle, expanded ? OperatorUi.Icon.CHEVRON_UP : OperatorUi.Icon.CHEVRON_DOWN, ui.secondary);
        if (!expanded) return;
        for (JSONObject session : observed) {
            LinearLayout row = sessionRow(session, all, false);
            String key = string(session, "key");
            row.setOnClickListener(view -> select(key, ""));
            ui.add(observedRows, row, 6);
            observedRows.addView(ui.divider());
        }
    }

    private static String discoveredHint(JSONObject session) {
        if (session != null && "background".equals(string(session.optJSONObject("session_info"), "mode")))
            return "仅发现后台会话，未接入消息和控制。请在电脑的 Claude Agent View 中继续。";
        return switch (string(session, "agent_id")) {
            case "codex" -> "先在电脑上运行 deskhelm，再启动 Codex。";
            case "claude" -> "先在电脑上运行 deskhelm，再启动 Claude。";
            case "grok" -> "在电脑上运行 deskhelm agent grok 启动 Grok。";
            default -> "请在电脑上通过 DeskHelm 启动 Agent。";
        };
    }

    private void setDrawerNotice(JSONObject session) {
        String key = string(session, "key");
        JSONObject handoff = session == null ? null : session.optJSONObject("terminal_handoff");
        String message = string(handoff, "message");
        String command = string(handoff, "command");
        boolean hasCommand = !message.isEmpty() && !command.isEmpty();
        if (!hasCommand || !key.equals(drawerNoticeKey)) drawerHandoffExpanded = false;
        drawerNoticeKey = key;
        drawerNotice.setVisibility(session == null ? View.GONE : View.VISIBLE);
        setText(drawerNoticeText, drawerHandoffExpanded ? message : discoveredHint(session));
        drawerHandoffToggle.setVisibility(hasCommand ? View.VISIBLE : View.GONE);
        setText(drawerHandoffToggle, drawerHandoffExpanded ? "收起说明" : "如何继续原对话？");
        drawerCommand.setVisibility(drawerHandoffExpanded ? View.VISIBLE : View.GONE);
        setText(drawerCommand, drawerHandoffExpanded ? command : "");
        copyDrawerCommand.setVisibility(drawerHandoffExpanded ? View.VISIBLE : View.GONE);
    }

    private LinearLayout sessionRow(JSONObject session, JSONArray all, boolean selected) {
        LinearLayout row = ui.column();
        row.setMinimumHeight(ui.dp(64));
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setFocusable(true);
        row.setSelected(selected);
        row.setBackground(ui.touch(0, 0, 16));
        ui.pad(row, 12, 9, 12, 9);
        TextView project = ui.heading(sessionProject(session), 16);
        project.setTextColor(selected ? ui.accent : ui.text);
        ui.add(row, project, 0);
        String byline = sessionAgent(session) + " · " + sessionActivity(session);
        if (ambiguous(session, all)) byline += " · " + distinguishSession(session, all);
        TextView status = ui.label(byline, 13, activityColor(session));
        ui.add(row, status, 3);
        if (presenceOnly(session)) {
            row.setContentDescription(project.getText() + "，" + byline);
            project.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            status.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        }
        return row;
    }

    private void addSessionGroup(String label, List<JSONObject> sessions, JSONArray all, boolean attention) {
        if (sessions.isEmpty()) return;
        TextView heading = ui.heading(label, 13);
        heading.setTextColor(attention ? ui.warning : ui.secondary);
        ui.pad(heading, 10, 0, 10, 2);
        ui.add(sessionRows, heading, 16);
        for (JSONObject session : sessions) {
            String key = string(session, "key");
            List<JSONObject> tickets = liveTickets(session);
            LinearLayout group = ui.column();
            boolean selected = key.equals(model.host().selected);
            int fill = selected ? ui.tinted : attention ? ui.warningSurface : 0;
            group.setBackground(ui.shape(fill, 0, 16));
            LinearLayout row = sessionRow(session, all, selected);
            if (tickets.isEmpty()) {
                TextView excerpt = ui.label("", 13, ui.secondary);
                excerpt.setMaxLines(2);
                excerpt.setEllipsize(TextUtils.TruncateAt.END);
                updatePreview(excerpt, string(session, "preview"));
                sessionPreviews.put(key, excerpt);
                ui.add(row, excerpt, 4);
            }
            row.setOnClickListener(view -> select(key, tickets.size() == 1 ? string(tickets.get(0), "approval_id") : ""));
            ui.add(group, row, 0);
            for (JSONObject ticket : tickets) {
                String id = string(ticket, "approval_id");
                TextView request = ui.label(ticketDetail(session, ticket), 14, ui.warning);
                request.setMinHeight(ui.dp(48));
                request.setGravity(Gravity.CENTER_VERTICAL);
                request.setMaxLines(3);
                request.setEllipsize(TextUtils.TruncateAt.END);
                request.setFocusable(true);
                request.setBackground(ui.touch(ui.warningSurface, 0, 12));
                ui.pad(request, 12, 6, 12, 6);
                request.setOnClickListener(view -> select(key, id));
                LinearLayout.LayoutParams requestParams = new LinearLayout.LayoutParams(MATCH, WRAP);
                requestParams.setMargins(ui.dp(4), ui.dp(8), ui.dp(4), ui.dp(8));
                if (dismissible(ticket)) {
                    LinearLayout line = ui.row();
                    line.setBackground(ui.shape(ui.warningSurface, 0, 12));
                    line.addView(request, new LinearLayout.LayoutParams(0, WRAP, 1));
                    ImageButton clear = ui.iconButton(OperatorUi.Icon.CLOSE, "清除提问提醒", 0, ui.warning);
                    clear.setTooltipText("标记为已处理，不发送回答");
                    ui.enable(clear, canDismiss(session, ticket));
                    String shownEpoch = epoch();
                    String shownHost = displayedHost;
                    long generation = displayedGeneration;
                    clear.setOnClickListener(view -> {
                        if (model.drawerOpen && shownHost.equals(displayedHost) && generation == displayedGeneration)
                            command("dismiss_input", key, shownEpoch, id, null, "");
                    });
                    line.addView(clear, ui.dp(48), ui.dp(48));
                    group.addView(line, requestParams);
                } else {
                    group.addView(request, requestParams);
                }
            }
            ui.add(sessionRows, group, 6);
            if (!attention) sessionRows.addView(ui.divider());
        }
    }

    static List<JSONObject> liveTickets(JSONObject session) {
        List<JSONObject> tickets = new ArrayList<>();
        if (presenceOnly(session)) return tickets;
        JSONArray approvals = array(session, "approvals");
        long now = System.currentTimeMillis();
        for (int index = 0; index < approvals.length(); index++) {
            JSONObject ticket = approvals.optJSONObject(index);
            if (ticket != null && !string(ticket, "approval_id").isEmpty() && ticket.optLong("expires_at") > now) {
                tickets.add(ticket);
            }
        }
        return tickets;
    }

    private String ticketDetail(JSONObject session, JSONObject ticket) {
        return ticketDetail(model.snapshot(), session, ticket);
    }

    static String ticketDetail(JSONObject snapshot, JSONObject session, JSONObject ticket) {
        JSONArray items = array(snapshot == null ? null : snapshot.optJSONObject("transcripts"), string(session, "key"));
        String id = string(ticket, "approval_id");
        JSONObject match = null;
        for (int index = items.length() - 1; index >= 0; index--) {
            JSONObject item = items.optJSONObject(index);
            if (id.equals(string(item, "approval_id"))) {
                match = item;
                break;
            }
        }
        if (!"input".equals(string(ticket, "kind"))) {
            return "审批 · " + first(string(match, "detail"), first(string(ticket, "summary"), "查看请求"));
        }
        JSONArray questions = array(match, "questions");
        if (questions.length() == 0) return "问题 · " + first(string(match, "detail"), "查看提问");
        JSONObject question = questions.optJSONObject(0);
        String title = question == null || question.optBoolean("secret") ? "私密问题"
                : first(string(question, "title"), first(string(question, "header"), "查看提问"));
        String action = TranscriptView.canAnswer(session, ticket, questions) ? "待回答" : "请在电脑终端回答";
        String count = questions.length() > 1 ? "（共 " + questions.length() + " 题）" : "";
        return action + count + " · " + title;
    }

    private static boolean ambiguous(JSONObject session, JSONArray sessions) {
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject other = sessions.optJSONObject(index);
            if (other != session && sessionProject(session).equals(sessionProject(other))
                    && sessionAgent(session).equals(sessionAgent(other))) return true;
        }
        return false;
    }

    private static String distinguishSession(JSONObject session, JSONArray sessions) {
        String id = string(session, "session_id");
        String shortened = shortenSessionId(id);
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject other = sessions.optJSONObject(index);
            if (other != session && shortened.equals(shortenSessionId(string(other, "session_id")))
                    && sessionProject(session).equals(sessionProject(other))
                    && sessionAgent(session).equals(sessionAgent(other))) {
                return id;
            }
        }
        return shortened;
    }

    private static String shortenSessionId(String id) {
        if (id.startsWith("native-") && id.length() == 43) return id.substring(id.length() - 8);
        return id.length() <= 16 ? id : id.substring(0, 8) + "…" + id.substring(id.length() - 6);
    }

    private void select(String key, String ticket) {
        if (model.screen != Screen.CONVERSATION || !model.drawerOpen) return;
        JSONObject session = findSession(model.snapshot(), key);
        if (session == null) return;
        if (presenceOnly(session)) {
            setDrawerNotice(session);
            return;
        }
        model.host().selected = key;
        setDrawer(false);
        if (!ticket.isEmpty()) transcript.revealTicket(ticket);
    }

    private void setDrawer(boolean open) {
        if (signIn || model.screen != Screen.CONVERSATION) return;
        if (open) hideKeyboard();
        model.drawerOpen = open;
        render();
        (open ? closeDrawer : menu).requestFocus();
    }

    private void rememberPosition() {
        HostState visible = model.workspaces.get(displayedHost);
        if (visible != null && !displayedKey.isEmpty() && transcript != null
                && transcript.getVisibility() == View.VISIBLE && transcript.isLaidOut()) {
            visible.positions.put(displayedKey, transcript.position());
        }
    }

    private void openScreen(Screen screen) {
        hideKeyboard();
        scanNotice = "";
        if (model.screen == Screen.NEW_SESSION && screen != Screen.NEW_SESSION) model.host().followLaunch = false;
        if (model.screen == Screen.PAIR && screen != Screen.PAIR && link != null) {
            link.getText().clear();
            link = null;
        }
        model.screen = screen;
        render();
    }

    private void renderSecondary() {
        Screen screen = model.screen;
        if (displayedScreen != screen) {
            Screen previous = displayedScreen;
            displayedScreen = screen;
            if (screen == Screen.PAIR && previous == Screen.HOSTS) {
                coverHostChooser();
            } else if (secondary != null) {
                workspace.removeView(secondary);
            }
            secondarySignature = null;
            closeAgentFeed();
            if (screen == Screen.HOSTS && coveredHostChooser != null) {
                secondary = coveredHostChooser;
                secondaryBody = coveredHostBody;
                secondaryBack = coveredHostBack;
                secondarySignature = coveredHostSignature;
                secondary.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_AUTO);
                secondary.setDescendantFocusability(LinearLayout.FOCUS_BEFORE_DESCENDANTS);
                clearCoveredHost();
            } else if (screen != Screen.CONVERSATION) {
                if (screen == Screen.PAIR && coveredHostChooser == null) {
                    // A configuration change can recreate the nested page directly.
                    buildSecondary(Screen.HOSTS);
                    renderHostChooser();
                    coverHostChooser();
                }
                buildSecondary(screen);
            } else {
                secondary = null;
                if (coveredHostChooser != null) {
                    workspace.removeView(coveredHostChooser);
                    clearCoveredHost();
                }
            }
            boolean forward = previous != null && screen != Screen.CONVERSATION
                    && !(previous == Screen.PAIR && screen == Screen.HOSTS);
            workspace.secondary(secondary, forward);
            if (secondary != null) secondaryBack.requestFocus();
            else if (model.drawerOpen) closeDrawer.requestFocus();
            else menu.requestFocus();
        }
        switch (screen) {
            case HOSTS:
                renderHostChooser();
                break;
            case PAIR:
                renderSignIn();
                break;
            case NEW_SESSION:
                maybeLoadLaunchCatalog();
                renderNewSession();
                break;
            case AGENTS:
                renderAgents();
                break;
            default:
                break;
        }
    }

    private void coverHostChooser() {
        coveredHostChooser = secondary;
        coveredHostBody = secondaryBody;
        coveredHostBack = secondaryBack;
        coveredHostSignature = secondarySignature;
        coveredHostChooser.setTranslationX(0);
        coveredHostChooser.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        coveredHostChooser.setDescendantFocusability(LinearLayout.FOCUS_BLOCK_DESCENDANTS);
    }

    private void clearCoveredHost() {
        coveredHostChooser = null;
        coveredHostBody = null;
        coveredHostBack = null;
        coveredHostSignature = null;
    }

    private void buildSecondary(Screen screen) {
        secondary = ui.column();
        secondary.setBackgroundColor(ui.background);
        secondary.setElevation(ui.dp(12));
        secondary.setClickable(true);
        workspace.addView(secondary, new FrameLayout.LayoutParams(MATCH, MATCH));
        LinearLayout header = ui.row();
        header.setBackgroundColor(ui.background);
        ui.pad(header, 4, 0, 16, 0);
        secondaryBack = ui.iconButton(OperatorUi.Icon.BACK, "返回", 0, ui.text);
        secondaryBack.setOnClickListener(view -> onBackPressed());
        header.addView(secondaryBack, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        String title;
        switch (screen) {
            case HOSTS: title = "已配对电脑"; break;
            case PAIR: title = "配对另一台电脑"; break;
            case SETTINGS: title = "设置"; break;
            case NEW_SESSION: title = "新建会话"; break;
            case AGENTS: title = "子代理"; break;
            default: throw new IllegalStateException("Conversation is the primary screen");
        }
        TextView heading = ui.heading(title, 18);
        LinearLayout.LayoutParams titleParams = new LinearLayout.LayoutParams(0, WRAP, 1);
        titleParams.setMarginStart(ui.dp(4));
        header.addView(heading, titleParams);
        ui.add(secondary, header, 0);
        secondary.addView(ui.divider());
        if (Build.VERSION.SDK_INT >= 28) secondary.setAccessibilityPaneTitle(title);
        if (screen == Screen.AGENTS) {
            buildAgents();
            return;
        }
        LinearLayout content = ui.column();
        content.setGravity(Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        secondaryBody = ui.column();
        ui.pad(secondaryBody, 0, 4, 0, 20);
        content.addView(secondaryBody, new LinearLayout.LayoutParams(ui.dp(contentWidth(560, 32)), WRAP));
        secondary.addView(ui.scroll(content), new LinearLayout.LayoutParams(MATCH, 0, 1));
        if (screen == Screen.PAIR) buildPairingForm(secondaryBody, false);
        if (screen == Screen.SETTINGS) buildSettings();
    }

    private static JSONArray agents(JSONObject session) {
        return session == null || presenceOnly(session) ? new JSONArray() : array(session, "agents");
    }

    private static String agentName(JSONObject agent) {
        return first(string(agent, "name"), first(string(agent, "role"), "子代理"));
    }

    private static String agentState(JSONObject agent) {
        switch (string(agent, "status")) {
            case "running": return "运行中";
            case "failed": return "失败";
            case "interrupted": return "已中断";
            default: return "已完成";
        }
    }

    private static String agentCount(JSONArray agents) {
        int running = 0;
        for (int index = 0; index < agents.length(); index++) {
            if ("running".equals(string(agents.optJSONObject(index), "status"))) running++;
        }
        return running > 0 ? running + " 个子代理运行中" : agents.length() > 0 ? "子代理 " + agents.length() : "";
    }

    private void openAgents() {
        if (agents(findSession(model.snapshot(), displayedKey)).length() > 0) openScreen(Screen.AGENTS);
    }

    private void closeAgentFeed() {
        if (agentFeed != null) agentFeed.stop();
        agentFeed = null;
        agentItems = null;
        agentMessage = "";
    }

    private void buildAgents() {
        agentTabs = ui.row();
        ui.pad(agentTabs, 8, 0, 8, 0);
        agentTabScroll = new HorizontalScrollView(this);
        agentTabScroll.setHorizontalScrollBarEnabled(false);
        agentTabScroll.addView(agentTabs);
        ui.add(secondary, agentTabScroll, 0);
        secondary.addView(ui.divider());
        agentAbout = ui.label("", 13, ui.secondary);
        agentAbout.setMaxLines(2);
        agentAbout.setEllipsize(TextUtils.TruncateAt.END);
        ui.pad(agentAbout, 18, 8, 18, 8);
        // A long task opens in place.
        agentAbout.setOnClickListener(view -> agentAbout.setMaxLines(agentAbout.getMaxLines() == 2 ? 12 : 2));
        ui.add(secondary, agentAbout, 0);
        agentNotice = ui.label("", 14, ui.secondary);
        agentNotice.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.pad(agentNotice, 18, 8, 18, 8);
        ui.add(secondary, agentNotice, 0);
        String host = model.hostId();
        agentTranscript = new TranscriptView(ui, new TranscriptView.ReadOnly() {
            @Override
            public OperatorClient.SessionImages images(String key, String epoch) {
                return model.client.sessionImages(host, model.view.generation, key, epoch());
            }
        });
        secondary.addView(agentTranscript, new LinearLayout.LayoutParams(MATCH, 0, 1));
    }

    private void renderAgents() {
        JSONObject session = findSession(model.snapshot(), displayedKey);
        JSONArray known = agents(session);
        List<JSONObject> agents = new ArrayList<>();
        // Those still running first; each group keeps the order they started in.
        for (boolean running : new boolean[] {true, false}) {
            for (int index = 0; index < known.length(); index++) {
                JSONObject agent = known.optJSONObject(index);
                if (running == "running".equals(string(agent, "status"))) agents.add(agent);
            }
        }
        if (agents.isEmpty()) {
            closeAgentFeed();
            agentTabScroll.setVisibility(View.GONE);
            agentAbout.setVisibility(View.GONE);
            agentTranscript.setVisibility(View.GONE);
            agentNotice.setVisibility(View.VISIBLE);
            setText(agentNotice, model.view.ready ? "这个会话现在没有子代理。" : "正在重新连接…");
            return;
        }
        JSONObject chosen = agents.get(0);
        for (JSONObject agent : agents) if (string(agent, "ref").equals(model.agent)) chosen = agent;
        String ref = string(chosen, "ref");
        model.agent = ref;
        String signature = ref + agents;
        if (!signature.equals(secondarySignature)) {
            secondarySignature = signature;
            renderAgentTabs(agents, ref);
        }
        String about = first(string(chosen, "task"), string(chosen, "role"));
        for (JSONObject agent : agents) {
            if (!ref.equals(string(agent, "ref")) && string(agent, "ref").equals(string(chosen, "parent"))) {
                about = "由「" + agentName(agent) + "」派出" + (about.isEmpty() ? "" : "\n" + about);
            }
        }
        setText(agentAbout, about);
        agentAbout.setVisibility(about.isEmpty() ? View.GONE : View.VISIBLE);
        agentTabScroll.setVisibility(View.VISIBLE);
        agentTranscript.setVisibility(View.VISIBLE);

        if (agentFeed != null && (!agentFeed.key.equals(displayedKey) || !agentFeed.ref.equals(ref)
                || agentFeed.generation != model.view.generation)) closeAgentFeed();
        if (agentFeed == null && model.view.ready && started) {
            agentFeed = model.client.openAgent(model.hostId(), model.view.generation, displayedKey, ref,
                    (feed, items, message) -> {
                        if (feed != agentFeed || model.screen != Screen.AGENTS) return;
                        agentItems = items;
                        agentMessage = message;
                        renderAgents();
                    });
        }
        String message = agentFeed == null ? "正在重新连接…" : !agentMessage.isEmpty() ? agentMessage
                : agentItems == null ? "正在读取…" : "";
        setText(agentNotice, message);
        agentNotice.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
        if (agentItems == null) return;
        JSONObject view = new JSONObject();
        put(view, "key", displayedKey);
        put(view, "agent_id", string(session, "agent_id"));
        put(view, "label", agentName(chosen));
        // Its own scope keeps opened tools and the reading place apart from other subagents.
        agentTranscript.render(displayedKey, epoch() + '\n' + ref, view, agentItems, model.snapshot(), null, true, true);
    }

    private void renderAgentTabs(List<JSONObject> agents, String chosen) {
        agentTabs.removeAllViews();
        for (JSONObject agent : agents) {
            String ref = string(agent, "ref");
            boolean selected = ref.equals(chosen);
            String status = string(agent, "status");
            Button tab = ui.button(agentName(agent), false);
            tab.setSingleLine();
            tab.setMaxWidth(ui.dp(200));
            tab.setEllipsize(TextUtils.TruncateAt.END);
            tab.setTextSize(14);
            tab.setTextColor(selected ? ui.text : ui.secondary);
            tab.setBackground(ui.touch(selected ? ui.tinted : 0, 0, 10));
            ui.startIcon(tab, "running".equals(status) ? OperatorUi.Icon.TERMINAL : "failed".equals(status)
                    ? OperatorUi.Icon.CLOSE : OperatorUi.Icon.CHECK, "running".equals(status) ? ui.accent
                    : "failed".equals(status) ? ui.warning : ui.secondary);
            tab.setContentDescription(agentName(agent) + "，" + agentState(agent));
            tab.setSelected(selected);
            tab.setOnClickListener(view -> {
                model.agent = ref;
                renderAgents();
            });
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(WRAP, ui.dp(48));
            params.setMarginEnd(ui.dp(4));
            agentTabs.addView(tab, params);
            if (selected) agentTabScroll.post(() -> tab.requestRectangleOnScreen(
                    new android.graphics.Rect(0, 0, tab.getWidth(), tab.getHeight()), true));
        }
    }

    private void renderHostChooser() {
        StringBuilder signature = new StringBuilder(model.hostId()).append(status()).append(pairingStatus())
                .append(model.view.reconnectable);
        for (OperatorClient.Host host : model.view.hosts) {
            signature.append(host.id).append(host.label).append(host.address);
        }
        if (signature.toString().equals(secondarySignature)) return;
        secondarySignature = signature.toString();
        secondaryBody.removeAllViews();
        String operation = pairingStatus();
        boolean changing = "pairing".equals(operation) || "forgetting".equals(operation)
                || "switching".equals(operation) || "restoring".equals(status());
        if (!operation.isEmpty()) {
            TextView message = ui.label(connectionText(operation, model.view.paired), 15, ui.secondary);
            message.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            ui.add(secondaryBody, message, 12);
        }
        if (activeProfile() == null && !model.hostId().isEmpty()) {
            addHostRow(model.hostId(), hostLabel(), "", true, false, changing);
        }
        for (OperatorClient.Host host : model.view.hosts) {
            addHostRow(host.id, displayHost(host), host.address, host.id.equals(model.hostId()), true, changing);
        }
        Button add = ui.button("配对另一台电脑", true);
        ui.startIcon(add, OperatorUi.Icon.ADD, ui.onAccent);
        ui.enable(add, !changing);
        add.setOnClickListener(view -> {
            if (model.screen == Screen.HOSTS) openScreen(Screen.PAIR);
        });
        ui.add(secondaryBody, add, 16);
    }

    private void addHostRow(String id, String name, String address, boolean current, boolean saved, boolean changing) {
        LinearLayout row = ui.column();
        if (current) row.setBackground(ui.shape(ui.tinted, 0, 16));
        ui.pad(row, 14, 14, 14, 8);
        LinearLayout top = ui.row();
        top.setGravity(Gravity.TOP);
        top.addView(ui.icon(OperatorUi.Icon.COMPUTER, current ? ui.accent : ui.secondary,
                current ? ui.background : ui.surface, 42));
        LinearLayout identity = ui.column();
        LinearLayout.LayoutParams identityParams = new LinearLayout.LayoutParams(0, WRAP, 1);
        identityParams.setMarginStart(ui.dp(12));
        top.addView(identity, identityParams);
        ui.add(identity, ui.heading(name, 17), 0);
        String state = current ? "当前电脑 · " + shortConnection(status()) : "未连接";
        int stateColor = current && model.view.ready ? ui.success : ui.secondary;
        ui.add(identity, ui.label(state, 14, stateColor), 3);
        if (!address.isEmpty() && !address.equals(name)) ui.add(identity, ui.label(address, 13, ui.secondary), 2);
        ui.add(row, top, 0);
        if (current && !"connected".equals(status())) {
            String detail = connectionText(status(), saved);
            if (!shortConnection(status()).equals(detail)) ui.add(row, ui.label(detail, 14, ui.secondary), 4);
        }
        if (!current || model.view.reconnectable && !model.view.ready) {
            Button action = ui.button(current ? "重新连接" : "切换到这台电脑", false);
            action.setBackground(ui.touch(current ? ui.background : ui.tinted, 0, 14));
            action.setContentDescription((current ? "重新连接 " : "切换到 ") + name);
            ui.enable(action, !changing && (!current || !"connecting".equals(status())));
            action.setOnClickListener(view -> {
                if (model.screen != Screen.HOSTS) return;
                if (current) {
                    model.client.reconnect();
                } else {
                    rememberPosition();
                    model.drawerOpen = true;
                    model.screen = Screen.CONVERSATION;
                    model.client.switchHost(id);
                    render();
                }
            });
            ui.add(row, action, 8);
        }
        Button remove = ui.button(saved ? "忘记这台电脑" : "断开连接", false);
        remove.setTextColor(ui.error);
        remove.setBackground(ui.touch(0, 0, 14));
        remove.setContentDescription((saved ? "忘记 " : "断开 ") + name);
        ui.enable(remove, !changing);
        remove.setOnClickListener(view -> {
            if (model.screen != Screen.HOSTS) return;
            if (!saved) {
                model.client.disconnect();
                return;
            }
            dialog().setTitle("忘记这台电脑？")
                    .setMessage(name + " 的配对和此手机上的草稿将被移除。")
                    .setNegativeButton("取消", null)
                    .setPositiveButton("忘记", (dialog, which) -> model.client.forget(id))
                    .show();
        });
        LinearLayout actions = ui.row();
        actions.setGravity(Gravity.END);
        ui.action(actions, remove, 0);
        ui.add(row, actions, 8);
        ui.add(secondaryBody, row, 12);
        if (!current) secondaryBody.addView(ui.divider());
    }

    private void showBackgroundGuide() {
        if (guide != null && guide.isShowing()) return;
        guide = BackgroundGuide.show(dialog(), ui);
    }

    private AlertDialog.Builder dialog() {
        return new AlertDialog.Builder(this, ui.dark
                ? android.R.style.Theme_Material_Dialog_Alert : android.R.style.Theme_Material_Light_Dialog_Alert);
    }

    private OperatorClient.Host activeProfile() {
        if (model.view == null) return null;
        for (OperatorClient.Host host : model.view.hosts) {
            if (host.id.equals(model.hostId())) return host;
        }
        return null;
    }

    private String hostLabel() {
        OperatorClient.Host host = activeProfile();
        if (host != null) return displayHost(host);
        return model.hostId().isEmpty() ? "电脑" : "连接链接";
    }

    private String displayHost(OperatorClient.Host host) {
        for (OperatorClient.Host other : model.view.hosts) {
            if (!host.id.equals(other.id) && host.label.equals(other.label)) {
                return host.label + " · " + host.id.substring(0, Math.min(8, host.id.length()));
            }
        }
        return host.label;
    }

    private String pairingStatus() {
        return model.view == null || model.view.pairingStatus == null ? "" : model.view.pairingStatus;
    }

    private static String shortConnection(String status) {
        switch (status) {
            case "connected": return "已连接";
            case "restoring":
            case "connecting": return "正在连接";
            case "reconnecting":
            case "bridge_unavailable": return "正在重新同步";
            case "unauthorized":
            case "connection_untrusted": return "需要重新配对";
            default: return "未连接";
        }
    }

    private int contentWidth(int limit, int margin) {
        return Math.max(1, Math.min(limit, getResources().getConfiguration().screenWidthDp - margin));
    }

    private boolean keyboardVisible() {
        android.view.WindowInsets insets = root.getRootWindowInsets();
        if (Build.VERSION.SDK_INT >= 30 && insets != null) {
            return insets.isVisible(android.view.WindowInsets.Type.ime());
        }
        android.graphics.Rect visible = new android.graphics.Rect();
        root.getWindowVisibleDisplayFrame(visible);
        return root.getRootView().getHeight() - visible.bottom > ui.dp(90);
    }

    private void buildSettings() {
        ui.add(secondaryBody, ui.heading(getString(R.string.appearance), 16), 18);
        Appearance current = Appearance.read(this);
        RadioGroup themes = new RadioGroup(this);
        themes.setOrientation(LinearLayout.HORIZONTAL);
        themes.setBackground(ui.shape(ui.surface, 0, 12));
        ui.pad(themes, 3, 3, 3, 3);
        for (Appearance choice : Appearance.values()) {
            RadioButton option = new RadioButton(this);
            option.setId(View.generateViewId());
            option.setText(choice.label);
            option.setTextSize(14);
            option.setButtonDrawable(null);
            option.setGravity(Gravity.CENTER);
            option.setTextColor(current == choice ? ui.text : ui.secondary);
            option.setBackground(ui.touch(current == choice ? ui.background : 0,
                    current == choice ? ui.outline : 0, 9));
            ui.pad(option, 4, 4, 4, 4);
            option.setMinHeight(ui.dp(48));
            themes.addView(option, new RadioGroup.LayoutParams(0, WRAP, 1));
            if (current == choice) themes.check(option.getId());
            option.setOnClickListener(view -> {
                if (choice != Appearance.read(this)) {
                    choice.save(this);
                    recreate();
                }
            });
        }
        ui.add(secondaryBody, themes, 10);
        ui.divider(secondaryBody, 24);
        ui.add(secondaryBody, ui.heading("通知", 16), 20);
        notifySwitch = new Switch(this);
        notifySwitch.setText("会话通知");
        notifySwitch.setTextColor(ui.text);
        notifySwitch.setTextSize(16);
        notifySwitch.setMinHeight(ui.dp(48));
        boolean watching = SessionWatch.enabled(this);
        notifySwitch.setChecked(watching);
        ui.add(secondaryBody, notifySwitch, 4);
        boolean denied = !SessionWatch.allowed(this) && (watching || SessionWatch.wanted(this));
        notifyHint = ui.label(denied ? NOTIFY_DENIED : !watching ? NOTIFY_OFF
                : model.watcher == null ? NOTIFY_BLOCKED : NOTIFY_HINT, 14, ui.secondary);
        notifyHint.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(secondaryBody, notifyHint, 4);
        notifySettings = ui.button("打开系统通知设置", false);
        notifySettings.setVisibility(denied ? View.VISIBLE : View.GONE);
        notifySettings.setOnClickListener(ignored -> startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName())));
        ui.add(secondaryBody, notifySettings, 4);
        notifyGuide = ui.button("收不到提醒？查看后台设置", false);
        notifyGuide.setVisibility(watching && !denied ? View.VISIBLE : View.GONE);
        notifyGuide.setOnClickListener(ignored -> showBackgroundGuide());
        ui.add(secondaryBody, notifyGuide, 8);
        notifySwitch.setOnCheckedChangeListener((button, on) -> {
            if (on == SessionWatch.enabled(this)) return;
            if (!on || SessionWatch.allowed(this)) {
                SessionWatch.setEnabled(this, on);
                notifyHint.setText(on ? NOTIFY_HINT : NOTIFY_OFF);
                notifySettings.setVisibility(View.GONE);
                notifyGuide.setVisibility(on ? View.VISIBLE : View.GONE);
                if (on) showBackgroundGuide();
            } else if (Build.VERSION.SDK_INT >= 33) {
                // The switch turns on once the permission is there.
                button.setChecked(false);
                SessionWatch.want(this);
                requestPermissions(new String[] {android.Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATION_PERMISSION);
            } else {
                button.setChecked(false);
                SessionWatch.want(this);
                notifyHint.setText(NOTIFY_DENIED);
                notifySettings.setVisibility(View.VISIBLE);
            }
        });
        ui.divider(secondaryBody, 24);
        String name = getString(R.string.app_name);
        LinearLayout about = ui.row();
        about.addView(ui.heading(getString(R.string.about_app, name), 16),
                new LinearLayout.LayoutParams(0, WRAP, 1));
        if (!updates.installedVersion().isEmpty()) {
            ui.action(about, ui.label(getString(R.string.app_version, updates.installedVersion()), 14, ui.secondary), 8);
        }
        ui.add(secondaryBody, about, 20);
        if (!updates.installedNotes().isEmpty()) {
            LinearLayout changes = ui.column();
            changes.setBackground(ui.shape(ui.surface, 0, 12));
            ui.pad(changes, 14, 12, 14, 14);
            ui.add(changes, ui.heading("本次更新", 15), 0);
            addUpdateNotes(changes, updates.installedNotes());
            ui.add(secondaryBody, changes, 12);
        }
        Switch automatic = new Switch(this);
        automatic.setText("自动更新");
        automatic.setTextColor(ui.text);
        automatic.setTextSize(16);
        automatic.setMinHeight(ui.dp(48));
        automatic.setChecked(updates.enabled());
        automatic.setOnCheckedChangeListener((button, enabled) -> updates.setEnabled(enabled));
        ui.add(secondaryBody, automatic, 12);
        updateStatus = ui.label("", 14, ui.secondary);
        updateStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(secondaryBody, updateStatus, 4);
        checkUpdates = ui.button("检查更新", false);
        checkUpdates.setOnClickListener(view -> updates.checkNow());
        ui.add(secondaryBody, checkUpdates, 12);
        refreshUpdates();
    }

    void refreshUpdates() {
        if (updateStatus != null) {
            setText(updateStatus, updates.status());
            setText(checkUpdates, updates.fetching() ? "查看进度" : updates.canInstall() ? "安装更新" : "检查更新");
            ui.enable(checkUpdates, !updates.busy() || updates.fetching());
        }
        if (!updates.showingProgress()) {
            if (progressDialog != null) progressDialog.dismiss();
            return;
        }
        if (progressDialog == null) {
            LinearLayout body = ui.column();
            ui.pad(body, 24, 8, 24, 12);
            downloadStage = ui.label("", 16, ui.text);
            downloadStage.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            ui.add(body, downloadStage, 0);
            downloadBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
            downloadBar.setProgressTintList(ColorStateList.valueOf(ui.accent));
            downloadBar.setIndeterminateTintList(ColorStateList.valueOf(ui.accent));
            downloadBar.setMax(100);
            ui.add(body, downloadBar, 18);
            LinearLayout row = ui.row();
            downloadSize = ui.label("", 14, ui.secondary);
            downloadPercent = ui.heading("", 15);
            row.addView(downloadSize, new LinearLayout.LayoutParams(0, WRAP, 1));
            ui.action(row, downloadPercent, 8);
            ui.add(body, row, 8);
            progressDialog = dialog().setTitle("应用更新").setView(ui.scroll(body))
                    .setNegativeButton("收起", (dialog, which) -> updates.hideProgress())
                    .setOnCancelListener(dialog -> updates.hideProgress()).create();
        }
        long size = updates.total();
        long received = updates.received();
        boolean downloading = updates.fetching() && size > 0;
        setText(downloadStage, updates.status());
        downloadBar.setVisibility(updates.busy() ? View.VISIBLE : View.GONE);
        ((View) downloadSize.getParent()).setVisibility(updates.busy() ? View.VISIBLE : View.GONE);
        downloadBar.setIndeterminate(!downloading);
        if (downloading) {
            int percent = (int) (received * 100 / size);
            downloadBar.setProgress(percent);
            setText(downloadPercent, percent + "%");
            setText(downloadSize, Formatter.formatShortFileSize(this, received) + " / "
                    + Formatter.formatShortFileSize(this, size));
        } else {
            setText(downloadPercent, "");
            setText(downloadSize, updates.fetching() ? "正在获取版本信息" : "正在准备系统安装程序");
        }
        if (!progressDialog.isShowing()) progressDialog.show();
        setText(progressDialog.getButton(AlertDialog.BUTTON_NEGATIVE), updates.busy() ? "收起" : "知道了");
    }

    boolean safeToUpdate() {
        if (!model.drafts.isEmpty() || !model.attachments.isEmpty() || model.attachmentRead != null
                || model.attachmentPicker != null || "pairing".equals(pairingStatus())
                || (link != null && link.length() > 0)) return false;
        for (HostState host : model.workspaces.values()) {
            if (!host.pending.isEmpty() || !host.questionDrafts.isEmpty() || !host.pendingLaunch.isEmpty()) return false;
        }
        return true;
    }

    private void addUpdateNotes(LinearLayout body, List<String> notes) {
        for (String text : notes) {
            LinearLayout item = ui.row();
            item.setGravity(Gravity.TOP);
            TextView bullet = ui.label("•", 15, ui.accent);
            bullet.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            item.addView(bullet, new LinearLayout.LayoutParams(ui.dp(16), WRAP));
            TextView line = ui.label(text, 15, ui.text);
            line.setLineSpacing(ui.dp(3), 1);
            item.addView(line, new LinearLayout.LayoutParams(0, WRAP, 1));
            ui.add(body, item, 9);
        }
    }

    private AlertDialog.Builder updateSummary(String title, List<String> notes, boolean needsPermission) {
        LinearLayout body = ui.column();
        ui.pad(body, 24, 6, 24, 12);
        addUpdateNotes(body, notes);
        if (needsPermission) {
            ui.add(body, ui.label("请允许 DeskHelm 安装应用，返回后继续更新。已有配对会保留。", 14, ui.secondary), 16);
        }
        return dialog().setTitle(title).setView(ui.scroll(body));
    }

    boolean showingUpdateDialog() {
        return updateDialog != null && updateDialog.isShowing();
    }

    void showInstalledNotes(Runnable dismissed) {
        updateDialog = updateSummary("已更新至 " + updates.installedVersion(), updates.installedNotes(), false)
                .setPositiveButton("知道了", null)
                .setOnDismissListener(dialog -> dismissed.run())
                .show();
    }

    void offerUpdate(ReleaseApk apk, boolean needsPermission, Runnable allow, Runnable defer) {
        updateDialog = updateSummary("下载完成 · DeskHelm " + apk.version, apk.notes, needsPermission)
                .setPositiveButton(needsPermission ? "去授权" : "立即安装", (dialog, which) -> allow.run())
                .setNegativeButton("稍后", (dialog, which) -> defer.run())
                .setOnCancelListener(dialog -> defer.run())
                .show();
    }

    private void openNewSession() {
        HostState host = model.host();
        if (host.pendingLaunch.isEmpty() && host.expectedSession.isEmpty()) {
            host.launchAgent = "";
            host.launchNotice = "";
            host.catalogGeneration = -1;
        }
        openScreen(Screen.NEW_SESSION);
    }

    private void maybeLoadLaunchCatalog() {
        if (model.view.ready && model.host().catalogGeneration != model.view.generation) {
            browse(null);
        }
    }

    private void browse(OperatorLaunch.Folder folder) {
        HostState host = model.host();
        long generation = model.view.generation;
        String hostId = model.hostId();
        State state = model;
        String epoch = string(host.launchCatalog, "epoch");
        long serial = ++host.catalogRequest;
        host.catalogGeneration = generation;
        host.catalogFailure = "";
        host.launchFullAccess = false;
        host.launchCatalog = null;
        host.launchFolder = null;
        host.launchProject = "";
        model.client.loadLaunchCatalog(hostId, generation, epoch, folder, (body, failure) -> {
            OperatorClient.View view = state.view;
            if (view == null || !hostId.equals(view.hostId) || generation != view.generation
                    || host != state.host() || host.catalogRequest != serial) return;
            if (body == null) {
                host.catalogFailure = first(failure == null ? "" : failure, "catalog_unavailable");
            } else {
                host.launchCatalog = body;
                host.launchFolder = folder;
            }
            state.repaint();
        });
    }

    private void navigateFolder(OperatorLaunch.Folder folder) {
        browse(folder);
        render();
    }

    private void renderNewSession() {
        HostState host = model.host();
        JSONObject catalog = host.catalogGeneration == model.view.generation ? host.launchCatalog : null;
        String signature = hostLabel() + status() + model.view.ready
                + catalog + host.catalogFailure + host.launchProject + host.launchAgent + host.launchFullAccess
                + host.pendingLaunch + host.launchNotice + host.expectedSession;
        if (signature.equals(secondarySignature)) return;
        secondarySignature = signature;
        secondaryBody.removeAllViews();
        ui.add(secondaryBody, ui.label(hostLabel(), 16, ui.secondary), 12);
        if (!host.launchNotice.isEmpty()) {
            TextView message = ui.label(host.launchNotice, 15, host.launchUnknown ? ui.warning : ui.text);
            message.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            ui.add(secondaryBody, message, 12);
        }
        if (!model.view.ready) {
            ui.add(secondaryBody, ui.label("连接并同步这台电脑后，可以新建会话。", 16, ui.secondary), 16);
            return;
        }
        if (catalog == null) {
            boolean waiting = host.catalogFailure.isEmpty();
            String message = waiting ? "正在读取工作目录…"
                    : launchMessage(host.catalogFailure, "读取工作目录失败。");
            ui.add(secondaryBody, ui.label(message, 16, ui.secondary), 16);
            if (!waiting) {
                Button retry = ui.button("重新读取", false);
                retry.setOnClickListener(view -> navigateFolder(null));
                ui.add(secondaryBody, retry, 12);
            }
            return;
        }
        JSONArray projects = array(catalog, "projects");
        JSONArray agents = array(catalog, "vendors");
        OperatorLaunch.Folder folder = host.launchFolder;
        if (folder == null && projects.length() == 0) {
            ui.add(secondaryBody, ui.label("请在电脑运行 deskhelm，输入 7 授权工作目录，再重新打开新建会话。",
                    16, ui.secondary), 16);
            return;
        }
        if (!catalog.optBoolean("enabled") || agents.length() == 0) {
            ui.add(secondaryBody, ui.label("请确认电脑已安装 Kitty 和至少一个受支持的 Agent。", 16, ui.secondary), 16);
            return;
        }
        boolean working = !host.pendingLaunch.isEmpty() || !host.expectedSession.isEmpty();
        if (host.launchProject.isEmpty()) {
            if (working) ui.add(secondaryBody, ui.label("正在等待主机…", 16, ui.secondary), 16);
            else renderFolders(host, catalog, projects, folder);
            return;
        }
        ui.add(secondaryBody, ui.heading("工作目录", 16), 16);
        String selected = folder == null ? optionLabel(projects, host.launchProject) : folder.trail();
        Button location = ui.button(selected, false);
        location.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        ui.endIcon(location, OperatorUi.Icon.CHEVRON, ui.secondary);
        ui.enable(location, !working);
        location.setOnClickListener(view -> {
            host.launchProject = "";
            host.launchFullAccess = false;
            host.launchNotice = "";
            render();
        });
        ui.add(secondaryBody, location, 8);
        ui.add(secondaryBody, ui.heading("Agent", 16), 16);
        addAgentChoice(agents, host.launchAgent, !working);
        String agent = host.launchAgent;
        boolean claude = "claude".equals(agent);
        if ("codex".equals(agent) || claude) {
            boolean allowed = Boolean.TRUE.equals(catalog.opt(agent + "_full_access"));
            ui.add(secondaryBody, ui.heading("访问权限", 16), 16);
            String[] modes = {claude ? "默认审批" : "默认 · 只读沙箱，按需审批", "完全访问 · 免审批"};
            Button access = ui.button(modes[host.launchFullAccess ? 1 : 0], false);
            ui.endIcon(access, OperatorUi.Icon.CHEVRON_DOWN, ui.secondary);
            access.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            ui.enable(access, allowed && !working);
            access.setOnClickListener(view -> dialog().setTitle("访问权限").setItems(modes, (dialog, which) -> {
                if (model.screen != Screen.NEW_SESSION || host != model.host() || host.launchCatalog != catalog
                        || host.catalogGeneration != model.view.generation || !agent.equals(host.launchAgent)) return;
                host.launchFullAccess = which == 1;
                render();
            }).setNegativeButton("取消", null).show());
            ui.add(secondaryBody, access, 8);
            if (!allowed) ui.add(secondaryBody, ui.label("当前工作站未提供完全访问，请更新电脑端。",
                    14, ui.secondary), 8);
        }
        ui.add(secondaryBody, ui.label(working ? "如需登录或确认，请查看电脑上的终端。" : "将在这台电脑上打开一个新的 Kitty 终端。",
                14, ui.secondary), 16);
        Button create = ui.button(working ? "正在等待主机…" : "创建会话", true);
        ui.enable(create, !working && !selected.isEmpty() && !optionLabel(agents, host.launchAgent).isEmpty());
        create.setOnClickListener(view -> {
            if (!host.launchFullAccess) {
                startNewSession(catalog, host, false);
                return;
            }
            String project = host.launchProject;
            dialog().setTitle("以完全访问启动 " + (claude ? "Claude" : "Codex") + "？")
                    .setMessage("工作目录：" + selected + "\n可免审批执行命令、联网并修改工作目录外的文件。断开远程连接不会恢复审批。")
                    .setNegativeButton("取消", null)
                    .setPositiveButton("确认完全访问", (dialog, which) -> {
                        if (project.equals(host.launchProject) && agent.equals(host.launchAgent)) startNewSession(catalog, host, true);
                    }).show();
        });
        ui.add(secondaryBody, create, 20);
    }

    private void renderFolders(HostState host, JSONObject catalog, JSONArray entries, OperatorLaunch.Folder current) {
        LinearLayout row = ui.row();
        row.addView(ui.heading("选择工作目录", 16), new LinearLayout.LayoutParams(0, WRAP, 1));
        if (current != null) {
            Button up = ui.button("上一级", false);
            up.setBackground(ui.touch(0, 0, 10));
            ui.startIcon(up, OperatorUi.Icon.BACK, ui.accent);
            up.setOnClickListener(view -> navigateFolder(current.parent));
            ui.action(row, up, 8);
        }
        ui.add(secondaryBody, row, 12);
        if (current != null) {
            ui.add(secondaryBody, ui.label(current.trail(), 15, ui.text), 4);
            Button choose = ui.button("使用当前目录", true);
            choose.setOnClickListener(view -> {
                host.launchProject = current.id;
                render();
            });
            ui.add(secondaryBody, choose, 12);
            ui.add(secondaryBody, ui.label(entries.length() == 0 ? "没有子目录" : "子目录", 14, ui.secondary), 20);
        }
        for (int i = 0; i < entries.length(); i++) {
            JSONObject entry = entries.optJSONObject(i);
            String id = string(entry, "id");
            String label = string(entry, "label");
            boolean browse = entry.optBoolean("browse");
            Button item = ui.button(label, false);
            item.setTextColor(ui.text);
            item.setBackground(ui.touch(0, 0, 8));
            item.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            ui.pad(item, 0, 8, 8, 8);
            if (browse) ui.endIcon(item, OperatorUi.Icon.CHEVRON, ui.secondary);
            item.setOnClickListener(view -> {
                if (host != model.host() || host.launchCatalog != catalog) return;
                if (browse) navigateFolder(new OperatorLaunch.Folder(current, id, label, 0));
                else {
                    host.launchProject = id;
                    render();
                }
            });
            ui.add(secondaryBody, item, 2);
            secondaryBody.addView(ui.divider());
        }
        if (current != null && (current.page > 0 || catalog.optBoolean("more"))) {
            LinearLayout pages = ui.row();
            for (int step : new int[]{-1, 1}) {
                Button turn = ui.button(step < 0 ? "上一页" : "下一页", false);
                ui.enable(turn, step < 0 ? current.page > 0 : catalog.optBoolean("more"));
                turn.setOnClickListener(view -> navigateFolder(new OperatorLaunch.Folder(
                        current.parent, current.id, current.label, current.page + step)));
                ui.action(pages, turn, step < 0 ? 0 : 12);
            }
            ui.add(secondaryBody, pages, 8);
        }
    }

    private void addAgentChoice(JSONArray options, String selected, boolean enabled) {
        String heading = "选择 Agent";
        Button button = ui.button(first(optionLabel(options, selected), heading), false);
        button.setContentDescription(heading + " · " + button.getText());
        ui.endIcon(button, OperatorUi.Icon.CHEVRON_DOWN, ui.secondary);
        button.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        ui.enable(button, enabled);
        HostState host = model.host();
        long generation = model.view.generation;
        button.setOnClickListener(view -> {
            List<String> labels = new ArrayList<>();
            List<String> ids = new ArrayList<>();
            for (int index = 0; index < options.length(); index++) {
                JSONObject value = options.optJSONObject(index);
                String id = string(value, "id");
                if (id.isEmpty()) continue;
                ids.add(id);
                labels.add(first(string(value, "label"), id));
            }
            dialog().setTitle(heading).setItems(labels.toArray(new String[0]), (dialog, which) -> {
                if (model.screen != Screen.NEW_SESSION || host != model.host()
                        || generation != model.view.generation) return;
                host.launchFullAccess = false;
                host.launchAgent = ids.get(which);
                render();
            }).setNegativeButton("取消", null).show();
        });
        ui.add(secondaryBody, button, 8);
    }

    private static String optionLabel(JSONArray options, String id) {
        if (id.isEmpty()) return "";
        for (int index = 0; index < options.length(); index++) {
            JSONObject option = options.optJSONObject(index);
            if (id.equals(string(option, "id"))) return first(string(option, "label"), id);
        }
        return "";
    }

    private void startNewSession(JSONObject catalog, HostState host, boolean fullAccess) {
        if (fullAccess != host.launchFullAccess || (fullAccess && (!("codex".equals(host.launchAgent)
                || "claude".equals(host.launchAgent)) || !Boolean.TRUE.equals(catalog.opt(host.launchAgent + "_full_access"))))) return;
        if (model.screen != Screen.NEW_SESSION || !model.view.ready
                || host != model.host() || host.launchCatalog != catalog || !host.pendingLaunch.isEmpty()
                || !host.expectedSession.isEmpty() || host.catalogGeneration != model.view.generation) return;
        String launchEpoch = string(catalog, "epoch");
        boolean validDirectory = host.launchFolder == null
                ? !optionLabel(array(catalog, "projects"), host.launchProject).isEmpty()
                : host.launchProject.equals(string(catalog, "directory"));
        if (launchEpoch.isEmpty() || !validDirectory
                || optionLabel(array(catalog, "vendors"), host.launchAgent).isEmpty()) return;
        String id = UUID.randomUUID().toString();
        State state = model;
        String hostId = state.hostId();
        String bridgeEpoch = epoch();
        long generation = state.view.generation;
        host.launchFullAccess = false;
        host.pendingLaunch = id;
        host.followLaunch = true;
        host.launchNotice = "";
        host.launchUnknown = false;
        state.client.launchSession(hostId, generation, launchEpoch, host.launchProject, host.launchAgent,
                id, fullAccess, host.launchFolder, (body, failure) -> {
                    if (state.workspaces.get(hostId) != host || !id.equals(host.pendingLaunch)) return;
                    host.pendingLaunch = "";
                    if ("opened".equals(string(body, "status")) && id.equals(string(body, "command_id"))) {
                        String key = launchSessionKey(body.optJSONObject("session"));
                        if (!key.isEmpty()) {
                            host.expectedSession = key;
                            host.expectedSessionEpoch = bridgeEpoch;
                            host.expectedSessionDeadline = SystemClock.elapsedRealtime() + LAUNCH_VISIBILITY_MS;
                            host.launchNotice = "会话已创建，正在等待会话列表同步。";
                        }
                    }
                    if (host.expectedSession.isEmpty()) {
                        String code = failure == null ? string(body, "code") : failure;
                        host.launchUnknown = "unknown".equals(string(body, "status")) || "request_lost".equals(code);
                        host.launchNotice = host.launchUnknown
                                ? "新建结果未知。请查看这台电脑上的会话。"
                                : launchMessage(code, "主机未能创建会话。");
                    }
                    if (hostId.equals(state.hostId())) state.repaint();
                });
        render();
    }

    private void applyLaunchedSession(JSONArray sessions) {
        HostState host = model.host();
        if (host.expectedSession.isEmpty()) return;
        if (SystemClock.elapsedRealtime() >= host.expectedSessionDeadline) {
            host.expectedSession = "";
            host.followLaunch = false;
            host.launchNotice = "会话已启动，但尚未出现在会话列表中。请在电脑上查看。";
            return;
        }
        if (!model.view.ready) return;
        if (!host.expectedSessionEpoch.equals(epoch())) {
            host.expectedSession = "";
            host.followLaunch = false;
            host.launchNotice = "主机已重新同步，无法定位刚创建的会话。";
            return;
        }
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.optJSONObject(index);
            if (host.expectedSession.equals(string(session, "key")) && !presenceOnly(session)) {
                if (host.followLaunch && model.screen == Screen.NEW_SESSION) {
                    host.selected = host.expectedSession;
                    model.screen = Screen.CONVERSATION;
                    model.drawerOpen = false;
                    host.launchNotice = "";
                } else {
                    host.launchNotice = "会话已创建。";
                }
                host.expectedSession = "";
                host.followLaunch = false;
                return;
            }
        }
    }

    private static String launchSessionKey(JSONObject session) {
        String agent = string(session, "agent_id");
        String id = string(session, "session_id");
        String project = string(session, "project_id");
        return agent.isEmpty() || id.isEmpty() || project.isEmpty() ? ""
                : agent + ID_SEPARATOR + id + ID_SEPARATOR + project;
    }

    private static String launchMessage(String code, String fallback) {
        switch (code) {
            case "launch_disabled": return "这台电脑未启用从手机新建会话。";
            case "launch_catalog_unavailable": return "这台电脑暂未提供可从手机新建会话的目录。";
            case "launch_not_found": return "主机找不到这次新建的回执。";
            case "client_busy": return "手机正在处理另一个新建请求，请稍后再试。";
            case "launch_not_allowed": return "工作目录或 Agent 已不可用，请重新选择。";
            case "launch_directory_changed": return "无法读取这个目录，请检查电脑上的目录和权限。";
            case "launch_directory_limit": return "目录过深或项目过多，请在电脑上指定更小的根目录。";
            case "launch_failed": return "启动失败，请在电脑上检查工作目录和 Kitty。";
            case "launch_busy": return "此目录已有该 Agent 的启动窗口，或电脑正忙。请先检查会话列表。";
            case "launch_epoch_changed": return "电脑的目录或连接已更新，请重新选择工作目录。";
            case "bridge_unavailable": return "电脑正在重新同步，请稍后再试。";
            case "command_not_sent": return "连接不可用，新建请求未发送。";
            default: return fallback;
        }
    }

    private void syncPrompt(String key) {
        String draft = model.host().draft(key);
        if (draft.contentEquals(prompt.getText())) return;
        updatingPrompt = true;
        prompt.setText(draft);
        prompt.setSelection(draft.length());
        updatingPrompt = false;
    }

    private static boolean supportsAttachment(JSONObject session) {
        return session != null && session.optInt("max_attachment_bytes") > 0 && !presenceOnly(session);
    }

    private AttachmentScope currentAttachmentScope() {
        return new AttachmentScope(model.hostId(), displayedKey, epoch());
    }

    private boolean matchesAttachmentScope(AttachmentScope scope) {
        return scope.equals(currentAttachmentScope()) && model.screen == Screen.CONVERSATION && !model.drawerOpen
                && supportsAttachment(findSession(model.snapshot(), scope.key));
    }

    private void showAttachmentStatus(AttachmentScope scope, String text) {
        model.attachmentNoticeScope = scope;
        model.attachmentNotice = text;
        render();
    }

    private void openAttachments() {
        AttachmentScope scope = currentAttachmentScope();
        if (!supportsAttachment(findSession(model.snapshot(), scope.key))) {
            showAttachmentStatus(scope, "当前会话未开放附件上传。");
            return;
        }
        PopupMenu choices = new PopupMenu(this, attach);
        choices.getMenu().add(0, 1, 0, "选择图片");
        choices.getMenu().add(0, 2, 1, "选择文件");
        choices.setOnMenuItemClickListener(item -> {
            pickAttachment(scope, item.getItemId() == 1 ? "image/*" : "*/*");
            return true;
        });
        choices.show();
    }

    private void pickAttachment(AttachmentScope scope, String mime) {
        if (!matchesAttachmentScope(scope) || !canControl(findSession(model.snapshot(), scope.key))
                || model.attachmentRead != null || model.attachmentPicker != null
                || pending(scope.key, "submit_prompt", "")) return;
        if (!model.attachments.containsKey(scope) && model.attachments.size() >= PromptAttachment.MAX_DRAFTS) {
            showAttachmentStatus(scope, "附件草稿已满。请先发送或移除其他会话的附件。");
            return;
        }
        model.attachmentPicker = new AttachmentWork(scope, -1);
        Intent picker = new Intent(Intent.ACTION_GET_CONTENT);
        picker.setType(mime);
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        picker.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivityForResult(picker, ATTACHMENT_PICK);
        } catch (ActivityNotFoundException failure) {
            model.attachmentPicker = null;
            showAttachmentStatus(scope, "无法打开文件选择器。");
        }
    }

    private void receiveAttachment(Uri selected) {
        State state = model;
        AttachmentWork work = state.attachmentPicker;
        state.attachmentPicker = null;
        if (selected == null || work == null || work.invalid || !matchesAttachmentScope(work.scope)) {
            render();
            return;
        }
        state.attachmentRead = work;
        ContentResolver resolver = getApplicationContext().getContentResolver();
        Handler dispatcher = handler;
        showAttachmentStatus(work.scope, "正在检查附件…");
        state.attachmentReader.execute(() -> {
            PromptAttachment file = null;
            String problem = "";
            try {
                file = PromptAttachment.inspect(resolver, selected);
            } catch (PromptAttachment.TooLarge error) {
                problem = PromptAttachment.TOO_LARGE;
            } catch (IOException | RuntimeException error) {
                problem = PromptAttachment.READ_FAILED;
            }
            PromptAttachment result = file;
            String status = problem;
            dispatcher.post(() -> {
                MainActivity activity = state.finishAttachmentRead(work);
                if (activity == null) return;
                if (result != null) state.attachments.put(work.scope, result);
                activity.showAttachmentStatus(work.scope, status);
            });
        });
    }

    private boolean canFinishAttachmentRead(AttachmentWork work) {
        return !work.invalid && matchesAttachmentScope(work.scope)
                && (work.sendGeneration < 0 || work.sendGeneration == displayedGeneration
                    && canControl(findSession(model.snapshot(), work.scope.key)));
    }

    private void sendPrompt(boolean now) {
        AttachmentScope scope = currentAttachmentScope();
        PromptAttachment file = model.attachments.get(scope);
        String text = prompt.getText().toString();
        JSONObject session = findSession(model.snapshot(), scope.key);
        boolean steer = now && steerable(session);
        if (file == null) {
            command("submit_prompt", scope.key, scope.epoch, "", null, text, null, null, steer);
            return;
        }
        if (!canControl(session) || !matchesAttachmentScope(scope)
                || !validPrompt(text, true) || pending(scope.key, "submit_prompt", "")
                || model.attachmentRead != null) return;
        State state = model;
        AttachmentWork work = new AttachmentWork(scope, displayedGeneration);
        state.attachmentRead = work;
        ContentResolver resolver = getApplicationContext().getContentResolver();
        Handler dispatcher = handler;
        showAttachmentStatus(scope, "正在读取附件…");
        state.attachmentReader.execute(() -> {
            PromptAttachment.Encoded upload = null;
            String problem = "";
            try {
                upload = file.read(resolver);
            } catch (PromptAttachment.TooLarge error) {
                problem = PromptAttachment.TOO_LARGE;
            } catch (IOException | RuntimeException error) {
                problem = PromptAttachment.READ_FAILED;
            }
            PromptAttachment.Encoded result = upload;
            String status = problem;
            dispatcher.post(() -> {
                MainActivity activity = state.finishAttachmentRead(work);
                if (activity == null) return;
                if (result == null) activity.showAttachmentStatus(scope, status);
                else {
                    state.attachmentNotice = "";
                    activity.command("submit_prompt", scope.key, scope.epoch, "", null, text, file, result, steer);
                }
            });
        });
    }

    private void updateModelSettings(JSONObject session) {
        HostState host = model.host();
        boolean hasModel = session != null && SessionSettings.supports(session, "model");
        boolean supported = session != null && !presenceOnly(session) && (hasModel || SessionSettings.supports(session, "access"));
        modelSettings.setVisibility(hasModel ? View.VISIBLE : View.GONE);
        boolean ready = supported && canControl(session);
        long revision = SessionSettings.revision(session);
        SettingsLookup lookup = host.settingsLookup;
        if (lookup != null && !lookup.matches(displayedKey, epoch(), displayedGeneration, revision)) lookup = null;
        if (settingsPicker != null && (!ready || pickerLookup != lookup
                || settingsPicker.allowEffort != SessionSettings.supports(session, "effort"))) dismissSettings();
        if (ready && revision > 0 && lookup == null) lookup = loadSettings(host, revision);

        modelSettingsBar.setVisibility(supported ? View.VISIBLE : View.GONE);
        if (!supported) return;
        boolean applying = pending(displayedKey, "configure_session", "");
        String label = "选择模型";
        String description = SessionSettings.supports(session, "effort") ? "选择模型与推理强度" : "选择模型";
        SessionSettings settings = lookup == null ? null : lookup.settings;
        boolean showAccess = settings != null && !settings.access.isEmpty() && SessionSettings.supports(session, "access");
        accessSettings.setVisibility(showAccess ? View.VISIBLE : View.GONE);
        if (showAccess) {
            setText(accessSettings, settings.accessLabel());
            accessSettings.setContentDescription("访问权限：" + settings.accessLabel());
            accessSettings.setTextColor("full".equals(settings.access) ? ui.warning : ui.secondary);
            ui.enable(accessSettings, ready && !applying && settings.accessKnown() && SessionSettings.accessEnabled(session));
        }
        boolean modelKnown = settings != null && settings.available && !settings.currentModel.isEmpty();
        if (modelKnown) {
            label = settings.currentModel;
            for (SessionSettings.Model choice : settings.models) {
                if (choice.id.equals(settings.currentModel)) {
                    label = choice.name;
                    break;
                }
            }
        } else if (applying) label = "发送中…";
        else if (ready && revision <= 0) label = "等待模型…";
        else if (lookup != null) {
            if (lookup.loading) label = "读取中…";
            else if (settings == null) label = "重试读取";
            else if (!settings.available) label = "模型不可用";
        }
        setText(modelSettings, label);
        String announcement = modelKnown ? "当前模型 " + label + "，" + description : label;
        if (applying && modelKnown) announcement += "，正在发送设置";
        if (!TextUtils.equals(announcement, modelSettings.getContentDescription())) {
            modelSettings.setContentDescription(announcement);
        }
        ui.enable(modelSettings, ready && lookup != null && !lookup.loading && !applying);
    }

    private SettingsLookup loadSettings(HostState host, long revision) {
        SettingsLookup lookup = new SettingsLookup(displayedKey, epoch(), displayedGeneration, revision);
        host.settingsLookup = lookup;
        State state = model;
        state.client.loadSessionSettings(host.id, lookup.generation, lookup.key, lookup.epoch, revision, settings -> {
            if (state.host() != host || host.settingsLookup != lookup || state.view.generation != lookup.generation
                    || !lookup.epoch.equals(string(state.snapshot(), "epoch"))
                    || SessionSettings.revision(findSession(state.snapshot(), lookup.key)) != lookup.revision) return;
            lookup.loading = false;
            lookup.settings = settings;
            state.repaint();
        });
        return lookup;
    }

    private void openModelSettings() {
        JSONObject session = findSession(model.snapshot(), displayedKey);
        SettingsLookup lookup = model.host().settingsLookup;
        if (settingsPicker != null || !settingsCurrent(lookup, session) || !SessionSettings.supports(session, "model")) return;
        if (lookup.settings == null) {
            loadSettings(model.host(), lookup.revision);
            render();
            return;
        }
        settingsPicker = ModelPicker.show(modelSettings, ui, lookup.settings, SessionSettings.supports(session, "effort"),
                (modelId, effort) -> sendSettings(lookup, modelId, effort, null), closed -> {
                    if (settingsPicker == closed) {
                        settingsPicker = null;
                        pickerLookup = null;
                    }
                });
        if (settingsPicker != null) pickerLookup = lookup;
    }

    private boolean settingsCurrent(SettingsLookup lookup, JSONObject session) {
        return lookup != null && model.host().settingsLookup == lookup && !lookup.loading
                && displayedHost.equals(model.hostId()) && canControl(session)
                && lookup.matches(displayedKey, epoch(), displayedGeneration, SessionSettings.revision(session))
                && !pending(displayedKey, "configure_session", "");
    }

    private void openAccessSettings() {
        SettingsLookup lookup = model.host().settingsLookup;
        JSONObject session = findSession(model.snapshot(), displayedKey);
        if (!settingsCurrent(lookup, session) || !SessionSettings.accessEnabled(session)
                || lookup.settings == null || !lookup.settings.accessKnown()) return;
        boolean claude = "claude".equals(string(session, "agent_id"));
        String[] modes = claude ? new String[]{"default", "full"} : new String[]{"read-only", "workspace", "full"};
        String[] labels = claude ? new String[]{"默认审批", "完全访问 · 免审批"}
                : new String[]{"只读 · 按需审批", "工作区写入 · 按需审批", "完全访问 · 免审批"};
        dialog().setTitle("访问权限 · 当前" + lookup.settings.accessLabel()).setItems(labels, (picker, which) -> {
            String access = modes[which];
            if (access.equals(lookup.settings.access)) return;
            if (!"full".equals(access)) {
                sendSettings(lookup, null, null, access);
                return;
            }
            dialog().setTitle("为当前会话开启完全访问？")
                    .setMessage("从下一轮起，" + (claude ? "Claude" : "Codex") + " 可免审批执行命令、联网并修改工作目录外的文件。")
                    .setNegativeButton("取消", null)
                    .setPositiveButton("确认完全访问", (confirmation, button) -> sendSettings(lookup, null, null, access))
                    .show();
        }).show();
    }

    private void sendSettings(SettingsLookup lookup, String modelId, String effort, String access) {
        JSONObject session = findSession(model.snapshot(), displayedKey);
        if (!settingsCurrent(lookup, session)) return;
        if (access != null && !SessionSettings.accessEnabled(session)) return;
        String commandId = UUID.randomUUID().toString();
        JSONObject body = put(new JSONObject(), "kind", "configure_session");
        for (String field : new String[]{"agent_id", "session_id", "project_id"}) {
            put(body, field, string(session, field));
        }
        put(body, "command_id", commandId);
        if (access != null) {
            put(body, "access", access);
        } else {
            put(body, "model", modelId == null ? JSONObject.NULL : modelId);
            if (SessionSettings.supports(session, "effort")) {
                put(body, "effort", effort == null || effort.isEmpty() ? JSONObject.NULL : effort);
            }
        }
        model.host().pending.put(commandId, new Pending(lookup.key, "configure_session", "", "",
                lookup.epoch, lookup.generation, null));
        model.client.sendSettings(body, displayedHost, lookup.generation, lookup.revision);
        render();
    }

    private void dismissSettings() {
        ModelPicker previous = settingsPicker;
        settingsPicker = null;
        pickerLookup = null;
        if (previous != null) previous.dismiss();
    }

    private void updateComposer(JSONObject session) {
        boolean ready = canControl(session);
        boolean running = available(session, "interrupt");
        AttachmentScope scope = currentAttachmentScope();
        AttachmentWork picker = model.attachmentPicker;
        AttachmentWork reading = model.attachmentRead;
        if (picker != null && !matchesAttachmentScope(picker.scope)) picker.invalid = true;
        if (reading != null && (!matchesAttachmentScope(reading.scope)
                || reading.sendGeneration >= 0 && (!ready || reading.sendGeneration != displayedGeneration))) {
            reading.invalid = true;
            if (reading.scope.equals(model.attachmentNoticeScope)) model.attachmentNotice = "";
        }
        boolean sending = pending(displayedKey, "submit_prompt", "");
        boolean selecting = reading != null && !reading.invalid && scope.equals(reading.scope);
        PromptAttachment file = model.attachments.get(scope);
        attach.setContentDescription(supportsAttachment(session) ? "添加图片或文件" : "附件 · 当前会话未开放上传");
        ui.enable(attach, ready && reading == null && picker == null && !sending);
        attachmentRow.setVisibility(file == null ? View.GONE : View.VISIBLE);
        setText(attachmentName, file == null ? "" : file.name);
        ui.enable(removeAttachment, !selecting && !sending);
        String status = scope.equals(model.attachmentNoticeScope) ? model.attachmentNotice : "";
        if (sending && file != null) status = "正在发送附件…";
        setText(attachmentStatus, status);
        attachmentStatus.setVisibility(status.isEmpty() ? View.GONE : View.VISIBLE);
        boolean submit = ready && !sending && !selecting;
        String text = prompt.getText().toString();
        boolean hasContent = file != null || hasText(text);
        attach.setVisibility(hasContent ? View.GONE : View.VISIBLE);
        send.setVisibility(hasContent ? View.VISIBLE : View.GONE);
        boolean sendable = submit && (file == null || reading == null && supportsAttachment(session))
                && validPrompt(text, file != null);
        ui.enable(send, sendable);
        // While a turn runs, send queues the prompt and send now joins the turn (ADR 0059).
        boolean queues = ready && action(session, "submit_prompt").optBoolean("queues");
        String sendLabel = queues ? "排队发送" : "发送";
        if (!sendLabel.contentEquals(send.getContentDescription())) {
            send.setContentDescription(sendLabel);
            send.setTooltipText(sendLabel);
        }
        String hint = !queues ? "输入指令" : "starting".equals(string(session, "activity"))
                ? "正在启动，消息会先排队" : "正在工作，消息会排队到这一轮结束";
        if (session != null && "disconnected".equals(string(session, "lifecycle")) && !presenceOnly(session)) {
            hint = "正在重连，暂时无法发送";
        }
        if (!hint.contentEquals(prompt.getHint())) prompt.setHint(hint);
        sendNow.setVisibility(hasContent && steerable(session) ? View.VISIBLE : View.GONE);
        ui.enable(sendNow, sendable);
        interrupt.setVisibility(running ? View.VISIBLE : View.GONE);
        ui.enable(interrupt, ready && running && !pending(displayedKey, "interrupt", ""));
    }

    private void command(String kind, String key, String epoch, String approvalId, JSONObject answers, String text) {
        command(kind, key, epoch, approvalId, answers, text, null, null, false);
    }

    private void command(String kind, String key, String epoch, String approvalId, JSONObject answers, String text,
                         PromptAttachment file, PromptAttachment.Encoded attachment, boolean steer) {
        JSONObject session = findSession(model.snapshot(), key);
        boolean dismiss = "dismiss_input".equals(kind);
        if (!displayedHost.equals(model.hostId()) || !epoch.equals(epoch()) || session == null
                || pending(key, kind, approvalId)) return;
        if (dismiss) {
            if ((!model.drawerOpen && !key.equals(displayedKey)) || !canDismiss(session, liveTicket(session, approvalId))) return;
        } else if (!key.equals(displayedKey) || !canControl(session)) return;
        boolean submit = "submit_prompt".equals(kind);
        if (submit && !validPrompt(text, file != null)) return;
        if (file != null && (!supportsAttachment(session) || model.attachments.get(currentAttachmentScope()) != file)) return;
        if ("interrupt".equals(kind) && !available(session, "interrupt")) return;
        if (!dismiss && !approvalId.isEmpty() && !canRespond(key, epoch, approvalId, "answer".equals(kind))) return;

        String commandId = UUID.randomUUID().toString();
        JSONObject body = put(new JSONObject(), "kind", kind);
        for (String field : new String[]{"agent_id", "session_id", "project_id"}) {
            put(body, field, string(session, field));
        }
        put(body, "command_id", commandId);
        if (!approvalId.isEmpty()) put(body, "approval_id", approvalId);
        if (answers != null) put(body, "answers", answers);
        if (submit) {
            put(body, "text", text);
            if (steer) put(body, "steer", true);
            if (file == null) {
                model.host().saveDraft(key, "");
                syncPrompt(key);
            }
        }
        model.host().pending.put(commandId, new Pending(key, kind, approvalId, text, epoch, displayedGeneration, file));
        if (attachment == null) model.client.send(body, displayedHost, displayedGeneration);
        else model.client.sendPromptWithAttachment(body, displayedHost, displayedGeneration, attachment);
        render();
    }

    private boolean pending(String key, String kind, String approvalId) {
        for (Pending entry : model.host().pending.values()) {
            if (!key.equals(entry.key)) continue;
            if (!approvalId.isEmpty() ? approvalId.equals(entry.approvalId) : kind.equals(entry.kind)) return true;
        }
        return false;
    }

    private boolean canChangeQueued(String key, String epoch, String promptId) {
        if (!displayedHost.equals(model.hostId()) || !key.equals(displayedKey) || !epoch.equals(epoch())
                || promptId.isEmpty() || !canControl(findSession(model.snapshot(), key))) return false;
        for (Pending entry : model.host().pending.values()) {
            if (key.equals(entry.key) && promptId.equals(entry.promptId)) return false;
        }
        return true;
    }

    // Withdraw a queued prompt, or send it into the running turn (ADR 0059).
    private void changeQueued(String kind, String key, String epoch, String promptId, String text) {
        JSONObject session = findSession(model.snapshot(), key);
        if (!canChangeQueued(key, epoch, promptId)
                || "steer_prompt".equals(kind) && !available(session, "steer_prompt")) return;
        String commandId = UUID.randomUUID().toString();
        JSONObject body = put(new JSONObject(), "kind", kind);
        for (String field : new String[]{"agent_id", "session_id", "project_id"}) {
            put(body, field, string(session, field));
        }
        put(body, "command_id", commandId);
        put(body, "prompt_id", promptId);
        Pending entry = new Pending(key, kind, "", text, epoch, displayedGeneration, null);
        entry.promptId = promptId;
        model.host().pending.put(commandId, entry);
        model.client.send(body, displayedHost, displayedGeneration);
        render();
    }

    private boolean canRespond(String key, String epoch, String approvalId, boolean question) {
        JSONObject session = findSession(model.snapshot(), key);
        if (!displayedHost.equals(model.hostId()) || !key.equals(displayedKey) || !epoch.equals(epoch()) || !canControl(session)
                || pending(key, "", approvalId) || model.host().delivered.containsKey(approvalId)) return false;
        JSONObject ticket = liveTicket(session, approvalId);
        return ticket != null && ticket.optBoolean("answerable")
                && (question ? "input" : "approval").equals(string(ticket, "kind"))
                && "answerable".equals(capability(session, question ? "user_input" : "approvals"));
    }

    private void respond(String kind, String key, String epoch, String approvalId, JSONObject answers) {
        command(kind, key, epoch, approvalId, answers, "");
    }

    private String status() {
        return model.view == null ? "signed_out" : model.view.status;
    }

    private String epoch() {
        return string(model.snapshot(), "epoch");
    }

    static boolean dismissible(JSONObject ticket) {
        return "input".equals(string(ticket, "kind")) && ticket.optBoolean("dismissible");
    }

    private boolean canDismiss(JSONObject session, JSONObject ticket) {
        String id = string(ticket, "approval_id");
        return dismissible(ticket) && activeSession(session) && !pending(string(session, "key"), "", id)
                && !model.host().delivered.containsKey(id);
    }

    private boolean canControl(JSONObject session) {
        return !model.drawerOpen && activeSession(session);
    }

    private boolean activeSession(JSONObject session) {
        if (!started || model.view == null || !model.view.ready || session == null
                || displayedGeneration != model.view.generation
                || model.screen != Screen.CONVERSATION
                || !"active".equals(string(session, "lifecycle")) || presenceOnly(session)) return false;
        String agent = string(session, "agent_id");
        String id = string(session, "session_id");
        String project = string(session, "project_id");
        return !agent.isEmpty() && !id.isEmpty() && !project.isEmpty()
                && (agent + ID_SEPARATOR + id + ID_SEPARATOR + project).equals(string(session, "key"));
    }

    /** What the workstation says the session can take now (ADR 0055). */
    static JSONObject action(JSONObject session, String name) {
        JSONObject actions = session == null ? null : session.optJSONObject("actions");
        JSONObject action = actions == null ? null : actions.optJSONObject(name);
        return action == null ? new JSONObject() : action;
    }

    static boolean available(JSONObject session, String name) {
        return "available".equals(string(action(session, name), "state"));
    }

    // Only a running turn can take a prompt now; any other prompt waits for it.
    private boolean steerable(JSONObject session) {
        return canControl(session) && action(session, "submit_prompt").optBoolean("steer");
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

    static boolean presenceOnly(JSONObject session) {
        return "observed".equals(string(session, "activity")) || "true".equals(capability(session, "presence_only"));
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

    private void scheduleExpiry(JSONArray sessions) {
        handler.removeCallbacks(expire);
        if (!started) return;
        long now = System.currentTimeMillis();
        long at = Long.MAX_VALUE;
        for (int i = 0; i < sessions.length(); i++) {
            for (JSONObject ticket : liveTickets(sessions.optJSONObject(i))) {
                long time = ticket.optLong("expires_at");
                if (time > now) at = Math.min(at, time);
            }
        }
        long delay = at == Long.MAX_VALUE ? Long.MAX_VALUE : at - now + 1;
        HostState host = model.host();
        if (!host.expectedSession.isEmpty()) {
            delay = Math.min(delay, Math.max(0, host.expectedSessionDeadline - SystemClock.elapsedRealtime()));
        }
        if (delay != Long.MAX_VALUE) handler.postDelayed(expire, delay);
    }

    private String sessionActivity(JSONObject session) {
        if (presenceOnly(session)) return DISCOVERED_LABEL;
        if ("disconnected".equals(string(session, "lifecycle"))) return "正在重连";
        String activity = string(session, "activity");
        return word(model.snapshot(), "activity", activity, activity);
    }

    private void updateActivityStatus(JSONObject session) {
        activityStatus.setVisibility(session == null ? View.GONE : View.VISIBLE);
        if (session == null) {
            activityIndicator.show(ui.secondary, false);
            return;
        }
        if (!model.view.ready || !"active".equals(string(session, "lifecycle"))) {
            activityIndicator.show(ui.secondary, false);
            setText(activityStatus, presenceOnly(session) ? DISCOVERED_LABEL : "正在重连");
            activityStatus.setTextColor(ui.secondary);
            return;
        }
        String activity = string(session, "activity");
        String detail = sessionActivity(session);
        JSONObject outcome = session.optJSONObject("outcome");
        String outcomeStatus = "idle".equals(activity) ? string(outcome, "status") : "";
        String ended;
        switch (outcomeStatus) {
            case "completed": ended = "已完成"; break;
            case "interrupted": ended = "已中断"; break;
            case "failed":
                String failure = word(model.snapshot(), "failure", string(outcome, "failure"), "");
                ended = failure.isEmpty() ? "失败" : "失败：" + failure;
                break;
            default: ended = "";
        }
        if (!ended.isEmpty()) detail = ended;
        boolean waitingApproval = "waiting_approval".equals(activity);
        boolean waitingInput = "waiting_input".equals(activity);
        for (JSONObject ticket : liveTickets(session)) {
            String kind = string(ticket, "kind");
            if (!waitingApproval && "approval".equals(kind)) {
                detail += " · " + word(model.snapshot(), "activity", "waiting_approval", "等待批准");
                waitingApproval = true;
            }
            if (!waitingInput && "input".equals(kind)) {
                detail += " · " + word(model.snapshot(), "activity", "waiting_input", "等待输入");
                waitingInput = true;
            }
        }
        int color = ui.secondary;
        if (waitingApproval || waitingInput) color = ui.warning;
        else if (busy(session)) color = ui.accent;
        else if ("failed".equals(outcomeStatus)) color = ui.error;
        else if ("completed".equals(outcomeStatus)) color = ui.success;
        setText(activityStatus, detail);
        activityStatus.setTextColor(color);
        activityIndicator.show(color, "working".equals(activity) && !waitingApproval && !waitingInput
                && model.screen == Screen.CONVERSATION && !model.drawerOpen);
    }

    private int activityColor(JSONObject session) {
        if (session == null || presenceOnly(session)) return ui.secondary;
        if ("disconnected".equals(string(session, "lifecycle"))) return ui.secondary;
        if (array(session, "approvals").length() > 0) return ui.warning;
        return busy(session) ? ui.accent : ui.success;
    }

    static String sessionProject(JSONObject session) {
        return first(string(session, "project_id"), first(string(session, "label"), "会话"));
    }

    static String sessionAgent(JSONObject session) {
        return first(string(session, "label"), string(session, "agent_id"));
    }

    private static String connectionText(String status, boolean paired) {
        switch (status) {
            case "invalid_link": return "连接链接无效，请粘贴主机打印的完整链接。";
            case "invalid_pairing": return "配对码无效，请扫描主机显示的二维码。";
            case "restoring": return "正在读取已保存的主机…";
            case "pairing": return "正在与主机配对…";
            case "pairing_rejected": return "配对码已失效或已使用，请在主机上生成新的二维码。";
            case "pairing_error": return "配对失败，请检查网络和主机连接后重试。";
            case "pairing_storage_error": return "无法保存配对更改，请重试。";
            case "pairing_limit": return "已达到配对数量上限。请先忘记一台不用的电脑。";
            case "pairing_untrusted": return "无法与主机建立安全连接，请核对主机上当前显示的二维码。";
            case "connection_untrusted": return "无法与主机建立安全连接，请核对主机证书后重新配对。";
            case "tls_unavailable": return "此设备不支持远程配对所需的 TLS 1.3。";
            case "forgetting": return "正在移除已保存的主机…";
            case "switching": return "正在切换主机…";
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
            case "dismissed": return "已手动处理，未发送回答";
            case "command_not_sent": return "连接不可用，操作未发送";
            case "catalog_changed": return "模型列表已更新，请重新选择";
            case "unauthorized": return "连接已失效，操作未发送";
            case "invalid_attachment": return "附件无效。请重新选择文件。";
            case "attachment_too_large": return PromptAttachment.TOO_LARGE;
            case "attachment_storage_full": return "电脑的附件暂存空间已满。请稍后再试。";
            case "attachment_unavailable": return "电脑暂时无法保存附件。请稍后再试。";
            case "upload_busy": return "电脑正在处理其他附件。请稍后再试。";
            case "upload_timeout": return "附件上传超时。请确认网络连接后重试。";
            default: return "操作没有完成";
        }
    }

    static String word(JSONObject snapshot, String group, String code, String fallback) {
        JSONObject words = snapshot == null ? null : snapshot.optJSONObject("words");
        return first(string(words == null ? null : words.optJSONObject(group), code), fallback);
    }

    private static boolean validPrompt(String text, boolean hasAttachment) {
        return text.codePointCount(0, text.length()) <= MAX_PROMPT_CHARS && (hasAttachment || hasText(text));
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
