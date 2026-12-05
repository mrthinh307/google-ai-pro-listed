# -*- coding: utf-8 -*-
"""
Google AI Pro trial checker
--------------------------------------------------
1. Query known Google AI Pro trial SKUs.
2. Keep offers whose first pricing phase is free.
3. Sort by trial duration, shortest first.
4. Open one Play checkout containing all discovered trial offers.

Usage:
    python pro_trials.py                     # query and open all offers
    python pro_trials.py --scan              # scan only; do not open checkout
    python pro_trials.py --serial 127.0.0.1:16448 --scan
    python pro_trials.py --list-devices      # list online devices
"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from session_lock import SessionLease


# ---------------------------------------------------------------------------
# Candidate SKUs
# ---------------------------------------------------------------------------
CANDIDATE_SKUS = [
    "g1.play.helium",
    "g1.2tb.ai.18months_eft",
    "g1.2tb.ai.15months_eft",
    "g1.2tb.ai.12months_eft",
    "g1.2tb.ai.9months_eft",
    "g1.2tb.ai.6months_eft",
    "g1.2tb.ai.4months_eft",
    "g1.2tb.ai.3months_eft",
    "g1.2tb.ai.2months_eft",
    "g1.2tb.ai.1month_eft",
    "g1.2tb.ai.subs_variant",
    "g1.5tb.ai.12months_eft",
    "g1.5tb.ai.6months_eft",
    "g1.30tb.ai.12months_eft",
    "g1.play.2tb.ai",
    "g1.play.2tb.ai.student",
    "g1.play.ai",
    "g1.ai.2tb.12months_eft",
    "g1.ai.5tb.12months_eft",
    "g1.gemini.2tb.12months_eft",
]


# ---------------------------------------------------------------------------
# Period to months
# ---------------------------------------------------------------------------
_PERIOD_RE = re.compile(r"P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)W)?(?:(\d+)D)?")


def period_to_months(period):
    if not period:
        return 0.0
    m = _PERIOD_RE.fullmatch(str(period).strip())
    if not m:
        return 0.0
    years = int(m.group(1) or 0)
    months = int(m.group(2) or 0)
    weeks = int(m.group(3) or 0)
    days = int(m.group(4) or 0)
    return years * 12 + months + weeks * 7 / 30.0 + days / 30.0


def months_label(months):
    if months <= 0:
        return "?"
    if abs(months - round(months)) < 0.01:
        n = int(round(months))
        if n % 12 == 0 and n >= 12:
            years = n // 12
            return "%d months (%d year%s)" % (n, years, "" if years == 1 else "s")
        return "%d month%s" % (n, "" if n == 1 else "s")
    return "%.1f months" % months


# ---------------------------------------------------------------------------
# ADB devices
# ---------------------------------------------------------------------------
def adb_path():
    for p in (r"C:\Program Files\Netease\MuMuPlayer\nx_device\12.0\shell\adb.exe",
              r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe",
              "C:\\Users\\%s\\AppData\\Local\\Android\\Sdk\\platform-tools\\adb.exe" % os.environ.get("USERNAME", ""),
              "adb.exe", "adb"):
        if p.startswith("C:") and not os.path.exists(p):
            continue
        try:
            subprocess.run([p, "version"], capture_output=True, timeout=8, check=True)
            return p
        except Exception:
            continue
    return "adb"


def _serial_priority(serial):
    preferred = {
        "127.0.0.1:16384": 0,
        "127.0.0.1:16416": 1,
        "127.0.0.1:16448": 2,
        "127.0.0.1:7555": 3,
    }
    if serial in preferred:
        return preferred[serial]
    if serial.startswith("127.0.0.1:"):
        return 100
    if serial.startswith("emulator-"):
        return 200
    return 150


def _dedupe_devices(devices, fingerprints):
    """Collapse transport aliases while retaining devices without a fingerprint."""
    selected = {}
    result = []
    for serial in devices:
        fingerprint = (fingerprints.get(serial) or "").strip()
        if not fingerprint or fingerprint.lower() == "null":
            result.append(serial)
            continue
        previous = selected.get(fingerprint)
        if previous is None:
            selected[fingerprint] = serial
            result.append(serial)
            continue
        if _serial_priority(serial) < _serial_priority(previous):
            result[result.index(previous)] = serial
            selected[fingerprint] = serial
    return result


def _device_fingerprint(adb, serial):
    try:
        result = subprocess.run(
            [adb, "-s", serial, "shell", "-n", "settings", "get", "secure", "android_id"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=8,
            encoding="utf-8",
            errors="replace",
        )
    except Exception:
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def mumu_endpoints(adb):
    """Read the actual ports of running MuMu instances, including clones."""
    for parent in Path(adb).resolve().parents:
        manager = parent / "nx_main" / "MuMuManager.exe"
        if not manager.is_file():
            continue
        try:
            result = subprocess.run(
                [str(manager), "info", "-v", "all"], capture_output=True,
                stdin=subprocess.DEVNULL, timeout=8, check=True,
                text=True, encoding="utf-8", errors="replace",
            )
            return parse_mumu_endpoints(json.loads(result.stdout))
        except (OSError, subprocess.SubprocessError, ValueError):
            return []
    return []


def parse_mumu_endpoints(info):
    endpoints = []
    if not isinstance(info, dict):
        return endpoints
    for row in info.values():
        if not isinstance(row, dict) or not row.get("is_android_started"):
            continue
        port = row.get("adb_port")
        if isinstance(port, int) and 0 < port < 65536:
            endpoints.append("%s:%d" % (row.get("adb_host_ip") or "127.0.0.1", port))
    return endpoints


def device_responds(adb, serial):
    try:
        result = subprocess.run(
            [adb, "-s", serial, "shell", "-n", "id"], capture_output=True,
            stdin=subprocess.DEVNULL, timeout=5,
        )
    except subprocess.TimeoutExpired:
        print("[WARN] Skipping %s: ADB shell timed out; root status is unknown." % serial)
        return False
    except OSError as exc:
        print("[WARN] Cannot probe %s: %s" % (serial, exc))
        return False
    if result.returncode != 0 or not re.search(rb"\buid=\d+", result.stdout):
        print("[WARN] Skipping %s: %s" % (
            serial, result.stderr.decode("utf-8", "replace").strip() or "no valid shell response",
        ))
        return False
    return True


def list_devices(dedupe=True):
    """Return online devices, collapsing multiple transports for one device."""
    adb = adb_path()
    endpoints = mumu_endpoints(adb) or [
        "127.0.0.1:" + port for port in ("16384", "16416", "16448", "7555", "62001", "21503")
    ]
    for endpoint in endpoints:
        try:
            subprocess.run([adb, "connect", endpoint],
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=8)
        except (OSError, subprocess.SubprocessError):
            continue
    try:
        out = subprocess.run([adb, "devices"], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, timeout=15,
                             encoding="utf-8", errors="replace").stdout
    except Exception:
        return []
    devices = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if not line or "\t" not in line:
            continue
        serial, state = line.split("\t", 1)
        if state.strip() == "device" and device_responds(adb, serial.strip()):
            devices.append(serial.strip())
    if not dedupe:
        return devices
    fingerprints = {serial: _device_fingerprint(adb, serial) for serial in devices}
    return _dedupe_devices(devices, fingerprints)


def choose_serial(explicit):
    """Use the explicit serial or the first online logical device."""
    devices = list_devices(dedupe=not bool(explicit))
    if explicit:
        if explicit not in devices:
            print("[!] Device %s is not online; available devices: %s" % (explicit, devices or "(none)"))
            # Try connecting directly once.
            adb = adb_path()
            subprocess.run([adb, "connect", explicit], capture_output=True, timeout=10)
            devices = list_devices(dedupe=False)
            if explicit not in devices:
                return None, devices
        return explicit, devices
    if not devices:
        return None, devices
    print("Online devices:")
    for serial in devices:
        print("  " + serial)
    print("Automatically selected: %s" % devices[0])
    return devices[0], devices


# ---------------------------------------------------------------------------
# Load the bridge and pin the selected device.
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
LIB_DIRS = [os.path.join(HERE, "_plan_a_lib"), HERE]


def configure_console():
    """Use UTF-8 output for Windows terminals."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def load_bridge(serial):
    for p in LIB_DIRS:
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)

    try:
        import multiline_ultra as M
    except Exception as exc:
        print("[ERROR] Could not load the billing bridge: %s" % exc)
        print("        Make sure _plan_a_lib is next to this script.")
        raise SystemExit(1)

    try:
        import plan_a_device as device
    except Exception as exc:
        print("[ERROR] Could not load the device module: %s" % exc)
        raise SystemExit(1)

    # Keep the selected serial instead of letting the bridge choose another device.
    device.SERIAL = serial
    device.pick_device = lambda: None
    return M


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------
def scan_trials(bridge, candidates):
    print("[1/3] Querying %d candidate SKUs..." % len(candidates))
    try:
        offers = bridge.query(candidates)
    except Exception as exc:
        print("      [ERROR] Query failed: %s" % exc)
        print("              Common causes: network failure, Play not ready, or Frida disconnected.")
        return None
    print("      Received %d offers" % len(offers))

    trials = []
    seen = set()
    for row in offers:
        prod = row.get("product")
        token = row.get("token")
        if not prod or not token or prod in seen:
            continue
        phases = row.get("phases")
        if not isinstance(phases, list) or not phases:
            continue
        head = phases[0]
        try:
            micros = int(head.get("micros"))
        except (TypeError, ValueError):
            continue
        if micros != 0:
            continue
        period = head.get("period")
        months = period_to_months(period)
        if months <= 0:
            continue
        seen.add(prod)
        trials.append({
            "product": prod,
            "offerId": row.get("id") or "(base)",
            "token": token,
            "period": period,
            "months": months,
        })

    trials.sort(key=lambda x: x["months"])
    return trials


