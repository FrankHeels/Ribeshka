import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from deploy.ci import check_migrations
from deploy.migration_policy import UnsafeMigration, check_changes


PREAPPLIED_CONTENT_MIGRATIONS = {
    "content/migrations/0010_storefront_copy.py": "138c9f68c113fcad7cdad9fd89aeea651650f7245a7598c71f05de7b88839530",
    "content/migrations/0011_catalog_editorial_update.py": "eb1c53e7a0ce3cb9e2a35a838f8cfb342d05c6703a4cdc84ce73d77016d3d410",
    "content/migrations/0012_remove_demo_copy.py": "f04787c27832cdbd8ef417be0c086b5676129538321eac8f1449014009a4eacf",
    "content/migrations/0013_operator_contact_details.py": "653a127bff988e37858aa826d9e196aafe4444b49929c96ad8a7ac4838749f4b",
}
ROOT = Path(__file__).resolve().parents[2]


class PreappliedCIMigrationTests(unittest.TestCase):
    def test_admission_is_pinned_to_the_four_verified_production_files(self):
        expected = PREAPPLIED_CONTENT_MIGRATIONS
        self.assertEqual(check_migrations.PREAPPLIED_CONTENT_MIGRATIONS, expected)
        for path, digest in expected.items():
            with self.subTest(path=path):
                self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), digest)

        read = lambda path: (ROOT / path).read_text()
        changes = [("added", path) for path in expected]
        self.assertEqual(check_changes(changes, read, preapplied=expected), expected)
        with self.assertRaises(UnsafeMigration):
            check_changes(changes, read)

    def test_pull_request_and_normal_push_use_the_same_explicit_admission(self):
        baseline = "a" * 40
        with TemporaryDirectory() as directory:
            event_path = Path(directory) / "event.json"
            event_path.write_text(json.dumps({"sender": {"type": "User", "login": "owner"}}))
            environment = {
                "GITHUB_EVENT_PATH": str(event_path),
                "MIGRATION_BASE": baseline,
            }
            for event_name in ("pull_request", "push"):
                with self.subTest(event=event_name), patch.dict(
                    os.environ, environment | {"GITHUB_EVENT_NAME": event_name}, clear=True,
                ), patch.object(check_migrations, "git", return_value="Synchronize production"), patch.object(
                    check_migrations, "check_git",
                ) as check:
                    check_migrations.main()
                    check.assert_called_once_with(baseline, preapplied=PREAPPLIED_CONTENT_MIGRATIONS)
