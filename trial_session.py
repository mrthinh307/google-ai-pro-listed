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
        self.serial = serial
        self.offers = []
        return self.refresh_offers()

    def refresh_offers(self):
        if not self.serial:
            raise RuntimeError("Select a device before refreshing offers.")
        self.lease = SessionLease()
        try:
            self.lease.__enter__()
            bridge = self.bridge_factory(self.serial)
            self.bridge = bridge
            bridge.__enter__()
            offers = pro_trials.scan_trials(bridge, pro_trials.CANDIDATE_SKUS)
            if offers is None:
                raise RuntimeError("Offer scan failed. Check the log, then scan again.")
            self.offers = offers
            return [dict(offer) for offer in offers]
        except BaseException:
            self._release_bridge()
            raise

    def open_checkout(self, indices):
        if self.checkout_pending:
            raise RuntimeError("Checkout is already open. Finish the session before continuing.")
        if not self.serial or not self.offers:
            raise RuntimeError("Scan offers before opening checkout.")
        if not indices:
            raise ValueError("Select at least one offer.")
        if any(type(index) is not int or not 0 <= index < len(self.offers) for index in indices):
            raise ValueError("The selection is invalid. Scan offers again.")
        selected_snapshot = [self.offers[index] for index in dict.fromkeys(indices)]
        if self.bridge is None:
            current = self.refresh_offers()
        else:
            current = pro_trials.scan_trials(self.bridge, pro_trials.CANDIDATE_SKUS)
            if current is None:
                raise RuntimeError("Could not recheck the selected offers. Finish the session and try again.")
        available = {(offer["product"], offer["offerId"]): offer for offer in current}
        refreshed_selection = [available.get((offer["product"], offer["offerId"])) for offer in selected_snapshot]
        if any(offer is None for offer in refreshed_selection):
            self.offers = current
            raise RuntimeError("The selected offers changed. Review the refreshed table and start registration again.")
        selected = refreshed_selection
        # Keep the manager's cached rows and tokens in sync with the silent preflight.
        self.offers = current
        # An interrupted response may still have opened checkout. Do not retry blindly.
        self.checkout_pending = True
        response = self.bridge.launch(pro_trials.build_all_trial_launch_message(selected))
        if not isinstance(response, dict) or response.get("code") != 0:
            message = response.get("message", response) if isinstance(response, dict) else response
            raise RuntimeError("Google Play did not confirm checkout opened: %s" % message)
        return len(selected)

    def open_checkout_keys(self, offer_keys):
        if not offer_keys:
            raise ValueError("Select at least one offer.")
        available = {(offer["product"], offer["offerId"]): index
                     for index, offer in enumerate(self.offers)}
        if any(key not in available for key in offer_keys):
            raise RuntimeError("Selected offers changed while queued. Review the updated table and try again.")
        return self.open_checkout([available[key] for key in offer_keys])

    def finish(self):
        """Release the device connection but preserve scanned offers for the next action."""
        # The manager asks the user before calling finish while checkout is pending.
        self.checkout_pending = False
        self._release_bridge()

    def _release_bridge(self):
        bridge, self.bridge = self.bridge, None
        try:
            if bridge is not None:
                bridge.__exit__(None, None, None)
        finally:
            if self.lease is not None:
                self.lease.__exit__(None, None, None)
                self.lease = None

    def close(self):
        self._release_bridge()
        self.serial = None
        self.offers = []
        self.checkout_pending = False
