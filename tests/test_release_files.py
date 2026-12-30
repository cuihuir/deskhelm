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

    def test_updaters_keep_their_fixed_names(self):
        with TemporaryDirectory() as directory:
            stage = Path(directory)
            image = "DeskHelm-x86_64.AppImage"
            for number, fixed in enumerate([*release.names(), "install.sh"]):
                (stage / fixed).write_text(str(number))
            self.assertEqual(release.main([directory]), 0)
            self.assertFalse((stage / image).exists())
            self.assertTrue((stage / release.names()[image]).exists())
            for fixed, versioned in release.names().items():
                if fixed == image:
                    continue
                self.assertEqual((stage / fixed).read_bytes(), (stage / versioned).read_bytes())
            self.assertEqual(len((stage / "SHA256SUMS").read_text().splitlines()), 8)


if __name__ == "__main__":
    unittest.main()
