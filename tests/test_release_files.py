"""Download links name the version that this source releases."""

import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("name_release_files", ROOT / "tools/name-release-files.py")
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)


class ReleaseFileTests(unittest.TestCase):
    def test_documentation_links_are_current(self):
        for name in release.DOCUMENTS:
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(release.linked(text), text, f"run tools/name-release-files.py --links for {name}")

    def test_only_versioned_packages_are_released(self):
        for options, kept in (([], ()), (["--for-old-updaters"], release.OLD_UPDATERS)):
            with self.subTest(options=options), TemporaryDirectory() as directory:
                stage = Path(directory)
                for number, fixed in enumerate([*release.names(), "install.sh"]):
                    (stage / fixed).write_text(str(number))
                self.assertEqual(release.main([directory, *options]), 0)
                expected = {*release.names().values(), *kept, "install.sh"}
                self.assertEqual({path.name for path in stage.iterdir()}, expected | {"SHA256SUMS"})
                listed = (stage / "SHA256SUMS").read_text().splitlines()
                self.assertEqual({line.split("  ")[1] for line in listed}, expected)
                for fixed in kept:
                    self.assertEqual((stage / fixed).read_bytes(), (stage / release.names()[fixed]).read_bytes())

    def test_updaters_look_for_the_released_names(self):
        names = release.names()
        manager = (ROOT / "desktop/internal/update/apply_windows.go").read_text(encoding="utf-8")
        version = names["DeskHelm-Setup.exe"].split("-")[1]
        self.assertIn(names["DeskHelm-Setup.exe"].replace(version, "{version}"), manager)
        app = (ROOT / "android/app/src/main/java/io/deskhelm/android/ReleaseApk.java").read_text(encoding="utf-8")
        self.assertIn('prefix = "DeskHelm-", suffix = "-android.apk"', app)


if __name__ == "__main__":
    unittest.main()