def print_trials(trials):
    if not trials:
        print("      [ERROR] No free trial offers are available.")
        return
    print("\n[2/3] Available free trial offers (sorted by duration):")
    print("      %-3s %-32s %-16s %s" % ("#", "SKU", "Offer", "Duration"))
    print("      " + "-" * 70)
    for i, t in enumerate(trials, 1):
        print("      %-3d %-32s %-16s %s"
              % (i, t["product"], t["offerId"], months_label(t["months"])))
    print("      " + "-" * 70)
    span = trials[-1]["months"]
    print("      Total: %d offer(s), longest %s, shortest %s"
          % (len(trials), months_label(span), months_label(trials[0]["months"])))
    print("      Benefits last approximately %s (based on the longest offer; durations are not additive)" % months_label(span))


def build_all_trial_launch_message(trials):
    items = [
        {"product": trial["product"], "offerToken": trial["token"], "keep": False}
        for trial in trials
    ]
    return {
        "action": "launch",
        "stage": "stack-trials",
        "oldToken": "",
        "items": items,
        "expectedProducts": [trial["product"] for trial in trials],
    }


def select_offer(trials):
    while True:
        try:
            raw = input("Offer number [1-%d, 0=cancel] (press Enter): " % len(trials)).strip()
        except (EOFError, KeyboardInterrupt):
            print("\nCancelled.")
            return None
        if raw == "0":
            print("Cancelled.")
            return None
        if raw.isascii() and raw.isdigit() and 1 <= int(raw) <= len(trials):
            return trials[int(raw) - 1]
        print("[ERROR] Enter a number from 1 to %d, or 0 to cancel." % len(trials))


