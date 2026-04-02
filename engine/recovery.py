from __future__ import annotations

try:
    from xd_supply_chain.studies.study_04_response_recovery.monthly_data_builder import (
        HISTORY_MONTHS,
        TOTAL_MONTHS,
        round_qty,
    )
except ImportError:
    from monthly_data_builder import HISTORY_MONTHS, TOTAL_MONTHS, round_qty


def resolve_strategy_type(node_scope: str) -> str:
    if node_scope == "general":
        return "strategy_a_local_replenishment"
    return "strategy_b_priority_linked_replenishment"


def plan_recovery_actions(
    month_index: int,
    month_labels: list[str],
    material_id: str,
    node_scope: str,
    supplier_mode: str,
    children_by_material: dict[str, list[str]],
    materials_by_id: dict[str, dict],
    monthly_planned_demand_by_material: dict[str, dict[int, int]],
    material_suppliers_by_material: dict[str, list[str]] | None = None,
) -> tuple[dict[tuple[int, str], int], list[dict]]:
    if not (HISTORY_MONTHS < month_index < TOTAL_MONTHS):
        return {}, []

    if node_scope == "general":
        targets = [material_id]
    else:
        downstream_targets = [
            child_material_id
            for child_material_id in children_by_material.get(material_id, [])
            if materials_by_id[child_material_id]["Is_Critical_Material"] == 1
        ]
        targets = [material_id] + downstream_targets[:2]

    scheduled_recovery_qty: dict[tuple[int, str], int] = {}
    recovery_rows: list[dict] = []
    strategy_type = resolve_strategy_type(node_scope)
    next_month_index = min(month_index + 1, TOTAL_MONTHS)

    for index, target_material_id in enumerate(targets, start=1):
        target_month_demand_qty = monthly_planned_demand_by_material[target_material_id].get(
            next_month_index,
            monthly_planned_demand_by_material[target_material_id][month_index],
        )
        planned_qty = round_qty(
            target_month_demand_qty
            * (
                0.28
                if node_scope == "general"
                else 0.35
                if index == 1
                else 0.2
            )
        )
        scheduled_recovery_qty[(month_index + 1, target_material_id)] = (
            scheduled_recovery_qty.get((month_index + 1, target_material_id), 0) + planned_qty
        )
        recovery_rows.append(
            {
                "Decision_Month": month_index,
                "Effective_Month": month_index + 1,
                "Decision_Month_Label": month_labels[month_index - 1],
                "Effective_Month_Label": month_labels[month_index],
                "Strategy_Type": strategy_type,
                "Interruption_Scope": node_scope,
                "Supplier_Mode": supplier_mode,
                "Source_Material_ID": material_id,
                "Target_Material_ID": target_material_id,
                "Planned_Replenishment_Qty": planned_qty,
                "Linked_Supplier_IDs": ",".join(
                    (material_suppliers_by_material or {}).get(material_id, [])
                ),
                "Timing_Rule": "decide_in_month_m_effective_in_month_m_plus_1",
            }
        )

    return scheduled_recovery_qty, recovery_rows

