"""Plan manual registration in Google One's official web flow."""

import tkinter as tk
from tkinter import simpledialog, ttk
from urllib.parse import urlsplit
import webbrowser


GOOGLE_ONE_PLANS = "https://one.google.com/about/plans"


class GoogleOneQueue:
    def __init__(self, root):
        self.root = root
        self.window = None
        self.offers = {}
        self.order = []
        self.links = {}
        self.row_keys = {}
        self.dragged_row = ""

    def refresh(self, offers):
        if offers == self.offers:
            return
        self.order.extend(key for key in offers if key not in self.order)
        self.offers = offers
        if self.window is not None:
            self.render()

    def show(self):
        if self.window is None:
            self.build()
            self.render()
        self.window.deiconify()
        self.window.lift()
        self.tree.focus_set()

    def build(self):
        self.window = tk.Toplevel(self.root)
        self.window.title("Google One queue")
        self.window.geometry("760x440")
        self.window.minsize(580, 320)
        self.window.protocol("WM_DELETE_WINDOW", self.window.withdraw)
        panel = ttk.Frame(self.window, padding=16)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        ttk.Label(panel, text="Drag selected offers into order, or use Alt+Up and Alt+Down.").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        self.tree = ttk.Treeview(panel, columns=("period", "offer", "link"), show="headings", selectmode="browse")
        self.tree.heading("period", text="Trial period")
        self.tree.heading("offer", text="Product / offer")
        self.tree.heading("link", text="Invitation link")
        self.tree.column("period", width=155, stretch=False)
        self.tree.column("offer", width=340)
        self.tree.column("link", width=130, stretch=False)
        self.tree.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(panel, orient="vertical", command=self.tree.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<ButtonPress-1>", self.start_drag)
        self.tree.bind("<B1-Motion>", self.drag)
        self.tree.bind("<ButtonRelease-1>", self.end_drag)
        self.tree.bind("<Alt-Up>", lambda _event: self.move_selected(self.tree.prev))
        self.tree.bind("<Alt-Down>", lambda _event: self.move_selected(self.tree.next))

        actions = ttk.Frame(panel)
        actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(actions, text="Set invitation link", command=self.edit_link).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Open invitation", command=self.open_invitation).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Open Google One", command=self.open_plans).pack(side="left")
        self.status = tk.StringVar(master=self.window, value="Add a Google One invitation link or open Google One to review plans.")
        ttk.Label(panel, textvariable=self.status, wraplength=525).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def render(self):
        previous_row = self.selected_row()
        previous_key = self.row_keys.get(previous_row)
        self.end_drag()
        self.tree.delete(*self.tree.get_children())
        self.row_keys.clear()
        selected = ""
        for key in self.order:
            if key in self.offers:
                product, offer_id = key
                row = self.tree.insert("", "end", values=(self.offers[key], f"{product} / {offer_id}",
                                                          "Added" if key in self.links else "Missing"))
                self.row_keys[row] = key
                if key == previous_key:
                    selected = row
        self.select_row(selected or next(iter(self.row_keys), ""))
        if not self.row_keys:
            self.status.set("Check offers in the Manager to add them to this queue.")
        elif not previous_row:
            self.status.set("Add a Google One invitation link or open Google One to review plans.")

    def selected_row(self):
        return next(iter(self.tree.selection()), "")

    def select_row(self, row):
        if row:
            self.tree.selection_set(row)
            self.tree.focus(row)
            self.tree.see(row)

    def start_drag(self, event):
        self.dragged_row = self.tree.identify_row(event.y)

    def drag(self, event):
        if not self.dragged_row:
            return
        if event.y < 24:
            self.tree.yview_scroll(-1, "units")
        elif event.y >= self.tree.winfo_height() - 16:
            self.tree.yview_scroll(1, "units")
        self.move_row(self.dragged_row, self.tree.identify_row(event.y))

    def end_drag(self, _event=None):
        self.dragged_row = ""

    def move_selected(self, neighbor):
        row = self.selected_row()
        if row:
            self.move_row(row, neighbor(row))
            self.tree.see(row)
        return "break"

    def move_row(self, row, target):
        if not target or row == target:
            return
        key = self.row_keys[row]
        target_index = self.order.index(self.row_keys[target])
        self.order.remove(key)
        self.order.insert(target_index, key)
        self.tree.move(row, "", self.tree.index(target))

    def edit_link(self):
        row = self.selected_row()
        if not row:
            self.status.set("Select an offer to set its official invitation link.")
            return
        key = self.row_keys[row]
        link = simpledialog.askstring("Google One invitation", "Paste the https://one.google.com invitation URL.\n"
                                      "Leave it blank to remove the saved link.",
                                      initialvalue=self.links.get(key, ""), parent=self.window)
        if link is None:
            return
        link = link.strip()
        if link:
            try:
                parsed = urlsplit(link)
                valid = parsed.scheme == "https" and parsed.netloc.lower() == "one.google.com"
            except ValueError:
                valid = False
            if not valid:
                self.status.set("Enter an official invitation link starting with https://one.google.com/.")
                return
            self.links[key] = link
        else:
            self.links.pop(key, None)
        for item, item_key in self.row_keys.items():
            if item_key == key:
                self.tree.set(item, "link", "Added" if link else "Missing")
                self.status.set("Invitation link saved for this window." if link else "Invitation link removed.")
                break

    def open_invitation(self):
        row = self.selected_row()
        key = self.row_keys.get(row)
        if key is None:
            self.status.set("Select an offer to open its invitation.")
        elif key not in self.links:
            self.status.set("Add the official invitation for this offer, or use Open Google One.")
        elif self.open_browser(self.links[key]):
            self.select_row(self.tree.next(row))
            self.status.set(f"Opened the {self.offers[key]} invitation. Review and confirm in Google One.")

    def open_plans(self):
        if self.open_browser(GOOGLE_ONE_PLANS):
            self.status.set("Opened Google One plans. Sign in to check available offers.")

    def open_browser(self, url):
        try:
            if webbrowser.open_new_tab(url):
                return True
        except (OSError, webbrowser.Error):
            pass
        self.status.set("Could not open the browser. Open the invitation or Google One directly.")
        return False
