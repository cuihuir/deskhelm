package io.deskhelm.android;

import static io.deskhelm.android.Language.text;
import static io.deskhelm.android.OperatorUi.WRAP;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Typeface;
import android.net.Uri;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextPaint;
import android.text.method.LinkMovementMethod;
import android.text.style.BackgroundColorSpan;
import android.text.style.ClickableSpan;
import android.text.style.StyleSpan;
import android.text.style.TypefaceSpan;
import android.view.Gravity;
import android.view.View;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.TableLayout;
import android.widget.TableRow;
import android.widget.TextView;
import android.widget.Toast;
import java.util.List;
import java.util.function.BiFunction;

final class ReplyView {
    private static final int MAX_IMAGES = 8;

    private final OperatorUi ui;
    private final ReplyMarkup markup = new ReplyMarkup();
    private int remainingImages = MAX_IMAGES;

    private final ItemImages images;

    private ReplyView(OperatorUi ui, ItemImages images) {
        this.images = images;
        this.ui = ui;
    }

    static void append(OperatorUi ui, LinearLayout parent, String value, BiFunction<String, Integer, View> codeBlock,
                       ItemImages images) {
        ReplyView reply = new ReplyView(ui, images);
        ReplyMarkup.Kind prior = null;
        int codeIndex = 0;
        for (ReplyMarkup.Block block : ReplyMarkup.blocks(value)) {
            int space = gap(prior, block.kind());
            switch (block.kind()) {
                case CODE:
                    ui.add(parent, codeBlock.apply(block.text(), codeIndex++), space);
                    break;
                case TABLE:
                    ui.add(parent, reply.table(block.rows()), space);
                    break;
                case LITERAL:
                    ui.add(parent, reply.label(block.text(), 16, false, ui.text), space);
                    break;
                case ITEM:
                    LinearLayout row = ui.row();
                    row.setGravity(Gravity.TOP);
                    row.setPaddingRelative(ui.dp(8 + 12 * block.level()), 0, 0, 0);
                    row.addView(reply.label(block.marker(), 16, false, ui.secondary),
                            new LinearLayout.LayoutParams(WRAP, WRAP));
                    LinearLayout item = ui.column();
                    item.setPaddingRelative(ui.dp(8), 0, 0, 0);
                    row.addView(item, new LinearLayout.LayoutParams(0, WRAP, 1));
                    reply.inline(item, block.text(), 16, false, ui.text, 0);
                    ui.add(parent, row, space);
                    break;
                case QUOTE:
                    LinearLayout quote = ui.column();
                    ui.pad(quote, 12, 4, 12, 4);
                    quote.setBackground(ui.shape(ui.surface, 0, 8));
                    reply.inline(quote, block.text(), 16, false, ui.secondary, 0);
                    ui.add(parent, quote, space);
                    break;
                case HEADING:
                    reply.inline(parent, block.text(), block.level() == 1 ? 22 : block.level() == 2 ? 20 : 17,
                            true, ui.text, space);
                    break;
                default:
                    reply.inline(parent, block.text(), 16, false, ui.text, space);
                    break;
            }
            prior = block.kind();
        }
    }

    private static int gap(ReplyMarkup.Kind prior, ReplyMarkup.Kind next) {
        if (prior == null) return 4;
        if (next == ReplyMarkup.Kind.HEADING) return 16;
        if (prior == ReplyMarkup.Kind.HEADING || prior == next && next == ReplyMarkup.Kind.ITEM) return 4;
        return 12;
    }

    private void inline(LinearLayout parent, String value, int size, boolean heading, int color, int gap) {
        InlineText inline = new InlineText(parent, size, heading, color, gap);
        markup.inline(value, inline);
        inline.flush();
    }

    private final class InlineText implements ReplyMarkup.Inline {
        private final LinearLayout parent;
        private final int size;
        private final boolean heading;
        private final int color;
        private SpannableStringBuilder value = new SpannableStringBuilder();
        private int gap;

        InlineText(LinearLayout parent, int size, boolean heading, int color, int gap) {
            this.parent = parent;
            this.size = size;
            this.heading = heading;
            this.color = color;
            this.gap = gap;
        }

        @Override
        public void text(String text) {
            value.append(text);
        }

