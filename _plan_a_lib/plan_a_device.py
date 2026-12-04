"""ADB, root, Frida, and Google One setup helpers for Plan A."""

import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PKG = "com.google.android.apps.subscriptions.red"
VENDING = "com.android.vending"
ADB = None
SERIAL = None
FRIDA_PROCESS = None
USE_SU = False

ADB_CANDIDATES = [
    os.environ.get("ADB_PATH", ""),
    r"C:\Program Files\Netease\MuMuPlayer\nx_device\12.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMu\emulator\nemu\vmonitor\bin\adb_server.exe",
    r"C:\Program Files\Netease\MuMu\nx_main\adb.exe",
    r"C:\Program Files (x86)\Netease\MuMuPlayer-12.0\shell\adb.exe",
    "adb.exe", "adb",
    os.path.expanduser("~/Library/Android/sdk/platform-tools/adb"),
    "/opt/homebrew/bin/adb", "/usr/local/bin/adb", "/usr/bin/adb",
]


def find_adb():
    for candidate in ADB_CANDIDATES:
        if not candidate:
            continue
        if candidate in ("adb", "adb.exe") or Path(candidate).exists():
            try:
                subprocess.run([candidate, "version"], capture_output=True, timeout=5)
                return candidate
            except Exception:
                continue
    sys.exit("ADB not found; install Android platform-tools and add it to PATH.")


def adb_command(*args):
    command = [ADB] + (["-s", SERIAL] if SERIAL else []) + list(args)
    if args and args[0] == "shell":
        shell_args = list(args[1:])
        if USE_SU:
            script = shell_args[0] if len(shell_args) == 1 else shlex.join(shell_args)
            shell_args = ["su -c " + shlex.quote(script)]
        command = [ADB] + (["-s", SERIAL] if SERIAL else []) + ["shell", "-n"] + shell_args
    return command


