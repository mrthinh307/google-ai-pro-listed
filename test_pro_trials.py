import contextlib
import io
import types
import unittest
from unittest.mock import patch

import pro_trials


class FakeBridge:
    def __init__(self, offers):
        self.offers = offers
        self.messages = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def query(self, _products):
        return self.offers

    def launch(self, message):
        self.messages.append(message)
        return {"code": 0}


class AllOffersTests(unittest.TestCase):
    def run_main(self, *args, offers=None):
        if offers is None:
            offers = [
                {"product": "long", "id": "year", "token": "long-token",
                 "phases": [{"micros": "0", "period": "P1Y"}]},
                {"product": "short", "id": "month", "token": "short-token",
                 "phases": [{"micros": "0", "period": "P2M"}]},
            ]
        bridge = FakeBridge(offers)
        output = io.StringIO()
        with patch.object(pro_trials, "configure_console"), \
             patch.object(pro_trials, "choose_serial", return_value=("serial", ["serial"])), \
             patch.object(pro_trials, "load_bridge",
                          return_value=types.SimpleNamespace(FridaBridge=lambda: bridge)), \
             patch("builtins.input", side_effect=AssertionError("Unexpected offer prompt")), \
             contextlib.redirect_stdout(output):
            result = pro_trials.main(["--serial", "serial", *args])
        return result, bridge.messages, output.getvalue()

    def test_default_opens_every_offer_once_in_duration_order(self):
        result, messages, output = self.run_main()
        self.assertEqual(result, 0)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0], {
            "action": "launch", "stage": "stack-trials", "oldToken": "",
            "items": [
                {"product": "short", "offerToken": "short-token", "keep": False},
                {"product": "long", "offerToken": "long-token", "keep": False},
            ],
            "expectedProducts": ["short", "long"],
        })
        self.assertIn("all discovered offers", output)

    def test_explicit_all_offers_matches_default(self):
        self.assertEqual(self.run_main("--all-offers")[:2], self.run_main()[:2])

    def test_scan_never_launches_even_with_all_offers_flag(self):
        for flags in (("--scan",), ("--scan", "--all-offers")):
            with self.subTest(flags=flags):
                result, messages, _ = self.run_main(*flags)
                self.assertEqual(result, 0)
                self.assertEqual(messages, [])

    def test_empty_scan_does_not_launch(self):
        result, messages, _ = self.run_main(offers=[])
        self.assertEqual(result, 1)
        self.assertEqual(messages, [])

    def test_removed_individual_selection_flag_is_rejected(self):
        with patch.object(pro_trials, "configure_console"), \
             contextlib.redirect_stderr(io.StringIO()), \
             self.assertRaises(SystemExit) as error:
            pro_trials.main(["--offer-index", "1"])
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
