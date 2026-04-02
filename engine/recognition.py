from __future__ import annotations

try:
    from xd_supply_chain.studies.study_04_response_recovery.core.contracts import (
        MonthlyPlanContext,
        ScenarioConfig,
        StaticNetworkContext,
    )
    from xd_supply_chain.studies.study_04_response_recovery.monthly_data_builder import (
        build_supplier_demand_monthly_state,
        simulate_material_monthly_state,
    )
except ImportError:
    from core.contracts import MonthlyPlanContext, ScenarioConfig, StaticNetworkContext
    from monthly_data_builder import build_supplier_demand_monthly_state, simulate_material_monthly_state


def run_material_recognition(
    config: ScenarioConfig,
    static_context: StaticNetworkContext,
    plan_context: MonthlyPlanContext,
) -> tuple[list[dict], list[dict], dict[int, dict[str, dict]], list[dict]]:
    return simulate_material_monthly_state(
        material_ids=static_context.material_ids,
        materials_by_id=static_context.materials_by_id,
        children_by_material=static_context.children_by_material,
        parents_by_material=static_context.parents_by_material,
        initial_inventory_by_material=plan_context.initial_inventory_by_material,
        monthly_planned_production_by_material=plan_context.monthly_planned_production_by_material,
        monthly_output_efficiency_by_material=plan_context.monthly_output_efficiency_by_material,
        monthly_planned_demand_by_material=plan_context.monthly_planned_demand_by_material,
        month_labels=plan_context.month_labels,
        material_shocks=plan_context.material_shocks,
        supplier_mode=config.supplier_mode,
        node_scope=config.node_scope,
        allow_recovery_actions=config.allow_recovery_actions,
        supplier_ids=static_context.supplier_ids,
        suppliers_by_id=static_context.suppliers_by_id,
        supplier_materials=static_context.supplier_materials,
        critical_suppliers=static_context.critical_suppliers,
        supplier_critical_flag_source=static_context.supplier_critical_flag_source,
        material_suppliers_by_material=static_context.material_suppliers_by_material,
        recovery_profile_key=config.recovery_profile_key,
    )


def run_supplier_demand_recognition(
    config: ScenarioConfig,
    static_context: StaticNetworkContext,
    plan_context: MonthlyPlanContext,
) -> tuple[list[dict], list[dict], list[dict]]:
    return build_supplier_demand_monthly_state(
        supplier_ids=static_context.supplier_ids,
        suppliers_by_id=static_context.suppliers_by_id,
        outgoing_edges=static_context.outgoing_edges,
        critical_suppliers=static_context.critical_suppliers,
        edge_material_pairs=static_context.edge_material_pairs,
        edge_monthly_active_counts=static_context.edge_monthly_active_counts,
        edge_activity_sources=static_context.edge_activity_sources,
        month_labels=plan_context.month_labels,
        node_scope=config.node_scope,
        supplier_critical_flag_source=static_context.supplier_critical_flag_source,
        forced_zero_demand_lookup=plan_context.forced_zero_demand_lookup,
    )
