"""Transient Databricks SQL warehouse cold-start retry behavior."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


def load_module():
    path = Path(__file__).resolve().parents[1] / "databricks_resilience.py"
    spec = importlib.util.spec_from_file_location("databricks_resilience_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DatabricksResilienceTests(unittest.TestCase):
    def setUp(self):
        self.resilience = load_module()

    def test_transient_cold_start_then_success(self):
        failures = iter((
            RuntimeError("BAD_REQUEST: Cannot create the resource, please try again later."),
            RuntimeError("Warehouse is starting"),
            "ok",
        ))
        read = Mock(side_effect=lambda: next(failures))
        sleep = Mock()
        self.assertEqual(self.resilience.retry_read_only(read, sleeper=sleep), "ok")
        self.assertEqual(read.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1.0, 3.0])

    def test_permanent_error_is_not_retried(self):
        read = Mock(side_effect=RuntimeError("PERMISSION_DENIED: invalid token"))
        sleep = Mock()
        with self.assertRaisesRegex(RuntimeError, "PERMISSION_DENIED"):
            self.resilience.retry_read_only(read, sleeper=sleep)
        read.assert_called_once_with()
        sleep.assert_not_called()

    def test_transient_retry_is_bounded(self):
        read = Mock(side_effect=RuntimeError("Cannot create the resource"))
        sleep = Mock()
        with patch.object(self.resilience.logger, "warning") as warning:
            with self.assertRaises(RuntimeError):
                self.resilience.retry_read_only(read, sleeper=sleep)
        self.assertEqual(read.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertTrue(all("token" not in str(call) for call in warning.call_args_list))

    def test_ordinary_transport_errors_are_not_retried(self):
        for message in ("syntax error in SQL", "unauthorized", "unknown error"):
            with self.subTest(message=message):
                read = Mock(side_effect=ConnectionError(message))
                with self.assertRaises(ConnectionError):
                    self.resilience.retry_read_only(read, sleeper=Mock())
                self.assertEqual(read.call_count, 1)


if __name__ == "__main__":
    unittest.main()
