from __future__ import annotations

try:
    from xd_supply_chain.studies.study_04_response_recovery.monthly_data_builder import (
        HISTORY_MONTHS,
        TOTAL_MONTHS,
        round_qty,
    )
except ImportError:
    from monthly_data_builder import HISTORY_MONTHS, TOTAL_MONTHS, round_qty


PHASE_STRATEGY_PROFILES = {
    "pre_event_safety_stock": {
        "stage_label": "事前预防",
        "action_label": "增加安全库存",
        "strategy_suffix": "preventive_safety_stock",
        "action_type": "increase_safety_stock",
    },
    "in_event_emergency_transfer": {
        "stage_label": "事中控制",
        "action_label": "当月紧急调拨",
        "strategy_suffix": "in_event_emergency_transfer",
        "action_type": "same_month_emergency_transfer",
    },
    "post_event_continuous_replenishment": {
        "stage_label": "事后恢复",
        "action_label": "连续补货修复",
        "strategy_suffix": "post_event_continuous_replenishment",
        "action_type": "post_event_continuous_replenishment",
    },
}
DEFAULT_PHASE_STRATEGY_PROFILE_KEYS = tuple(PHASE_STRATEGY_PROFILES.keys())


def get_phase_strategy_profile(profile_key: str) -> dict:
    if profile_key in PHASE_STRATEGY_PROFILES:
        return {**PHASE_STRATEGY_PROFILES[profile_key], "profile_key": profile_key}
    return {
        "profile_key": profile_key,
        "stage_label": "无恢复动作",
        "action_label": "基线",
        "strategy_suffix": "baseline",
        "action_type": "none",
    }


def _material_matches_scope(material: dict, node_scope: str) -> bool:
    is_critical = int(float(material.get("Is_Critical_Material", 0))) == 1
    if node_scope == "general":
        return not is_critical
    return is_critical


def _selected_target_materials(
    material_id: str,
    node_scope: str,
    children_by_material: dict[str, list[str]],
    materials_by_id: dict[str, dict],
) -> list[str]:
    if node_scope == "general":
        return [material_id]

    downstream_targets = [
        child_material_id
        for child_material_id in children_by_material.get(material_id, [])
        if int(float(materials_by_id[child_material_id].get("Is_Critical_Material", 0))) == 1
    ]
    return [material_id] + downstream_targets[:2]


def resolve_strategy_type(
    node_scope: str,
    recovery_profile_key: str = "post_event_continuous_replenishment",
) -> str:
    base = "strategy_a" if node_scope == "general" else "strategy_b"
    profile = get_phase_strategy_profile(recovery_profile_key)
    return f"{base}_{profile['strategy_suffix']}"


def build_prevention_actions(
    month_labels: list[str],
    material_ids: list[str],
    materials_by_id: dict[str, dict],
    monthly_planned_demand_by_material: dict[str, dict[int, int]],
    node_scope: str,
    supplier_mode: str,
    material_suppliers_by_material: dict[str, list[str]] | None,
    recovery_profile_key: str,
) -> tuple[dict[tuple[int, str], int], list[dict]]:
    if recovery_profile_key != "pre_event_safety_stock":
        return {}, []

    effective_month = HISTORY_MONTHS + 1
    decision_month = max(1, HISTORY_MONTHS)
    profile = get_phase_strategy_profile(recovery_profile_key)
    strategy_type = resolve_strategy_type(node_scope, recovery_profile_key)

    scheduled_recovery_qty: dict[tuple[int, str], int] = {}
    recovery_rows: list[dict] = []
    stock_ratio = 0.22 if node_scope == "general" else 0.38

    for material_id in material_ids:
        material = materials_by_id[material_id]
        if not _material_matches_scope(material, node_scope):
            continue
        demand_qty = monthly_planned_demand_by_material[material_id].get(effective_month, 0)
        planned_qty = round_qty(demand_qty * stock_ratio)
        if planned_qty <= 0:
            continue
        scheduled_recovery_qty[(effective_month, material_id)] = (
            scheduled_recovery_qty.get((effective_month, material_id), 0) + planned_qty
        )
        recovery_rows.append(
            {
                "Decision_Month": decision_month,
                "Effective_Month": effective_month,
                "Decision_Month_Label": month_labels[decision_month - 1],
                "Effective_Month_Label": month_labels[effective_month - 1],
                "Strategy_Type": strategy_type,
                "Interruption_Scope": node_scope,
                "Supplier_Mode": supplier_mode,
                "Source_Material_ID": material_id,
                "Target_Material_ID": material_id,
                "Planned_Replenishment_Qty": planned_qty,
                "Linked_Supplier_IDs": ",".join(
                    (material_suppliers_by_material or {}).get(material_id, [])
                ),
                "Timing_Rule": "prepare_before_forecast_and_hold_as_safety_stock",
                "Phase_Category": profile["stage_label"],
                "Phase_Strategy_Key": recovery_profile_key,
                "Phase_Strategy_Label": profile["action_label"],
                "Action_Type": profile["action_type"],
            }
        )

    return scheduled_recovery_qty, recovery_rows


