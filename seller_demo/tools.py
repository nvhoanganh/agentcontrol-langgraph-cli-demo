"""Two local read-only tool handlers. Only the app controls which files are read."""

from importlib.resources import files
import json
import re

TOOL_BY_ROLE = {"shipment": "lookup_shipment", "orders": "get_order_analytics"}


def run_tool(role: str, name: str, args: dict) -> dict:
    """Dispatch an allowlisted tool against packaged demo data, not user paths."""
    if TOOL_BY_ROLE.get(role) != name or not isinstance(args, dict):
        raise ValueError("Unsupported tool for this specialist")
    if name == "lookup_shipment":
        key = args.get("shipment_id")
        if set(args) != {"shipment_id"} or not isinstance(key, str) or not re.fullmatch(r"DEMO-[0-9]{4}", key):
            return {"found": False, "reason": "A shipment ID such as DEMO-1042 is required."}
        filename = "shipments.json"
    else:
        key = args.get("period")
        if set(args) != {"period"} or key not in ("last_7_days", "last_30_days"):
            return {"found": False, "reason": "Choose last_7_days or last_30_days."}
        filename = "order_analytics.json"
    # The filename is chosen above by trusted code; model arguments only
    # select a key within that JSON document. Replace this with a seller-scoped
    # API call in your PoC while keeping the same result shape.
    data_file = files("seller_demo").joinpath("data", filename)
    records = json.loads(data_file.read_text(encoding="utf-8"))
    if key not in records:
        return {"found": False, "reason": "No matching demo record."}
    return {"found": True, "data": records[key]}
