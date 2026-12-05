import contextlib
import io
import queue
import threading
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import pro_trials
from trial_session import OfferSession
from test_pro_trials import FakeBridge


def offer(product, months=2):
    return {"product": product, "id": "trial-" + product, "token": "token-" + product,
            "phases": [{"micros": 0, "period": "P%dM" % months}]}


class ManagedBridge(FakeBridge):
    def __init__(self, offers):
        super().__init__(offers)
        self.closed = False

    def __exit__(self, *_args):
        self.closed = True


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.bridge = ManagedBridge([offer("short"), offer("medium", 4), offer("long", 12)])
        self.session = OfferSession(lambda _serial: self.bridge)
        self.capture = contextlib.redirect_stdout(io.StringIO())
        self.capture.__enter__()

    def tearDown(self):
        self.session.close()
        self.capture.__exit__(None, None, None)

    def test_scan_accepts_numeric_zero_and_does_not_launch(self):
        offers = self.session.scan("device")
        self.assertEqual([row["product"] for row in offers], ["short", "medium", "long"])
        self.assertEqual(self.bridge.messages, [])
        self.assertFalse(self.bridge.closed)

    def test_only_checked_offer_tokens_are_sent_once(self):
        self.session.scan("device")
        self.assertEqual(self.session.open_checkout([0, 2]), 2)
        self.assertEqual(self.bridge.messages[0]["items"], [
            {"product": "short", "offerToken": "token-short", "keep": False},
            {"product": "long", "offerToken": "token-long", "keep": False},
        ])
        with self.assertRaisesRegex(RuntimeError, "already open"):
            self.session.open_checkout([1])
        with self.assertRaisesRegex(RuntimeError, "Finish"):
            self.session.scan("other-device")
        self.assertEqual(len(self.bridge.messages), 1)
        self.assertFalse(self.bridge.closed)

    def test_empty_and_invalid_selections_cannot_launch(self):
        self.session.scan("device")
        for indices in ([], [-1], [3], [True], ["0"]):
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                self.session.open_checkout(indices)
        self.assertEqual(self.bridge.messages, [])

    def test_finish_releases_bridge_and_discards_snapshot(self):
        self.session.scan("device")
        self.session.open_checkout([0])
        self.session.close()
        self.assertTrue(self.bridge.closed)
        self.assertEqual(self.session.offers, [])
        self.assertFalse(self.session.checkout_pending)
        with self.assertRaises(RuntimeError):
            self.session.open_checkout([0])

    def test_failed_scan_cleans_up(self):
        with patch.object(self.bridge, "query", side_effect=RuntimeError("lost connection")), \
             self.assertRaises(RuntimeError):
            self.session.scan("device")
        self.assertTrue(self.bridge.closed)
        self.assertIsNone(self.session.bridge)

    def test_partial_connection_failure_releases_bridge(self):
        with patch.object(self.bridge, "__enter__", side_effect=RuntimeError("connection failed")), \
             self.assertRaisesRegex(RuntimeError, "connection failed"):
            self.session.scan("device")
        self.assertTrue(self.bridge.closed)
        self.assertIsNone(self.session.bridge)

    def test_rejected_checkout_is_not_reported_as_success(self):
        self.session.scan("device")
        with patch.object(self.bridge, "launch", return_value={"code": 5, "message": "Unavailable"}), \
             self.assertRaisesRegex(RuntimeError, "Unavailable"):
            self.session.open_checkout([0])
        self.assertTrue(self.session.checkout_pending)

    def test_uncertain_checkout_requires_session_finish(self):
        self.session.scan("device")
        with patch.object(self.bridge, "launch", side_effect=TimeoutError("response lost")), \
             self.assertRaises(TimeoutError):
            self.session.open_checkout([0])
        self.assertTrue(self.session.checkout_pending)

    def test_changed_offer_is_rejected_before_launch(self):
        self.session.scan("device")
        self.bridge.offers[0]["token"] = "replacement-token"
        with self.assertRaisesRegex(RuntimeError, "offers changed"):
            self.session.open_checkout([0])
        self.assertEqual(self.bridge.messages, [])

    def test_second_session_cannot_interrupt_first(self):
        self.session.scan("device")
        other_bridge = ManagedBridge([offer("other")])
        other = OfferSession(lambda _: other_bridge)
        with self.assertRaisesRegex(RuntimeError, "Another trial session"):
            other.scan("device")
        self.assertFalse(self.bridge.closed)
        self.session.close()
        other.scan("device")
        other.close()


class DesktopTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from trial_manager import TrialManager
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Desktop display unavailable: %s" % exc)
        self.root.withdraw()
        self.bridge = ManagedBridge([offer("short"), offer("medium", 4), offer("long", 12)])
        self.session = OfferSession(lambda _serial: self.bridge)
        self.app = TrialManager(self.root, self.session, discovery=lambda: ["test-device"], auto_refresh=False)

    def settle(self):
        deadline = time.monotonic() + 3
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.root.update()
        self.assertFalse(self.app.busy, "UI operation did not complete")

    def tearDown(self):
        if not hasattr(self, "app"):
            return
        self.app.worker.submit("close")
        self.app.worker.thread.join(timeout=3)
        self.app.destroy()

    def test_checkbox_flow_and_manual_checkout_lifecycle(self):
        self.app.refresh_devices()
        self.settle()
        self.assertEqual(self.app.device.get(), "test-device")
        self.app.scan_button.invoke()
        self.settle()
        self.assertEqual(self.app.selected_indices(), [0, 1, 2])
        self.assertEqual(self.bridge.messages, [])
        self.app.none_button.invoke()
        self.assertTrue(self.app.checkout_button.instate(["disabled"]))
        self.app.all_button.invoke()
        self.app.check_buttons[1].invoke()
        self.assertEqual(self.app.selected_indices(), [0, 2])
        self.app.checkout_button.invoke()
        self.assertTrue(self.app.checkout_button.instate(["disabled"]))
        self.settle()
        self.assertEqual(self.bridge.messages[0]["expectedProducts"], ["short", "long"])
        self.assertTrue(self.app.pending)
        self.assertFalse(self.bridge.closed)
        self.assertTrue(self.app.device_combo.instate(["disabled"]))
        with patch("trial_manager.messagebox.askyesno", return_value=True):
            self.app.finish_button.invoke()
        self.settle()
        self.assertTrue(self.bridge.closed)
        self.assertEqual(self.app.offers, [])
        self.assertTrue(self.app.scan_button.instate(["!disabled"]))

    def test_no_device_disables_scan_and_registration(self):
        self.app.worker.discovery = lambda: []
        self.app.refresh_devices()
        self.settle()
        self.assertTrue(self.app.scan_button.instate(["disabled"]))
        self.assertTrue(self.app.checkout_button.instate(["disabled"]))
        self.assertIn("No responsive devices", self.app.status.get())

    def test_selection_stays_editable_by_default_after_checkout(self):
        self.app.device.set("test-device")
        self.app.scan()
        self.settle()
        self.assertFalse(self.app.auto_lock_selection.get())
        self.app.checkout()
        self.settle()
        self.app.check_buttons[1].invoke()
        self.assertEqual(self.app.selected_indices(), [0, 2])
        self.app.none_button.invoke()
        self.assertEqual(self.app.selected_indices(), [])
        self.app.all_button.invoke()
        self.assertEqual(self.app.selected_indices(), [0, 1, 2])
        self.assertEqual(len(self.bridge.messages), 1)
        self.assertEqual(self.bridge.messages[0]["expectedProducts"], ["short", "medium", "long"])
        self.assertTrue(self.app.checkout_button.instate(["disabled"]))

    def test_auto_lock_toggle_unlocks_without_resetting_selection(self):
        self.app.device.set("test-device")
        self.app.scan()
        self.settle()
        self.app.check_buttons[1].invoke()
        self.app.auto_lock_toggle.invoke()
        self.assertTrue(self.app.auto_lock_selection.get())
        self.app.checkout()
        self.settle()
        self.assertTrue(self.app.all_button.instate(["disabled"]))
        self.assertTrue(self.app.none_button.instate(["disabled"]))
        self.assertTrue(all(button.instate(["disabled"]) for button in self.app.check_buttons))
        self.app.auto_lock_toggle.invoke()
        self.assertEqual(self.app.selected_indices(), [0, 2])
        self.assertTrue(all(button.instate(["!disabled"]) for button in self.app.check_buttons))
        self.app.check_buttons[2].invoke()
        self.assertEqual(self.app.selected_indices(), [0])
        self.assertEqual(self.bridge.messages[0]["expectedProducts"], ["short", "long"])

    def test_inflight_edits_do_not_change_submitted_selection(self):
        self.app.device.set("test-device")
        self.app.scan()
        self.settle()
        entered, release = threading.Event(), threading.Event()
        original_launch = self.bridge.launch
        def launch(message):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test release timeout")
            return original_launch(message)
        with patch.object(self.bridge, "launch", side_effect=launch):
            self.app.checkout()
            try:
                self.assertTrue(entered.wait(2))
                self.app.none_button.invoke()
                self.assertEqual(self.app.selected_indices(), [])
                self.app.auto_lock_toggle.invoke()
                self.assertTrue(self.app.all_button.instate(["disabled"]))
                self.app.auto_lock_toggle.invoke()
                self.assertTrue(self.app.all_button.instate(["!disabled"]))
            finally:
                release.set()
            self.settle()
        self.assertEqual(self.bridge.messages[0]["expectedProducts"], ["short", "medium", "long"])

    def test_checkout_error_stays_visible_and_blocks_repeat_launch(self):
        self.app.device.set("test-device")
        self.app.scan()
        self.settle()
        with patch.object(self.bridge, "launch", return_value={"code": 5, "message": "Offer unavailable"}):
            self.app.checkout_button.invoke()
            self.settle()
        self.assertIn("Offer unavailable", self.app.status.get())
        self.assertTrue(self.app.checkout_button.instate(["disabled"]))
        self.assertTrue(self.app.finish_button.instate(["!disabled"]))

    def test_close_during_launch_waits_for_manual_confirmation(self):
        self.app.device.set("test-device")
        self.app.scan()
        self.settle()
        entered, release = threading.Event(), threading.Event()
        def launch(_message):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test release timeout")
            return {"code": 0}
        with patch.object(self.bridge, "launch", side_effect=launch), \
             patch("trial_manager.messagebox.askyesno", return_value=False) as confirm:
            self.app.checkout()
            try:
                self.assertTrue(entered.wait(2))
                self.app.close()
                self.assertFalse(self.app.closing)
                confirm.assert_not_called()
            finally:
                release.set()
            self.settle()
            confirm.assert_called_once()
        self.assertTrue(self.app.pending)
        self.assertFalse(self.bridge.closed)


