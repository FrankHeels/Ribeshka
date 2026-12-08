import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from deploy.migration_policy import UnsafeMigration, check_changes, check_git, validate_added


def migration(operation):
    return "from django.db import migrations, models\nclass Migration(migrations.Migration):\n    dependencies = [('catalog', '0001_initial')]\n    operations = [" + operation + "]\n"


class MigrationPolicyTests(unittest.TestCase):
    def test_noncanonical_relative_aliased_and_wildcard_imports_are_rejected(self):
        for header in (
            "from django import migrations, models",
            "from other_module import migrations, models",
            "from django.db import migrations as migrations, models",
            "from django.db import migrations, models as renamed_models",
            "from django.db import *",
            "from django.db import migrations, models, transaction",
            "from .django.db import migrations, models",
            "from .django import migrations, models",
            "from . import migrations, models",
            "import django.db",
        ):
            source = migration("").replace("from django.db import migrations, models", header)
            with self.subTest(header=header), self.assertRaises(UnsafeMigration):
                validate_added(source)

    def test_nullable_scalar_column_accepts_old_insert_shape(self):
        validate_added(migration("migrations.AddField(model_name='product', name='note', field=models.TextField(null=True))"))

    def test_new_table_and_non_unique_index_are_allowed(self):
        for op in (
            "migrations.CreateModel(name='Extra', fields=[('id', models.BigAutoField(primary_key=True))])",
            "migrations.AddIndex(model_name='product', index=models.Index(fields=['name'], name='product_name_idx'))",
        ):
            validate_added(migration(op))

    def test_python_default_is_not_a_database_default_for_old_writers(self):
        with self.assertRaises(UnsafeMigration):
            validate_added(migration("migrations.AddField(model_name='product', name='flag', field=models.BooleanField(default=False))"))

    def test_destructive_data_custom_and_constraint_operations_are_rejected(self):
        for op in (
            "migrations.RemoveField(model_name='product', name='name')",
            "migrations.AlterField(model_name='product', name='name', field=models.TextField(null=True))",
            "migrations.RunSQL('DELETE FROM catalog_product')",
            "migrations.RunPython(models.F) ;",  # Syntax errors also fail closed.
            "migrations.AddField(model_name='product', name='code', field=models.CharField(null=True, unique=True))",
            "migrations.AddField(model_name='product', name='owner', field=models.ForeignKey('auth.User', null=True, on_delete=models.CASCADE))",
        ):
            with self.subTest(op=op), self.assertRaises((UnsafeMigration, SyntaxError)):
                validate_added(migration(op))

    def test_existing_migrations_cannot_be_modified_removed_or_renamed(self):
        for change in ("modified", "removed", "renamed"):
            with self.assertRaises(UnsafeMigration):
                check_changes([(change, "catalog/migrations/0001_initial.py")], lambda p: "")

    def test_data_helpers_imports_and_squashes_are_rejected(self):
        for source in (
            "import os\n" + migration(""),
            migration("") + "print('executed')\n",
            migration("").replace("    operations", "    replaces = [('catalog', '0001_initial')]\n    operations"),
        ):
            with self.assertRaises(UnsafeMigration):
                validate_added(source)

    def test_previously_applied_name_cannot_be_reused_for_different_schema(self):
        path = "catalog/migrations/0002_note.py"
        source = migration("migrations.AddField(model_name='product', name='note', field=models.TextField(null=True))")
        hashes = check_changes([("added", path)], lambda p: source)
        self.assertEqual(check_changes([("added", path)], lambda p: source, hashes), hashes)
        with self.assertRaises(UnsafeMigration):
            check_changes([("added", path)], lambda p: source.replace("note", "other"), hashes)


class PreappliedMigrationTests(unittest.TestCase):
    path = "content/migrations/0010_storefront_copy.py"
    source = migration("migrations.RunPython(models.F)")

    @property
    def digest(self):
        return hashlib.sha256(self.source.encode()).hexdigest()

    def test_exact_data_migration_requires_explicit_path_and_hash_admission(self):
        changes = [("added", self.path)]
        with self.assertRaises(UnsafeMigration):
            check_changes(changes, lambda path: self.source)

        hashes = check_changes(
            changes, lambda path: self.source, preapplied={self.path: self.digest},
        )

        self.assertEqual(hashes, {self.path: self.digest})

    def test_admission_does_not_follow_identical_bytes_to_another_path(self):
        with self.assertRaises(UnsafeMigration):
            check_changes(
                [("added", "content/migrations/0014_new_data_change.py")],
                lambda path: self.source,
                preapplied={self.path: self.digest},
            )

    def test_admitted_path_rejects_changed_hash_even_for_an_expand_only_migration(self):
        safe_source = migration(
            "migrations.AddField(model_name='product', name='note', field=models.TextField(null=True))"
        )
        validate_added(safe_source)

        with self.assertRaises(UnsafeMigration):
            check_changes(
                [("added", self.path)], lambda path: safe_source,
                preapplied={self.path: self.digest},
            )

    def test_admission_preserves_immutable_existing_files_and_ledger(self):
        admission = {self.path: self.digest}
        for status in ("modified", "removed", "renamed"):
            with self.subTest(status=status), self.assertRaises(UnsafeMigration):
                check_changes(
                    [(status, self.path)], lambda path: self.source, preapplied=admission,
                )
        with self.assertRaises(UnsafeMigration):
            check_changes(
                [("added", self.path)], lambda path: self.source,
                ledger={self.path: "0" * 64}, preapplied=admission,
            )

    def test_git_admission_checks_exact_bytes_including_line_endings(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root).decode().strip()

            git("init", "--quiet")
            git("-c", "user.name=Migration test", "-c", "user.email=test@example.test",
                "commit", "--quiet", "--allow-empty", "-m", "baseline")
            base = git("rev-parse", "HEAD")
            source = root / self.path
            source.parent.mkdir(parents=True)
            source.write_bytes(self.source.encode())
            git("add", self.path)
            git("-c", "user.name=Migration test", "-c", "user.email=test@example.test",
                "commit", "--quiet", "-m", "preapplied migration")
            exact = git("rev-parse", "HEAD")
            source.write_bytes(self.source.replace("\n", "\r\n").encode())
            git("-c", "core.autocrlf=false", "add", self.path)
            git("-c", "user.name=Migration test", "-c", "user.email=test@example.test",
                "commit", "--quiet", "-m", "changed line endings")
            changed = git("rev-parse", "HEAD")
            original_check_output = subprocess.check_output

            def read_git(command, **kwargs):
                return original_check_output(command, cwd=root, **kwargs)

            with patch("deploy.migration_policy.subprocess.check_output", side_effect=read_git):
                self.assertEqual(
                    check_git(base, exact, preapplied={self.path: self.digest}),
                    {self.path: self.digest},
                )
                with self.assertRaises(UnsafeMigration):
                    check_git(base, changed, preapplied={self.path: self.digest})
