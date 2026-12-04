import subprocess
import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).parent / "_plan_a_lib"))
import plan_a_device as device
import pro_trials


class AdbShellExecutionTests(TestCase):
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
