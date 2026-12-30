import asyncio
import importlib.util
import json
import pathlib
import sys
import tempfile
import types
import unittest


ROOT = pathlib.Path(__file__).parents[1] / "custom_components" / "meoof"
PACKAGE = "meoof_history_test"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(ROOT)]
sys.modules[PACKAGE] = package
sys.modules[f"{PACKAGE}.cloud_auth"] = types.ModuleType(f"{PACKAGE}.cloud_auth")
for name in ("pet_profiles", "feed_plan"):
    spec = importlib.util.spec_from_file_location(
        f"{PACKAGE}.{name}", ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

spec = importlib.util.spec_from_file_location(
    f"{PACKAGE}.runtime_client", ROOT / "runtime_client.py")
runtime_client = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = runtime_client
spec.loader.exec_module(runtime_client)


def record(record_id, evt):
    return {"id": record_id, "evt": evt, "ft": 0, "lf": 7, "rf": 7}


class FakeCloud:
    """Scripted feed_history stand-in that records the requested windows."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, login, days, page_size):
        self.calls.append((days, page_size))
        outcome = self.responses.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return {"ok": True, "records": outcome, "count": len(outcome)}


class CloudHistoryTest(unittest.TestCase):
    def make_client(self):
        client = runtime_client.MeoofRuntimeClient.__new__(
            runtime_client.MeoofRuntimeClient)
        self.addCleanup(self._cleanup, client)
        secrets = pathlib.Path(tempfile.mkdtemp()) / "device-secrets.json"
        secrets.write_text(json.dumps({"userid": "u"}), encoding="utf-8")
        client.secrets_path = secrets
        client._history = None
        client._history_expires = 0.0
        client._history_backfilled = False
        client._history_retry_at = 0.0
        client._foraging = None
        client._foraging_expires = 0.0
        client._foraging_backfilled = False
        client._foraging_retry_at = 0.0
        return client

    @staticmethod
    def _cleanup(client):
        client.secrets_path.unlink(missing_ok=True)
        client.secrets_path.parent.rmdir()

    def refresh(self, client, cloud):
        return asyncio.run(client._refresh_history("history", cloud, 30))

    def test_full_backfill_runs_once_then_two_day_windows(self):
        client = self.make_client()
        cloud = FakeCloud([[record(1, 100), record(2, 200)], [record(3, 300)]])
        self.assertTrue(self.refresh(client, cloud))
        self.assertTrue(client._history_backfilled)
        self.assertEqual(client._history["count"], 2)
        self.assertTrue(self.refresh(client, cloud))
        self.assertEqual([days for days, _ in cloud.calls], [30, 2])
        self.assertEqual(client._history["count"], 3)

    def test_failed_first_backfill_is_retried_instead_of_shrinking(self):
        client = self.make_client()
        cloud = FakeCloud([
            RuntimeError("Meoof server returned 50000"),
            [record(1, 100), record(2, 200)],
            [record(2, 200), record(3, 300)],
        ])
        self.assertFalse(self.refresh(client, cloud))
        self.assertFalse(client._history_backfilled)
        self.assertFalse(client._history["ok"])

        # The retry is throttled: meanwhile only the 2-day window is merged.
        self.assertTrue(self.refresh(client, cloud))
        self.assertEqual([days for days, _ in cloud.calls], [30, 2])
        self.assertEqual(client._history["count"], 2)
        self.assertTrue(client._history["ok"])

        client._history_retry_at = 0.0
        self.assertTrue(self.refresh(client, cloud))
        self.assertEqual([days for days, _ in cloud.calls], [30, 2, 30])
        self.assertTrue(client._history_backfilled)
        self.assertEqual(client._history["count"], 3)

    def test_transient_error_keeps_collected_records(self):
        client = self.make_client()
        cloud = FakeCloud([
            [record(1, 100), record(2, 200)],
            OSError("timed out"),
            [record(2, 200), record(3, 300)],
        ])
        self.refresh(client, cloud)
        self.assertFalse(self.refresh(client, cloud))
        self.assertFalse(client._history["ok"])
        self.assertEqual(client._history["count"], 2)
        self.assertEqual(client._history["records"], [record(2, 200), record(1, 100)])

        self.assertTrue(self.refresh(client, cloud))
        self.assertTrue(client._history["ok"])
        self.assertEqual(client._history["count"], 3)
        self.assertEqual([days for days, _ in cloud.calls], [30, 2, 2])

    def test_reauth_flag_clears_after_recovery(self):
        client = self.make_client()
        cloud = FakeCloud([
            RuntimeError("cloud_reauthentication_required"),
            [record(1, 100)],
        ])
        self.assertFalse(self.refresh(client, cloud))
        self.assertTrue(client._history["reauth_required"])
        self.assertTrue(self.refresh(client, cloud))
        self.assertFalse(client._history["reauth_required"])
        self.assertTrue(client._history["ok"])


if __name__ == "__main__":
    unittest.main()
