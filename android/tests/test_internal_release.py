import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from android.play import internal_release as release


class InternalReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "app").mkdir()
        (root / "app/build.gradle").write_text("versionCode 18\nversionName '0.0.16'")
        (root / "play/notes").mkdir(parents=True)
        self.notes = root / "play/notes/0.0.16.txt"
        self.notes.write_text("Pin Slack channels.")
        self.bundle = root / "bundle.aab"
        self.bundle.write_bytes(b"test bundle")
        config = patch.object(release, "ANDROID", root)
        config.start()
        self.addCleanup(config.stop)

    def test_release_requires_matching_tag_and_notes(self):
        with self.assertRaises(ValueError):
            release.metadata("android-v0.0.15")
        self.notes.write_text("  ")
        with self.assertRaises(ValueError):
            release.metadata("android-v0.0.16")

    def test_publishes_notes_to_internal_only_and_rerun_is_idempotent(self):
        calls, track = [], {"releases": []}
        def api(method, url, data=None):
            calls.append((method, url))
            if url == release.API:
                return {"id": "test"}
            if method == "GET":
                self.assertTrue(url.endswith("/tracks/internal"))
                return track
            if "?uploadType" in url:
                return {"versionCode": 18, "sha256": hashlib.sha256(data).hexdigest()}
            if method == "PUT":
                self.assertTrue(url.endswith("/tracks/internal"))
                track.update(data)
            return {}
        release.publish("android-v0.0.16", self.bundle, api)
        self.assertEqual(track["releases"][0]["releaseNotes"], [{"language": "en-US", "text": "Pin Slack channels."}])
        self.assertTrue(calls[-1][1].endswith(":commit"))
        calls.clear()
        release.publish("android-v0.0.16", self.bundle, api)
        self.assertEqual([method for method, _ in calls], ["POST", "GET", "DELETE"])
