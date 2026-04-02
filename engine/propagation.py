from __future__ import annotations


def active_supplier_rows(payload: dict) -> list[dict]:
    if payload["metadata"]["supplier_mode"] == "supply":
        return payload["supplier_monthly_supply_state"]
    return payload["supplier_monthly_demand_state"]