def sh(*args, timeout=60, check=False):
    command = adb_command(*args)
    result = subprocess.run(
        command, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
        raise RuntimeError("ADB %s failed (exit %d): %s" % (
            SERIAL or "device", result.returncode, detail[:300],
        ))
    return result.stdout.decode("utf-8", "ignore").strip()


def note(message):
    print("   %s" % message, flush=True)


def ok(message):
    print("   [OK] %s" % message, flush=True)


def warn(message):
    print("   [!] %s" % message, flush=True)


def pick_device():
    global SERIAL
    output = sh("devices")
    lines = [line for line in output.splitlines()[1:] if "\tdevice" in line]
    if not lines:
        for port in ("16384", "7555", "16416", "62001", "21503"):
            try:
                sh("connect", "127.0.0.1:%s" % port, timeout=10)
            except Exception:
                pass
            output = sh("devices")
            lines = [line for line in output.splitlines()[1:] if "\tdevice" in line]
            if lines:
                note("Connected to emulator 127.0.0.1:%s" % port)
                break
    if not lines:
        sys.exit("No device detected; start MuMu and enable ADB debugging.")
    SERIAL = lines[0].split("\t")[0]
    ok("Connected to device: %s" % SERIAL)


def ensure_root():
    global USE_SU
    USE_SU = False
    def current_id():
        for attempt in range(2):
            try:
                output = sh("shell", "id", timeout=8, check=True)
                if not re.search(r"\buid=\d+", output):
                    raise RuntimeError("shell id returned no valid user ID")
                return output
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                if attempt == 1:
                    raise RuntimeError(
                        "Cannot check root on %s: ADB shell is unavailable (%s). "
                        "Check this instance's ADB port and restart it if unresponsive." % (SERIAL, exc)
                    ) from exc
                time.sleep(1)

    def is_root(output):
        return re.search(r"\buid=0(?:\D|$)", output) is not None

    if is_root(current_id()):
        return
    # MuMu can provide root through su while adb root breaks its transport.
    try:
        if is_root(sh("shell", "su -c id", timeout=8, check=True)):
            USE_SU = True
            return
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        pass
    root_error = ""
    try:
        sh("root", timeout=20, check=True)
        sh("wait-for-device", timeout=10, check=True)
        if is_root(current_id()):
            return
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        root_error = str(exc)
    try:
        output = sh("shell", "su -c id", timeout=8, check=True)
        if is_root(output):
            USE_SU = True
            return
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(
            "Root access could not be verified on %s. adb root: %s; su: %s" % (
                SERIAL, root_error or "did not grant root", exc,
            )
        ) from exc
    raise RuntimeError(
        "Root is unavailable on %s (su returned: %s). Enable ROOT for this "
        "MuMu instance and restart it." % (SERIAL, output)
    )


def kill_frida_processes():
    sh("shell", "ps -A | grep frida | awk '{print $2}' | xargs -r kill -9")


def stop_frida_server():
    global FRIDA_PROCESS
    if FRIDA_PROCESS and FRIDA_PROCESS.poll() is None:
        try:
            FRIDA_PROCESS.terminate()
            FRIDA_PROCESS.wait(timeout=3)
        except Exception:
            try:
                FRIDA_PROCESS.kill()
            except Exception:
                pass
    FRIDA_PROCESS = None
    kill_frida_processes()


def ensure_frida_server(port=27042):
    """Match the host Frida version and keep the server running through ADB."""
    global FRIDA_PROCESS
    stop_frida_server()
    try:
        import frida
        version = frida.__version__
    except Exception:
        sys.exit("Frida is not installed; install the project dependencies first.")
    remote = "/data/local/tmp/frida-server-%s" % version
    if not sh("shell", "ls %s 2>/dev/null" % remote):
        abi = sh("shell", "getprop ro.product.cpu.abi") or "arm64-v8a"
        arch = {
            "arm64-v8a": "arm64", "armeabi-v7a": "arm", "armeabi": "arm",
            "x86_64": "x86_64", "x86": "x86",
        }.get(abi, "arm64")
        import lzma
        import urllib.request
        url = (
            "https://github.com/frida/frida/releases/download/%s/"
            "frida-server-%s-android-%s.xz" % (version, version, arch)
        )
        note("Downloading %s" % url)
        packed = Path(tempfile.gettempdir()) / "plan-a-frida-server.xz"
        raw = Path(tempfile.gettempdir()) / "plan-a-frida-server"
        with urllib.request.urlopen(url, timeout=120) as response, open(packed, "wb") as target:
            target.write(response.read())
        with lzma.open(packed, "rb") as source, open(raw, "wb") as target:
            target.write(source.read())
        sh("push", str(raw), remote, timeout=180, check=True)
        sh("shell", "chmod 755 %s" % remote, check=True)
    command = adb_command("shell", "%s -l 0.0.0.0:%d" % (remote, port))
    FRIDA_PROCESS = subprocess.Popen(
        command, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(30):
        if ":%d" % port in sh("shell", "ss -ltnp | grep %d" % port):
            ok("frida-server %s is listening on port %d" % (version, port))
            return
        if FRIDA_PROCESS.poll() is not None:
            break
        time.sleep(0.5)
    stop_frida_server()
    sys.exit("Could not start frida-server; check root access and the device port state.")


def ensure_vending():
    if sh("shell", "pidof %s" % VENDING):
        return
    sh("shell", "monkey -p %s -c android.intent.category.LAUNCHER 1" % VENDING, timeout=30)
    for _ in range(20):
        time.sleep(1)
        if sh("shell", "pidof %s" % VENDING):
            time.sleep(2)
            return
    warn("Play Store did not start; open Play Store manually and try again.")


def ensure_network():
    proxy = sh("shell", "settings get global http_proxy")
    if proxy and proxy not in ("null", ":0"):
        sh("shell", "settings put global http_proxy :0")
        warn("Removed the device proxy (previous value: %s)" % proxy)
    for package in ("com.github.metacubex.clash.meta", "com.github.kr328.clash"):
        if sh("shell", "pm list packages | grep -q %s && echo yes" % package):
            sh("shell", "am force-stop %s" % package)
            warn("Temporarily stopped %s" % package)


def launch_app():
    sh("shell", "am force-stop %s" % PKG)
    time.sleep(1)
    sh("shell", "monkey -p %s -c android.intent.category.LAUNCHER 1" % PKG)
    for attempt in range(25):
        time.sleep(1)
        pid = sh("shell", "pidof %s" % PKG)
        if pid.strip().isdigit():
            if attempt >= 3:
                time.sleep(2)
            return int(pid)
    sh("shell", "am start -n %s/%s.LauncherActivity" % (PKG, PKG))
    for _ in range(10):
        time.sleep(1)
        pid = sh("shell", "pidof %s" % PKG)
        if pid.strip().isdigit():
            time.sleep(2)
            return int(pid)
    return 0
