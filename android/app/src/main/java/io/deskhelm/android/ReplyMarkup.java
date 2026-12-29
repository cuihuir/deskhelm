package io.deskhelm.android;

import static io.deskhelm.android.Language.text;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** A bounded Markdown subset for completed assistant messages. */
final class ReplyMarkup {
    private static final int MAX_CHARS = 65_536;
    private static final int MAX_LINES = 1_024;
    private static final int MAX_BLOCKS = 128;
    private static final int MAX_INLINE = 256;
    private static final int MAX_LINK = 2_048;
    private static final int MAX_TABLE_COLUMNS = 6;
    private static final int MAX_TABLE_ROWS = 16;
    private static final int MAX_TABLES = 3;
    private static final Pattern FENCE = Pattern.compile("^ {0,3}(`{3,}|~{3,})(.*)$");
    private static final Pattern HEADING = Pattern.compile("^ {0,3}(#{1,6})[ \t]+(.*)$");
    private static final Pattern QUOTE = Pattern.compile("^ {0,3}>[ \t]?(.*)$");
    private static final Pattern ITEM = Pattern.compile("^( {0,3})([-+*]|[0-9]{1,9}[.)])[ \t]+(.*)$");
    private static final Pattern TAG = Pattern.compile("<(/?)([A-Za-z][A-Za-z0-9-]*)(?=[ \t/>]|$)");
    private static final Pattern TABLE_RULE = Pattern.compile(":?-{3,}:?");
    private static final List<String> VOID_TAGS = Arrays.asList(
            "area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr");
    private static final String ESCAPABLE = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~";

    enum Kind { TEXT, HEADING, QUOTE, ITEM, CODE, LITERAL, TABLE }

    record Block(Kind kind, String text, int level, String marker, List<List<String>> rows) {
        Block(Kind kind, String text) {
            this(kind, text, 0, "", Collections.emptyList());
        }
    }

    enum Span { BOLD, ITALIC, BOLD_ITALIC, CODE, LINK, IMAGE }

    interface Inline {
        void text(String value);
        void span(Span kind, String value, String target);
    }

    private int remainingInline = MAX_INLINE;

    static List<Block> blocks(String text) {
        if (text.length() > MAX_CHARS) return Collections.singletonList(new Block(Kind.LITERAL, text));
        String[] lines = text.replace("\r\n", "\n").split("\n", MAX_LINES + 1);
        if (lines.length > MAX_LINES) return Collections.singletonList(new Block(Kind.LITERAL, text));
        List<Block> blocks = new ArrayList<>();
        StringBuilder paragraph = new StringBuilder();
        int tables = 0;
        for (int index = 0; index < lines.length; index++) {
            if (blocks.size() >= MAX_BLOCKS - 2) {
                flush(blocks, paragraph);
                blocks.add(new Block(Kind.LITERAL, join(lines, index, lines.length)));
                break;
            }
            String line = lines[index];
            Matcher quote = QUOTE.matcher(line);
            Matcher item = ITEM.matcher(line);
            boolean quoted = quote.matches();
            boolean indented = line.startsWith("    ") || line.startsWith("\t");
            boolean listed = !indented && item.matches();
            String fenceLine = quoted ? quote.group(1) : listed ? item.group(3) : line;
            Matcher fence = FENCE.matcher(fenceLine);
            if (fence.matches() && (fence.group(1).charAt(0) == '~' || fence.group(2).indexOf('`') < 0)) {
                flush(blocks, paragraph);
                String opening = fence.group(1);
                StringBuilder code = new StringBuilder();
                int end = index + 1;
                for (; end < lines.length; end++) {
                    String row = lines[end];
                    if (quoted) {
                        Matcher continuation = QUOTE.matcher(row);
                        if (!continuation.matches()) break;
                        row = continuation.group(1);
                    }
                    if (closesFence(row, opening)) {
                        end++;
                        break;
                    }
                    if (end > index + 1) code.append('\n');
                    code.append(row);
                }
                blocks.add(new Block(Kind.CODE, code.toString()));
                index = end - 1;
                continue;
            }
            String html = htmlStart(line);
            if (html != null) {
                flush(blocks, paragraph);
                int end = htmlBlockEnd(lines, index, html);
                blocks.add(new Block(Kind.LITERAL, join(lines, index, end)));
                index = end - 1;
                continue;
            }
            Matcher heading = HEADING.matcher(line);
            if (line.trim().isEmpty()) {
                flush(blocks, paragraph);
            } else if (heading.matches()) {
                flush(blocks, paragraph);
                String title = trimHeading(heading.group(2));
                blocks.add(new Block(Kind.HEADING, title, heading.group(1).length(), "", Collections.emptyList()));
            } else if (quoted) {
                flush(blocks, paragraph);
                blocks.add(new Block(Kind.QUOTE, quote.group(1)));
            } else if (listed) {
                flush(blocks, paragraph);
                String marker = item.group(2);
                blocks.add(new Block(Kind.ITEM, item.group(3),
                        item.group(1).length() / 2,
                        marker.length() == 1 ? "•" : marker, Collections.emptyList()));
            } else if (indented) {
                flush(blocks, paragraph);
                int end = index;
                StringBuilder code = new StringBuilder();
                while (end < lines.length) {
                    String row = lines[end];
                    int indent = row.startsWith("\t") ? 1 : row.startsWith("    ") ? 4 : 0;
                    if (indent == 0) break;
                    if (end > index) code.append('\n');
                    code.append(row, indent, row.length());
                    end++;
                }
                blocks.add(new Block(Kind.CODE, code.toString()));
                index = end - 1;
            } else {
                List<String> columns = cells(line);
                if (tables < MAX_TABLES && index + 1 < lines.length && isTable(columns, lines[index + 1])) {
                    tables++;
                    flush(blocks, paragraph);
                    List<List<String>> rows = new ArrayList<>();
                    rows.add(columns);
                    int end = index + 2;
                    while (end < lines.length && rows.size() < MAX_TABLE_ROWS) {
                        List<String> row = cells(lines[end]);
                        if (row.size() != columns.size()) break;
                        rows.add(row);
                        end++;
                    }
                    blocks.add(new Block(Kind.TABLE, "", 0, "", rows));
                    index = end - 1;
                } else {
                    if (paragraph.length() > 0) paragraph.append('\n');
                    paragraph.append(line);
                }
            }
        }
        flush(blocks, paragraph);
        return blocks;
    }

