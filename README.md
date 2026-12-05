# Google AI Pro Trial Checker

Review available Pro trials in a desktop table and open checkout for the offers you select.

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
2. Double-click `start_trials.bat` to open the desktop manager.
3. The first online device is selected automatically. Click **Scan offers**.
4. All offers start checked. Uncheck any you do not want, then click **Start registration**.
5. Confirm **Subscribe** yourself in Google Play after reviewing prices and renewal dates.
6. Click **Finish session** after completing or cancelling checkout. You can scan again.

The offer table has separate **Current project offers** and **AI-2028-only offers**
sections. The second section compares the AI-2028 SKU catalog with this project's
catalog, then shows only offers actually returned for the signed-in account whose
first phase costs exactly $0. Percentage discounts such as 75%, 80%, 85%, and 90%
are excluded. The AI-2028-only section remains visible when no matching trial is available.
Its candidate SKUs are kept in `ai_2028_only_skus.json`.

The table, selection controls, device selector, and action buttons stay available
while operations run. Actions execute in click order. If checkout is already open,
another registration click reports that state; finish the session before opening another.
Table edits do not change a checkout already sent to Google Play.

For manual registration on the web, click **Google One queue** and drag the checked
offers into order. Paste a Google One invitation URL with **Set invitation link**,
then click **Open invitation** to review and confirm it yourself in your browser.
The queue highlights the next row after opening a link. Use **Open Google One** to
check your account when you have no invitation link. The order and links stay in
the Manager after **Finish session** and are cleared when you close the Manager.

Keep the same Google account during a session. If you switch accounts in the
emulator, finish the session and scan again. Only one tool session can run at a time.

Use `scan_trials.bat` to list offers without opening checkout.
Optional: run `choose_offer.bat` to open just one offer. Enter its number and
press Enter, or enter `0` to cancel.
The equivalent CLI option is `--choose-offer`.
For the original all-offers CLI, run `.venv\Scripts\python.exe pro_trials.py`.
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
