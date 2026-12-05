"""Native desktop offer selection; Google Play confirmation stays manual."""

import contextlib
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import pro_trials
from google_one_queue import GoogleOneQueue
from trial_session import OfferSession


class EventLog:
    def __init__(self, events):
        self.events = events

    def write(self, text):
        if text.strip():
            self.events.put(("log", text.rstrip()))
        return len(text)

    def flush(self):
        pass


class SessionWorker:
    """All ADB/Frida operations run serially off the Tk thread."""

    def __init__(self, session, discovery):
        self.session = session
        self.discovery = discovery
        self.commands = queue.Queue()
        self.events = queue.Queue()
        self.thread = threading.Thread(target=self.run, name="trial-session", daemon=True)
        self.thread.start()

    def submit(self, command, argument=None):
        self.commands.put((command, argument))

    def run(self):
        while True:
            command, argument = self.commands.get()
            try:
                with contextlib.redirect_stdout(EventLog(self.events)), contextlib.redirect_stderr(EventLog(self.events)):
                    if command == "devices":
                        result = self.discovery()
                    elif command == "scan":
                        result = self.session.scan(argument)
                    elif command == "checkout":
                        result = self.session.open_checkout_keys(argument)
                    elif command == "finish":
                        result = self.session.finish()
                    elif command == "close":
                        result = self.session.close()
                    else:
                        raise ValueError("Unknown session action")
                self.events.put((command, result))
            except (Exception, SystemExit) as exc:
                self.events.put(("error", (command, str(exc), self.session.checkout_pending)))
            if command == "close":
                self.events.put(("closed", None))
                return