    private static String trimHeading(String title) {
        int end = title.length();
        int last = end;
        while (last > 0 && Character.isWhitespace(title.charAt(last - 1))) last--;
        int hash = last;
        while (hash > 0 && title.charAt(hash - 1) == '#') hash--;
        if (hash == last || hash == 0 || !Character.isWhitespace(title.charAt(hash - 1))) return title;
        return title.substring(0, hash).trim();
    }

    private static boolean closesFence(String line, String opening) {
        int indent = run(line, 0, ' ');
        if (!line.startsWith(opening, indent)) return false;
        return line.substring(indent + run(line, indent, opening.charAt(0))).trim().isEmpty();
    }

    private static void flush(List<Block> blocks, StringBuilder paragraph) {
        if (paragraph.length() == 0) return;
        blocks.add(new Block(Kind.TEXT, paragraph.toString()));
        paragraph.setLength(0);
    }

    private static String join(String[] lines, int start, int end) {
        StringBuilder text = new StringBuilder();
        for (int index = start; index < end; index++) {
            if (index > start) text.append('\n');
            text.append(lines[index]);
        }
        return text.toString();
    }

    // A closing marker, or the start column of a standalone tag or declaration.
    private static String htmlStart(String line) {
        for (int index = 0; index < line.length();) {
            char current = line.charAt(index);
            if (current == '\\' && index + 1 < line.length() && ESCAPABLE.indexOf(line.charAt(index + 1)) >= 0) {
                index += 2;
                continue;
            }
            if (current == '`') {
                int width = run(line, index, current);
                int end = closingCode(line, index + width, width);
                if (end < 0) return null;
                index = end + width;
                continue;
            }
            if (current == '<') {
                if (line.startsWith("<!--", index)) return "-->";
                if (line.startsWith("<![CDATA[", index)) return "]]>";
                if (line.startsWith("<?", index)) return "?>";
                if (line.startsWith("<!", index)) return ">" + index;
                Matcher tag = TAG.matcher(line).region(index, line.length());
                if (tag.lookingAt()) {
                    String name = tag.group(2).toLowerCase(Locale.ROOT);
                    int end = tagEnd(line, tag.end());
                    if (!tag.group(1).isEmpty() || VOID_TAGS.contains(name)
                            || end >= 1 && line.charAt(end - 1) == '/') return ">" + index;
                    return "</" + name;
                }
            }
            index++;
        }
        return null;
    }

    private static int tagEnd(String line, int start) {
        char quote = 0;
        for (int index = start; index < line.length(); index++) {
            char current = line.charAt(index);
            if (quote != 0) {
                if (quote == current) quote = 0;
            } else if (current == '\'' || current == '"') {
                quote = current;
            } else if (current == '>') {
                return index;
            }
        }
        return -1;
    }

