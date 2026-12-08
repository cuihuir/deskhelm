package io.deskhelm.android;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** The model controls need only a bounded slice of the operator catalog. */
final class SessionSettings {
    static final int RESPONSE_LIMIT = 256 * 1024 + 4096;
    private static final int MAX_MODELS = 40;
    private static final int MAX_EFFORTS = 8;

    final boolean available;
    final boolean modelsUnavailable;
    /** The agent applies a choice to the whole session and keeps it for new sessions. */
    final boolean savedByAgent;
    final String currentModel;
    final String currentEffort;
    final List<Model> models;

    static final class Model {
        final String id;
        final String name;
        final String defaultEffort;
        final List<String> efforts;

        Model(String id, String name, String defaultEffort, List<String> efforts) {
            this.id = id;
            this.name = name;
            this.defaultEffort = defaultEffort;
            this.efforts = Collections.unmodifiableList(efforts);
        }

        String preferredEffort(String current) {
            return efforts.contains(current) ? current : defaultEffort;
        }
    }

    private SessionSettings(boolean available, boolean modelsUnavailable, boolean savedByAgent, String currentModel,
                            String currentEffort, List<Model> models) {
        this.available = available;
        this.modelsUnavailable = modelsUnavailable;
        this.savedByAgent = savedByAgent;
        this.currentModel = currentModel;
        this.currentEffort = currentEffort;
        this.models = Collections.unmodifiableList(models);
    }

    static SessionSettings read(JSONObject value, String key) throws JSONException {
        if (!key.equals(OperatorProjection.target(value)) || !(value.opt("available") instanceof Boolean)) {
            throw invalid();
        }
        if (!value.getBoolean("available")) {
            return new SessionSettings(false, false, false, "", "", Collections.emptyList());
        }
        String currentModel = token(value, "model", 128, true);
        String currentEffort = token(value, "reasoning_effort", 64, true);
        JSONArray choices = value.getJSONArray("models");
        if (choices.length() > MAX_MODELS) throw invalid();
        List<Model> models = new ArrayList<>();
        for (int i = 0; i < choices.length(); i++) {
            JSONObject choice = choices.getJSONObject(i);
            String id = token(choice, "id", 128, false);
            String name = OperatorProjection.text(choice, "name");
            if (name.length() > 256 || name.codePoints().anyMatch(Character::isISOControl)) throw invalid();
            JSONArray levels = choice.getJSONArray("efforts");
            if (levels.length() > MAX_EFFORTS) throw invalid();
            List<String> efforts = new ArrayList<>();
            for (int j = 0; j < levels.length(); j++) {
                String effort = token(levels.getJSONObject(j), "id", 64, false);
                if (!efforts.contains(effort)) efforts.add(effort);
            }
            String defaultEffort = token(choice, "default_effort", 64, true);
            if (!defaultEffort.isEmpty() && !efforts.contains(defaultEffort)) throw invalid();
            if (models.stream().noneMatch(model -> model.id.equals(id))) {
                models.add(new Model(id, name.isEmpty() ? id : name, defaultEffort, efforts));
            }
        }
        return new SessionSettings(true, "unavailable".equals(value.opt("models_notice")),
                "vendor_default".equals(value.opt("settings_scope")), currentModel, currentEffort, models);
    }

    private static String token(JSONObject value, String field, int limit, boolean empty) throws JSONException {
        String text = OperatorProjection.text(value, field);
        if ((text.isEmpty() && !empty) || text.codePointCount(0, text.length()) > limit
                || text.codePoints().anyMatch(point -> Character.isWhitespace(point)
                || Character.isSpaceChar(point) || Character.isISOControl(point))) {
            throw invalid();
        }
        return text;
    }

    private static JSONException invalid() {
        return new JSONException("Invalid session settings catalog");
    }

    static long revision(JSONObject session) {
        Object value = session == null ? null : session.opt("catalog_rev");
        return value instanceof Integer || value instanceof Long ? ((Number) value).longValue() : 0;
    }

    static boolean supports(JSONObject session, String field) {
        JSONObject capabilities = session == null ? null : session.optJSONObject("capabilities");
        JSONArray fields = capabilities == null ? null : capabilities.optJSONArray("configure");
        if (fields == null) return false;
        for (int i = 0; i < fields.length(); i++) {
            if (field.equals(fields.opt(i))) return true;
        }
        return false;
    }

    String choiceLabel() {
        if (currentModel.isEmpty()) return "模型与推理强度";
        String name = currentModel;
        for (Model model : models) {
            if (currentModel.equals(model.id)) {
                name = model.name;
                break;
            }
        }
        return currentEffort.isEmpty() ? name : name + " · 推理" + effortLabel(currentEffort);
    }

    static String effortLabel(String effort) {
        switch (effort) {
            case "minimal": return "极低";
            case "none": return "无";
            case "low": return "低";
            case "medium": return "中";
            case "high": return "高";
            case "xhigh": return "很高";
            case "max": return "最高";
            default: return effort;
        }
    }
}
