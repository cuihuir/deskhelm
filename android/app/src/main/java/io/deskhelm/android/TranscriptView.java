package io.deskhelm.android;

import static io.deskhelm.android.Language.text;
import static io.deskhelm.android.MainActivity.available;
import static io.deskhelm.android.MainActivity.capability;
import static io.deskhelm.android.MainActivity.liveTicket;
import static io.deskhelm.android.MainActivity.presenceOnly;
import static io.deskhelm.android.MainActivity.word;
import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;
import static io.deskhelm.android.OperatorUi.array;
import static io.deskhelm.android.OperatorUi.first;
import static io.deskhelm.android.OperatorUi.put;
import static io.deskhelm.android.OperatorUi.string;

import android.animation.ValueAnimator;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.InsetDrawable;
import android.text.InputType;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextUtils;
import android.text.format.DateUtils;
import android.text.style.ForegroundColorSpan;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewTreeObserver;
import android.view.animation.PathInterpolator;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Formatter;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;
import org.json.JSONArray;
import org.json.JSONObject;

final class TranscriptView extends FrameLayout {
    private static final int MAX_ANSWER_CHARS = 4096;
    private static final int CODE_PREVIEW_LINES = 8;

    interface Actions {
        OperatorClient.SessionImages images(String key, String epoch);
        boolean canRespond(String key, String epoch, String approvalId, boolean question);
        boolean canDismiss(String key, String epoch, String approvalId);
        /** A string resource, or 0 when there is nothing to say. */
        int responseState(String key, String epoch, String approvalId);
        void respond(String kind, String key, String epoch, String approvalId, JSONObject answers);
        AnswerDraft draft(String sessionKey, String questionKey, int defaultChoice);
        // A queued prompt is withdrawn or sent into the running turn by its id (ADR 0059).
        boolean canChangeQueued(String key, String epoch, String promptId);
        void changeQueued(String kind, String key, String epoch, String promptId, String text);
        boolean cleared(String key, String itemId);
        void clearUnsent(String key, String epoch, String itemId, String putBack);
    }

    /** For a transcript that is only looked at, such as a subagent's. */
    abstract static class ReadOnly implements Actions {
        @Override public final boolean canRespond(String key, String epoch, String approvalId, boolean question) {
            return false;
        }

        @Override public final boolean canDismiss(String key, String epoch, String approvalId) {
            return false;
        }

        @Override public final int responseState(String key, String epoch, String approvalId) {
            return 0;
        }

        @Override public final void respond(String kind, String key, String epoch, String approvalId, JSONObject answers) {}

        @Override public final AnswerDraft draft(String sessionKey, String questionKey, int defaultChoice) {
            return new AnswerDraft(defaultChoice);
        }

        @Override public final boolean canChangeQueued(String key, String epoch, String promptId) {
            return false;
        }

        @Override public final void changeQueued(String kind, String key, String epoch, String promptId, String text) {}

        @Override public final boolean cleared(String key, String itemId) {
            return false;
        }

        @Override public final void clearUnsent(String key, String epoch, String itemId, String putBack) {}
    }

    static final class AnswerDraft {
        int choice;
        final Set<Integer> checked = new HashSet<>();
        String text = "";

        AnswerDraft(int choice) {
            this.choice = choice;
        }
    }

    static final class Position {
        final int scrollY;
        final boolean follow;

        Position(int scrollY, boolean follow) {
            this.scrollY = scrollY;
            this.follow = follow;
        }
    }

    private static final class Node {
        final View view;
        String signature;
        final Runnable sync;
        TextView streamingBody;
        String speaker = "";
        String requestState = "";

        Node(View view, String signature, Runnable sync) {
            this.view = view;
            this.signature = signature;
            this.sync = sync;
        }
    }

    private record CodeKey(String itemId, int index) {}

    private final ScrollView scroll;
    private final ImageButton latest;
    private final ValueAnimator jump = ValueAnimator.ofFloat(0, 1);
    private int jumpStart;
    private final OperatorUi ui;
    private final Actions actions;
    private final LinearLayout list;
    private final Map<String, Node> nodes = new HashMap<>();
    private final Map<String, Set<String>> expandedTools = new HashMap<>();
    private final Map<String, Set<CodeKey>> expandedCode = new HashMap<>();
    private final Set<StickyFooter> stickyFooters = new HashSet<>();
    private String showingKey = "";
    private String showingEpoch = "";
    private int scrollRequest;
    // Where the page is about to scroll. Until then its own offset says nothing about the reader.
    private Position unsettled;
    private String pendingReveal = "";

    TranscriptView(OperatorUi ui, Actions actions) {
        super(ui.context);
        this.ui = ui;
        this.actions = actions;
        list = ui.column();
        ui.pad(list, 18, 8, 18, 20);
        scroll = new ScrollView(ui.context) {
            @Override
            public boolean dispatchTouchEvent(MotionEvent event) {
                if (event.getActionMasked() == MotionEvent.ACTION_DOWN) jump.cancel();
                return super.dispatchTouchEvent(event);
            }

            @Override
            protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
                super.onLayout(changed, left, top, right, bottom);
                updateScrollControls();
            }
        };
        scroll.setFillViewport(true);
        scroll.addView(list, new ScrollView.LayoutParams(MATCH, WRAP));
        scroll.setClipToPadding(false);
        scroll.setOnScrollChangeListener((view, x, y, oldX, oldY) -> updateScrollControls());
        addView(scroll, new FrameLayout.LayoutParams(MATCH, MATCH));

