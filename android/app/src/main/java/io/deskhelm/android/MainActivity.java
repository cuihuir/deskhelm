package io.deskhelm.android;

import static io.deskhelm.android.Language.count;
import static io.deskhelm.android.Language.text;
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

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable expire = this::render;
    private State model;
    private OperatorUi ui;
    private boolean signIn;
    private boolean started;
    private boolean updatingPrompt;
    private boolean enterPairCode;
    private int scanNotice;
    private LinearLayout root;
    private TextView connection;
    private TextView pairConnection;
    private AppUpdates updates;
    private TextView updateStatus;
    private Switch notifySwitch;
    private TextView notifyHint;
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
    private boolean agentRetrying;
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
        static final Notice UNKNOWN = new Notice("", true);
        final String code;
        final boolean unknown;

        Notice(String code, boolean unknown) {
            this.code = code;
            this.unknown = unknown;
        }

        String describe(JSONObject snapshot) {
            return unknown ? text(R.string.result_unknown) : word(snapshot, "result", code, resultFallback(code));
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
        int launchNotice;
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
                notices.put(command.key, unknown ? Notice.UNKNOWN : new Notice(code, false));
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
        int attachmentNotice;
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
            if (view == null) return text(R.string.connecting);
            String name = "";
            for (OperatorClient.Host host : view.hosts) if (host.id.equals(view.hostId)) name = host.label;
            if (view.ready) return name.isEmpty() ? text(R.string.connected) : text(R.string.connected_to, name);
            if (view.hostId.isEmpty() && view.hosts.isEmpty() && !"restoring".equals(view.status)) return text(R.string.watch_no_computer);
            switch (view.status) {
                case "unauthorized":
                case "connection_untrusted": return text(R.string.watch_expired);
                case "bridge_unavailable": return text(R.string.watch_bridge_down);
                default: return text(R.string.reconnecting);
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
            if (context.getSystemService(android.app.KeyguardManager.class).isDeviceLocked()) refused = text(R.string.unlock_first);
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
            state.alerts.outcome(host, state.snapshot(), key, approval, text(R.string.request_submitting), false);
            state.client.send(body, host, state.view.generation);
            state.repaint();
        }

        /** The computer words the snapshot, so a new language reads it again. */
        static void languageChanged() {
            if (current != null) current.client.refreshWords();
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
                        result == null ? text(R.string.result_dispatched) : result.describe(snapshot()), unsent);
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
            if (work.scope.equals(attachmentNoticeScope)) attachmentNotice = 0;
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
        ui.add(form, ui.label(text(R.string.connect_computer), 20, ui.text), 16);
        buildPairingForm(form, true);
    }

    private void buildPairingForm(LinearLayout form, boolean firstPairing) {
        ui.add(form, ui.label(text(R.string.pair_run_command), 16, ui.secondary), 16);
        TextView terminal = ui.label("deskhelm", 16, ui.text);
        terminal.setTypeface(android.graphics.Typeface.MONOSPACE);
        terminal.setBackground(ui.shape(ui.code, ui.outline, 12));
        terminal.setTextIsSelectable(true);
        ui.pad(terminal, 16, 12, 16, 12);
        ui.add(form, terminal, 8);
        ui.add(form, ui.label(text(R.string.pair_menu_hint), 14, ui.secondary), 8);

        scan = ui.button(text(R.string.scan_pairing_code), true);
        scan.setOnClickListener(view -> startScan());
        ui.add(form, scan, 20);

        pairConnection = ui.label("", 14, ui.secondary);
        pairConnection.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(form, pairConnection, 10);

        pastePairCode = ui.button(text(R.string.paste_pairing_code), false);
        pastePairCode.setOnClickListener(view -> openManualEntry(true));
        ui.add(form, pastePairCode, 8);
        openLink = ui.button(text(R.string.use_link), false);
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
        connect = ui.button(text(R.string.connect), false);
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
        String message = scanNotice == 0 ? "" : text(scanNotice);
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
        scanNotice = 0;
        manualEntry.setVisibility(close ? View.GONE : View.VISIBLE);
        if (close) {
            hideKeyboard();
        } else {
            String label = text(pairing ? R.string.pairing_code : R.string.connection_link);
            link.setHint(text(pairing ? R.string.pairing_code_hint : R.string.connection_link_hint));
            link.setContentDescription(label);
            connect.setText(text(pairing ? R.string.pair_action : R.string.connect));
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
        scanNotice = 0;
        if (enterPairCode) {
            model.client.pair(entry);
        } else {
            model.client.connect(entry);
        }
    }

    private void startScan() {
        scanNotice = 0;
        if (link != null) link.getText().clear();
        hideKeyboard();
        if (!getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
            scanNotice = R.string.camera_missing;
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
                notifyHint.setText(text(granted ? R.string.notify_on_hint : R.string.notify_denied));
                notifySettings.setVisibility(granted ? View.GONE : View.VISIBLE);
                notifyGuide.setVisibility(granted ? View.VISIBLE : View.GONE);
            }
            return;
        }
        if (request != CAMERA_PERMISSION) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            launchScanner();
        } else {
            scanNotice = R.string.camera_denied;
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
                scanNotice = 0;
                model.client.pair(code);
            }
        } else if (result == PairingScannerActivity.CAMERA_UNAVAILABLE) {
            scanNotice = R.string.camera_failed;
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
        menu = ui.iconButton(OperatorUi.Icon.MENU, text(R.string.menu_open), 0, ui.text);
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
        modelSettings = ui.button(text(R.string.model), false);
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
        accessSettings = ui.button(text(R.string.access), false);
        accessSettings.setSingleLine();
        accessSettings.setTextSize(13);
        accessSettings.setBackground(ui.touch(0, 0, 8));
        ui.pad(accessSettings, 6, 0, 6, 0);
        accessSettings.setOnClickListener(view -> openAccessSettings());
        modelSettingsBar = ui.row();
        modelSettingsBar.addView(modelSettings, new LinearLayout.LayoutParams(WRAP, WRAP, 1));
        modelSettingsBar.addView(accessSettings, new LinearLayout.LayoutParams(WRAP, WRAP));
        ImageButton newSession = ui.iconButton(OperatorUi.Icon.COMPOSE, text(R.string.new_session), 0, ui.text);
        newSession.setTooltipText(text(R.string.new_session));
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
        View dismissNotice = ui.iconButton(OperatorUi.Icon.CLOSE, text(R.string.notice_dismiss), 0, ui.text);
        dismissNotice.setContentDescription(text(R.string.notice_dismiss));
        dismissNotice.setOnClickListener(view -> {
            HostState host = model.host();
            if (host.notice(displayedKey) != null) host.dismissNotice(displayedKey);
            else host.launchNotice = 0;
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
        removeAttachment = ui.iconButton(OperatorUi.Icon.CLOSE, text(R.string.attachment_remove), 0, ui.secondary);
        removeAttachment.setTooltipText(text(R.string.attachment_remove));
        removeAttachment.setOnClickListener(view -> {
            AttachmentScope scope = currentAttachmentScope();
            model.attachments.remove(scope);
            showAttachmentStatus(scope, 0);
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
        prompt = ui.editor(text(R.string.prompt_hint), 2 * MAX_PROMPT_CHARS);
        prompt.setContentDescription(text(R.string.prompt));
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
        sendNow = ui.button(text(R.string.send_now), false);
        sendNow.setTextSize(13);
        sendNow.setBackground(new InsetDrawable(ui.touch(ui.raised, 0, 18), 0, ui.dp(6), 0, ui.dp(6)));
        ui.pad(sendNow, 12, 0, 12, 0);
        sendNow.setContentDescription(text(R.string.send_now_description));
        sendNow.setOnClickListener(view -> sendPrompt(true));
        controls.addView(sendNow, new LinearLayout.LayoutParams(WRAP, ui.dp(48)));
        interrupt = ui.composerAction(OperatorUi.Icon.STOP, text(R.string.interrupt), 0, ui.secondary);
        interrupt.setOnClickListener(view -> command("interrupt", displayedKey, epoch(), "", null, ""));
        controls.addView(interrupt, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        send = ui.composerAction(OperatorUi.Icon.SEND, text(R.string.send), ui.accent, ui.onAccent);
        send.setOnClickListener(view -> sendPrompt(false));
        controls.addView(send, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        attach = ui.composerAction(OperatorUi.Icon.ADD, text(R.string.attach), ui.raised, ui.text);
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
        if (android.os.Build.VERSION.SDK_INT >= 28) sessionsPane.setAccessibilityPaneTitle(text(R.string.menu_title));
        workspace.addView(sessionsPane, new FrameLayout.LayoutParams(
                ui.dp(contentWidth(352, 40)), MATCH, Gravity.LEFT));
        LinearLayout drawerHeader = ui.column();
        ui.pad(drawerHeader, 16, 4, 12, 6);
        LinearLayout drawerTitle = ui.row();
        drawerTitle.addView(ui.heading(text(R.string.menu_title), 22), new LinearLayout.LayoutParams(0, WRAP, 1));
        closeDrawer = ui.iconButton(OperatorUi.Icon.CLOSE, text(R.string.menu_close));
        closeDrawer.setOnClickListener(view -> setDrawer(false));
        drawerTitle.addView(closeDrawer, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        ui.add(drawerHeader, drawerTitle, 0);
        drawerNew = ui.button(text(R.string.new_session), false);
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
        copyDrawerCommand = ui.button(text(R.string.copy_command), false);
        copyDrawerCommand.setOnClickListener(view -> {
            ClipboardManager clipboard = getSystemService(ClipboardManager.class);
            if (clipboard != null && drawerCommand.length() > 0) {
                clipboard.setPrimaryClip(ClipData.newPlainText("DeskHelm", drawerCommand.getText()));
                copyDrawerCommand.announceForAccessibility(text(R.string.command_copied));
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
        View settings = ui.iconButton(OperatorUi.Icon.SETTINGS, text(R.string.settings), 0, ui.text);
        settings.setTooltipText(text(R.string.settings));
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
            public int responseState(String key, String epoch, String approvalId) {
                if (!current() || !epoch.equals(epoch())) return 0;
                if (pending(key, "", approvalId)) return R.string.request_submitting;
                if (key.equals(host.delivered.get(approvalId))) return R.string.request_delivered;
                return 0;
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
        setText(title, session == null ? text(R.string.session) : sessionProject(session));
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
            message = text(R.string.bridge_restarted);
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
        if (result != null) {
            renderNotice(result.describe(snapshot), result.unknown, !showDrawer && !showSecondary);
        } else {
            boolean launch = host.launchNotice != 0 && model.screen != Screen.NEW_SESSION;
            renderNotice(launch ? text(host.launchNotice) : "", host.launchUnknown, !showDrawer && !showSecondary);
        }

        emptyArea.setVisibility(session == null ? View.VISIBLE : View.GONE);
        transcript.setVisibility(session == null ? View.GONE : View.VISIBLE);
        String emptyMessage = text(R.string.empty_after_sync);
        if (model.view.ready) {
            emptyMessage = sessions.length() == 0
                    ? text(R.string.empty_no_sessions)
                    : text(R.string.empty_none_interactive);
        }
        setText(emptyConversation, emptyMessage);
        JSONArray items = array(snapshot == null ? null : snapshot.optJSONObject("transcripts"), key);
        transcript.render(key, epoch(), session, items, snapshot, host.positions.get(key), session != null,
                !showDrawer && !showSecondary);
        if (animateSession) ui.enter(conversationBody, 0, 8, 0.65f, 200);
        scheduleExpiry(sessions);
    }

    private void renderNotice(String message, boolean unknown, boolean foreground) {
        String identity = message.isEmpty() ? "" : displayedHost + '\n' + displayedKey + '\n'
                + unknown + '\n' + message;
        if (identity.equals(noticeIdentity)) return;
        noticeIdentity = identity;
        noticeRow.animate().cancel();
        noticeRow.setTranslationY(0);
        noticeRow.setAlpha(1);
        noticeRow.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
        if (message.isEmpty()) return;
        noticeRow.setBackground(ui.shape(unknown ? ui.warningSurface : ui.tinted, 0, 14));
        notice.setTextColor(unknown ? ui.warning : ui.text);
        setText(notice, message);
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
        drawerHost.setContentDescription(text(R.string.switch_computer_description, name, state));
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
            String message = !model.view.ready ? text(R.string.list_after_sync)
                    : text(observed.isEmpty() ? R.string.list_empty : R.string.list_none_interactive);
            TextView empty = ui.label(message, 15, ui.secondary);
            ui.pad(empty, 6, 12, 6, 0);
            ui.add(sessionRows, empty, 0);
        }
        addSessionGroup(text(R.string.needs_you), attention, sessions, true);
        addSessionGroup(text(R.string.sessions), other, sessions, false);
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
        String label = text(R.string.discovered_count, observed.size());
        String state = text(expanded ? R.string.state_expanded : R.string.state_collapsed);
        setText(observedToggle, label);
        if (Build.VERSION.SDK_INT >= 30) observedToggle.setStateDescription(state);
        else observedToggle.setContentDescription(text(R.string.pair, label, state));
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
            return text(R.string.discovered_background);
        return switch (string(session, "agent_id")) {
            case "codex" -> text(R.string.discovered_codex);
            case "claude" -> text(R.string.discovered_claude);
            case "grok" -> text(R.string.discovered_grok);
            default -> text(R.string.discovered_other);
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
        setText(drawerHandoffToggle, text(drawerHandoffExpanded ? R.string.handoff_hide : R.string.handoff_show));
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
            row.setContentDescription(text(R.string.pair, project.getText(), byline));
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
                    ImageButton clear = ui.iconButton(OperatorUi.Icon.CLOSE, text(R.string.clear_question), 0, ui.warning);
                    clear.setTooltipText(text(R.string.clear_question_hint));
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
            return text(R.string.ticket_approval,
                    first(string(match, "detail"), first(string(ticket, "summary"), text(R.string.ticket_view_request))));
        }
        JSONArray questions = array(match, "questions");
        if (questions.length() == 0) return text(R.string.ticket_question, first(string(match, "detail"), text(R.string.ticket_view_question)));
        JSONObject question = questions.optJSONObject(0);
        String title = question == null || question.optBoolean("secret") ? text(R.string.ticket_secret)
                : first(string(question, "title"), first(string(question, "header"), text(R.string.ticket_view_question)));
        String action = text(TranscriptView.canAnswer(session, ticket, questions) ? R.string.ticket_answer
                : R.string.ticket_answer_terminal);
        int total = questions.length();
        if (total > 1) action = count(R.plurals.ticket_questions, total, action, total);
        return action + " · " + title;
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
        scanNotice = 0;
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
        secondaryBack = ui.iconButton(OperatorUi.Icon.BACK, text(R.string.back), 0, ui.text);
        secondaryBack.setOnClickListener(view -> onBackPressed());
        header.addView(secondaryBack, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
        String title;
        switch (screen) {
            case HOSTS: title = text(R.string.paired_computers); break;
            case PAIR: title = text(R.string.pair_another); break;
            case SETTINGS: title = text(R.string.settings); break;
            case NEW_SESSION: title = text(R.string.new_session); break;
            case AGENTS: title = text(R.string.subagents); break;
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
        return first(string(agent, "name"), first(string(agent, "role"), text(R.string.subagent)));
    }

    private static String agentState(JSONObject agent) {
        switch (string(agent, "status")) {
            case "running": return text(R.string.agent_running);
            case "failed": return text(R.string.turn_failed);
            case "interrupted": return text(R.string.turn_interrupted);
            default: return text(R.string.turn_completed);
        }
    }

    private static String agentCount(JSONArray agents) {
        int running = 0;
        for (int index = 0; index < agents.length(); index++) {
            if ("running".equals(string(agents.optJSONObject(index), "status"))) running++;
        }
        return running > 0 ? count(R.plurals.agents_running, running, running)
                : agents.length() > 0 ? count(R.plurals.agents_total, agents.length(), agents.length()) : "";
    }

    private void openAgents() {
        if (agents(findSession(model.snapshot(), displayedKey)).length() > 0) openScreen(Screen.AGENTS);
    }

    private void closeAgentFeed() {
        if (agentFeed != null) agentFeed.stop();
        agentFeed = null;
        agentItems = null;
        agentRetrying = false;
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
            setText(agentNotice, text(model.view.ready ? R.string.agents_none : R.string.reconnecting));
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
                about = text(R.string.agent_started_by, agentName(agent)) + (about.isEmpty() ? "" : "\n" + about);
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
                    (feed, items, retrying) -> {
                        if (feed != agentFeed || model.screen != Screen.AGENTS) return;
                        agentItems = items;
                        agentRetrying = retrying;
                        renderAgents();
                    });
        }
        String message = agentFeed == null ? text(R.string.reconnecting) : agentRetrying ? text(R.string.agents_retrying)
                : agentItems == null ? text(R.string.agents_reading) : "";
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
            tab.setContentDescription(text(R.string.pair, agentName(agent), agentState(agent)));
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
        Button add = ui.button(text(R.string.pair_another), true);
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
        String state = current ? text(R.string.current_computer, shortConnection(status())) : text(R.string.not_connected);
        int stateColor = current && model.view.ready ? ui.success : ui.secondary;
        ui.add(identity, ui.label(state, 14, stateColor), 3);
        if (!address.isEmpty() && !address.equals(name)) ui.add(identity, ui.label(address, 13, ui.secondary), 2);
        ui.add(row, top, 0);
        if (current && !"connected".equals(status())) {
            String detail = connectionText(status(), saved);
            if (!shortConnection(status()).equals(detail)) ui.add(row, ui.label(detail, 14, ui.secondary), 4);
        }
        if (!current || model.view.reconnectable && !model.view.ready) {
            Button action = ui.button(text(current ? R.string.reconnect : R.string.switch_here), false);
            action.setBackground(ui.touch(current ? ui.background : ui.tinted, 0, 14));
            action.setContentDescription(text(current ? R.string.reconnect_to : R.string.switch_to, name));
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
        Button remove = ui.button(text(saved ? R.string.forget_computer : R.string.disconnect), false);
        remove.setTextColor(ui.error);
        remove.setBackground(ui.touch(0, 0, 14));
        remove.setContentDescription(text(saved ? R.string.forget_named : R.string.disconnect_named, name));
        ui.enable(remove, !changing);
        remove.setOnClickListener(view -> {
            if (model.screen != Screen.HOSTS) return;
            if (!saved) {
                model.client.disconnect();
                return;
            }
            dialog().setTitle(text(R.string.forget_question))
                    .setMessage(text(R.string.forget_message, name))
                    .setNegativeButton(text(R.string.cancel), null)
                    .setPositiveButton(text(R.string.forget), (dialog, which) -> model.client.forget(id))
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
        return new AlertDialog.Builder(this, ui.dark ? R.style.DeskHelmDialogDark : R.style.DeskHelmDialog);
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
        return text(model.hostId().isEmpty() ? R.string.computer : R.string.connection_link);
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
            case "connected": return text(R.string.connected);
            case "restoring":
            case "connecting": return text(R.string.connecting_short);
            case "reconnecting":
            case "bridge_unavailable": return text(R.string.resyncing);
            case "unauthorized":
            case "connection_untrusted": return text(R.string.pair_again);
            default: return text(R.string.not_connected);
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

    private RadioGroup choices() {
        RadioGroup group = new RadioGroup(this);
        group.setOrientation(LinearLayout.HORIZONTAL);
        // A label that wraps on a narrow phone stays inside its choice.
        group.setBaselineAligned(false);
        group.setBackground(ui.shape(ui.surface, 0, 12));
        ui.pad(group, 3, 3, 3, 3);
        return group;
    }

    private void addChoice(RadioGroup group, String label, boolean selected, Runnable choose) {
        RadioButton option = new RadioButton(this);
        option.setId(View.generateViewId());
        option.setText(label);
        option.setTextSize(14);
        option.setButtonDrawable(null);
        option.setGravity(Gravity.CENTER);
        option.setTextColor(selected ? ui.text : ui.secondary);
        option.setBackground(ui.touch(selected ? ui.background : 0, selected ? ui.outline : 0, 9));
        ui.pad(option, 4, 4, 4, 4);
        option.setMinHeight(ui.dp(48));
        group.addView(option, new RadioGroup.LayoutParams(0, WRAP, 1));
        if (selected) group.check(option.getId());
        option.setOnClickListener(view -> choose.run());
    }

    private void buildSettings() {
        ui.add(secondaryBody, ui.heading(text(R.string.appearance), 16), 18);
        Appearance current = Appearance.read(this);
        RadioGroup themes = choices();
        for (Appearance choice : Appearance.values()) {
            addChoice(themes, text(choice.label), current == choice, () -> {
                if (choice == Appearance.read(this)) return;
                choice.save(this);
                recreate();
            });
        }
        ui.add(secondaryBody, themes, 10);
        ui.add(secondaryBody, ui.heading(text(R.string.language), 16), 20);
        Language language = Language.read(this);
        RadioGroup languages = choices();
        for (Language choice : Language.values()) {
            addChoice(languages, text(choice.label), language == choice, () -> {
                if (choice == Language.read(this)) return;
                choice.save(this);
                recreate();
            });
        }
        ui.add(secondaryBody, languages, 10);
        ui.divider(secondaryBody, 24);
        ui.add(secondaryBody, ui.heading(text(R.string.notifications), 16), 20);
        notifySwitch = new Switch(this);
        notifySwitch.setText(text(R.string.session_notifications));
        notifySwitch.setTextColor(ui.text);
        notifySwitch.setTextSize(16);
        notifySwitch.setMinHeight(ui.dp(48));
        boolean watching = SessionWatch.enabled(this);
        notifySwitch.setChecked(watching);
        ui.add(secondaryBody, notifySwitch, 4);
        boolean denied = !SessionWatch.allowed(this) && (watching || SessionWatch.wanted(this));
        notifyHint = ui.label(text(denied ? R.string.notify_denied : !watching ? R.string.notify_off_hint
                : model.watcher == null ? R.string.notify_blocked : R.string.notify_on_hint), 14, ui.secondary);
        notifyHint.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(secondaryBody, notifyHint, 4);
        notifySettings = ui.button(text(R.string.notify_open_settings), false);
        notifySettings.setVisibility(denied ? View.VISIBLE : View.GONE);
        notifySettings.setOnClickListener(ignored -> startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName())));
        ui.add(secondaryBody, notifySettings, 4);
        notifyGuide = ui.button(text(R.string.notify_open_guide), false);
        notifyGuide.setVisibility(watching && !denied ? View.VISIBLE : View.GONE);
        notifyGuide.setOnClickListener(ignored -> showBackgroundGuide());
        ui.add(secondaryBody, notifyGuide, 8);
        notifySwitch.setOnCheckedChangeListener((button, on) -> {
            if (on == SessionWatch.enabled(this)) return;
            if (!on || SessionWatch.allowed(this)) {
                SessionWatch.setEnabled(this, on);
                notifyHint.setText(text(on ? R.string.notify_on_hint : R.string.notify_off_hint));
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
                notifyHint.setText(text(R.string.notify_denied));
                notifySettings.setVisibility(View.VISIBLE);
            }
        });
        ui.divider(secondaryBody, 24);
        String name = text(R.string.app_name);
        LinearLayout about = ui.row();
        about.addView(ui.heading(text(R.string.about_app, name), 16),
                new LinearLayout.LayoutParams(0, WRAP, 1));
        if (!updates.installedVersion().isEmpty()) {
            ui.action(about, ui.label(text(R.string.app_version, updates.installedVersion()), 14, ui.secondary), 8);
        }
        ui.add(secondaryBody, about, 20);
        if (!updates.installedNotes().isEmpty()) {
            LinearLayout changes = ui.column();
            changes.setBackground(ui.shape(ui.surface, 0, 12));
            ui.pad(changes, 14, 12, 14, 14);
            ui.add(changes, ui.heading(text(R.string.updates_changes), 15), 0);
            addUpdateNotes(changes, updates.installedNotes());
            ui.add(secondaryBody, changes, 12);
        }
        Switch automatic = new Switch(this);
        automatic.setText(text(R.string.updates_auto));
        automatic.setTextColor(ui.text);
        automatic.setTextSize(16);
        automatic.setMinHeight(ui.dp(48));
        automatic.setChecked(updates.enabled());
        automatic.setOnCheckedChangeListener((button, enabled) -> updates.setEnabled(enabled));
        ui.add(secondaryBody, automatic, 12);
        updateStatus = ui.label("", 14, ui.secondary);
        updateStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ui.add(secondaryBody, updateStatus, 4);
        checkUpdates = ui.button(text(R.string.updates_check), false);
        checkUpdates.setOnClickListener(view -> updates.checkNow());
        ui.add(secondaryBody, checkUpdates, 12);
        refreshUpdates();
    }

    void refreshUpdates() {
        if (updateStatus != null) {
            setText(updateStatus, updates.status());
            setText(checkUpdates, text(updates.fetching() ? R.string.updates_progress
                    : updates.canInstall() ? R.string.updates_install
                    : updates.canReview() ? R.string.updates_view : R.string.updates_check));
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
            progressDialog = dialog().setTitle(text(R.string.updates_title)).setView(ui.scroll(body))
                    .setNegativeButton(text(R.string.updates_hide), (dialog, which) -> updates.hideProgress())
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
            setText(downloadSize, text(updates.fetching() ? R.string.update_fetching : R.string.update_preparing));
        }
        if (!progressDialog.isShowing()) progressDialog.show();
        setText(progressDialog.getButton(AlertDialog.BUTTON_NEGATIVE), text(updates.busy() ? R.string.updates_hide : R.string.got_it));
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

    private AlertDialog.Builder updateSummary(String title, List<String> notes) {
        LinearLayout body = ui.column();
        ui.pad(body, 24, 6, 24, 12);
        addUpdateNotes(body, notes);
        if (notes.isEmpty()) ui.add(body, ui.label(text(R.string.update_no_notes), 15, ui.secondary), 9);
        return dialog().setTitle(title).setView(ui.scroll(body));
    }

    boolean showingUpdateDialog() {
        return updateDialog != null && updateDialog.isShowing();
    }

    void showInstalledNotes(Runnable dismissed) {
        updateDialog = updateSummary(text(R.string.updated_to, updates.installedVersion()), updates.installedNotes())
                .setPositiveButton(text(R.string.got_it), null)
                .setOnDismissListener(dialog -> dismissed.run())
                .show();
    }

    void offerUpdate(ReleaseApk.Offer offer, Runnable accept, Runnable decline) {
        updateDialog = updateSummary(text(R.string.update_available, offer.version), offer.notes.in(Language.code()))
                .setPositiveButton(text(R.string.update_now), (dialog, which) -> accept.run())
                .setNegativeButton(text(R.string.later), (dialog, which) -> decline.run())
                .setOnCancelListener(dialog -> decline.run())
                .show();
    }

    void askInstallPermission(String version, Runnable allow, Runnable defer) {
        updateDialog = dialog().setTitle(text(R.string.update_downloaded, version))
                .setMessage(text(R.string.update_needs_permission))
                .setPositiveButton(text(R.string.update_allow), (dialog, which) -> allow.run())
                .setNegativeButton(text(R.string.later), (dialog, which) -> defer.run())
                .setOnCancelListener(dialog -> defer.run())
                .show();
    }

    private void openNewSession() {
        HostState host = model.host();
        if (host.pendingLaunch.isEmpty() && host.expectedSession.isEmpty()) {
            host.launchAgent = "";
            host.launchNotice = 0;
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
        if (host.launchNotice != 0) {
            TextView message = ui.label(text(host.launchNotice), 15, host.launchUnknown ? ui.warning : ui.text);
            message.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            ui.add(secondaryBody, message, 12);
        }
        if (!model.view.ready) {
            ui.add(secondaryBody, ui.label(text(R.string.launch_after_sync), 16, ui.secondary), 16);
            return;
        }
        if (catalog == null) {
            boolean waiting = host.catalogFailure.isEmpty();
            String message = waiting ? text(R.string.launch_reading)
                    : text(launchMessage(host.catalogFailure, R.string.launch_catalog_failed));
            ui.add(secondaryBody, ui.label(message, 16, ui.secondary), 16);
            if (!waiting) {
                Button retry = ui.button(text(R.string.launch_reload), false);
                retry.setOnClickListener(view -> navigateFolder(null));
                ui.add(secondaryBody, retry, 12);
            }
            return;
        }
        JSONArray projects = array(catalog, "projects");
        JSONArray agents = array(catalog, "vendors");
        OperatorLaunch.Folder folder = host.launchFolder;
        if (folder == null && projects.length() == 0) {
            ui.add(secondaryBody, ui.label(text(R.string.launch_no_roots),
                    16, ui.secondary), 16);
            return;
        }
        if (!catalog.optBoolean("enabled") || agents.length() == 0) {
            ui.add(secondaryBody, ui.label(text(R.string.launch_no_agents), 16, ui.secondary), 16);
            return;
        }
        boolean working = !host.pendingLaunch.isEmpty() || !host.expectedSession.isEmpty();
        if (host.launchProject.isEmpty()) {
            if (working) ui.add(secondaryBody, ui.label(text(R.string.launch_waiting), 16, ui.secondary), 16);
            else renderFolders(host, catalog, projects, folder);
            return;
        }
        ui.add(secondaryBody, ui.heading(text(R.string.launch_directory), 16), 16);
        String selected = folder == null ? optionLabel(projects, host.launchProject) : folder.trail();
        Button location = ui.button(selected, false);
        location.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        ui.endIcon(location, OperatorUi.Icon.CHEVRON, ui.secondary);
        ui.enable(location, !working);
        location.setOnClickListener(view -> {
            host.launchProject = "";
            host.launchFullAccess = false;
            host.launchNotice = 0;
            render();
        });
        ui.add(secondaryBody, location, 8);
        ui.add(secondaryBody, ui.heading("Agent", 16), 16);
        addAgentChoice(agents, host.launchAgent, !working);
        String agent = host.launchAgent;
        boolean claude = "claude".equals(agent);
        if ("codex".equals(agent) || claude) {
            boolean allowed = Boolean.TRUE.equals(catalog.opt(agent + "_full_access"));
            ui.add(secondaryBody, ui.heading(text(R.string.access_title), 16), 16);
            String[] modes = {text(claude ? R.string.access_default : R.string.access_choice_launch),
                    text(R.string.access_choice_full)};
            Button access = ui.button(modes[host.launchFullAccess ? 1 : 0], false);
            ui.endIcon(access, OperatorUi.Icon.CHEVRON_DOWN, ui.secondary);
            access.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            ui.enable(access, allowed && !working);
            access.setOnClickListener(view -> dialog().setTitle(text(R.string.access_title)).setItems(modes, (dialog, which) -> {
                if (model.screen != Screen.NEW_SESSION || host != model.host() || host.launchCatalog != catalog
                        || host.catalogGeneration != model.view.generation || !agent.equals(host.launchAgent)) return;
                host.launchFullAccess = which == 1;
                render();
            }).setNegativeButton(text(R.string.cancel), null).show());
            ui.add(secondaryBody, access, 8);
            if (!allowed) ui.add(secondaryBody, ui.label(text(R.string.launch_no_full_access),
                    14, ui.secondary), 8);
        }
        ui.add(secondaryBody, ui.label(text(working ? R.string.launch_check_terminal : R.string.launch_opens_kitty),
                14, ui.secondary), 16);
        Button create = ui.button(text(working ? R.string.launch_waiting : R.string.launch_create), true);
        ui.enable(create, !working && !selected.isEmpty() && !optionLabel(agents, host.launchAgent).isEmpty());
        create.setOnClickListener(view -> {
            if (!host.launchFullAccess) {
                startNewSession(catalog, host, false);
                return;
            }
            String project = host.launchProject;
            dialog().setTitle(text(R.string.launch_full_title, claude ? "Claude" : "Codex"))
                    .setMessage(text(R.string.launch_full_message, selected))
                    .setNegativeButton(text(R.string.cancel), null)
                    .setPositiveButton(text(R.string.access_full_confirm), (dialog, which) -> {
                        if (project.equals(host.launchProject) && agent.equals(host.launchAgent)) startNewSession(catalog, host, true);
                    }).show();
        });
        ui.add(secondaryBody, create, 20);
    }

    private void renderFolders(HostState host, JSONObject catalog, JSONArray entries, OperatorLaunch.Folder current) {
        LinearLayout row = ui.row();
        row.addView(ui.heading(text(R.string.launch_choose_directory), 16), new LinearLayout.LayoutParams(0, WRAP, 1));
        if (current != null) {
            Button up = ui.button(text(R.string.launch_up), false);
            up.setBackground(ui.touch(0, 0, 10));
            ui.startIcon(up, OperatorUi.Icon.BACK, ui.accent);
            up.setOnClickListener(view -> navigateFolder(current.parent));
            ui.action(row, up, 8);
        }
        ui.add(secondaryBody, row, 12);
        if (current != null) {
            ui.add(secondaryBody, ui.label(current.trail(), 15, ui.text), 4);
            Button choose = ui.button(text(R.string.launch_use_directory), true);
            choose.setOnClickListener(view -> {
                host.launchProject = current.id;
                render();
            });
            ui.add(secondaryBody, choose, 12);
            ui.add(secondaryBody, ui.label(text(entries.length() == 0 ? R.string.launch_no_subdirectories
                    : R.string.launch_subdirectories), 14, ui.secondary), 20);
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
                Button turn = ui.button(text(step < 0 ? R.string.launch_previous_page : R.string.launch_next_page), false);
                ui.enable(turn, step < 0 ? current.page > 0 : catalog.optBoolean("more"));
                turn.setOnClickListener(view -> navigateFolder(new OperatorLaunch.Folder(
                        current.parent, current.id, current.label, current.page + step)));
                ui.action(pages, turn, step < 0 ? 0 : 12);
            }
            ui.add(secondaryBody, pages, 8);
        }
    }

    private void addAgentChoice(JSONArray options, String selected, boolean enabled) {
        String heading = text(R.string.launch_choose_agent);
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
            }).setNegativeButton(text(R.string.cancel), null).show();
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
        host.launchNotice = 0;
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
                            host.launchNotice = R.string.launch_created_waiting;
                        }
                    }
                    if (host.expectedSession.isEmpty()) {
                        String code = failure == null ? string(body, "code") : failure;
                        host.launchUnknown = "unknown".equals(string(body, "status")) || "request_lost".equals(code);
                        host.launchNotice = host.launchUnknown
                                ? R.string.launch_unknown
                                : launchMessage(code, R.string.launch_not_created);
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
            host.launchNotice = R.string.launch_not_listed;
            return;
        }
        if (!model.view.ready) return;
        if (!host.expectedSessionEpoch.equals(epoch())) {
            host.expectedSession = "";
            host.followLaunch = false;
            host.launchNotice = R.string.launch_lost;
            return;
        }
        for (int index = 0; index < sessions.length(); index++) {
            JSONObject session = sessions.optJSONObject(index);
            if (host.expectedSession.equals(string(session, "key")) && !presenceOnly(session)) {
                if (host.followLaunch && model.screen == Screen.NEW_SESSION) {
                    host.selected = host.expectedSession;
                    model.screen = Screen.CONVERSATION;
                    model.drawerOpen = false;
                    host.launchNotice = 0;
                } else {
                    host.launchNotice = R.string.launch_created;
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

    private static int launchMessage(String code, int fallback) {
        switch (code) {
            case "launch_disabled": return R.string.launch_disabled;
            case "launch_catalog_unavailable": return R.string.launch_catalog_unavailable;
            case "launch_not_found": return R.string.launch_not_found;
            case "client_busy": return R.string.launch_client_busy;
            case "launch_not_allowed": return R.string.launch_not_allowed;
            case "launch_directory_changed": return R.string.launch_directory_changed;
            case "launch_directory_limit": return R.string.launch_directory_limit;
            case "launch_failed": return R.string.launch_failed;
            case "launch_busy": return R.string.launch_busy;
            case "launch_epoch_changed": return R.string.launch_epoch_changed;
            case "bridge_unavailable": return R.string.launch_bridge_unavailable;
            case "command_not_sent": return R.string.launch_command_not_sent;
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

    private void showAttachmentStatus(AttachmentScope scope, int status) {
        model.attachmentNoticeScope = scope;
        model.attachmentNotice = status;
        render();
    }

    private void openAttachments() {
        AttachmentScope scope = currentAttachmentScope();
        if (!supportsAttachment(findSession(model.snapshot(), scope.key))) {
            showAttachmentStatus(scope, R.string.attachment_unsupported);
            return;
        }
        PopupMenu choices = new PopupMenu(this, attach);
        choices.getMenu().add(0, 1, 0, text(R.string.attachment_image));
        choices.getMenu().add(0, 2, 1, text(R.string.attachment_file));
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
            showAttachmentStatus(scope, R.string.attachment_drafts_full);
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
            showAttachmentStatus(scope, R.string.attachment_no_picker);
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
        showAttachmentStatus(work.scope, R.string.attachment_checking);
        state.attachmentReader.execute(() -> {
            PromptAttachment file = null;
            int problem = 0;
            try {
                file = PromptAttachment.inspect(resolver, selected);
            } catch (PromptAttachment.TooLarge error) {
                problem = PromptAttachment.TOO_LARGE;
            } catch (IOException | RuntimeException error) {
                problem = PromptAttachment.READ_FAILED;
            }
            PromptAttachment result = file;
            int status = problem;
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
        showAttachmentStatus(scope, R.string.attachment_reading);
        state.attachmentReader.execute(() -> {
            PromptAttachment.Encoded upload = null;
            int problem = 0;
            try {
                upload = file.read(resolver);
            } catch (PromptAttachment.TooLarge error) {
                problem = PromptAttachment.TOO_LARGE;
            } catch (IOException | RuntimeException error) {
                problem = PromptAttachment.READ_FAILED;
            }
            PromptAttachment.Encoded result = upload;
            int status = problem;
            dispatcher.post(() -> {
                MainActivity activity = state.finishAttachmentRead(work);
                if (activity == null) return;
                if (result == null) activity.showAttachmentStatus(scope, status);
                else {
                    state.attachmentNotice = 0;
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
        String label = text(R.string.model_choose);
        String description = text(SessionSettings.supports(session, "effort") ? R.string.model_effort_choose : R.string.model_choose);
        SessionSettings settings = lookup == null ? null : lookup.settings;
        boolean showAccess = settings != null && !settings.access.isEmpty() && SessionSettings.supports(session, "access");
        accessSettings.setVisibility(showAccess ? View.VISIBLE : View.GONE);
        if (showAccess) {
            setText(accessSettings, settings.accessLabel());
            accessSettings.setContentDescription(text(R.string.access_value, settings.accessLabel()));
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
        } else if (applying) label = text(R.string.model_sending);
        else if (ready && revision <= 0) label = text(R.string.model_waiting);
        else if (lookup != null) {
            if (lookup.loading) label = text(R.string.model_loading);
            else if (settings == null) label = text(R.string.model_retry);
            else if (!settings.available) label = text(R.string.model_unavailable);
        }
        setText(modelSettings, label);
        String announcement = modelKnown ? text(R.string.model_current, label, description) : label;
        if (applying && modelKnown) announcement = text(R.string.pair, announcement, text(R.string.settings_sending));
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
        String[] labels = claude ? new String[]{text(R.string.access_default), text(R.string.access_choice_full)}
                : new String[]{text(R.string.access_choice_read_only), text(R.string.access_choice_workspace),
                        text(R.string.access_choice_full)};
        dialog().setTitle(text(R.string.access_current, lookup.settings.accessLabel())).setItems(labels, (picker, which) -> {
            String access = modes[which];
            if (access.equals(lookup.settings.access)) return;
            if (!"full".equals(access)) {
                sendSettings(lookup, null, null, access);
                return;
            }
            dialog().setTitle(text(R.string.access_full_question))
                    .setMessage(text(R.string.access_full_message, claude ? "Claude" : "Codex"))
                    .setNegativeButton(text(R.string.cancel), null)
                    .setPositiveButton(text(R.string.access_full_confirm), (confirmation, button) -> sendSettings(lookup, null, null, access))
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
            if (reading.scope.equals(model.attachmentNoticeScope)) model.attachmentNotice = 0;
        }
        boolean sending = pending(displayedKey, "submit_prompt", "");
        boolean selecting = reading != null && !reading.invalid && scope.equals(reading.scope);
        PromptAttachment file = model.attachments.get(scope);
        attach.setContentDescription(text(supportsAttachment(session) ? R.string.attach : R.string.attach_unsupported));
        ui.enable(attach, ready && reading == null && picker == null && !sending);
        attachmentRow.setVisibility(file == null ? View.GONE : View.VISIBLE);
        setText(attachmentName, file == null ? "" : file.name);
        ui.enable(removeAttachment, !selecting && !sending);
        int status = scope.equals(model.attachmentNoticeScope) ? model.attachmentNotice : 0;
        if (sending && file != null) status = R.string.attachment_sending;
        setText(attachmentStatus, status == 0 ? "" : text(status));
        attachmentStatus.setVisibility(status == 0 ? View.GONE : View.VISIBLE);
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
        String sendLabel = text(queues ? R.string.send_queued : R.string.send);
        if (!sendLabel.contentEquals(send.getContentDescription())) {
            send.setContentDescription(sendLabel);
            send.setTooltipText(sendLabel);
        }
        String hint = !queues ? text(R.string.prompt_hint) : "starting".equals(string(session, "activity"))
                ? text(R.string.prompt_hint_starting) : text(R.string.prompt_hint_working);
        if (session != null && "disconnected".equals(string(session, "lifecycle")) && !presenceOnly(session)) {
            hint = text(R.string.prompt_hint_reconnecting);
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
        if (presenceOnly(session)) return text(R.string.discovered);
        if ("disconnected".equals(string(session, "lifecycle"))) return text(R.string.reconnecting_short);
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
            setText(activityStatus, text(presenceOnly(session) ? R.string.discovered : R.string.reconnecting_short));
            activityStatus.setTextColor(ui.secondary);
            return;
        }
        String activity = string(session, "activity");
        String detail = sessionActivity(session);
        JSONObject outcome = session.optJSONObject("outcome");
        String outcomeStatus = "idle".equals(activity) ? string(outcome, "status") : "";
        String ended;
        switch (outcomeStatus) {
            case "completed": ended = text(R.string.turn_completed); break;
            case "interrupted": ended = text(R.string.turn_interrupted); break;
            case "failed":
                String failure = word(model.snapshot(), "failure", string(outcome, "failure"), "");
                ended = failure.isEmpty() ? text(R.string.turn_failed) : text(R.string.turn_failed_reason, failure);
                break;
            default: ended = "";
        }
        if (!ended.isEmpty()) detail = ended;
        boolean waitingApproval = "waiting_approval".equals(activity);
        boolean waitingInput = "waiting_input".equals(activity);
        for (JSONObject ticket : liveTickets(session)) {
            String kind = string(ticket, "kind");
            if (!waitingApproval && "approval".equals(kind)) {
                detail += " · " + word(model.snapshot(), "activity", "waiting_approval", text(R.string.waiting_approval));
                waitingApproval = true;
            }
            if (!waitingInput && "input".equals(kind)) {
                detail += " · " + word(model.snapshot(), "activity", "waiting_input", text(R.string.waiting_input));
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
        return first(string(session, "project_id"), first(string(session, "label"), text(R.string.session)));
    }

    static String sessionAgent(JSONObject session) {
        return first(string(session, "label"), string(session, "agent_id"));
    }

    private static String connectionText(String status, boolean paired) {
        switch (status) {
            case "invalid_link": return text(R.string.status_invalid_link);
            case "invalid_pairing": return text(R.string.status_invalid_pairing);
            case "restoring": return text(R.string.status_restoring);
            case "pairing": return text(R.string.status_pairing);
            case "pairing_rejected": return text(R.string.status_pairing_rejected);
            case "pairing_error": return text(R.string.status_pairing_error);
            case "pairing_storage_error": return text(R.string.status_pairing_storage_error);
            case "pairing_limit": return text(R.string.status_pairing_limit);
            case "pairing_untrusted": return text(R.string.status_pairing_untrusted);
            case "connection_untrusted": return text(R.string.status_connection_untrusted);
            case "tls_unavailable": return text(R.string.status_tls_unavailable);
            case "forgetting": return text(R.string.status_forgetting);
            case "switching": return text(R.string.status_switching);
            case "connecting": return text(R.string.status_connecting);
            case "reconnecting": return text(R.string.status_reconnecting);
            case "connected": return text(R.string.connected);
            case "bridge_unavailable": return text(R.string.status_bridge_unavailable);
            case "unauthorized": return paired ? text(R.string.status_unauthorized_paired)
                    : text(R.string.status_unauthorized);
            case "connection_error": return text(R.string.status_connection_error);
            default: return text(R.string.disconnected);
        }
    }

    private static String resultFallback(String code) {
        switch (code) {
            case "dispatched": return text(R.string.result_dispatched);
            case "dismissed": return text(R.string.result_dismissed);
            case "command_not_sent": return text(R.string.result_not_sent);
            case "catalog_changed": return text(R.string.result_catalog_changed);
            case "unauthorized": return text(R.string.result_unauthorized);
            case "invalid_attachment": return text(R.string.result_invalid_attachment);
            case "attachment_too_large": return text(PromptAttachment.TOO_LARGE);
            case "attachment_storage_full": return text(R.string.result_storage_full);
            case "attachment_unavailable": return text(R.string.result_attachment_unavailable);
            case "upload_busy": return text(R.string.result_upload_busy);
            case "upload_timeout": return text(R.string.result_upload_timeout);
            default: return text(R.string.result_incomplete);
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