        @Override
        public void span(ReplyMarkup.Span kind, String text, String target) {
            if (kind == ReplyMarkup.Span.IMAGE) {
                if (remainingImages > 0) {
                    remainingImages--;
                    flush();
                    ui.add(parent, images.inline(text, target), gap);
                    gap = 6;
                    return;
                }
                text = "![" + text + "](" + target + ")";
            }
            appendSpan(value, kind, text, target);
        }

        void flush() {
            if (value.length() == 0) return;
            ui.add(parent, label(value, size, heading, color), gap);
            value = new SpannableStringBuilder();
            gap = 6;
        }
    }

    private void appendSpan(SpannableStringBuilder value, ReplyMarkup.Span kind, String text, String target) {
        int start = value.length();
        value.append(text);
        if (text.isEmpty()) return;
        switch (kind) {
            case BOLD:
                setSpan(value, new StyleSpan(Typeface.BOLD), start);
                break;
            case ITALIC:
                setSpan(value, new StyleSpan(Typeface.ITALIC), start);
                break;
            case BOLD_ITALIC:
                setSpan(value, new StyleSpan(Typeface.BOLD_ITALIC), start);
                break;
            case CODE:
                setSpan(value, new TypefaceSpan("monospace"), start);
                setSpan(value, new BackgroundColorSpan(ui.code), start);
                break;
            case LINK:
                setSpan(value, new ReplyLink(target), start);
                break;
            default:
                break;
        }
    }

    private static void setSpan(SpannableStringBuilder value, Object span, int start) {
        value.setSpan(span, start, value.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
    }

    private TextView label(CharSequence value, int size, boolean heading, int color) {
        TextView label = heading ? ui.heading("", size) : ui.label("", size, color);
        label.setTextIsSelectable(true);
        label.setLineSpacing(ui.dp(4), 1);
        label.setHighlightColor(ui.tinted);
        label.setText(value);
        if (value instanceof Spanned
                && ((Spanned) value).getSpans(0, value.length(), ReplyLink.class).length > 0) {
            label.setMovementMethod(LinkMovementMethod.getInstance());
        }
        return label;
    }

    private final class ReplyLink extends ClickableSpan {
        private final String target;

        ReplyLink(String target) {
            this.target = target;
        }

        @Override
        public void updateDrawState(TextPaint paint) {
            paint.setColor(ui.accent);
            paint.setUnderlineText(true);
        }

        @Override
        public void onClick(View view) {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(target));
            intent.addCategory(Intent.CATEGORY_BROWSABLE);
            try {
                view.getContext().startActivity(intent);
            } catch (ActivityNotFoundException | SecurityException exception) {
                Toast.makeText(view.getContext(), text(R.string.link_no_app), Toast.LENGTH_SHORT).show();
            }
        }
    }

    private View table(List<List<String>> rows) {
        HorizontalScrollView scroll = new HorizontalScrollView(ui.context);
        scroll.setFillViewport(true);
        scroll.setBackground(ui.shape(ui.surface, 0, 8));
        scroll.setClipToOutline(true);
        TableLayout table = new TableLayout(ui.context);
        table.setStretchAllColumns(true);
        for (int index = 0; index < rows.size(); index++) {
            boolean header = index == 0;
            TableRow row = new TableRow(ui.context);
            if (header) row.setBackgroundColor(ui.raised);
            for (String cell : rows.get(index)) {
                SpannableStringBuilder body = new SpannableStringBuilder();
                markup.inline(cell, new ReplyMarkup.Inline() {
                    @Override
                    public void text(String text) {
                        body.append(text);
                    }

                    @Override
                    public void span(ReplyMarkup.Span kind, String text, String target) {
                        if (kind == ReplyMarkup.Span.IMAGE) body.append("![" + text + "](" + target + ")");
                        else appendSpan(body, kind, text, target);
                    }
                });
                TextView label = label(body, 14, header, ui.text);
                label.setMinWidth(ui.dp(96));
                label.setMaxWidth(ui.dp(220));
                ui.pad(label, 12, 7, 12, 7);
                row.addView(label, new TableRow.LayoutParams(WRAP, WRAP));
            }
            if (!header) table.addView(ui.divider());
            table.addView(row);
        }
        scroll.addView(table, new HorizontalScrollView.LayoutParams(WRAP, WRAP));
        return scroll;
    }
}
