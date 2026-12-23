from __future__ import annotations

import base64
from importlib.util import find_spec
from io import BytesIO
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deskhelm_host import images
from deskhelm_protocol.model import Fact, ProtocolViolation
from deskhelm_client.transcript import Transcript

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


class SessionImageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.dict(os.environ, XDG_RUNTIME_DIR=directory.name))
        self.project = self.root / "project"
        self.project.mkdir()

    def test_project_snapshot_is_immutable_and_does_not_publish_a_path(self):
        path = self.project / "图 1.png"
        path.write_bytes(PNG)
        content = images.project_images({"text": f"![图]({path.as_posix().replace(' ', '%20')})"}, self.project)
        path.write_bytes(b"changed")
        image, = content["images"]
        self.assertEqual(content["text"], f'![图]({image["source"]})')
        self.assertNotIn(str(self.project), str(content))
        self.assertEqual(images.read_image(image["ref"]), PNG)
        self.assertEqual((self.root / "deskhelm/images" / image["ref"]).stat().st_mode & 0o777, 0o600)

    def test_markdown_examples_do_not_load_local_files(self):
        (self.project / "a.png").write_bytes(PNG)
        text = "```md\n![](a.png)\n```\n`![](a.png)`\n\\![](a.png)\n"
        self.assertEqual(images.project_images({"text": text}, self.project), {"text": text})
        visible = images.project_images({"text": text + "![shown](a.png)"}, self.project)
        self.assertTrue(visible["text"].startswith(text))
        self.assertEqual(len(visible["images"]), 1)

    def test_no_traversal_symlink_device_or_external_fetch(self):
        outside = self.root / "out.png"
        outside.write_bytes(PNG)
        (self.project / "alias").symlink_to(outside)
        (self.project / "dir").symlink_to(self.root)
        os.mkfifo(self.project / "pipe")
        for name in (outside, "alias", "dir/out.png", "../out.png", "%2e%2e/out.png", "pipe", "https://example.org/x.png"):
            content = {"text": f"![]({name})"}
            self.assertEqual(images.project_images(content, self.project), content)
        self.assertIsNone(images.read_image("../out.png"))

    def test_eviction_and_expiry_are_bounded(self):
        with patch.object(images, "MAX_STORE_BYTES", len(PNG)):
            first = images.store_image(PNG, "1.png")
            second = images.store_image(PNG, "2.png")
        self.assertIsNone(images.read_image(first["ref"]))
        self.assertEqual(images.read_image(second["ref"]), PNG)
        with patch.object(images, "LIFETIME_SECONDS", -1):
            self.assertIsNone(images.read_image(second["ref"]))
        self.assertIsNone(images.store_image(b"x", "x.png"))
        self.assertIsNone(images.store_image(PNG + bytes(images.MAX_FILE_BYTES), "huge.png"))
        self.assertIsNone(images.inline_image("invalid!!!"))

    @unittest.skipUnless(find_spec("PIL"), "requires the images extra")
    def test_decoder_rejects_bad_data_and_oversize_and_limits_thumbnails(self):
        from PIL import Image
        from deskhelm_web import image_worker

        def decode(data):
            return subprocess.run([sys.executable, "-I", image_worker.__file__, "thumb"], input=data,
                                  capture_output=True, timeout=5)

        self.assertNotEqual(decode(PNG[:20]).returncode, 0)
        for width, height in ((8193, 1), (4097, 4096), (1280, 640)):
            output = BytesIO()
            Image.new("L", (width, height)).save(output, "PNG")
            result = decode(output.getvalue())
            if width == 1280:
                self.assertEqual(result.returncode, 0)
                with Image.open(BytesIO(result.stdout)) as thumbnail:
                    self.assertEqual(thumbnail.size, (640, 320))
            else:
                self.assertNotEqual(result.returncode, 0)

    def test_only_bounded_descriptors_on_completed_items(self):
        image = images.store_image(PNG, "image.png")
        meta = {"role": "assistant", "phase": "complete", "message_ref": "x"}
        frame = {"seq": 1, "kind": "message", "meta": meta, "content": {"images": [image]}}
        Fact.from_dict(frame)
        for change in ({"ref": "../x"}, {"bytes": True}, {"source": "/s"}, {"name": "../a"},
                       {"path": "/tmp"}, {"media_type": "image/svg+xml"}):
            with self.assertRaises(ProtocolViolation):
                Fact.from_dict({**frame, "content": {"images": [{**image, **change}]}})
        for other in ({"meta": {**meta, "phase": "delta"}}, {"meta": {**meta, "images": [image]}},
                      {"content": {"images": [image] * 9}}):
            with self.assertRaises(ProtocolViolation):
                Fact.from_dict({**frame, **other})
        transcript = Transcript()
        transcript.apply({"kind": "tool", "sequence": 1, "payload": {
            "phase": "complete", "name": "Read", "tool_call_id": "a", "images": [image], "status": "completed"}})
        self.assertEqual(transcript.items()[0]["images"], [image])