        latest = ui.iconButton(OperatorUi.Icon.ARROW_DOWN, text(R.string.scroll_latest));
        latest.setTooltipText(latest.getContentDescription());
        latest.setScaleType(ImageView.ScaleType.CENTER);
        latest.setBackground(new InsetDrawable(ui.touch(ui.dark ? ui.raised : ui.background,
                ui.dark ? ui.outline : 0, 20), ui.dp(4)));
        latest.setElevation(ui.dp(4));
        latest.setVisibility(INVISIBLE);
        jump.setDuration(230);
        jump.setInterpolator(new PathInterpolator(0.2f, 0f, 0f, 1f));
        jump.addUpdateListener(animation -> {
            // The last reply can grow while the button is scrolling toward it.
            int bottom = Math.max(0, list.getHeight() - scroll.getHeight());
            scroll.scrollTo(0, jumpStart + Math.round((bottom - jumpStart) * animation.getAnimatedFraction()));
        });
        latest.setOnClickListener(view -> {
            scrollRequest++;
            unsettled = null;
            pendingReveal = "";
            if (OperatorUi.animationsEnabled()) {
                scroll.fling(0);
                jumpStart = scroll.getScrollY();
                jump.start();
            } else {
                // A zero-velocity fling settles at the position where it starts.
                scroll.scrollTo(0, list.getHeight());
                scroll.fling(0);
            }
        });
        FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(ui.dp(48), ui.dp(48), Gravity.BOTTOM | Gravity.END);
        params.setMarginEnd(ui.dp(12));
        params.bottomMargin = ui.dp(8);
        addView(latest, params);
    }

    @Override
    protected void onDetachedFromWindow() {
        jump.cancel();
        super.onDetachedFromWindow();
    }

    private boolean nearBottom() {
        return list.getHeight() - scroll.getHeight() - scroll.getScrollY() <= ui.dp(72);
    }

    Position position() {
        if (unsettled != null) return unsettled;
        return new Position(scroll.getScrollY(), jump.isStarted() || nearBottom());
    }

    void render(String key, String epoch, JSONObject session, JSONArray items, JSONObject snapshot,
                Position restore, boolean selected, boolean foreground) {
        boolean switched = !key.equals(showingKey) || !epoch.equals(showingEpoch);
        Position prior = switched ? restore : position();
        if (switched) {
            jump.cancel();
            list.removeAllViews();
            nodes.clear();
            pendingReveal = "";
            if (!epoch.equals(showingEpoch)) {
                expandedTools.clear();
                expandedCode.clear();
            }
            showingKey = key;
            showingEpoch = epoch;
        }
        expandedTools.keySet().removeIf(sessionKey -> MainActivity.findSession(snapshot, sessionKey) == null);
        expandedCode.keySet().removeIf(sessionKey -> MainActivity.findSession(snapshot, sessionKey) == null);
        Map<String, JSONObject> wanted = new LinkedHashMap<>();
        if (session == null) {
            wanted.put("empty", message(selected ? text(R.string.transcript_ended) : text(R.string.transcript_choose)));
        } else if (presenceOnly(session)) {
            wanted.put("empty", message(text(R.string.transcript_native)));
        } else {
            wanted.put("recent", message(text(R.string.transcript_recent)));
            Set<String> represented = new HashSet<>();
            Map<String, JSONObject> waiting = new LinkedHashMap<>();
            boolean hasReply = false;
            for (int index = 0; index < items.length(); index++) {
                JSONObject item = items.optJSONObject(index);
                String id = string(item, "id");
                if (id.isEmpty()) continue;
                if ("queued".equals(string(item, "type"))) {
                    // Queued prompts sit at the end, by the composer, until they leave the queue.
                    if (!actions.cleared(key, id)) waiting.put(id, item);
                    continue;
                }
                if ("turn".equals(string(item, "type"))) {
                    boolean quiet = hasReply && quietCompletion(item);
                    hasReply = false;
                    if (quiet) continue;
                } else if ("message".equals(string(item, "type"))) {
                    String role = string(item, "role");
                    if ("user".equals(role)) hasReply = false;
                    if ("assistant".equals(role) && !item.optBoolean("streaming") && !string(item, "text").isEmpty()) {
                        hasReply = true;
                    }
                }
                wanted.put(id, item);
                represented.add(string(item, "approval_id"));
            }
            JSONArray tickets = array(session, "approvals");
            boolean approval = false;
            for (int index = 0; index < tickets.length(); index++) {
                JSONObject ticket = tickets.optJSONObject(index);
                String id = string(ticket, "approval_id");
                if (id.isEmpty() || liveTicket(session, id) == null) continue;
                boolean input = "input".equals(string(ticket, "kind"));
                approval |= !input;
                if (represented.contains(id)) continue;
                JSONObject fallback = put(new JSONObject(), "type", input ? "input" : "approval");
                put(fallback, "approval_id", id);
                put(fallback, input ? "prompt" : "summary", string(ticket, "summary"));
                wanted.put((input ? "i:" : "a:") + id, fallback);
            }
            if (session.optBoolean("attention") && !approval) {
                wanted.put("attention", message(text(R.string.transcript_attention)));
            }
            wanted.putAll(waiting);
            if (wanted.size() == 1) wanted.put("empty", message(text(R.string.transcript_empty)));
        }
        Set<String> tools = expandedTools.get(key);
        if (tools != null && tools.retainAll(wanted.keySet()) && tools.isEmpty()) expandedTools.remove(key);
        Set<CodeKey> code = expandedCode.get(key);
        if (code != null && code.removeIf(block -> !wanted.containsKey(block.itemId())) && code.isEmpty()) {
            expandedCode.remove(key);
        }

        boolean changed = switched;
        for (Iterator<Map.Entry<String, Node>> iterator = nodes.entrySet().iterator(); iterator.hasNext();) {
            Map.Entry<String, Node> entry = iterator.next();
            if (wanted.containsKey(entry.getKey())) continue;
            list.removeView(entry.getValue().view);
            iterator.remove();
            changed = true;
        }
        int index = 0;
        boolean needsSpeaker = true;
        // A time from an earlier day also shows its date, so a new day draws messages again.
        String today = LocalDate.now().toString();
        String assistant = first(string(session, "label"), string(session, "agent_id"));
        for (Map.Entry<String, JSONObject> entry : wanted.entrySet()) {
            String id = entry.getKey();
            JSONObject item = entry.getValue();
            String approvalId = string(item, "approval_id");
            JSONObject ticket = approvalId.isEmpty() ? null : liveTicket(session, approvalId);
            boolean expanded = tools != null && tools.contains(id);
            String role = string(item, "role");
            String speaker = "";
            if ("user".equals(role)) needsSpeaker = true;
            if ("assistant".equals(role) && needsSpeaker) {
                speaker = assistant;
                needsSpeaker = false;
            }
            String signature = item.toString();
            if (!"message".equals(string(item, "type"))) {
                signature += "\n" + ticket + ':' + capability(session, "user_input") + ':' + capability(session, "approvals")
                        + ':' + available(session, "steer_prompt");
            } else {
                signature += "\n" + today;
            }
            Node node = nodes.get(id);
            boolean differs = node == null || !node.signature.equals(signature) || !node.speaker.equals(speaker);
            if (differs && node != null && node.streamingBody != null
                    && node.speaker.equals(speaker) && streamReply(item)) {
                node.streamingBody.setText(messageBody(item));
                node.signature = signature;
                changed = true;
            } else if (differs) {
                String priorState = node == null ? "" : node.requestState;
                if (node != null) list.removeView(node.view);
                node = create(id, item, session, ticket, snapshot, signature, expanded, speaker);
                node.speaker = speaker;
                node.requestState = requestState(item, ticket);
                nodes.put(id, node);
                LinearLayout.LayoutParams params = node.view.getLayoutParams() instanceof LinearLayout.LayoutParams
                        ? (LinearLayout.LayoutParams) node.view.getLayoutParams()
                        : new LinearLayout.LayoutParams(MATCH, WRAP);
                params.topMargin = ui.dp("recent".equals(id) ? 4 : 16);
                list.addView(node.view, index, params);
                if (foreground && !switched && !node.requestState.equals(priorState)
                        && ("pending".equals(node.requestState)
                        || !priorState.isEmpty() && node.requestState.startsWith("resolved:"))) {
                    ui.enter(node.view, 0, 8, 0.72f, 200);
                    if (node.requestState.startsWith("resolved:")) {
                        String announcement = resolution(item, snapshot, "input".equals(string(item, "type")));
                        scroll.announceForAccessibility(announcement);
                    }
                }
                changed = true;
            }
            if (list.getChildAt(index) != node.view) {
                list.removeView(node.view);
                list.addView(node.view, index);
                changed = true;
            }
            if (!approvalId.isEmpty()) node.view.setTag(approvalId);
            if (node.sync != null) node.sync.run();
            index++;
        }
        if (changed && !jump.isStarted() && pendingReveal.isEmpty()) restore(prior);
    }

    void revealTicket(String approvalId) {
        jump.cancel();
        unsettled = null;
        pendingReveal = approvalId;
        int request = ++scrollRequest;
        ViewTreeObserver observer = scroll.getViewTreeObserver();
        observer.addOnPreDrawListener(new ViewTreeObserver.OnPreDrawListener() {
            @Override
            public boolean onPreDraw() {
                if (observer.isAlive()) observer.removeOnPreDrawListener(this);
                if (request != scrollRequest || !approvalId.equals(pendingReveal)) return true;
                pendingReveal = "";
                for (Node node : nodes.values()) {
                    if (approvalId.equals(node.view.getTag())) {
                        scroll.scrollTo(0, node.view.getTop());
                        break;
                    }
                }
                return true;
            }
        });
        scroll.invalidate();
    }

    private void restore(Position position) {
        int request = ++scrollRequest;
        unsettled = position == null ? new Position(0, true) : position;
        Runnable settle = () -> {
            if (request != scrollRequest) return;
            unsettled = null;
            int y = position == null || position.follow ? list.getHeight() : position.scrollY;
            scroll.scrollTo(0, y);
        };
        // A retained connection has items before the first layout.
        if (scroll.isLaidOut()) {
            scroll.post(settle);
            return;
        }
        scroll.addOnLayoutChangeListener(new OnLayoutChangeListener() {
            @Override
            public void onLayoutChange(View view, int l, int t, int r, int b, int ol, int ot, int or, int ob) {
                view.removeOnLayoutChangeListener(this);
                view.post(settle);
            }
        });
    }

    private static String requestState(JSONObject item, JSONObject ticket) {
        String type = string(item, "type");
        if (!"approval".equals(type) && !"input".equals(type)) return "";
        if (ticket != null) return "pending";
        String resolution = string(item, "resolution");
        return resolution.isEmpty() ? "" : "resolved:" + resolution + ':' + string(item, "decision");
    }

    private static JSONObject message(String value) {
        return put(new JSONObject(), "text", value);
    }

    private static boolean quietCompletion(JSONObject item) {
        return "turn".equals(string(item, "type")) && "completed".equals(string(item, "status"))
                && string(item, "code").isEmpty() && string(item, "message").isEmpty();
    }

    private Node create(String id, JSONObject item, JSONObject session, JSONObject ticket,
                        JSONObject snapshot, String signature, boolean expanded, String speaker) {
        switch (string(item, "type")) {
            case "message":
                return messageView(id, item, signature, speaker);
            case "tool":
                return new Node(tool(id, item, snapshot, expanded), signature, null);
            case "approval":
                return approval(id, item, session, ticket, snapshot, signature);
            case "input":
                return question(id, item, session, ticket, snapshot, signature);
            case "queued":
                return queued(id, item, session, snapshot, signature);
            case "turn":
                String status = string(item, "status");
                String title = word(snapshot, "outcome", status, status);
                String detail = word(snapshot, "failure", string(item, "code"), string(item, "message"));
                return new Node(ui.label(joinLines(title, detail), 13,
                        "failed".equals(status) ? ui.error : ui.secondary), signature, null);
            default:
                return new Node(ui.label(string(item, "text"), 14, ui.secondary), signature, null);
        }
    }

    private static String messageBody(JSONObject item) {
        return first(string(item, "text"), item.optBoolean("streaming") ? text(R.string.replying) : "");
    }

    private static boolean streamReply(JSONObject item) {
        return "message".equals(string(item, "type")) && "assistant".equals(string(item, "role"))
                && item.optBoolean("streaming");
    }

    private ItemImages images(JSONObject item) {
        return new ItemImages(ui, actions.images(showingKey, showingEpoch), item.optJSONArray("images"));
    }

    private Node messageView(String id, JSONObject item, String signature, String speaker) {
        String role = string(item, "role");
        String body = messageBody(item);
        if ("system".equals(role)) return new Node(selectable(body, 14, ui.secondary), signature, null);
        if ("user".equals(role)) {
            TextView bubble = selectable(body, 16, ui.text);
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(WRAP, WRAP);
            params.gravity = Gravity.END;
            params.setMarginStart(ui.dp(48));
            bubble.setLayoutParams(params);
            bubble.setMaxWidth(ui.dp(500));
            bubble.setBackground(ui.shape(ui.raised, 0, 12));
            bubble.setLineSpacing(ui.dp(4), 1);
            bubble.setHighlightColor(ui.tinted);
            bubble.setContentDescription(text(R.string.message_from_you, body));
            ui.pad(bubble, 14, 10, 14, 10);
            LinearLayout group = ui.column();
            if (!body.trim().isEmpty() || !item.has("images")) group.addView(bubble);
            if (item.has("images")) images(item).appendRemaining(group);
            addTime(group, item, Gravity.END);
            return new Node(group, signature, null);
        }
        LinearLayout block = ui.column();
        if (!speaker.isEmpty()) {
            TextView author = ui.heading(speaker, 13);
            author.setTextColor(ui.secondary);
            ui.add(block, author, 0);
        }
        Node node = new Node(block, signature, null);
        boolean streaming = streamReply(item);
        if ("assistant".equals(role) && !streaming) {
            ItemImages images = images(item);
            ReplyView.append(ui, block, body, (code, index) -> collapsibleCode(new CodeKey(id, index), code), images);
            images.appendRemaining(block);
        } else {
            TextView text = selectable(body, 16, ui.text);
            text.setLineSpacing(ui.dp(4), 1);
            ui.add(block, text, 4);
            if (streaming) node.streamingBody = text;
        }
        if (!streaming) addTime(block, item, Gravity.START);
        return node;
    }

    /** The Bridge's clock, so every surface shows the same time, in this phone's 12 or 24 hour format. */
    private void addTime(LinearLayout block, JSONObject item, int gravity) {
        long at = item.optLong("at");
        if (at <= 0) return;
        int flags = DateUtils.FORMAT_SHOW_TIME;
        if (!DateUtils.isToday(at)) flags |= DateUtils.FORMAT_SHOW_DATE | DateUtils.FORMAT_ABBREV_MONTH;
        Locale locale = getResources().getConfiguration().getLocales().get(0);
        String time = DateUtils.formatDateRange(getContext(), new Formatter(new StringBuilder(), locale), at, at, flags).toString();
        TextView label = ui.label(time, 12, ui.secondary);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(WRAP, WRAP);
        params.gravity = gravity;
        params.topMargin = ui.dp(4);
        block.addView(label, params);
    }

    // A prompt waiting for the running turn to end. It can join that turn or be
    // withdrawn; one that was not sent can go back to the composer (ADR 0059).
    private Node queued(String itemId, JSONObject item, JSONObject session, JSONObject snapshot, String signature) {
        boolean failed = "failed".equals(string(item, "status"));
        String text = string(item, "text");
        String state = failed ? word(snapshot, "queue", string(item, "outcome"), text(R.string.queued_unsent))
                : word(snapshot, "queue", "queued", text(R.string.queued_waiting));
        if (item.optBoolean("attachment")) state = text(R.string.queued_with_attachment, state);
        LinearLayout block = ui.column();
        TextView bubble = selectable(first(text, text(R.string.attachment)), 16, ui.text);
        LinearLayout.LayoutParams bubbleParams = new LinearLayout.LayoutParams(WRAP, WRAP);
        bubbleParams.gravity = Gravity.END;
        bubbleParams.setMarginStart(ui.dp(48));
        bubble.setMaxWidth(ui.dp(500));
        bubble.setBackground(ui.shape(ui.background, failed ? ui.error : ui.outline, 12));
        bubble.setLineSpacing(ui.dp(4), 1);
        bubble.setHighlightColor(ui.tinted);
        bubble.setContentDescription(text(failed ? R.string.queued_unsent_text : R.string.queued_waiting_text, text));
        ui.pad(bubble, 14, 10, 14, 10);
        block.addView(bubble, bubbleParams);
        TextView note = ui.label(state, 13, failed ? ui.error : ui.secondary);
        LinearLayout.LayoutParams noteParams = new LinearLayout.LayoutParams(WRAP, WRAP);
        noteParams.gravity = Gravity.END;
        noteParams.topMargin = ui.dp(4);
        block.addView(note, noteParams);
        LinearLayout row = ui.row();
        String key = showingKey;
        String epoch = showingEpoch;
        String promptId = string(item, "command_id");
        List<Button> buttons = new ArrayList<>();
        if (failed) {
            if (!text.isEmpty()) {
                Button back = queueButton(text(R.string.queued_put_back));
                back.setOnClickListener(view -> actions.clearUnsent(key, epoch, itemId, text));
                row.addView(back);
            }
            Button clear = queueButton(text(R.string.remove));
            clear.setOnClickListener(view -> actions.clearUnsent(key, epoch, itemId, ""));
            row.addView(clear);
        } else {
            if (available(session, "steer_prompt")) {
                Button now = queueButton(text(R.string.send_now));
                now.setContentDescription(text(R.string.queued_send_now));
                now.setOnClickListener(view -> actions.changeQueued("steer_prompt", key, epoch, promptId, text));
                buttons.add(now);
                row.addView(now);
            }
            Button withdraw = queueButton(text(R.string.queued_withdraw));
            withdraw.setContentDescription(text(R.string.queued_withdraw_description));
            withdraw.setOnClickListener(view -> actions.changeQueued("withdraw_prompt", key, epoch, promptId, text));
            buttons.add(withdraw);
            row.addView(withdraw);
        }
        LinearLayout.LayoutParams rowParams = new LinearLayout.LayoutParams(WRAP, WRAP);
        rowParams.gravity = Gravity.END;
        block.addView(row, rowParams);
        return new Node(block, signature, () -> {
            boolean enabled = actions.canChangeQueued(key, epoch, promptId);
            for (Button button : buttons) ui.enable(button, enabled);
        });
    }

    private Button queueButton(String title) {
        Button button = ui.button(title, false);
        button.setTextSize(13);
        button.setBackground(ui.touch(ui.background, 0, 12));
        ui.pad(button, 10, 0, 10, 0);
        return button;
    }

    private View tool(String id, JSONObject item, JSONObject snapshot, boolean expanded) {
        LinearLayout block = card(ui.surface);
        String kind = string(item, "kind");
        String status = string(item, "status");
        String state = word(snapshot, "tool_status", status, status);
        if ("failed".equals(status) && item.opt("exit_code") instanceof Number) {
            state = word(snapshot, "tool_status", "exit", text(R.string.tool_exit_code))
                    .replace("{code}", item.opt("exit_code").toString());
        }

        String name = word(snapshot, "tool", kind, first(kind, text(R.string.tool)));
        String title = string(item, "title");
        String output = string(item, "output");
        Button toggle = disclosureButton(ui.surface);
        ui.add(block, ui.heading(name, 15), 0);
        ui.add(block, ui.label(state, 13, "failed".equals(status) ? ui.error : ui.secondary), 1);
        TextView excerpt = ui.label(title, 13, ui.secondary);
        if (!title.isEmpty()) {
            excerpt.setTypeface(Typeface.MONOSPACE);
            excerpt.setMaxLines(1);
            excerpt.setEllipsize(TextUtils.TruncateAt.END);
            ui.add(block, excerpt, 2);
        }
        if (item.has("images")) images(item).appendRemaining(block);
        LinearLayout detail = ui.column();
        ui.add(block, detail, 0);
        StickyFooter sticky = addStickyFooter(block, detail, toggle, 4, 0);

        Runnable addDetails = () -> {
            if (!title.isEmpty()) ui.add(detail, codeBlock(title, false), 8);
            if (item.optBoolean("truncated")) {
                ui.add(detail, ui.label(text(R.string.tool_truncated), 13, ui.secondary), 6);
            }
            if (output.isEmpty()) {
                ui.add(detail, ui.label("running".equals(status) ? text(R.string.tool_no_output_yet) : text(R.string.tool_no_output), 13, ui.secondary), 6);
            } else {
                ui.add(detail, codeBlock(output, "file_change".equals(kind) || output.startsWith("diff --git ")), 8);
            }
        };
        Consumer<Boolean> showDetails = open -> {
            if (open && detail.getChildCount() == 0) addDetails.run();
            detail.setVisibility(open ? View.VISIBLE : View.GONE);
            excerpt.setVisibility(open ? View.GONE : View.VISIBLE);
            showDisclosure(toggle, open, false, name);
            sticky.setExpanded(open);
        };
        showDetails.accept(expanded);
        String key = showingKey;
        toggle.setOnClickListener(view -> {
            boolean open = toggleExpansion(expandedTools, key, id);
            if (!open) anchorCollapse(block);
            showDetails.accept(open);
        });
        return block;
    }

    private Node approval(String itemId, JSONObject item, JSONObject session, JSONObject ticket,
                          JSONObject snapshot, String signature) {
        String id = string(item, "approval_id");
        LinearLayout card = card(ticket == null ? ui.surface : ui.warningSurface);
        TextView heading = ui.heading(ticket == null ? text(R.string.approval_past) : text(R.string.approval_needed), 16);
        ui.add(card, heading, 0);
        String summary = first(string(item, "summary"), text(R.string.approval_summary));
        ui.add(card, selectable(summary, 15, ui.text), 4);
        String detail = string(item, "detail");
        if (!detail.isEmpty()) ui.add(card, collapsibleCode(new CodeKey(itemId, 0), detail), 10);
        boolean answerable = ticket != null && ticket.optBoolean("answerable")
                && "answerable".equals(capability(session, "approvals"));
        if (!answerable) {
            String state = ticket == null ? resolution(item, snapshot, false) : text(R.string.approval_in_agent);
            ui.add(card, ui.label(state, 14, ui.secondary), 6);
            return new Node(card, signature, null);
        }
        LinearLayout row = ui.row();
        Button approve = ui.button(text(R.string.approve_once), true);
        Button reject = ui.button(text(R.string.reject), false);
        reject.setBackground(ui.touch(ui.background, 0, 12));
        row.addView(approve, new LinearLayout.LayoutParams(0, WRAP, 1));
        LinearLayout.LayoutParams rejection = new LinearLayout.LayoutParams(0, WRAP, 1);
        rejection.setMarginStart(ui.dp(8));
        row.addView(reject, rejection);
        ui.add(card, row, 12);
        TextView feedback = requestFeedback(card);
        String key = showingKey;
        String epoch = showingEpoch;
        approve.setOnClickListener(view -> actions.respond("approve", key, epoch, id, null));
        reject.setOnClickListener(view -> actions.respond("reject", key, epoch, id, null));
        return new Node(card, signature, () -> {
            boolean enabled = actions.canRespond(key, epoch, id, false);
            ui.enable(approve, enabled);
            ui.enable(reject, enabled);
            syncFeedback(feedback, actions.responseState(key, epoch, id));
        });
    }

    static boolean canAnswer(JSONObject session, JSONObject ticket, JSONArray questions) {
        if (ticket == null || !ticket.optBoolean("answerable") || questions.length() == 0
                || !"answerable".equals(capability(session, "user_input"))) return false;
        for (int index = 0; index < questions.length(); index++) {
            JSONObject question = questions.optJSONObject(index);
            if (question == null || question.optBoolean("secret") || string(question, "id").isEmpty()) return false;
        }
        return true;
    }

    private Node question(String itemId, JSONObject item, JSONObject session, JSONObject ticket,
                          JSONObject snapshot, String signature) {
        String id = string(item, "approval_id");
        LinearLayout card = card(ticket == null ? ui.surface : ui.warningSurface);
        TextView heading = ui.heading(ticket == null ? text(R.string.question_past) : text(R.string.question_open), 16);
        String key = showingKey;
        String epoch = showingEpoch;
        Runnable syncClear;
        if (MainActivity.dismissible(ticket)) {
            ImageButton clear = ui.iconButton(OperatorUi.Icon.CLOSE, text(R.string.clear_question), 0, ui.secondary);
            syncClear = () -> ui.enable(clear, actions.canDismiss(key, epoch, id));
            LinearLayout header = ui.row();
            header.addView(heading, new LinearLayout.LayoutParams(0, WRAP, 1));
            clear.setTooltipText(text(R.string.clear_question_hint));
            clear.setOnClickListener(view -> actions.respond("dismiss_input", key, epoch, id, null));
            header.addView(clear, ui.dp(48), ui.dp(48));
            ui.add(card, header, 0);
        } else {
            syncClear = null;
            ui.add(card, heading, 0);
        }
        JSONArray questions = array(item, "questions");
        if (questions.length() == 0) {
            String summary = string(item, "prompt");
            String detail = string(item, "detail");
            if (!summary.isEmpty()) ui.add(card, selectable(summary, 15, ui.text), 4);
            if (!detail.isEmpty()) ui.add(card, collapsibleCode(new CodeKey(itemId, 0), detail), 8);
        }
        if (!canAnswer(session, ticket, questions)) {
            for (int index = 0; index < questions.length(); index++) {
                JSONObject question = questions.optJSONObject(index);
                String questionId = string(question, "id");
                if (questionId.isEmpty()) continue;
                ui.add(card, ui.heading(questionTitle(question), 15), 8);
                JSONArray answers = array(item.optJSONObject("answers"), questionId);
                if (answers.length() > 0 && !question.optBoolean("secret")) {
                    List<String> text = new ArrayList<>();
                    for (int entry = 0; entry < answers.length(); entry++) text.add(answers.optString(entry));
                    ui.add(card, selectable(text(R.string.question_answer, TextUtils.join(text(R.string.answer_separator), text)), 15, ui.text), 4);
                }
            }
            String state = ticket == null ? resolution(item, snapshot, true) : text(R.string.question_in_agent);
            ui.add(card, ui.label(state, 14, ui.secondary), 8);
            return new Node(card, signature, syncClear);
        }

        Button submit = ui.button(text(R.string.question_submit), true);
        List<QuestionField> fields = new ArrayList<>();
        Runnable sync = () -> ui.enable(submit, collect(fields) != null && actions.canRespond(key, epoch, id, true));
        for (int index = 0; index < questions.length(); index++) {
            JSONObject question = questions.optJSONObject(index);
            QuestionField field = new QuestionField(question, key, id, sync);
            fields.add(field);
            ui.add(card, field.root, 10);
        }
        submit.setOnClickListener(view -> {
            JSONObject answers = collect(fields);
            if (answers != null) actions.respond("answer", key, epoch, id, answers);
        });
        LinearLayout controls = ui.row();
        ui.action(controls, submit, 0);
        ui.add(card, controls, 10);
        TextView feedback = requestFeedback(card);
        return new Node(card, signature, () -> {
            sync.run();
            if (syncClear != null) syncClear.run();
            syncFeedback(feedback, actions.responseState(key, epoch, id));
        });
    }

    private TextView requestFeedback(LinearLayout card) {
        TextView feedback = ui.label("", 13, ui.secondary);
        feedback.setVisibility(View.GONE);
        ui.add(card, feedback, 6);
        return feedback;
    }

    private void syncFeedback(TextView feedback, int state) {
        if (Integer.valueOf(state).equals(feedback.getTag())) return;
        feedback.setTag(state);
        // The conversation notice already announces a received command result.
        feedback.setAccessibilityLiveRegion(state == R.string.request_submitting
                ? View.ACCESSIBILITY_LIVE_REGION_POLITE : View.ACCESSIBILITY_LIVE_REGION_NONE);
        feedback.setVisibility(state == 0 ? View.GONE : View.VISIBLE);
        feedback.setText(state == 0 ? "" : text(state));
    }

    private final class QuestionField {
        final LinearLayout root;
        final EditText text;
        final AnswerDraft draft;
        final JSONArray options;
        final boolean multi;
        final String id;

        QuestionField(JSONObject question, String key, String approvalId, Runnable sync) {
            root = ui.column();
            id = string(question, "id");
            options = array(question, "options");
            multi = question.optBoolean("multi") && options.length() > 0;
            boolean other = question.optBoolean("other") || options.length() == 0;
            draft = actions.draft(key, approvalId + "\u001f" + id, options.length() == 0 ? -1 : 0);
            if (draft.choice >= options.length() || (draft.choice < 0 && !other)) {
                draft.choice = options.length() > 0 ? 0 : -1;
            }
            String title = multi ? text(R.string.question_multiple, questionTitle(question)) : questionTitle(question);
            ui.add(root, ui.heading(title, 15), 0);

            if (other) {
                text = ui.editor(options.length() > 0 ? text(R.string.answer_other_hint) : text(R.string.answer_hint), 2 * MAX_ANSWER_CHARS);
                text.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
                text.setImeOptions(EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
                text.setMaxLines(4);
                text.setMinHeight(ui.dp(48));
                text.setContentDescription(text(R.string.pair, title, text(R.string.answer_hint)));
                text.setText(draft.text);
                text.setVisibility(selected(-1) ? View.VISIBLE : View.GONE);
                MainActivity.watch(text, () -> {
                    draft.text = text.getText().toString();
                    sync.run();
                });
            } else {
                text = null;
            }
            if (multi) {
                for (int index = 0; index < options.length(); index++) {
                    JSONObject option = options.optJSONObject(index);
                    addCheck(index, joinLines(string(option, "label"), string(option, "description")), sync);
                }
                if (other) addCheck(-1, text(R.string.answer_other), sync);
            } else if (options.length() > 0) {
                RadioGroup group = new RadioGroup(ui.context);
                List<Integer> ids = new ArrayList<>();
                for (int index = 0; index < options.length(); index++) {
                    JSONObject option = options.optJSONObject(index);
                    ids.add(addOption(group, joinLines(string(option, "label"), string(option, "description"))));
                }
                if (other) ids.add(addOption(group, text(R.string.answer_other)));
                int chosen = draft.choice < 0 ? options.length() : draft.choice;
                group.check(ids.get(chosen));
                group.setOnCheckedChangeListener((buttons, selected) -> {
                    int index = ids.indexOf(selected);
                    draft.choice = index >= 0 && index < options.length() ? index : -1;
                    if (text != null) text.setVisibility(draft.choice < 0 ? View.VISIBLE : View.GONE);
                    sync.run();
                });
                ui.add(root, group, 2);
            }
            if (text != null) ui.add(root, text, 4);
        }

        private boolean selected(int index) {
            return multi ? draft.checked.contains(index) : draft.choice == index;
        }

        private void addCheck(int index, String title, Runnable sync) {
            CheckBox button = new CheckBox(ui.context);
            styleOption(button, title);
            button.setChecked(selected(index));
            button.setOnCheckedChangeListener((view, checked) -> {
                if (checked) draft.checked.add(index);
                else draft.checked.remove(index);
                if (index < 0 && text != null) text.setVisibility(checked ? View.VISIBLE : View.GONE);
                sync.run();
            });
            ui.add(root, button, 2);
        }

        private void styleOption(CompoundButton button, String title) {
            button.setId(View.generateViewId());
            button.setSaveEnabled(false);
            button.setMinHeight(ui.dp(48));
            button.setTextSize(15);
            button.setTextColor(ui.text);
            button.setText(title);
            button.setButtonTintList(ColorStateList.valueOf(ui.accent));
        }

        private int addOption(RadioGroup group, String title) {
            RadioButton button = new RadioButton(ui.context);
            styleOption(button, title);
            group.addView(button, new RadioGroup.LayoutParams(MATCH, WRAP));
            return button.getId();
        }

        JSONArray answers() {
            List<String> values = new ArrayList<>();
            for (int index = 0; index < options.length(); index++) {
                if (selected(index)) values.add(string(options.optJSONObject(index), "label"));
            }
            if (selected(-1) && text != null) values.add(draft.text.trim());
            if (values.isEmpty() || new HashSet<>(values).size() != values.size()) return null;
            for (String value : values) {
                if (!MainActivity.hasText(value) || value.codePointCount(0, value.length()) > MAX_ANSWER_CHARS) return null;
            }
            return new JSONArray(values);
        }
    }

    private static JSONObject collect(List<QuestionField> fields) {
        if (fields.isEmpty()) return null;
        JSONObject answers = new JSONObject();
        for (QuestionField field : fields) {
            JSONArray selected = field.answers();
            if (selected == null) return null;
            put(answers, field.id, selected);
        }
        return answers;
    }

    private static String questionTitle(JSONObject question) {
        String title = string(question, "title");
        String header = string(question, "header");
        return header.isEmpty() || header.equals(title) ? title : joinLines(header, title);
    }

    private String resolution(JSONObject item, JSONObject snapshot, boolean question) {
        String resolution = string(item, "resolution");
        if ("deskhelm".equals(resolution)) {
            String decision = string(item, "decision");
            resolution = question ? "answered" : "reject".equals(decision) ? "reject" : "approve";
        } else if (question && "native".equals(resolution)) {
            resolution = "answered_native";
        }
        String result = word(snapshot, "resolution", resolution, text(R.string.resolution_waiting));
        return item.optBoolean("uncertain")
                ? text(R.string.pair, result, word(snapshot, "resolution", "uncertain", text(R.string.resolution_uncertain)))
                : result;
    }

    private LinearLayout card(int background) {
        LinearLayout card = ui.column();
        // A card that waits for the user is outlined rather than filled.
        boolean waiting = background == ui.warningSurface;
        card.setBackground(ui.shape(waiting ? ui.surface : background, waiting ? ui.warning : 0, 10));
        ui.pad(card, 14, 12, 14, 12);
        return card;
    }

    private TextView selectable(String value, int size, int color) {
        TextView text = ui.label(value, size, color);
        text.setTextIsSelectable(true);
        return text;
    }

    private View collapsibleCode(CodeKey id, String value) {
        int previewEnd = 0;
        for (int line = 0; line < CODE_PREVIEW_LINES; line++) {
            previewEnd = value.indexOf('\n', previewEnd) + 1;
            if (previewEnd == 0 || previewEnd == value.length()) return codeBlock(value, false);
        }
        String preview = value.substring(0, previewEnd - 1);
        LinearLayout block = ui.column();
        block.setBackground(ui.shape(ui.code, 0, 8));
        block.setClipToOutline(true);
        TextView content = codeText("");
        HorizontalScrollView code = codeScroller(content);
        ui.add(block, code, 0);
        Button toggle = disclosureButton(ui.code);
        StickyFooter sticky = addStickyFooter(block, code, toggle, 0, 4);

        Consumer<Boolean> showCode = open -> {
            content.setText(open ? value : preview);
            showDisclosure(toggle, open, true, text(R.string.code_block));
            sticky.setExpanded(open);
        };
        String key = showingKey;
        Set<CodeKey> openBlocks = expandedCode.get(key);
        showCode.accept(openBlocks != null && openBlocks.contains(id));
        toggle.setOnClickListener(view -> {
            boolean open = toggleExpansion(expandedCode, key, id);
            if (!open) anchorCollapse(block);
            showCode.accept(open);
        });
        return block;
    }

    private static <T> boolean toggleExpansion(Map<String, Set<T>> state, String key, T id) {
        Set<T> items = state.computeIfAbsent(key, ignored -> new HashSet<>());
        if (items.add(id)) return true;
        items.remove(id);
        if (items.isEmpty()) state.remove(key);
        return false;
    }

    private void anchorCollapse(View block) {
        jump.cancel();
        scrollRequest++;
        pendingReveal = "";
        int blockTop = topInScroll(block) - scroll.getPaddingTop();
        if (scroll.getScrollY() > blockTop) scroll.scrollTo(0, blockTop);
    }

    private Button disclosureButton(int surface) {
        Button toggle = ui.button("", false);
        toggle.setTextSize(13);
        int inset = ui.dp(8);
        toggle.setBackground(new InsetDrawable(ui.touch(surface, 0, 8), 0, inset, 0, inset));
        toggle.setPaddingRelative(ui.dp(10), ui.dp(8), ui.dp(4), ui.dp(8));
        return toggle;
    }

    private void showDisclosure(Button toggle, boolean open, boolean code, String subject) {
        toggle.setText(text(code ? open ? R.string.code_collapse : R.string.code_expand
                : open ? R.string.collapse : R.string.expand));
        toggle.setContentDescription(text(open ? R.string.collapse_subject : R.string.expand_subject, subject));
        ui.endIcon(toggle, open ? OperatorUi.Icon.CHEVRON_UP : OperatorUi.Icon.CHEVRON_DOWN, ui.accent);
        toggle.setCompoundDrawablePadding(ui.dp(2));
    }

    private int topInScroll(View view) {
        int top = 0;
        while (view != scroll) {
            top += view.getTop();
            view = (View) view.getParent();
        }
        return top;
    }

    private StickyFooter addStickyFooter(LinearLayout block, View content, Button toggle, int top, int inset) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(WRAP, WRAP);
        params.gravity = Gravity.END;
        params.topMargin = ui.dp(top);
        params.bottomMargin = ui.dp(inset);
        params.setMarginEnd(ui.dp(inset));
        block.addView(toggle, params);
        return new StickyFooter(content, toggle);
    }

    private void updateScrollControls() {
        int viewportBottom = scroll.getScrollY() + scroll.getHeight() - scroll.getPaddingBottom() - ui.dp(4);
        int lift = 0;
        for (StickyFooter sticky : stickyFooters) {
            // Leave the collapse action of an expanded tool or code block tappable.
            int top = sticky.update(viewportBottom);
            if (top < viewportBottom && top + sticky.toggle.getHeight() > viewportBottom - ui.dp(52)) {
                lift = Math.max(lift, viewportBottom - top);
            }
        }
        boolean show = !nearBottom() && scroll.getHeight() >= ui.dp(56) + lift;
        if (show != (latest.getVisibility() == VISIBLE)) {
            latest.setVisibility(show ? VISIBLE : INVISIBLE);
            if (show && OperatorUi.animationsEnabled()) {
                latest.setAlpha(0.35f);
                latest.animate().alpha(1).setDuration(140).start();
            }
        }
        latest.setTranslationY(-lift);
    }

    private final class StickyFooter implements View.OnAttachStateChangeListener {
        private final View content;
        private final Button toggle;
        private boolean expanded;

        StickyFooter(View content, Button toggle) {
            this.content = content;
            this.toggle = toggle;
            // Keep the same native button above the code without covering the rest of the row.
            toggle.setElevation(0);
            toggle.setOutlineProvider(null);
            toggle.setTranslationZ(1);
            toggle.addOnAttachStateChangeListener(this);
        }

        void setExpanded(boolean open) {
            expanded = open;
            if (open) {
                if (toggle.isAttachedToWindow()) stickyFooters.add(this);
            } else {
                stickyFooters.remove(this);
                toggle.setTranslationY(0);
            }
        }

        int update(int viewportBottom) {
            int top = topInScroll(toggle);
            int distance = viewportBottom - top - toggle.getHeight();
            int limit = content.getTop() - toggle.getTop();
            int offset = Math.min(0, Math.max(distance, limit));
            toggle.setTranslationY(offset);
            return top + offset;
        }

        @Override
        public void onViewAttachedToWindow(View view) {
            if (expanded) stickyFooters.add(this);
        }

        @Override
        public void onViewDetachedFromWindow(View view) {
            stickyFooters.remove(this);
        }
    }

    private View codeBlock(String value, boolean diff) {
        TextView content = codeText(value);
        if (diff) content.setText(colorDiff(value));
        HorizontalScrollView scroller = codeScroller(content);
        scroller.setBackground(ui.shape(ui.code, 0, 8));
        scroller.setClipToOutline(true);
        return scroller;
    }

    private TextView codeText(String value) {
        TextView content = selectable(value, 13, ui.text);
        content.setTypeface(Typeface.MONOSPACE);
        content.setHorizontallyScrolling(true);
        content.setLineSpacing(ui.dp(2), 1);
        content.setHighlightColor(ui.tinted);
        ui.pad(content, 14, 11, 14, 11);
        return content;
    }

    private HorizontalScrollView codeScroller(TextView content) {
        HorizontalScrollView scroller = new HorizontalScrollView(ui.context);
        scroller.setFillViewport(true);
        scroller.addView(content, new HorizontalScrollView.LayoutParams(WRAP, WRAP, Gravity.TOP));
        return scroller;
    }

    private CharSequence colorDiff(String value) {
        SpannableStringBuilder result = new SpannableStringBuilder(value);
        for (int start = 0; start < value.length();) {
            int nextLine = value.indexOf('\n', start);
            int end = nextLine < 0 ? value.length() : nextLine + 1;
            int color = 0;
            switch (value.charAt(start)) {
                case '+': color = ui.success; break;
                case '-': color = ui.error; break;
                case '@': color = ui.accent; break;
                default: break;
            }
            if (color != 0) {
                result.setSpan(new ForegroundColorSpan(color), start, end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            }
            start = end;
        }
        return result;
    }

    private static String joinLines(String first, String second) {
        if (second.isEmpty()) return first;
        return first.isEmpty() ? second : first + "\n" + second;
    }
}
