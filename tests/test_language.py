"""Every interface text has English with the same placeholders (ADR 0082)."""

import ast
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from deskhelm_client import texts
from deskhelm_protocol.english import ENGLISH
from deskhelm_protocol.language import Later, accepted, language, speaking, tr

ROOT = Path(__file__).resolve().parent.parent
CHINESE = re.compile(r"[\u4e00-\u9fff]")
JS = ROOT / "bridge/deskhelm_web/assets/js"
# Input the simulator recognizes, spoken lines, and a body that already holds both languages.
UNTRANSLATED = {"simulate.py": {"批准"}, "http.py": None, "policy.py": None}


def fields(text):
    return sorted(re.findall(r"\{\w+\}", text))


def python_texts(path):
    """The texts looked up in a module, and Chinese ones that are not."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skipped = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    looked_up = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "Later") and node.args:
            for part in ast.walk(node.args[0]):
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    skipped.add(id(part))
                    looked_up.add(part.value)
    allowed = UNTRANSLATED.get(path.name, set())
    loose = {node.value for node in ast.walk(tree)
             if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped
             and CHINESE.search(node.value) and allowed is not None and node.value not in allowed}
    return {text for text in looked_up if CHINESE.search(text)}, loose


class CatalogTest(unittest.TestCase):
    def test_python_text_is_translated(self):
        used = {text for table in vars(texts).values() if isinstance(table, dict)
                for text in table.values() if isinstance(text, str) and CHINESE.search(text)}
        for folder in ("bridge", "adapters"):
            for path in (ROOT / folder).rglob("*.py"):
                if path.name == "english.py":
                    continue
                looked_up, loose = python_texts(path)
                used |= looked_up
                if path.name == "server.py":
                    loose -= {"后台", "前台", "运行中", "空闲", "等待输入"}
                    used |= {"后台", "前台", "运行中", "空闲", "等待输入"}
                if path.name != "texts.py":
                    self.assertEqual(loose, set(), path)
        self.assertEqual(used - ENGLISH.keys(), set())

    def test_translations_keep_placeholders(self):
        for text, english in ENGLISH.items():
            self.assertEqual(fields(text), fields(english), text)
            self.assertNotRegex(english.replace("连接 (Connections)", ""), CHINESE)

    def test_page_text_is_translated(self):
        source = (JS / "english.js").read_text(encoding="utf-8")
        english = json.loads(source[source.index("= {") + 2:].rstrip().rstrip(";").replace(",\n}", "\n}"))
        for text, said in english.items():
            for form in said if isinstance(said, list) else [said]:
                self.assertEqual(fields(text), fields(form), text)
        used = set()
        for path in JS.rglob("*.js"):
            if path.name == "english.js":
                continue
            code = "\n".join(line for line in path.read_text(encoding="utf-8").split("\n")
                             if not line.lstrip().startswith("//"))
            found = re.findall(r'(?<![\w.])t\(("(?:[^"\\]|\\.)*")', code)
            used |= {json.loads(text) for text in found}
            rest = re.sub(r'(?<![\w.])t\("(?:[^"\\]|\\.)*"', "", code)
            self.assertEqual(CHINESE.findall(rest), [], path)
        page = (JS.parent / "index.html").read_text(encoding="utf-8")
        page = re.sub(r"<noscript>.*?</noscript>|<option value=\"zh\">.*?</option>", "", page)
        used |= {text.strip() for text in re.findall(r'[>"]([^<>"]*)[<"]', page) if CHINESE.search(text)}
        self.assertEqual({text for text in used if CHINESE.search(text)} - english.keys(), set())


class ChoiceTest(unittest.TestCase):
    def test_computer_language(self):
        for environment, expected in (
            ({}, "en"), ({"LANG": "zh_CN.UTF-8"}, "zh"), ({"LANG": "zh_CN.UTF-8", "LC_ALL": "C"}, "en"),
            ({"LANG": "de_DE.UTF-8"}, "en"), ({"LANG": "C", "DESKHELM_LANGUAGE": "zh"}, "zh"),
            ({"LANG": "zh_TW.UTF-8", "DESKHELM_LANGUAGE": "xx"}, "zh"),
        ):
            with patch.dict(os.environ, environment, clear=True):
                self.assertEqual(language(), expected, environment)

    def test_a_request_names_its_language(self):
        self.assertEqual(accepted("en"), "en")
        self.assertEqual(accepted("en;q=0.5, zh-CN"), "zh")
        self.assertEqual(accepted("fr, zh;q=0.4"), "en")
        with patch.dict(os.environ, {"DESKHELM_LANGUAGE": "zh"}):
            for header in (None, "", "*", "en;q=many"):
                self.assertEqual(accepted(header), "zh")
            waiting = Later("{reason}，{delay} 秒后重试", reason=Later("未连接"), delay=2)
            with speaking("en"):
                self.assertEqual(str(waiting), "Not connected, retrying in 2 s")
            with speaking("unknown"):
                self.assertEqual(tr("已连接"), "已连接")
            self.assertEqual(str(waiting), "未连接，2 秒后重试")


if __name__ == "__main__":
    unittest.main()
