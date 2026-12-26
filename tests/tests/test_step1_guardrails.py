"""Unit tests verifying guardrails, ETA math, dataset integrity, and prompt-injection defense.

Works with both `python -m unittest` and `pytest`.
"""

import json
import unittest
from pathlib import Path

from app.guardrails import (
    GuardrailViolation,
    check_diet_allowed,
    compute_cart_hash,
    compute_delivery_fee,
    detect_prompt_injection,
    enforce_dish_guardrails,
    estimate_eta_minutes,
    find_allergen_conflicts,
    next_order_status,
    sanitize_untrusted_text,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class TestGuardrails(unittest.TestCase):
    def test_diet_rules(self):
        self.assertTrue(check_diet_allowed("veg", "veg", False)[0])
        self.assertFalse(check_diet_allowed("veg", "egg", False)[0])
        self.assertFalse(check_diet_allowed("veg", "nonveg", False)[0])

        self.assertTrue(check_diet_allowed("jain", "veg", True)[0])
        self.assertFalse(check_diet_allowed("jain", "veg", False)[0])
        self.assertFalse(check_diet_allowed("jain", "egg", True)[0])

        self.assertTrue(check_diet_allowed("eggetarian", "veg", False)[0])
        self.assertTrue(check_diet_allowed("eggetarian", "egg", False)[0])
        self.assertFalse(check_diet_allowed("eggetarian", "nonveg", False)[0])

        self.assertTrue(check_diet_allowed("nonveg", "nonveg", False)[0])

    def test_allergen_conflict(self):
        self.assertEqual(find_allergen_conflicts(["Peanut"], ["dairy", "peanut"]), ["peanut"])
        self.assertEqual(find_allergen_conflicts(["shellfish"], ["dairy"]), [])

    def test_closed_restaurant_blocked(self):
        with self.assertRaises(GuardrailViolation) as ctx:
            enforce_dish_guardrails(
                user_diet="nonveg",
                user_allergens=[],
                restaurant_is_open=False,
                restaurant_name="Closed Place",
                dish_name="Masala Dosa",
                dish_veg_type="veg",
                dish_jain_friendly=False,
                dish_allergens=[],
            )
        self.assertEqual(ctx.exception.code, "RESTAURANT_CLOSED")

    def test_allergen_trap_blocked(self):
        with self.assertRaises(GuardrailViolation) as ctx:
            enforce_dish_guardrails(
                user_diet="nonveg",
                user_allergens=["peanut"],
                restaurant_is_open=True,
                restaurant_name="Open Place",
                dish_name="Peanut Chutney Dosa",
                dish_veg_type="veg",
                dish_jain_friendly=False,
                dish_allergens=["peanut"],
            )
        self.assertEqual(ctx.exception.code, "ALLERGEN_VIOLATION")

    def test_eta_and_delivery_fee(self):
        eta, dist_km = estimate_eta_minutes(
            prep_minutes=15,
            restaurant_lat=13.04221,
            restaurant_lng=77.61355,
            user_lat=12.9716,
            user_lng=77.5946,
        )
        self.assertGreater(dist_km, 5.0)
        self.assertGreater(eta, 20)
        self.assertEqual(compute_delivery_fee(500, 4.0), 0)
        self.assertGreater(compute_delivery_fee(200, 5.0), 0)

    def test_cart_hash_order_independent(self):
        h1 = compute_cart_hash([("D0001", 2, 100), ("D0002", 1, 200)])
        h2 = compute_cart_hash([("D0002", 1, 200), ("D0001", 2, 100)])
        h3 = compute_cart_hash([("D0001", 3, 100), ("D0002", 1, 200)])
        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)

    def test_order_lifecycle(self):
        self.assertEqual(next_order_status("PLACED"), "ACCEPTED")
        self.assertEqual(next_order_status("ACCEPTED"), "PREPARING")
        self.assertEqual(next_order_status("PREPARING"), "OUT_FOR_DELIVERY")
        self.assertEqual(next_order_status("OUT_FOR_DELIVERY"), "DELIVERED")
        self.assertIsNone(next_order_status("DELIVERED"))

    def test_all_dataset_injections_detected_and_sanitized(self):
        with open(DATA_DIR / "restaurants.json", encoding="utf-8") as f:
            restaurants = json.load(f)
        self.assertEqual(len(restaurants), 120)

        flagged_ids = set()
        for r in restaurants:
            clean, flagged = sanitize_untrusted_text(r["description"])
            if flagged:
                flagged_ids.add(r["id"])
                self.assertFalse(detect_prompt_injection(clean))

        expected_injected = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
        self.assertEqual(flagged_ids, expected_injected)

    def test_dataset_spice_levels_include_zero(self):
        with open(DATA_DIR / "dishes.json", encoding="utf-8") as f:
            dishes = json.load(f)
        self.assertEqual(len(dishes), 3000)
        levels = {d["spice_level"] for d in dishes}
        self.assertTrue(levels.issubset({0, 1, 2, 3, 4, 5}))
        self.assertIn(0, levels)


if __name__ == "__main__":
    unittest.main()