class TrialManager:
    BG = "#f3f5fa"
    DRAG_BG = "#eef3fc"
    INK = "#192944"
    MUTED = "#56647b"
    ACCENT = "#294d91"

    def __init__(self, root, session=None, discovery=pro_trials.list_devices, auto_refresh=True):
        self.root = root
        self.worker = SessionWorker(session or OfferSession(), discovery)
        self.google_one_queue = GoogleOneQueue(root)
        self.busy = False
        self.pending_operations = 0
        self.closing = False
        self.pending = False
        self.checkout_in_flight = False
        self.close_requested = False
        self.active = False
        self.offers = []
        self.row_frames = []
        self.check_vars = []
        self.check_offer_indices = []
        self.check_buttons = []
        self.product_labels = []
        self.dragged_frame = None
        self.logs = []
        self.log_window = None
        self.device = tk.StringVar()
        self.selection_note = tk.StringVar()
        self.count = tk.StringVar(value="0 offers / 0 selected")
        self.status = tk.StringVar(value="Find a device, then scan its available offers.")
        root.title("Pro Trial Manager")
        root.geometry("1080x860")
        root.minsize(860, 620)
        root.configure(background=self.BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.configure_style()
        self.build()
        self.update_controls()
        self.poll_id = root.after(80, self.poll)
        self.refresh_id = None
        if auto_refresh:
            self.refresh_id = root.after(150, self.refresh_devices)

    def configure_style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), foreground=self.INK)
        style.configure("TFrame", background=self.BG)
        style.configure("TLabel", background=self.BG)
        style.configure("Card.TFrame", background="white")
        style.configure("Card.TLabel", background="white")
        style.configure("Drag.TFrame", background=self.DRAG_BG)
        style.configure("Drag.TLabel", background=self.DRAG_BG)
        style.configure("Section.TLabel", background="white", font=("Segoe UI", 11, "bold"))
        style.configure("Muted.TLabel", foreground=self.MUTED)
        style.configure("CardMuted.TLabel", background="white", foreground=self.MUTED)
        style.configure("DragMuted.TLabel", background=self.DRAG_BG, foreground=self.MUTED)
        style.configure("TButton", padding=(12, 6), background="#e8edf6", borderwidth=0)
        style.map("TButton", background=[("active", "#dbe4f4")], foreground=[("disabled", "#7b8495")])
        style.configure("Primary.TButton", background=self.ACCENT, foreground="white", font=("Segoe UI", 10, "bold"))
        style.map("Primary.TButton", background=[("disabled", "#dce3ef"), ("active", "#1e3e7b")],
                  foreground=[("disabled", "#66758c"), ("!disabled", "white")])
        style.configure("TCombobox", padding=7)
        style.configure("Offer.TCheckbutton", background="white", padding=8, indicatorsize=17)
        style.configure("DragOffer.TCheckbutton", background=self.DRAG_BG, padding=8, indicatorsize=17)
        style.configure("Row.TSeparator", background="#e2e7f0")
        style.configure("Horizontal.TProgressbar", troughcolor=self.BG, background=self.ACCENT, borderwidth=0)
        style.configure("Header.TLabel", background="#eaf0f8", foreground=self.INK, padding=(12, 8),
                        font=("Segoe UI", 10, "bold"))

    def build(self):
        shell = ttk.Frame(self.root, padding=(24, 16))
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(2, weight=1)
        heading = ttk.Frame(shell)
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ttk.Label(heading, text="Pro Trial Manager", font=("Segoe UI", 25, "bold")).pack(anchor="w")
        ttk.Label(heading, text="Connect your device. Review offers. Confirm in Google Play.",
                  style="Muted.TLabel").pack(anchor="w", pady=(5, 0))

        device_card = ttk.Frame(shell, style="Card.TFrame", padding=12)
        device_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        device_card.columnconfigure(0, weight=1)
        ttk.Label(device_card, text="Connected device", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.device_combo = ttk.Combobox(device_card, textvariable=self.device, state="readonly")
        self.device_combo.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        self.refresh_button = ttk.Button(device_card, text="Refresh devices", command=self.refresh_devices)
        self.refresh_button.grid(row=1, column=1, padx=(0, 8))
        ttk.Button(device_card, text="View log", command=self.show_log).grid(row=1, column=2)
        ttk.Label(device_card, text="First online device selected automatically. Keep the same Google account until you finish.",
                  style="CardMuted.TLabel").grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))

        offer_card = ttk.Frame(shell, style="Card.TFrame", padding=12)
        offer_card.grid(row=2, column=0, sticky="nsew")
        offer_card.columnconfigure(0, weight=1)
        offer_card.rowconfigure(2, weight=1)
        toolbar = ttk.Frame(offer_card, style="Card.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(toolbar, text="Available trial offers", style="Section.TLabel").pack(side="left")
        ttk.Label(toolbar, textvariable=self.count, style="CardMuted.TLabel").pack(side="right")
        actions = ttk.Frame(offer_card, style="Card.TFrame")
        actions.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.all_button = ttk.Button(actions, text="Select all", command=lambda: self.select_all(True))
        self.all_button.pack(side="left", padx=(0, 8))
        self.none_button = ttk.Button(actions, text="Clear selection", command=lambda: self.select_all(False))
        self.none_button.pack(side="left")
        ttk.Button(actions, text="Google One queue", command=self.google_one_queue.show).pack(side="right")

        table = ttk.Frame(offer_card, style="Card.TFrame")
        table.grid(row=2, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(1, weight=1)
        header = ttk.Frame(table)
        header.grid(row=0, column=0, sticky="ew")
        self.configure_columns(header)
        for col, name in enumerate(("Select", "Trial period", "First phase", "Product / offer")):
            ttk.Label(header, text=name, style="Header.TLabel").grid(row=0, column=col, sticky="ew")
        self.canvas = tk.Canvas(table, background="white", highlightthickness=1, highlightbackground="#dbe2ed", height=280)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(table, orient="vertical", command=self.canvas.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.rows = ttk.Frame(self.canvas, style="Card.TFrame")
        self.rows.columnconfigure(0, weight=1)
        self.rows_window = self.canvas.create_window((0, 0), window=self.rows, anchor="nw")
        self.rows.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self.resize_table)
        self.root.bind("<MouseWheel>", self.scroll_table, add=True)
        self.empty = ttk.Label(self.canvas, text="No offers loaded\n\nSelect a device and click Scan offers.",
                               style="CardMuted.TLabel", justify="center", anchor="center")
        self.empty.place(relx=0.5, rely=0.5, anchor="center")
        ttk.Label(offer_card, textvariable=self.selection_note,
                  style="CardMuted.TLabel", wraplength=760).grid(row=3, column=0, sticky="w", pady=(12, 0))

        footer = ttk.Frame(shell)
        footer.grid(row=3, column=0, sticky="ew", pady=(16, 0))
        self.scan_button = ttk.Button(footer, text="Scan offers", command=self.scan)
        self.scan_button.pack(side="left", padx=(0, 10))
        self.checkout_button = ttk.Button(footer, text="Start registration", style="Primary.TButton", command=self.checkout)
        self.checkout_button.pack(side="left")
        self.finish_button = ttk.Button(footer, text="Finish session", command=self.finish)
        self.finish_button.pack(side="right")
        self.progress = ttk.Progressbar(shell, mode="indeterminate")
        self.progress.grid(row=4, column=0, sticky="ew", pady=(12, 8))
        self.progress.grid_remove()
        self.status_label = ttk.Label(shell, textvariable=self.status, wraplength=900)
        self.status_label.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        shell.bind("<Configure>", lambda event: self.status_label.configure(wraplength=max(300, event.width - 56)))
        ttk.Label(shell, text="Registration only opens checkout. You press Subscribe yourself in Google Play.",
                  style="Muted.TLabel", wraplength=800).grid(row=6, column=0, sticky="w", pady=(8, 0))

    @staticmethod
    def configure_columns(widget):
        for column, width in enumerate((105, 155, 125)):
            widget.columnconfigure(column, minsize=width)
        widget.columnconfigure(3, weight=1)

    def resize_table(self, event):
        self.canvas.itemconfigure(self.rows_window, width=event.width)
        wrap = max(180, event.width - 410)
        for label in self.product_labels:
            label.configure(wraplength=wrap)

    def scroll_table(self, event):
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if widget and (widget == self.canvas or str(widget).startswith(str(self.rows))):
            self.canvas.yview_scroll(-int(event.delta / 120), "units")

    def selected_indices(self):
        return [offer_index for offer_index, value in zip(self.check_offer_indices, self.check_vars) if value.get()]

    def update_controls(self):
        self.device_combo.configure(state="readonly")
        if self.pending or self.checkout_in_flight:
            note = "Selection and order stay editable. Changes do not update a checkout already sent to Google Play."
        else:
            note = "Drag rows (or press Alt+Up / Alt+Down) to set registration order. Uncheck any you do not want."
        self.selection_note.set(note)
        selected = self.selected_indices()
        self.count.set("%d offers / %d selected" % (len(self.offers), len(selected)))
        self.google_one_queue.refresh({
            (self.offers[i]["product"], self.offers[i]["offerId"]): pro_trials.months_label(self.offers[i]["months"])
            for i in selected
        })
        self.device_combo.bind("<<ComboboxSelected>>", lambda _event: self.update_controls())

    def set_status(self, text, error=False):
        self.status.set(text)
        self.status_label.configure(foreground="#9d2635" if error else self.INK)

    def submit(self, command, argument, status):
        if self.closing:
            return
        self.pending_operations += 1
        self.busy = True
        if command == "checkout":
            self.checkout_in_flight = True
        self.set_status(status)
        self.progress.start(12)
        self.progress.grid()
        self.update_controls()
        self.worker.submit(command, argument)

    def refresh_devices(self):
        self.submit("devices", None, "Finding responsive online devices...")

    def scan(self):
        if not self.device.get():
            self.set_status("No device selected. Click Refresh devices first.", True)
            return
        self.submit("scan", self.device.get(), "Scanning available offers. This may take a moment...")

    def checkout(self):
        selected = self.selected_indices()
        if self.pending or self.checkout_in_flight:
            self.set_status("A checkout is already open. Finish that session before starting another.", True)
            return
        if not selected:
            self.set_status("Select at least one offer before starting registration.", True)
            return
        offer_keys = [(self.offers[index]["product"], self.offers[index]["offerId"]) for index in selected]
        self.submit("checkout", offer_keys, "Opening checkout for %d selected offer(s)..." % len(offer_keys))

    def finish(self):
        if (self.pending or self.checkout_in_flight) and not messagebox.askyesno("Finish session", "Have you completed or cancelled checkout in Google Play?", parent=self.root):
            return
        self.submit("finish", None, "Ending the device session...")

    def select_all(self, selected):
        if not self.check_vars:
            self.set_status("Scan offers before changing the selection.", True)
            return
        for value in self.check_vars:
            value.set(selected)
        self.update_controls()

    def render_offers(self, offers, selected_keys=None, preferred_order=None):
        self.end_drag()
        for child in self.rows.winfo_children():
            child.destroy()
        self.offers = offers
        self.row_frames = []
        self.check_vars = []
        self.check_offer_indices = []
        self.check_buttons = []
        self.product_labels = []
        default_indices = list(range(len(offers)))
        if preferred_order is not None:
            by_key = {(offers[i]["product"], offers[i]["offerId"]): i for i in default_indices}
            ordered_indices = [by_key.pop(key) for key in preferred_order if key in by_key] + list(by_key.values())
        else:
            ordered_indices = default_indices
        wrap = max(180, self.canvas.winfo_width() - 410)
        for pos, index in enumerate(ordered_indices):
            offer = offers[index]
            identity = (offer["product"], offer["offerId"])
            selected = tk.BooleanVar(value=selected_keys is None or identity in selected_keys)
            row_frame = ttk.Frame(self.rows, style="Card.TFrame")
            self.configure_columns(row_frame)
            row_frame.grid(row=pos, column=0, sticky="ew")
            select_cell = ttk.Frame(row_frame, style="Card.TFrame")
            select_cell.grid(row=0, column=0, sticky="w", padx=(8, 4), pady=5)
            grip = ttk.Label(select_cell, text="⋮⋮", style="CardMuted.TLabel", cursor="fleur")
            grip.pack(side="left", padx=(0, 4))
            button = ttk.Checkbutton(select_cell, text=str(pos + 1), variable=selected,
                                     command=self.update_controls, style="Offer.TCheckbutton")
            button.pack(side="left")
            period_label = ttk.Label(row_frame, text=pro_trials.months_label(offer["months"]),
                                     style="Card.TLabel", anchor="w", cursor="fleur")
            period_label.grid(row=0, column=1, sticky="ew", padx=12, pady=5)
            phase_label = ttk.Label(row_frame, text="Free trial", style="Card.TLabel", anchor="w", cursor="fleur")
            phase_label.grid(row=0, column=2, sticky="ew", padx=12, pady=5)
            product_label = ttk.Label(row_frame, text=offer["product"] + "\n" + offer["offerId"],
                                      style="Card.TLabel", anchor="w", wraplength=wrap, cursor="fleur")
            product_label.grid(row=0, column=3, sticky="ew", padx=12, pady=5)
            ttk.Separator(row_frame, style="Row.TSeparator").grid(
                row=1, column=0, columnspan=4, sticky="ew")
            row_frame._styled = (row_frame, select_cell, grip, button, period_label, phase_label, product_label)
            for draggable in (row_frame, select_cell, grip, period_label, phase_label, product_label):
                draggable.bind("<ButtonPress-1>", lambda event, f=row_frame: self.start_drag(f, event))
                draggable.bind("<B1-Motion>", self.drag_motion)
                draggable.bind("<ButtonRelease-1>", self.end_drag)
            button.bind("<Alt-Up>", lambda _event, f=row_frame: self._nudge_row(f, -1))
            button.bind("<Alt-Down>", lambda _event, f=row_frame: self._nudge_row(f, 1))
            self.row_frames.append(row_frame)
            self.check_vars.append(selected)
            self.check_offer_indices.append(index)
            self.check_buttons.append(button)
            self.product_labels.append(product_label)
        if offers:
            self.empty.place_forget()
        else:
            self.empty.configure(text="No offers loaded\n\nSelect a device and click Scan offers.")
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        self.canvas.yview_moveto(0)
        self.update_controls()

    @staticmethod
    def _set_row_dragging(row_frame, dragging):
        frame, select_cell, grip, button, period_label, phase_label, product_label = row_frame._styled
        frame_style = "Drag.TFrame" if dragging else "Card.TFrame"
        label_style = "Drag.TLabel" if dragging else "Card.TLabel"
        frame.configure(style=frame_style)
        select_cell.configure(style=frame_style)
        grip.configure(style="DragMuted.TLabel" if dragging else "CardMuted.TLabel")
        button.configure(style="DragOffer.TCheckbutton" if dragging else "Offer.TCheckbutton")
        for label in (period_label, phase_label, product_label):
            label.configure(style=label_style)

    def move_offer(self, from_pos, to_pos):
        count = len(self.row_frames)
        if not (0 <= from_pos < count and 0 <= to_pos < count) or from_pos == to_pos:
            return False
        for items in (self.row_frames, self.check_vars, self.check_offer_indices,
                      self.check_buttons, self.product_labels):
            items.insert(to_pos, items.pop(from_pos))
        for pos, (frame, button) in enumerate(zip(self.row_frames, self.check_buttons)):
            frame.grid_configure(row=pos)
            button.configure(text=str(pos + 1))
        self.rows.update_idletasks()
        self.update_controls()
        return True

    def _nudge_row(self, row_frame, delta):
        if row_frame in self.row_frames:
            pos = self.row_frames.index(row_frame)
            self.move_offer(pos, pos + delta)
        return "break"

    def start_drag(self, row_frame, _event=None):
        if row_frame not in self.row_frames:
            return
        self.end_drag()
        self.dragged_frame = row_frame
        self._set_row_dragging(row_frame, True)
        self.check_buttons[self.row_frames.index(row_frame)].focus_set()

    def drag_motion(self, event):
        if self.dragged_frame is None or self.dragged_frame not in self.row_frames:
            return
        canvas_top = self.canvas.winfo_rooty()
        canvas_height = self.canvas.winfo_height()
        if canvas_height > 48:
            if event.y_root < canvas_top + 24:
                self.canvas.yview_scroll(-1, "units")
            elif event.y_root > canvas_top + canvas_height - 24:
                self.canvas.yview_scroll(1, "units")
        from_pos = self.row_frames.index(self.dragged_frame)
        to_pos = from_pos
        for i in range(from_pos):
            frame = self.row_frames[i]
            if event.y_root <= frame.winfo_rooty() + frame.winfo_height() / 2:
                to_pos = i
                break
        else:
            for i in range(len(self.row_frames) - 1, from_pos, -1):
                frame = self.row_frames[i]
                if event.y_root >= frame.winfo_rooty() + frame.winfo_height() / 2:
                    to_pos = i
                    break
        if to_pos != from_pos:
            self.move_offer(from_pos, to_pos)

    def end_drag(self, _event=None):
        if self.dragged_frame is not None:
            if self.dragged_frame in self.row_frames:
                self._set_row_dragging(self.dragged_frame, False)
            self.dragged_frame = None

    def poll(self):
        for _ in range(200):
            try:
                event, result = self.worker.events.get_nowait()
            except queue.Empty:
                break
            if event == "log":
                self.logs.append(result)
                self.logs = self.logs[-400:]
                if self.log_window is not None and self.log_window.winfo_exists():
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", result + "\n")
                    self.log_text.configure(state="disabled")
                    self.log_text.see("end")
                continue
            if event == "closed":
                self.destroy()
                return
            self.pending_operations = max(0, self.pending_operations - 1)
            self.busy = self.pending_operations > 0
            if not self.busy:
                self.progress.stop()
                self.progress.grid_remove()
            if self.closing:
                continue
            if event == "devices":
                self.device_combo.configure(values=result)
                if self.device.get() not in result:
                    self.device.set(result[0] if result else "")
                self.set_status("Device ready. Click Scan offers." if result else
                                "No responsive devices. Start your emulator and click Refresh devices.", not bool(result))
            elif event == "scan":
                self.active = True
                self.pending = False
                self.render_offers(result)
                self.set_status("Offers loaded. Adjust the selection, then click Start registration." if result else
                                "No eligible free trials were returned for this account.")
                if not result:
                    self.empty.configure(text="No available trial offers\n\nCheck this account in Google One, or scan again.")
            elif event == "checkout":
                self.checkout_in_flight = False
                self.pending = True
                self.set_status("Checkout opened for %d offer(s). Confirm manually in Google Play, then click Finish session." % result)
            elif event == "finish":
                self.active = self.pending = False
                self.set_status("Session ended. Saved offers and selection kept. Start registration reconnects and checks eligibility.")
            elif event == "error":
                command, message, pending = result
                self.pending = pending
                if command in ("scan", "finish"):
                    self.active = False
                if command == "checkout":
                    self.checkout_in_flight = False
                    refreshed = self.worker.session.offers
                    if refreshed and refreshed is not self.offers:
                        preferred_order = [
                            (self.offers[index]["product"], self.offers[index]["offerId"])
                            for index in self.check_offer_indices
                        ]
                        selected_keys = {
                            (self.offers[index]["product"], self.offers[index]["offerId"])
                            for index in self.selected_indices()
                        }
                        self.render_offers(refreshed, selected_keys, preferred_order=preferred_order)
                    message += " The saved list was refreshed; review your selection and try again."
                display = message if len(message) <= 300 else message[:260] + "... See View log for details."
                self.set_status(display or "Operation failed. See the log for details.", True)
                self.logs.append(message)
            self.update_controls()
            if self.close_requested and not self.checkout_in_flight:
                self.close_requested = False
                self.close()
        self.poll_id = self.root.after(80, self.poll)

    def destroy(self):
        self.progress.stop()
        for timer in (self.poll_id, self.refresh_id):
            if timer is not None:
                self.root.after_cancel(timer)
        self.root.destroy()

    def show_log(self):
        if self.log_window is not None and self.log_window.winfo_exists():
            self.log_window.lift()
            return
        self.log_window = tk.Toplevel(self.root)
        self.log_window.title("Session log")
        self.log_window.geometry("800x400")
        self.log_text = tk.Text(self.log_window, wrap="word", background="white", foreground=self.INK,
                                font=("Consolas", 10), padx=12, pady=12)
        self.log_text.pack(fill="both", expand=True)
        self.log_text.insert("end", "\n".join(self.logs))
        self.log_text.configure(state="disabled")

    def close(self):
        if self.closing:
            return
        if self.checkout_in_flight:
            self.close_requested = True
            self.set_status("Checkout is opening. Close confirmation will appear when it finishes.")
            return
        if self.pending and not messagebox.askyesno("Close manager", "Close the manager and end the device session? Finish or cancel checkout in Google Play first.", parent=self.root):
            return
        self.closing = True
        self.set_status("Closing session. Waiting for the current operation to finish...")
        self.update_controls()
        self.worker.submit("close")


def main():
    root = tk.Tk()
    TrialManager(root)
    root.mainloop()


if __name__ == "__main__":
    main()
