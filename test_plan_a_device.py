import subprocess
import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).parent / "_plan_a_lib"))
import plan_a_device as device
import pro_trials


class AdbShellExecutionTests(TestCase):
    def setUp(self):
        self.saved_su = device.USE_SU
        self.saved_adb = device.ADB
        self.saved_serial = device.SERIAL
        device.USE_SU = False

    def tearDown(self):
        device.USE_SU = self.saved_su
        device.ADB = self.saved_adb
        device.SERIAL = self.saved_serial

    def test_su_root_does_not_restart_adbd(self):
        def sh(*args, **kwargs):
            if args == ("shell", "id"):
                return "uid=2000(shell)"
            if args == ("shell", "su -c id"):
                return "uid=0(root)"
            raise AssertionError("Unexpected command: %r" % (args,))
        with patch.object(device, "sh", side_effect=sh):
            device.ensure_root()
        self.assertTrue(device.USE_SU)

    def test_su_mode_wraps_shell_and_server_commands_but_not_push(self):
        import shlex
        device.ADB = "adb"
        device.SERIAL = "serial"
        device.USE_SU = True
        for script in ("id", "ps -A | grep frida", "/data/local/tmp/frida-server -l 0.0.0.0:27042"):
            command = device.adb_command("shell", script)
            self.assertEqual(command[:5], ["adb", "-s", "serial", "shell", "-n"])
            self.assertEqual(shlex.split(command[5]), ["su", "-c", script])
        self.assertEqual(device.adb_command("push", "local", "remote"),
                         ["adb", "-s", "serial", "push", "local", "remote"])

    def test_discovers_running_clone_port_from_mumu_metadata(self):
        info = {
            "0": {"is_android_started": False, "adb_port": 16384},
            "8": {"is_android_started": True, "adb_port": 16640, "adb_host_ip": "127.0.0.1"},
            "9": {"is_android_started": True, "adb_port": "invalid"},
        }
        self.assertEqual(pro_trials.parse_mumu_endpoints(info), ["127.0.0.1:16640"])

    def test_list_excludes_stale_transport_and_connects_actual_clone_port(self):
        def run(command, **kwargs):
            if command[1] == "devices":
                return subprocess.CompletedProcess(command, 0,
                    "List of devices attached\n127.0.0.1:7555\tdevice\n127.0.0.1:16640\tdevice\n", "")
            if command[1] == "connect":
                self.assertEqual(command[2], "127.0.0.1:16640")
                return subprocess.CompletedProcess(command, 0, b"connected", b"")
            if command[2] == "127.0.0.1:7555":
                raise subprocess.TimeoutExpired(command, 5)
            return subprocess.CompletedProcess(command, 0, b"uid=0(root)", b"")
        with patch.object(pro_trials, "adb_path", return_value="adb"), \
             patch.object(pro_trials, "mumu_endpoints", return_value=["127.0.0.1:16640"]), \
             patch.object(pro_trials.subprocess, "run", side_effect=run):
            self.assertEqual(pro_trials.list_devices(dedupe=False), ["127.0.0.1:16640"])

    def test_root_timeout_reports_transport_failure_not_missing_root(self):
        with patch.object(device, "sh", side_effect=subprocess.TimeoutExpired("adb shell id", 8)), \
             patch.object(device.time, "sleep"), \
             self.assertRaisesRegex(RuntimeError, "ADB shell is unavailable"):
            device.ensure_root()

    def test_root_check_recovers_from_transient_timeout(self):
        with patch.object(device, "sh", side_effect=[subprocess.TimeoutExpired("adb", 8), "uid=0(root)"]), \
             patch.object(device.time, "sleep"):
            device.ensure_root()

    def test_root_restart_waits_for_device_and_rechecks_id(self):
        ready = False
        def sh(*args, **kwargs):
            nonlocal ready
            if args == ("root",):
                return "restarting adbd as root"
            if args == ("shell", "su -c id"):
                raise RuntimeError("su unavailable")
            if args == ("wait-for-device",):
                ready = True
                return ""
            if args == ("shell", "id"):
                return "uid=0(root)" if ready else "uid=2000(shell)"
            raise AssertionError(args)
        with patch.object(device, "sh", side_effect=sh):
            device.ensure_root()

    def test_failed_adb_command_retains_stderr(self):
        result = subprocess.CompletedProcess([], 1, b"", b"error: device offline")
        with patch.object(device.subprocess, "run", return_value=result), \
             self.assertRaisesRegex(RuntimeError, "device offline"):
            device.sh("shell", "id", check=True)

    def test_non_root_su_result_reports_unavailable_root(self):
        with patch.object(device, "sh", return_value="uid=2000(shell)"), \
             self.assertRaisesRegex(RuntimeError, "Root is unavailable"):
            device.ensure_root()

    def test_automatically_selects_first_online_device(self):
        devices = ["127.0.0.1:16384", "127.0.0.1:16416"]
        with patch.object(pro_trials, "list_devices", return_value=devices):
            self.assertEqual(pro_trials.choose_serial(None), (devices[0], devices))

    def test_no_online_devices_returns_no_selection(self):
        with patch.object(pro_trials, "list_devices", return_value=[]):
            self.assertEqual(pro_trials.choose_serial(None), (None, []))

    def test_explicit_device_overrides_first_device(self):
        devices = ["127.0.0.1:16384", "127.0.0.1:16416"]
        with patch.object(pro_trials, "list_devices", return_value=devices):
            self.assertEqual(pro_trials.choose_serial(devices[1]), (devices[1], devices))

    def test_shell_commands_are_noninteractive(self):
        device.ADB = "adb"
        device.SERIAL = "127.0.0.1:16384"
        completed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=b"uid=0(root)\n", stderr=b""
        )

        with patch.object(device.subprocess, "run", return_value=completed) as run:
            self.assertEqual(device.sh("shell", "id"), "uid=0(root)")

        command = run.call_args.args[0]
        self.assertEqual(
            command,
            ["adb", "-s", "127.0.0.1:16384", "shell", "-n", "id"],
        )
        self.assertIs(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_prefers_the_mumu_embedded_adb(self):
        mumu_adb = r"C:\Program Files\Netease\MuMuPlayer\nx_device\12.0\shell\adb.exe"

        def exists(path):
            return path == mumu_adb

        with patch.object(pro_trials.os.path, "exists", side_effect=exists):
            with patch.object(pro_trials.subprocess, "run"):
                self.assertEqual(pro_trials.adb_path(), mumu_adb)

    def test_collapses_multiple_serial_aliases_for_one_device(self):
        devices = ["127.0.0.1:16384", "127.0.0.1:7555", "emulator-5554"]
        fingerprints = {serial: "same-device" for serial in devices}

        self.assertEqual(
            pro_trials._dedupe_devices(devices, fingerprints),
            ["127.0.0.1:16384"],
        )


if __name__ == "__main__":
    main()
