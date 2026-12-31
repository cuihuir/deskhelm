package io.deskhelm.android;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.xml.parsers.DocumentBuilderFactory;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

/** Both languages carry the same texts, and the sources carry none of their own (ADR 0082). */
public final class LanguageChecks {
    private static final Pattern PLACEHOLDER = Pattern.compile("%(?:\\d+\\$)?[-#+ 0,(]*\\d*(?:\\.\\d+)?[a-zA-Z%]|\\{\\w+\\}");
    // Han, and the punctuation and full-width forms only Chinese text uses.
    private static final Pattern CHINESE = Pattern.compile("[\\p{IsHan}\\u3000-\\u303f\\uff00-\\uffef]");
    // Comments are matched first, so a quote inside one never starts a literal.
    private static final Pattern TOKEN = Pattern.compile(
            "//[^\\n]*|/\\*.*?\\*/|\"\"\".*?\"\"\"|\"(?:\\\\.|[^\"\\\\\\n])*\"|'(?:\\\\.|[^'\\\\\\n])+'", Pattern.DOTALL);
    private static final Pattern ESCAPE = Pattern.compile("\\\\u+([0-9a-fA-F]{4})");

    public static void main(String[] args) throws Exception {
        checkScanner();
        Path main = Path.of(args[0]);
        Map<String, List<String>> english = texts(main.resolve("res/values/strings.xml"));
        Map<String, List<String>> chinese = texts(main.resolve("res/values-zh/strings.xml"));
        List<String> problems = new ArrayList<>();
        for (String key : english.keySet()) if (!chinese.containsKey(key)) problems.add("no Chinese text: " + key);
        for (String key : chinese.keySet()) if (!english.containsKey(key)) problems.add("no English text: " + key);
        for (Map.Entry<String, List<String>> entry : english.entrySet()) {
            String key = entry.getKey();
            List<String> all = new ArrayList<>(entry.getValue());
            for (String text : all) {
                if (CHINESE.matcher(text).find()) problems.add("Chinese in the English text: " + key);
            }
            all.addAll(chinese.getOrDefault(key, List.of()));
            // Quantities differ between languages, but each must show the same values.
            if (all.stream().map(LanguageChecks::placeholders).distinct().count() != 1) {
                problems.add("placeholders differ: " + key);
            }
            if (all.stream().anyMatch(String::isBlank)) problems.add("empty text: " + key);
        }
        try (Stream<Path> files = Files.walk(main.resolve("java"))) {
            for (Path file : files.filter(path -> path.toString().endsWith(".java")).sorted().toList()) {
                for (String literal : chineseLiterals(Files.readString(file))) {
                    // The heading in a published release, not a text of the interface.
                    if (file.endsWith("ReleaseNotes.java") && literal.equals("\"简体中文\"")) continue;
                    problems.add("Chinese literal in " + file.getFileName() + ": " + literal);
                }
            }
        }
        if (english.isEmpty()) problems.add("no texts found");
        if (!problems.isEmpty()) throw new AssertionError(String.join("\n", problems));
        System.out.println("Android language checks passed (" + english.size() + " texts)");
    }

    /** Name -> its text, or one text for each quantity. */
    private static Map<String, List<String>> texts(Path file) throws Exception {
        Map<String, List<String>> found = new TreeMap<>();
        NodeList nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(file.toFile())
                .getDocumentElement().getChildNodes();
        for (int index = 0; index < nodes.getLength(); index++) {
            if (!(nodes.item(index) instanceof Element element)) continue;
            List<String> values = new ArrayList<>();
            NodeList items = element.getElementsByTagName("item");
            for (int item = 0; item < items.getLength(); item++) values.add(items.item(item).getTextContent());
            if (values.isEmpty()) values.add(element.getTextContent());
            if (found.put(element.getTagName() + "/" + element.getAttribute("name"), values) != null) {
                throw new AssertionError("Repeated text " + element.getAttribute("name") + " in " + file);
            }
        }
        return found;
    }

    private static List<String> placeholders(String text) {
        return PLACEHOLDER.matcher(text).results().map(match -> match.group()).sorted().toList();
    }

    private static List<String> chineseLiterals(String source) {
        List<String> found = new ArrayList<>();
        Matcher tokens = TOKEN.matcher(source);
        while (tokens.find()) {
            String token = tokens.group();
            if (token.startsWith("/")) continue;
            String plain = ESCAPE.matcher(token).replaceAll(match ->
                    Matcher.quoteReplacement(String.valueOf((char) Integer.parseInt(match.group(1), 16))));
            if (CHINESE.matcher(plain).find()) found.add(token);
        }
        return found;
    }

    private static void checkScanner() throws IOException {
        check(chineseLiterals("// \"注释\"\n/* \"注释\" */ a(\"https://x\"); b('\"'); // 说明").isEmpty());
        check(chineseLiterals("a(\"x // \" + \"文字\"); b(\"\\u6587\"); c('，');").size() == 3);
        check(placeholders("%2$s of %1$d {code}").equals(placeholders("{code} %1$d / %2$s")));
        check(!placeholders("%1$s").equals(placeholders("%1$d")));
    }

    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Unexpected language check result");
    }
}
