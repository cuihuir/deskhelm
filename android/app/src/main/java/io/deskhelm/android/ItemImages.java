package io.deskhelm.android;

import android.view.View;
import android.widget.LinearLayout;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

final class ItemImages {
    private final OperatorUi ui;
    private final OperatorClient.SessionImages session;
    private final List<JSONObject> pending = new ArrayList<>();

    ItemImages(OperatorUi ui, OperatorClient.SessionImages session, JSONArray images) {
        this.ui = ui;
        this.session = session;
        if (images == null) return;
        for (int i = 0; i < Math.min(8, images.length()); i++) {
            JSONObject image = images.optJSONObject(i);
            if (OperatorWire.IMAGE_REF.matcher(OperatorUi.string(image, "ref")).matches()) pending.add(image);
        }
    }

    View inline(String alt, String target) {
        // 只有当前条目明确列出的引用可以走带凭据的连接，不能直接信任 Markdown。
        for (int i = 0; i < pending.size(); i++) {
            JSONObject image = pending.get(i);
            String ref = OperatorUi.string(image, "ref");
            if (target.equals("deskhelm-image:" + ref) && target.equals(image.opt("source"))) {
                pending.remove(i);
                return new SessionPreview(ui, OperatorUi.first(alt, OperatorUi.string(image, "name")), session, ref);
            }
        }
        return ImagePreview.create(ui, alt, target);
    }

    void appendRemaining(LinearLayout parent) {
        for (JSONObject image : pending) {
            ui.add(parent, new SessionPreview(ui, OperatorUi.string(image, "name"), session,
                    OperatorUi.string(image, "ref")), 6);
        }
    }
}
