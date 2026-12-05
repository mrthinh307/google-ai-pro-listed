# Trial manager

The desktop surface follows the supplied reference: device controls above a large
checkbox table, with scan, registration, and finish-session actions below it.
All text remains English. This is an operational tool used beside an emulator;
light neutral surfaces and native Segoe UI typography support quick reading.
The offer table separates offers found by this project from offers found only in
the AI-2028 catalog. The latter appears only when the current signed-in account
returns the candidate with a first pricing phase of exactly zero. Percentage-discount
offers are excluded. Keep the AI-2028-only section visible with a clear empty state.

The palette uses a light blue-gray background, white content areas, dark navy text,
and blue for the primary action. Status messages use text as well as color.
Native checkboxes support mouse and keyboard selection; every scan checks all rows.
The table scrolls independently while the action buttons remain visible.

One background worker owns the device session. Scanning never opens checkout.
The displayed snapshot stays attached to the selected device until finish or close.
Registration sends only the checked rows and never presses Subscribe. Checkout
blocks additional launches and device changes until the user finishes the session.
Selection stays editable by default. The Auto-lock selection toggle optionally
locks checkboxes and bulk selection during checkout; turning it off unlocks them
without changing their values. Editing the table never modifies a sent checkout.
Loading, empty, no-device, rejected-checkout, and connection-error states remain
visible in the window; details are available in the session log.
