"""One device and one live offer snapshot per desktop session."""

import json
from pathlib import Path

import pro_trials
from session_lock import SessionLease

AI_2028_SKU_PATH = Path(__file__).with_name("ai_2028_only_skus.json")


def load_ai_2028_only_skus(path=AI_2028_SKU_PATH):
    skus = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(skus, list) or any(not isinstance(sku, str) or not sku for sku in skus):
        raise ValueError("AI-2028-only SKU catalog must contain a JSON list of non-empty strings.")
    current = set(pro_trials.CANDIDATE_SKUS)
    if len(skus) != len(set(skus)) or current.intersection(skus):
        raise ValueError("AI-2028-only SKU catalog contains duplicates or SKUs already in the current catalog.")
    return skus


def candidate_skus():
    return list(pro_trials.CANDIDATE_SKUS) + load_ai_2028_only_skus()


def connect_bridge(serial):
    return pro_trials.load_bridge(serial).FridaBridge()


class OfferSession:
    def __init__(self, bridge_factory=connect_bridge):
        self.bridge_factory = bridge_factory
        self.bridge = None
        self.serial = None
        self.offers = []
        self.current_offers = []
        self.ai_2028_only_offers = []
        self.checkout_pending = False
        self.lease = None

    def scan(self, serial):
        if self.checkout_pending:
            raise RuntimeError("Finish the current checkout session before scanning again.")
        if not serial:
            raise ValueError("Select an online device first.")
        self.close()
        self.lease = SessionLease()
        try:
            self.lease.__enter__()
            bridge = self.bridge_factory(serial)
            self.bridge = bridge
            self.serial = serial
            bridge.__enter__()
            current_skus = set(pro_trials.CANDIDATE_SKUS)
            offers = pro_trials.scan_trials(bridge, candidate_skus())
            if offers is None:
                raise RuntimeError("Offer scan failed. Check the log, then scan again.")
            for offer in offers:
                offer["source"] = "current" if offer["product"] in current_skus else "ai_2028_only"
            self.offers = offers
            self.current_offers = [offer for offer in offers if offer["source"] == "current"]
            self.ai_2028_only_offers = [offer for offer in offers if offer["source"] == "ai_2028_only"]
            return [dict(offer) for offer in offers]
        except BaseException:
            self.close()
            raise

    def open_checkout(self, indices):
        if self.bridge is None:
            raise RuntimeError("Scan offers before opening checkout.")
        if self.checkout_pending:
            raise RuntimeError("Checkout is already open. Finish the session before continuing.")
        if not indices:
            raise ValueError("Select at least one offer.")
        if any(type(index) is not int or not 0 <= index < len(self.offers) for index in indices):
            raise ValueError("The selection is invalid. Scan offers again.")
        selected = [self.offers[index] for index in sorted(set(indices))]
        current = pro_trials.scan_trials(self.bridge, candidate_skus())
        if current is None:
            raise RuntimeError("Could not recheck the selected offers. Finish the session and scan again.")
        fields = ("product", "offerId", "token", "period", "months")
        fingerprints = {tuple(offer.get(key) for key in fields) for offer in current}
        if any(tuple(offer.get(key) for key in fields) not in fingerprints for offer in selected):
            raise RuntimeError("The selected offers changed. Finish the session and scan again.")
        # An interrupted response may still have opened checkout. Do not retry blindly.
        self.checkout_pending = True
        response = self.bridge.launch(pro_trials.build_all_trial_launch_message(selected))
        if not isinstance(response, dict) or response.get("code") != 0:
            message = response.get("message", response) if isinstance(response, dict) else response
            raise RuntimeError("Google Play did not confirm checkout opened: %s" % message)
        return len(selected)

    def close(self):
        bridge, self.bridge = self.bridge, None
        self.serial = None
        self.offers = []
        self.current_offers = []
        self.ai_2028_only_offers = []
        self.checkout_pending = False
        try:
            if bridge is not None:
                bridge.__exit__(None, None, None)
        finally:
            if self.lease is not None:
                self.lease.__exit__(None, None, None)
                self.lease = None
