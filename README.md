# Google AI Pro Trial Checker

List available Pro trials and open all discovered offers in one Google Play checkout.

## Setup (Windows)

1. Install [Python 3.13](https://www.python.org/downloads/windows/) with the **Python launcher**.
2. Install MuMu, enable **Root** and **ADB debugging**, then restart the emulator.
3. Install Google One and Google Play in the emulator and sign in.
4. Download and extract the complete project. Double-click `setup.bat`.
   Wait for **Setup complete**. Internet access is required.

Setup creates a local `.venv`, installs the pinned dependencies, and checks Python,
Frida, ADB, and the bundled APK. If MuMu is installed in a custom location,
add its ADB folder (or Android platform-tools) to Windows `PATH` before setup.

## Run

1. Open the emulator and wait for the Android home screen.
2. Double-click `start_trials.bat`.
3. The tool automatically selects and displays the first online device.
4. Review the offers and checkout. Confirm manually in Google Play only after
   checking the price and renewal dates.

Use `scan_trials.bat` to list offers without opening checkout.
Optional: run `choose_offer.bat` to open just one offer. Enter its number and
press Enter, or enter `0` to cancel. `start_trials.bat` still opens all offers.
The equivalent CLI option is `--choose-offer`.
To use a different device, run `.venv\Scripts\python.exe pro_trials.py --serial SERIAL`.
Availability depends on your account; trial durations are not added together.

## If something fails

- **Python / Frida error:** rerun `setup.bat` and read its error message.
- **Moved project / broken .venv:** rename `.venv` and rerun `setup.bat`.
- **Device offline / ADB timeout:** restart the affected MuMu instance; the tool
  detects its actual ADB port, including cloned instances. A timeout does not
  prove that root is disabled. Enable Root if a working shell reports no root access.
- Root through `su` is supported; the tool uses it before attempting `adb root`.
- **No offers:** check the account directly in Google One.

## Development

```bat
.venv\Scripts\python.exe -m unittest discover -v
```

Use Conventional Commits, for example `fix(setup): handle missing Python`.
