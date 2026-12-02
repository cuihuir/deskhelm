package io.deskhelm.android;

import static io.deskhelm.android.MainActivity.capability;
import static io.deskhelm.android.MainActivity.liveTicket;
import static io.deskhelm.android.MainActivity.word;
import static io.deskhelm.android.OperatorUi.MATCH;
import static io.deskhelm.android.OperatorUi.WRAP;
import static io.deskhelm.android.OperatorUi.array;
import static io.deskhelm.android.OperatorUi.first;
import static io.deskhelm.android.OperatorUi.put;
import static io.deskhelm.android.OperatorUi.string;

import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.text.InputType;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextUtils;
import android.text.style.ForegroundColorSpan;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONObject;

final class TranscriptView {
    private static final int MAX_ANSWER_CHARS = 4096;

    interface Actions {
        boolean canRespond(String key, String epoch, String approvalId, boolean question);
        void respond(String kind, String key, String epoch, String approvalId, JSONObject answers);
        AnswerDraft draft(String sessionKey, String questionKey, int defaultChoice);
    }

    static final class AnswerDraft {
        int choice;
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
        final String signature;
        final Runnable sync;

        Node(View view, String signature, Runnable sync) {
            this.view = view;
            this.signature = signature;
            this.sync = sync;
        }
    }

    final ScrollView scroll;
    private final OperatorUi ui;
    private final Actions actions;
    private final LinearLayout list;
    private final Map<String, Node> nodes = new HashMap<>();
    private final Map<String, Set<String>> expandedTools = new HashMap<>();
    private String showingKey = "";
    private String showingEpoch = "";
    private int scrollRequest;

    TranscriptView(OperatorUi ui, Actions actions) {
        this.ui = ui;
        this.actions = actions;
        list = ui.column();
        ui.pad(list, 16, 0, 16, 16);
        scroll = ui.scroll(list);
        scroll.setClipToPadding(false);
    }

    Position position() {
        int y = scroll.getScrollY();
        return new Position(y, list.getHeight() - scroll.getHeight() - y <= ui.dp(72));
    }

