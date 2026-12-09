import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from django.core.management.base import CommandError
from django.db.migrations.exceptions import InconsistentMigrationHistory

from deploy.migration_policy import UnsafeMigration


class PendingMigrationTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "container.py"
        spec = importlib.util.spec_from_file_location("tested_deploy_container", path)
        self.container = importlib.util.module_from_spec(spec)
        with patch("django.setup"):
            spec.loader.exec_module(self.container)
        self.executor = Mock()
        self.executor.connection = object()
        self.leaves = [("catalog", "0002_note")]
        self.executor.loader.graph.leaf_nodes.return_value = self.leaves
        self.executor.loader.detect_conflicts.return_value = {}

    def test_empty_plan_does_not_invoke_migrate(self):
        self.executor.migration_plan.return_value = []
        with patch.object(self.container, "call_command") as command:
            self.container.apply_pending_migrations(self.executor)
        command.assert_not_called()
        self.executor.migration_plan.assert_called_once_with(self.leaves)

    def test_empty_plan_rejects_inconsistent_applied_history(self):
        error = InconsistentMigrationHistory("catalog.0002_note precedes its dependency")
        self.executor.loader.check_consistent_history.side_effect = error
        self.executor.migration_plan.return_value = []

        with patch.object(self.container, "call_command") as command:
            with self.assertRaises(InconsistentMigrationHistory) as raised:
                self.container.apply_pending_migrations(self.executor)

        self.assertIs(raised.exception, error)
        self.executor.loader.check_consistent_history.assert_called_once_with(self.executor.connection)
        command.assert_not_called()

    def test_empty_plan_rejects_conflicting_migration_leaves(self):
        self.executor.loader.detect_conflicts.return_value = {
            "catalog": ["0002_first", "0002_second"],
        }
        self.executor.migration_plan.return_value = []

        with patch.object(self.container, "call_command") as command:
            with self.assertRaises((RuntimeError, CommandError)):
                self.container.apply_pending_migrations(self.executor)

        command.assert_not_called()

    def test_nonempty_safe_plan_invokes_migrate(self):
        source = (
            "from django.db import migrations, models\n"
            "class Migration(migrations.Migration):\n"
            "    dependencies = [('catalog', '0001_initial')]\n"
            "    operations = [migrations.AddField(model_name='product', name='note', field=models.TextField(null=True))]\n"
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "0002_note.py"
            path.write_text(source)
            self.executor.migration_plan.return_value = [(SimpleNamespace(), False)]
            with patch.object(self.container.inspect, "getsourcefile", return_value=str(path)), patch.object(
                self.container, "call_command",
            ) as command:
                self.container.apply_pending_migrations(self.executor)
            command.assert_called_once_with("migrate", interactive=False)

    def test_pending_runpython_is_rejected_before_calling_migrate(self):
        source = (
            "from django.db import migrations, models\n"
            "class Migration(migrations.Migration):\n"
            "    dependencies = [('catalog', '0001_initial')]\n"
            "    operations = [migrations.RunPython(models.F)]\n"
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "0002_data.py"
            path.write_text(source)
            self.executor.migration_plan.return_value = [(SimpleNamespace(), False)]
            with patch.object(self.container.inspect, "getsourcefile", return_value=str(path)), patch.object(
                self.container, "call_command",
            ) as command, self.assertRaises(UnsafeMigration):
                self.container.apply_pending_migrations(self.executor)
            command.assert_not_called()

    def test_backward_plan_is_rejected_before_calling_migrate(self):
        self.executor.migration_plan.return_value = [(SimpleNamespace(), True)]
        with patch.object(self.container, "call_command") as command, self.assertRaises(RuntimeError):
            self.container.apply_pending_migrations(self.executor)
        command.assert_not_called()