def plan_in_event_actions(
    month_index: int,
    month_labels: list[str],
    material_id: str,
    node_scope: str,
    supplier_mode: str,
    planned_demand_qty: int,
    effective_available_qty: int,
    is_scope_target: bool,
    has_shortage_signal: bool,
    material_suppliers_by_material: dict[str, list[str]] | None,
    recovery_profile_key: str,
) -> tuple[int, list[dict]]:
    if recovery_profile_key != "in_event_emergency_transfer":
        return 0, []
    if not is_scope_target or month_index <= HISTORY_MONTHS or month_index > TOTAL_MONTHS:
        return 0, []
    if not has_shortage_signal:
        return 0, []

    shortage_qty = max(0, planned_demand_qty - effective_available_qty)
    if shortage_qty <= 0:
        return 0, []

    response_ratio = 0.35 if node_scope == "general" else 0.55
    emergency_qty = round_qty(min(shortage_qty, planned_demand_qty * response_ratio))
    if emergency_qty <= 0:
        return 0, []

    profile = get_phase_strategy_profile(recovery_profile_key)
    strategy_type = resolve_strategy_type(node_scope, recovery_profile_key)
    recovery_rows = [
        {
            "Decision_Month": month_index,
            "Effective_Month": month_index,
            "Decision_Month_Label": month_labels[month_index - 1],
            "Effective_Month_Label": month_labels[month_index - 1],
            "Strategy_Type": strategy_type,
            "Interruption_Scope": node_scope,
            "Supplier_Mode": supplier_mode,
            "Source_Material_ID": material_id,
            "Target_Material_ID": material_id,
            "Planned_Replenishment_Qty": emergency_qty,
            "Linked_Supplier_IDs": ",".join(
                (material_suppliers_by_material or {}).get(material_id, [])
            ),
            "Timing_Rule": "same_month_immediate_emergency_transfer",
            "Phase_Category": profile["stage_label"],
            "Phase_Strategy_Key": recovery_profile_key,
            "Phase_Strategy_Label": profile["action_label"],
            "Action_Type": profile["action_type"],
        }
    ]
    return emergency_qty, recovery_rows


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
    recovery_profile_key: str = "post_event_continuous_replenishment",
) -> tuple[dict[tuple[int, str], int], list[dict]]:
    if recovery_profile_key != "post_event_continuous_replenishment":
        return {}, []
    if not (HISTORY_MONTHS < month_index < TOTAL_MONTHS):
        return {}, []

    targets = _selected_target_materials(
        material_id,
        node_scope,
        children_by_material,
        materials_by_id,
    )
    profile = get_phase_strategy_profile(recovery_profile_key)
    strategy_type = resolve_strategy_type(node_scope, recovery_profile_key)
    recovery_schedule = (
        (1, 0.28 if node_scope == "general" else 0.38),
        (2, 0.16 if node_scope == "general" else 0.24),
    )

    scheduled_recovery_qty: dict[tuple[int, str], int] = {}
    recovery_rows: list[dict] = []

    for target_index, target_material_id in enumerate(targets, start=1):
        for month_offset, base_ratio in recovery_schedule:
            effective_month = min(month_index + month_offset, TOTAL_MONTHS)
            if effective_month <= month_index:
                continue
            linked_ratio = base_ratio if target_index == 1 else base_ratio * 0.65
            demand_qty = monthly_planned_demand_by_material[target_material_id].get(
                effective_month,
                monthly_planned_demand_by_material[target_material_id].get(month_index, 0),
            )
            planned_qty = round_qty(demand_qty * linked_ratio)
            if planned_qty <= 0:
                continue
            scheduled_recovery_qty[(effective_month, target_material_id)] = (
                scheduled_recovery_qty.get((effective_month, target_material_id), 0) + planned_qty
            )
            recovery_rows.append(
                {
                    "Decision_Month": month_index,
                    "Effective_Month": effective_month,
                    "Decision_Month_Label": month_labels[month_index - 1],
                    "Effective_Month_Label": month_labels[effective_month - 1],
                    "Strategy_Type": strategy_type,
                    "Interruption_Scope": node_scope,
                    "Supplier_Mode": supplier_mode,
                    "Source_Material_ID": material_id,
                    "Target_Material_ID": target_material_id,
                    "Planned_Replenishment_Qty": planned_qty,
                    "Linked_Supplier_IDs": ",".join(
                        (material_suppliers_by_material or {}).get(material_id, [])
                    ),
                    "Timing_Rule": "post_event_continuous_replenishment_m_plus_1_and_m_plus_2",
                    "Phase_Category": profile["stage_label"],
                    "Phase_Strategy_Key": recovery_profile_key,
                    "Phase_Strategy_Label": profile["action_label"],
                    "Action_Type": profile["action_type"],
                }
            )

    return scheduled_recovery_qty, recovery_rows