def launch_trials(bridge, trials):
    if not trials:
        print("[ERROR] No trial offers are available to launch.")
        return False
    msg = build_all_trial_launch_message(trials)
    print("\n[3/3] Opening checkout with %d trial offers..." % len(trials))
    try:
        bridge.launch(msg)
    except Exception as exc:
        print("      [ERROR] Could not open checkout: %s" % exc)
        print("              Common causes: network failure, a previous transaction is still processing, or a Play cache error.")
        return False
    print("      [OK] Checkout opened with %d offer(s)." % len(trials))
    return True


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv=None):
    configure_console()
    ap = argparse.ArgumentParser(description="Google AI Pro trial checker", add_help=False)
    ap._optionals.title = "options"
    ap.add_argument("-h", "--help", action="help", help="show this help and exit")
    ap.add_argument("--serial", default=None, help="ADB device serial, for example 127.0.0.1:16448")
    ap.add_argument("--scan", action="store_true", help="scan only; do not open checkout")
    ap.add_argument("--list-devices", action="store_true", help="list online devices")
    ap.add_argument("--skus", default=None, help="custom comma-separated SKU list")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--all-offers", action="store_true",
                      help="open all discovered offers (the default)")
    mode.add_argument("--choose-offer", action="store_true",
                      help="optionally choose one offer from the scanned list")
    args = ap.parse_args(argv)

    if args.list_devices:
        devs = list_devices()
        if devs:
            print("Online devices:")
            for d in devs:
                print("  " + d)
        else:
            print("No responsive ADB devices. Check the warnings above and the emulator's ADB connection.")
        return 0

    serial, devices = choose_serial(args.serial)
    if not serial:
        if not devices:
            print("[ERROR] No responsive ADB devices. Check the warnings above and the emulator's ADB connection.")
        else:
            print("[ERROR] Multiple devices found; pass --serial to select one device:")
            for d in devices:
                print("      " + d)
            print("    Example: python pro_trials.py --serial %s" % devices[0])
        return 1

    print("Device: %s\n" % serial)

    candidates = CANDIDATE_SKUS
    if args.skus:
        candidates = [s.strip() for s in args.skus.split(",") if s.strip()]

    M = load_bridge(serial)
    try:
        with SessionLease(), M.FridaBridge() as bridge:
            trials = scan_trials(bridge, candidates)
            if trials is None:
                return 1
            print_trials(trials)
            if args.scan:
                print("\n(--scan: scan only; checkout will not be opened)")
                return 0
            if not trials:
                return 1
            if args.choose_offer:
                selected = select_offer(trials)
                if selected is None:
                    return 0
                trials = [selected]
            ok = launch_trials(bridge, trials)
            if ok:
                scope = "only the selected offer" if args.choose_offer else "all discovered offers"
                print("""
---------------------------------------------------------------
                Check the checkout screen on the emulator:

                  - The checkout should contain %s
                  - Today's charge must be US$0.00

                If the information is correct:
                  1. Tap [Subscribe]
                  2. Check the final confirmation page (duration and cancellation date)
                  3. Tap [Subscribe] once more
                  4. Wait for processing to finish; do not disconnect the network

                [WARN] If the network drops during processing, the order may be cancelled and need to be retried.
---------------------------------------------------------------""" % scope)
            return 0 if ok else 1
    except Exception as exc:
        print("\n[ERROR] Program failed: %s" % exc)
        print("        If this is a Frida connection error, reopen Google One in the emulator and try again.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