    void render(String key, String epoch, JSONObject session, JSONArray items, JSONObject snapshot,
                Position restore, boolean selected) {
        boolean switched = !key.equals(showingKey) || !epoch.equals(showingEpoch);
        Position prior = switched ? restore : position();
        if (switched) {
            list.removeAllViews();
            nodes.clear();
            showingKey = key;
            showingEpoch = epoch;
        }
        expandedTools.keySet().removeIf(sessionKey -> MainActivity.findSession(snapshot, sessionKey) == null);
        Map<String, JSONObject> wanted = new LinkedHashMap<>();
        if (session == null) {
            wanted.put("empty", message(selected ? "这个会话已结束。请从会话列表选择活动会话。" : "选择会话以查看最近活动。"));
        } else {
            wanted.put("recent", message("最近活动"));
            Set<String> represented = new HashSet<>();
            for (int index = 0; index < items.length(); index++) {
                JSONObject item = items.optJSONObject(index);
                String id = string(item, "id");
                if (id.isEmpty()) continue;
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
                wanted.put("attention", message("Agent 在等待批准。请在 Agent 自己的界面里处理。"));
            }
            if (wanted.size() == 1) wanted.put("empty", message("还没有新的活动。"));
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
        for (Map.Entry<String, JSONObject> entry : wanted.entrySet()) {
            String id = entry.getKey();
            JSONObject item = entry.getValue();
            String approvalId = string(item, "approval_id");
            JSONObject ticket = approvalId.isEmpty() ? null : liveTicket(session, approvalId);
            boolean expanded = expandedTools.containsKey(key) && expandedTools.get(key).contains(id);
            String signature = item.toString() + '\n' + ticket + ':' + expanded
                    + ':' + capability(session, "user_input") + ':' + capability(session, "approvals");
            Node node = nodes.get(id);
            if (node == null || !node.signature.equals(signature)) {
                if (node != null) list.removeView(node.view);
                node = create(id, item, session, ticket, snapshot, signature, expanded);
                nodes.put(id, node);
                LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(MATCH, WRAP);
                params.topMargin = ui.dp("recent".equals(id) ? 8 : 12);
                list.addView(node.view, index, params);
                changed = true;
            } else if (list.getChildAt(index) != node.view) {
                list.removeView(node.view);
                list.addView(node.view, index);
                changed = true;
            }
            if (node.sync != null) node.sync.run();
            index++;
        }
        if (changed) restore(prior);
    }

    private void restore(Position position) {
        int request = ++scrollRequest;
        scroll.post(() -> {
            if (request != scrollRequest) return;
            int y = position == null || position.follow ? list.getHeight() : position.scrollY;
            scroll.scrollTo(0, y);
        });
    }

    private static JSONObject message(String value) {
        return put(new JSONObject(), "text", value);
    }

    private Node create(String id, JSONObject item, JSONObject session, JSONObject ticket,
                        JSONObject snapshot, String signature, boolean expanded) {
        switch (string(item, "type")) {
            case "message":
                return new Node(messageView(item), signature, null);
            case "tool":
                return new Node(tool(id, item, snapshot, expanded), signature, null);
            case "approval":
                return approval(item, session, ticket, snapshot, signature);
            case "input":
                return question(item, session, ticket, snapshot, signature);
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

    private View messageView(JSONObject item) {
        String role = string(item, "role");
        String body = first(string(item, "text"), item.optBoolean("streaming") ? "正在回复…" : "");
        if ("system".equals(role)) return selectable(body, 14, ui.secondary);
        LinearLayout block = ui.column();
        boolean user = "user".equals(role);
        if (user) {
            block.setBackground(ui.shape(ui.raised, 0, 12));
            ui.pad(block, 12, 9, 12, 10);
        }
        ui.add(block, ui.heading(user ? "你" : "Agent", 14), 0);
        TextView text = selectable(body, 16, ui.text);
        text.setLineSpacing(ui.dp(3), 1);
        ui.add(block, text, 3);
        return block;
    }

    private View tool(String id, JSONObject item, JSONObject snapshot, boolean expanded) {
        LinearLayout block = card(ui.surface);
        String kind = string(item, "kind");
        String status = string(item, "status");
        String state = word(snapshot, "tool_status", status, status);
        if ("failed".equals(status) && item.opt("exit_code") instanceof Number) {
            state = word(snapshot, "tool_status", "exit", "退出码 {code}")
                    .replace("{code}", item.opt("exit_code").toString());
        }

        String name = word(snapshot, "tool", kind, first(kind, "工具"));
        String title = string(item, "title");
        String output = string(item, "output");
        Button toggle = ui.button(expanded ? "收起" : "展开", false);
        toggle.setContentDescription((expanded ? "收起" : "展开") + name);
        LinearLayout header = ui.row();
        LinearLayout labels = ui.column();
        ui.add(labels, ui.heading(name, 15), 0);
        ui.add(labels, ui.label(state, 13, "failed".equals(status) ? ui.error : ui.secondary), 1);
        if (!expanded && !title.isEmpty()) {
            TextView excerpt = ui.label(title, 13, ui.secondary);
            excerpt.setTypeface(Typeface.MONOSPACE);
            excerpt.setMaxLines(1);
            excerpt.setEllipsize(TextUtils.TruncateAt.END);
            ui.add(labels, excerpt, 2);
        }
        header.addView(labels, new LinearLayout.LayoutParams(0, WRAP, 1));
        ui.action(header, toggle, 8);
        block.addView(header);
        if (expanded) {
            if (!title.isEmpty()) ui.add(block, codeBlock(title, false), 8);
            if (item.optBoolean("truncated")) {
                ui.add(block, ui.label("前面的输出已省略。", 13, ui.secondary), 6);
            }
            if (output.isEmpty()) {
                ui.add(block, ui.label("运行中".equals(state) ? "还没有输出" : "没有输出", 13, ui.secondary), 6);
            } else {
                ui.add(block, codeBlock(output, "file_change".equals(kind) || output.startsWith("diff --git ")), 8);
            }
        }
        String key = showingKey;
        toggle.setOnClickListener(view -> {
            Set<String> expansions = expandedTools.computeIfAbsent(key, ignored -> new HashSet<>());
            if (!expansions.remove(id)) expansions.add(id);
            if (expansions.isEmpty()) expandedTools.remove(key);
            Node old = nodes.get(id);
            if (old == null || old.view != block) return;
            int index = list.indexOfChild(block);
            int top = block.getTop() - scroll.getScrollY();
            list.removeView(block);
            Node changed = new Node(tool(id, item, snapshot, !expanded), "", null);
            nodes.put(id, changed);
            list.addView(changed.view, index, block.getLayoutParams());
            scroll.post(() -> {
                if (nodes.get(id) == changed) scroll.scrollTo(0, changed.view.getTop() - top);
            });
        });
        return block;
    }

    private Node approval(JSONObject item, JSONObject session, JSONObject ticket, JSONObject snapshot, String signature) {
        String id = string(item, "approval_id");
        LinearLayout card = card(ticket == null ? ui.surface : ui.tinted);
        ui.add(card, ui.heading(ticket == null ? "批准请求" : "需要批准", 16), 0);
        String summary = first(string(item, "summary"), "Agent 请求执行一个操作");
        ui.add(card, selectable(summary, 15, ui.text), 4);
        String detail = string(item, "detail");
        if (!detail.isEmpty()) ui.add(card, codeBlock(detail, false), 10);
        boolean answerable = ticket != null && ticket.optBoolean("answerable")
                && "answerable".equals(capability(session, "approvals"));
        if (!answerable) {
            String state = ticket == null ? resolution(item, snapshot, false) : "请在 Agent 自己的界面里处理。";
            ui.add(card, ui.label(state, 14, ui.secondary), 6);
            return new Node(card, signature, null);
        }
        LinearLayout row = ui.row();
        Button approve = ui.button("批准", true);
        Button reject = ui.button("拒绝", false);
        ui.action(row, approve, 0);
        ui.action(row, reject, 8);
        ui.add(card, row, 10);
        String key = showingKey;
        String epoch = showingEpoch;
        approve.setOnClickListener(view -> actions.respond("approve", key, epoch, id, null));
        reject.setOnClickListener(view -> actions.respond("reject", key, epoch, id, null));
        return new Node(card, signature, () -> {
            boolean enabled = actions.canRespond(key, epoch, id, false);
            ui.enable(approve, enabled);
            ui.enable(reject, enabled);
        });
    }

    private Node question(JSONObject item, JSONObject session, JSONObject ticket, JSONObject snapshot, String signature) {
        String id = string(item, "approval_id");
        LinearLayout card = card(ticket == null ? ui.surface : ui.tinted);
        ui.add(card, ui.heading(ticket == null ? "Agent 的提问" : "Agent 在提问", 16), 0);
        JSONArray questions = array(item, "questions");
        if (questions.length() == 0) {
            String summary = string(item, "prompt");
            String detail = string(item, "detail");
            if (!summary.isEmpty()) ui.add(card, selectable(summary, 15, ui.text), 4);
            if (!detail.isEmpty()) ui.add(card, codeBlock(detail, false), 8);
        }
        boolean answerable = ticket != null && ticket.optBoolean("answerable") && questions.length() > 0
                && "answerable".equals(capability(session, "user_input"));
        for (int index = 0; index < questions.length(); index++) {
            JSONObject question = questions.optJSONObject(index);
            if (question == null || question.optBoolean("secret") || string(question, "id").isEmpty()) {
                answerable = false;
                break;
            }
        }
        if (!answerable) {
            for (int index = 0; index < questions.length(); index++) {
                JSONObject question = questions.optJSONObject(index);
                String questionId = string(question, "id");
                if (questionId.isEmpty()) continue;
                ui.add(card, ui.heading(questionTitle(question), 15), 8);
                JSONArray answers = array(item.optJSONObject("answers"), questionId);
                if (answers.length() > 0 && !question.optBoolean("secret")) {
                    List<String> text = new ArrayList<>();
                    for (int entry = 0; entry < answers.length(); entry++) text.add(answers.optString(entry));
                    ui.add(card, selectable("回答：" + TextUtils.join("；", text), 15, ui.text), 4);
                }
            }
            String state = ticket == null ? resolution(item, snapshot, true) : "请在 Agent 自己的界面里回答。";
            ui.add(card, ui.label(state, 14, ui.secondary), 8);
            return new Node(card, signature, null);
        }

        String key = showingKey;
        String epoch = showingEpoch;
        Button submit = ui.button("提交回答", true);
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
        return new Node(card, signature, sync);
    }

    private final class QuestionField {
        final LinearLayout root;
        final EditText text;
        final AnswerDraft draft;
        final JSONArray options;
        final String id;

        QuestionField(JSONObject question, String key, String approvalId, Runnable sync) {
            root = ui.column();
            id = string(question, "id");
            options = array(question, "options");
            boolean other = question.optBoolean("other") || options.length() == 0;
            draft = actions.draft(key, approvalId + "\u001f" + id, options.length() == 0 ? -1 : 0);
            if (draft.choice >= options.length() || (draft.choice < 0 && !other)) {
                draft.choice = options.length() > 0 ? 0 : -1;
            }
            String title = questionTitle(question);
            ui.add(root, ui.heading(title, 15), 0);

            if (other) {
                text = ui.editor(options.length() > 0 ? "输入其他回答" : "输入回答", 2 * MAX_ANSWER_CHARS);
                text.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
                text.setImeOptions(EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
                text.setMaxLines(4);
                text.setMinHeight(ui.dp(48));
                text.setContentDescription(title + "，输入回答");
                text.setText(draft.text);
                text.setVisibility(draft.choice < 0 ? View.VISIBLE : View.GONE);
                MainActivity.watch(text, () -> {
                    draft.text = text.getText().toString();
                    sync.run();
                });
            } else {
                text = null;
            }
            if (options.length() > 0) {
                RadioGroup group = new RadioGroup(ui.context);
                List<Integer> ids = new ArrayList<>();
                for (int index = 0; index < options.length(); index++) {
                    JSONObject option = options.optJSONObject(index);
                    ids.add(addOption(group, joinLines(string(option, "label"), string(option, "description"))));
                }
                if (other) ids.add(addOption(group, "其他回答"));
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

        private int addOption(RadioGroup group, String title) {
            RadioButton button = new RadioButton(ui.context);
            button.setId(View.generateViewId());
            button.setSaveEnabled(false);
            button.setMinHeight(ui.dp(48));
            button.setTextSize(15);
            button.setTextColor(ui.text);
            button.setText(title);
            button.setButtonTintList(ColorStateList.valueOf(ui.accent));
            group.addView(button, new RadioGroup.LayoutParams(MATCH, WRAP));
            return button.getId();
        }

        String answer() {
            return draft.choice < 0 ? draft.text.trim()
                    : string(options.optJSONObject(draft.choice), "label");
        }
    }

    private static JSONObject collect(List<QuestionField> fields) {
        if (fields.isEmpty()) return null;
        JSONObject answers = new JSONObject();
        for (QuestionField field : fields) {
            String answer = field.answer();
            if (!MainActivity.hasText(answer) || answer.codePointCount(0, answer.length()) > MAX_ANSWER_CHARS) {
                return null;
            }
            put(answers, field.id, new JSONArray().put(answer));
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
        String result = word(snapshot, "resolution", resolution, "等待状态更新");
        return item.optBoolean("uncertain")
                ? result + "，" + word(snapshot, "resolution", "uncertain", "结果未知")
                : result;
    }

    private LinearLayout card(int background) {
        LinearLayout card = ui.column();
        card.setBackground(ui.shape(background, ui.outline, 12));
        ui.pad(card, 12, 10, 12, 10);
        return card;
    }

    private TextView selectable(String value, int size, int color) {
        TextView text = ui.label(value, size, color);
        text.setTextIsSelectable(true);
        return text;
    }

    private View codeBlock(String value, boolean diff) {
        TextView content = selectable(value, 13, ui.text);
        content.setTypeface(Typeface.MONOSPACE);
        content.setHorizontallyScrolling(true);
        ui.pad(content, 10, 9, 10, 9);
        if (diff) content.setText(colorDiff(value));
        HorizontalScrollView scroller = new HorizontalScrollView(ui.context);
        scroller.setFillViewport(true);
        scroller.setBackground(ui.shape(ui.code, 0, 8));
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
