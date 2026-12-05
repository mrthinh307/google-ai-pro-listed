"""One device and one live offer snapshot per desktop session."""

import pro_trials
from session_lock import SessionLease


def connect_bridge(serial):
    return pro_trials.load_bridge(serial).FridaBridge()


class OfferSession:
    def __init__(self, bridge_factory=connect_bridge):
        self.bridge_factory = bridge_factory
        self.bridge = None
        self.serial = None
        self.offers = []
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
            offers = pro_trials.scan_trials(bridge, pro_trials.CANDIDATE_SKUS)
            if offers is None:
                raise RuntimeError("Offer scan failed. Check the log, then scan again.")
            self.offers = offers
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
        current = pro_trials.scan_trials(self.bridge, pro_trials.CANDIDATE_SKUS)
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
        self.checkout_pending = False
        try:
            if bridge is not None:
                bridge.__exit__(None, None, None)
        finally:
            if self.lease is not None:
                self.lease.__exit__(None, None, None)
                self.lease = None