class LeaseTests(unittest.TestCase):
    def test_another_process_cannot_take_active_lease(self):
        from pathlib import Path
        from session_lock import SessionLease
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "test.lock")
            script = "from session_lock import SessionLease; import sys; lease=SessionLease(sys.argv[1]); lease.__enter__()"
            with SessionLease(path):
                result = subprocess.run([sys.executable, "-c", script, path], capture_output=True, timeout=5)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"Another trial session", result.stderr)
            result = subprocess.run([sys.executable, "-c", script, path], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)


class WorkerTests(unittest.TestCase):
    def test_close_queued_during_scan_cleans_up_after_scan(self):
        from trial_manager import SessionWorker
        entered, release = threading.Event(), threading.Event()
        bridge = ManagedBridge([offer("short")])
        def scan_query(_products):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test release timeout")
            return bridge.offers
        session = OfferSession(lambda _serial: bridge)
        with patch.object(bridge, "query", side_effect=scan_query):
            worker = SessionWorker(session, lambda: [])
            worker.submit("scan", "device")
            try:
                self.assertTrue(entered.wait(2))
                worker.submit("close")
            finally:
                release.set()
                worker.thread.join(3)
        self.assertFalse(worker.thread.is_alive())
        self.assertTrue(bridge.closed)
        events = []
        while True:
            try:
                events.append(worker.events.get_nowait()[0])
            except queue.Empty:
                break
        self.assertIn("scan", events)
        self.assertIn("closed", events)
        self.assertNotIn("checkout", events)


if __name__ == "__main__":
    unittest.main()
