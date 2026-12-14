package io.deskhelm.android;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.util.HashSet;
import java.util.Set;
import java.util.regex.Pattern;

/** Wire validation for the connected host's native-launch endpoints. */
final class OperatorLaunch {
    private static final int MAX_RESPONSE_BYTES = 32 * 1024;
    private static final Pattern EPOCH = Pattern.compile("[a-f0-9]{32}");
    private static final Pattern PROJECT = Pattern.compile("[A-Za-z0-9][A-Za-z0-9_-]{0,63}");
    private static final Pattern RESULT = Pattern.compile("[a-z][a-z0-9_]{0,63}");
    private static final Set<String> VENDORS = java.util.Collections.unmodifiableSet(
            new HashSet<>(java.util.Arrays.asList("codex", "claude", "grok")));
    private static final Set<String> FAILURES = java.util.Collections.unmodifiableSet(
            new HashSet<>(java.util.Arrays.asList("invalid_launch_request", "launch_disabled", "launch_not_allowed",
                    "launch_busy", "launch_epoch_changed", "launch_not_found", "launch_command_conflict",
                    "launch_directory_changed", "launch_directory_limit", "bridge_unavailable")));

    static final class Folder {
        final Folder parent;
        final String id;
        final String label;
        final int page;

        Folder(Folder parent, String id, String label, int page) {
            this.parent = parent;
            this.id = id;
            this.label = label;
            this.page = page;
        }

        String trail() {
            return parent == null ? label : parent.trail() + " / " + label;
        }

        String catalogPath(String epoch) {
            return "/api/launch/catalog?epoch=" + epoch + "&directory=" + id + "&page=" + page;
        }
    }

    static boolean validEpoch(String epoch) {
        return epoch != null && EPOCH.matcher(epoch).matches();
    }

    static boolean validTarget(String project, String vendor) {
        return project != null && PROJECT.matcher(project).matches() && VENDORS.contains(vendor);
    }

    static String receiptPath(String epoch, String id) {
        // Both components have already passed their ASCII identifier validation.
        return "/api/launch?epoch=" + epoch + "&command_id=" + id;
    }

    static final class Reply {
        final JSONObject body;
        final String failure;

        Reply(JSONObject body, String failure) {
            this.body = body;
            this.failure = failure;
        }

        boolean pending() {
            return body != null && "pending".equals(body.opt("status"));
        }
    }

    static Reply read(HttpURLConnection connection, String id, String project, String vendor,
                      String epoch, Folder folder)
            throws IOException, JSONException {
        int status = connection.getResponseCode();
        if (status == 401) return failure("unauthorized");
        if (!OperatorWire.hasMediaType(connection, "application/json")) throw new IOException();
        InputStream input = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
        if (input == null) throw new IOException();
        JSONObject body = OperatorWire.readObject(input, MAX_RESPONSE_BYTES);
        if (status >= 400 && FAILURES.contains(body.opt("error"))) return failure(body.getString("error"));
        if (id == null) {
            require(status == 200 && body.opt("enabled") instanceof Boolean
                    && validEpoch(OperatorProjection.text(body, "epoch")));
            if (folder != null) {
                require(epoch.equals(body.opt("epoch")) && folder.id.equals(body.opt("directory"))
                        && Integer.valueOf(folder.page).equals(body.opt("page")) && body.opt("more") instanceof Boolean);
            } else {
                require(!body.has("directory"));
            }
            catalogItems(body.getJSONArray("projects"), 32, PROJECT);
            catalogItems(body.getJSONArray("vendors"), VENDORS.size(), RESULT);
        } else {
            require(id.equals(body.opt("command_id"))
                    && RESULT.matcher(OperatorProjection.text(body, "code")).matches());
            String outcome = OperatorProjection.text(body, "status");
            require("pending".equals(outcome) ? status == 202 : status == 200);
            switch (outcome) {
                case "opened":
                    JSONObject session = body.getJSONObject("session");
                    String actualVendor = OperatorProjection.text(session, "agent_id");
                    String actualProject = OperatorProjection.text(session, "project_id");
                    String expected = folder != null && folder.parent != null ? folder.label : project;
                    require(expected.equals(actualProject) && vendor.equals(actualVendor));
                    OperatorProjection.target(session);
                    break;
                case "pending":
                case "failed":
                case "unknown":
                    require(body.has("session") && body.isNull("session"));
                    break;
                default:
                    throw new JSONException("Invalid launch receipt");
            }
        }
        return new Reply(body, null);
    }

    static Reply failure(String code) {
        return new Reply(null, code);
    }

    private static void catalogItems(JSONArray items, int limit, Pattern idPattern) throws JSONException {
        require(items.length() <= limit);
        Set<String> ids = new HashSet<>();
        for (int index = 0; index < items.length(); index++) {
            JSONObject item = items.getJSONObject(index);
            String id = OperatorProjection.text(item, "id");
            require(idPattern.matcher(id).matches() && ids.add(id));
            String label = OperatorProjection.identity(OperatorProjection.text(item, "label"));
            require(!label.contains("/") && !label.equals(".") && !label.equals(".."));
            if (item.has("browse")) require(item.opt("browse") instanceof Boolean);
        }
    }

    private static void require(boolean valid) throws JSONException {
        if (!valid) throw new JSONException("Invalid launch response");
    }
}