    // Keep markup and its contents inert, including across blank lines.
    private static int htmlBlockEnd(String[] lines, int start, String close) {
        if (close.startsWith(">")) {
            int column = Integer.parseInt(close.substring(1));
            char quote = 0;
            for (int index = start; index < lines.length; index++, column = 0) {
                String line = lines[index];
                for (; column < line.length(); column++) {
                    char current = line.charAt(column);
                    if (quote != 0) {
                        if (quote == current) quote = 0;
                    } else if (current == '\'' || current == '"') {
                        quote = current;
                    } else if (current == '>') {
                        return index + 1;
                    }
                }
            }
            return lines.length;
        }
        if (!close.startsWith("</")) {
            for (int index = start; index < lines.length; index++) {
                if (lines[index].contains(close)) return index + 1;
            }
            return lines.length;
        }
        String name = close.substring(2);
        int depth = 0;
        for (int index = start; index < lines.length; index++) {
            String line = lines[index];
            Matcher tags = TAG.matcher(line);
            int angle = -1;
            while (tags.find()) {
                if (!name.equalsIgnoreCase(tags.group(2))) continue;
                if (angle < tags.end()) {
                    angle = line.indexOf('>', tags.end());
                    if (angle < 0) angle = line.length();
                }
                if (!tags.group(1).isEmpty()) {
                    if (--depth == 0 && angle < line.length()) return index + 1;
                } else if (angle == line.length() || line.charAt(angle - 1) != '/') {
                    depth++;
                }
            }
        }
        return lines.length;
    }

    private static List<String> cells(String line) {
        if (line.indexOf('|') < 0 || line.indexOf('<') >= 0) return Collections.emptyList();
        String row = line.trim();
        List<String> cells = new ArrayList<>();
        int start = row.startsWith("|") ? 1 : 0;
        for (int index = start; index < row.length(); index++) {
            char current = row.charAt(index);
            if (current == '\\') {
                index++;
            } else if (current == '`') {
                int width = run(row, index, current);
                int end = closingCode(row, index + width, width);
                if (end < 0) return Collections.emptyList();
                index = end + width - 1;
            } else if (current == '|') {
                cells.add(row.substring(start, index).trim());
                if (cells.size() > MAX_TABLE_COLUMNS) return Collections.emptyList();
                start = index + 1;
            }
        }
        if (start < row.length()) cells.add(row.substring(start).trim());
        if (cells.size() < 2 || cells.size() > MAX_TABLE_COLUMNS) return Collections.emptyList();
        return cells;
    }

    private static boolean isTable(List<String> columns, String separator) {
        if (columns.isEmpty()) return false;
        List<String> rule = cells(separator);
        if (columns.size() != rule.size()) return false;
        for (String value : rule) if (!TABLE_RULE.matcher(value).matches()) return false;
        return true;
    }

    void inline(String line, Inline output) {
        int plain = 0;
        for (int index = 0; index < line.length() && remainingInline > 0;) {
            char current = line.charAt(index);
            if (current == '\\' && index + 1 < line.length() && ESCAPABLE.indexOf(line.charAt(index + 1)) >= 0) {
                appendText(line, plain, index, output);
                output.text(line.substring(index + 1, index + 2));
                index += 2;
                plain = index;
                continue;
            }
            if (current == '`') {
                int width = run(line, index, current);
                int start = index + width;
                int end = closingCode(line, start, width);
                if (end >= 0) {
                    appendText(line, plain, index, output);
                    String code = line.substring(start, end).replace('\n', ' ');
                    if (!code.trim().isEmpty() && code.startsWith(" ") && code.endsWith(" ")) {
                        code = code.substring(1, code.length() - 1);
                    }
                    emit(output, Span.CODE, code, "");
                    index = end + width;
                    plain = index;
                } else {
                    // A code span can exceed the supported look-ahead. Leave the
                    // rest of this block literal rather than interpreting content inside it.
                    break;
                }
                continue;
            }
            boolean image = line.startsWith("![", index);
            if (image || current == '[') {
                int start = index + (image ? 2 : 1);
                int end = find(line, "](", start, start + 512);
                if (end >= start && !containsTick(line, start, end)) {
                    int stop = destinationEnd(line, end + 2);
                    if (stop > end + 2 && !containsTick(line, end + 2, stop)) {
                        appendText(line, plain, index, output);
                        String label = line.substring(start, end);
                        String target = line.substring(end + 2, stop).trim();
                        if (target.startsWith("<") && target.endsWith(">")) {
                            target = target.substring(1, target.length() - 1);
                        }
                        if (image || safeLink(target)) {
                            emit(output, image ? Span.IMAGE : Span.LINK, label, target);
                        } else {
                            output.text(line.substring(index, stop + 1));
                        }
                        index = stop + 1;
                        plain = index;
                        continue;
                    }
                }
                if (image) {
                    index += 2;
                    continue;
                }
            }
            if (current == '*' || current == '_') {
                int width = run(line, index, current);
                int start = index + width;
                if (width <= 3 && start < line.length() && !Character.isWhitespace(line.charAt(start))
                        && (current != '_' || index == 0 || !Character.isLetterOrDigit(line.charAt(index - 1)))) {
                    int end = emphasisEnd(line, start, current, width);
                    if (end > start) {
                        appendText(line, plain, index, output);
                        Span style = width == 1 ? Span.ITALIC : width == 2 ? Span.BOLD : Span.BOLD_ITALIC;
                        emit(output, style, line.substring(start, end), "");
                        index = end + width;
                        plain = index;
                        continue;
                    }
                }
                index = start;
                continue;
            }
            boolean angle = current == '<';
            int start = angle ? index + 1 : index;
            if (linkPrefix(line, start) && linkBoundary(line, index)) {
                int end = angle ? find(line, ">", start, start + MAX_LINK) : bareEnd(line, start);
                if (end > start && !containsTick(line, start, end)) {
                    String target = line.substring(start, end);
                    if (safeLink(target)) {
                        appendText(line, plain, index, output);
                        emit(output, Span.LINK, target, target);
                        index = angle ? end + 1 : end;
                        plain = index;
                        continue;
                    }
                }
            }
            index++;
        }
        appendText(line, plain, line.length(), output);
    }

