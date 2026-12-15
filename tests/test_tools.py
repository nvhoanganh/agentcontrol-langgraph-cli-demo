import unittest

from seller_demo.tools import run_tool


class ToolTests(unittest.TestCase):
    def test_different_shipment_ids_return_different_results(self):
        first = run_tool("shipment", "lookup_shipment", {"shipment_id": "DEMO-1042"})
        second = run_tool("shipment", "lookup_shipment", {"shipment_id": "DEMO-2048"})
        self.assertEqual(first["data"]["status"], "In transit")
        self.assertEqual(second["data"]["status"], "Delivered")

    def test_order_periods_and_unsupported_period(self):
        first = run_tool("orders", "get_order_analytics", {"period": "last_7_days"})
        second = run_tool("orders", "get_order_analytics", {"period": "last_30_days"})
        self.assertEqual(first["data"]["orders"], 23)
        self.assertEqual(second["data"]["orders"], 96)
        self.assertFalse(run_tool("orders", "get_order_analytics", {"period": "unsupported"})["found"])

    def test_bad_id_cannot_choose_a_file(self):
        self.assertFalse(run_tool("shipment", "lookup_shipment", {"shipment_id": "../orders.json"})["found"])
        with self.assertRaises(ValueError):
            run_tool("orders", "lookup_shipment", {"shipment_id": "DEMO-1042"})