    private void emit(Inline output, Span kind, String value, String target) {
        remainingInline--;
        output.span(kind, value, target);
    }

    private static void appendText(String line, int start, int end, Inline output) {
        if (end > start) output.text(line.substring(start, end));
    }

    private static int run(String line, int start, char marker) {
        int end = start;
        while (end < line.length() && line.charAt(end) == marker) end++;
        return end - start;
    }

    private static int closingCode(String line, int start, int width) {
        int limit = Math.min(line.length(), start + MAX_LINK);
        for (int cursor = start; cursor < limit;) {
            if (line.charAt(cursor) == '`') {
                int found = run(line, cursor, '`');
                if (found == width) return cursor;
                cursor += found;
            } else {
                cursor++;
            }
        }
        return -1;
    }

    private static int emphasisEnd(String line, int start, char marker, int width) {
        int limit = Math.min(line.length(), start + 512);
        for (int cursor = start; cursor < limit;) {
            char current = line.charAt(cursor);
            if (current == '`') return -1;
            if (current == '\\') {
                cursor += 2;
            } else if (current == marker) {
                int found = run(line, cursor, marker);
                int after = cursor + found;
                if (found == width && !Character.isWhitespace(line.charAt(cursor - 1))
                        && (marker != '_' || after == line.length() || !Character.isLetterOrDigit(line.charAt(after)))) {
                    return cursor;
                }
                cursor = after;
            } else {
                cursor++;
            }
        }
        return -1;
    }

    private static int find(String line, String marker, int start, int limit) {
        for (int cursor = start; cursor < Math.min(line.length(), limit); cursor++) {
            if (line.charAt(cursor) == '\\') cursor++;
            else if (line.startsWith(marker, cursor)) return cursor;
        }
        return -1;
    }

    private static boolean containsTick(String line, int start, int end) {
        for (int index = start; index < end; index++) {
            if (line.charAt(index) == '`') return true;
        }
        return false;
    }

    private static int destinationEnd(String line, int start) {
        int depth = 0;
        for (int index = start; index < Math.min(line.length(), start + MAX_LINK); index++) {
            char current = line.charAt(index);
            if (current == '(') depth++;
            if (current == ')' && depth-- == 0) return index;
        }
        return -1;
    }

    private static boolean linkBoundary(String line, int index) {
        if (index == 0) return true;
        char before = line.charAt(index - 1);
        return Character.isWhitespace(before) || "([{=\"'".indexOf(before) >= 0;
    }

    private static boolean linkPrefix(String line, int start) {
        return line.regionMatches(true, start, "https://", 0, 8)
                || line.regionMatches(true, start, "http://", 0, 7)
                || line.regionMatches(true, start, "mailto:", 0, 7);
    }

    private static int bareEnd(String line, int start) {
        int end = start;
        int parentheses = 0;
        while (end < line.length() && end - start <= MAX_LINK) {
            char current = line.charAt(end);
            if (Character.isWhitespace(current) || "<>\"`".indexOf(current) >= 0) break;
            if (current == '(') parentheses++;
            if (current == ')' && parentheses-- == 0) break;
            end++;
        }
        while (end > start && ".,;:!?]}".indexOf(line.charAt(end - 1)) >= 0) end--;
        return end;
    }

    static boolean safeLink(String target) {
        if (target.length() > MAX_LINK || !linkPrefix(target, 0)) return false;
        try {
            URI uri = new URI(target);
            if ("mailto".equalsIgnoreCase(uri.getScheme())) {
                String address = uri.getSchemeSpecificPart();
                return !address.isEmpty() && address.indexOf('\r') < 0 && address.indexOf('\n') < 0;
            }
            return uri.getHost() != null && uri.getUserInfo() == null;
        } catch (URISyntaxException exception) {
            return false;
        }
    }
}
