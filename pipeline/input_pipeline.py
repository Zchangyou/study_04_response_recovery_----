from __future__ import annotations

try:
    from xd_supply_chain.studies.study_04_response_recovery.core.contracts import (
        MonthlyPlanContext,
        StaticNetworkContext,
        StudyInputBundle,
    )
    from xd_supply_chain.studies.study_04_response_recovery.monthly_data_builder import (
        build_event_driven_material_shocks,
        build_forced_zero_demand_lookup,
        build_material_context,
        build_material_suppliers,
        build_month_index,
        build_month_labels,
        build_supplier_context,
        build_supplier_demand_edge_context,
    )
except ImportError:
    from core.contracts import MonthlyPlanContext, StaticNetworkContext, StudyInputBundle
    from monthly_data_builder import (
        build_event_driven_material_shocks,
        build_forced_zero_demand_lookup,
        build_material_context,
        build_material_suppliers,
        build_month_index,
        build_month_labels,
        build_supplier_context,
        build_supplier_demand_edge_context,
    )


def build_study_input_bundle(
    source_tables: dict[str, list[dict]],
    critical_supplier_ids: set[str] | None = None,
    critical_material_ids: set[str] | None = None,
    scenario_tuning: dict | None = None,
) -> StudyInputBundle:
    return StudyInputBundle(
        source_tables=source_tables,
        critical_supplier_ids=set(critical_supplier_ids or set()),
        critical_material_ids=set(critical_material_ids or set()),
        scenario_tuning=dict(scenario_tuning or {}),
    )


def build_static_network_context(bundle: StudyInputBundle) -> StaticNetworkContext:
    month_labels = build_month_labels(bundle.source_tables)
    month_index_by_key = build_month_index(month_labels)

    material_rows = bundle.source_tables["Material_Summary_Table"]
    supplier_rows = bundle.source_tables["Supplier_Summary_Table"]
    order_rows = bundle.source_tables["Order_Table"]
    bom_rows = bundle.source_tables["Material_BOM"]
    supplier_network_rows = bundle.source_tables["Supplier_Network"]

    (
        material_ids,
        materials_by_id,
        children_by_material,
        parents_by_material,
        _initial_inventory_by_material,
        monthly_planned_production_by_material,
        _monthly_output_efficiency_by_material,
        monthly_planned_demand_by_material,
    ) = build_material_context(
        material_rows,
        order_rows,
        bom_rows,
        month_labels,
        month_index_by_key,
        explicit_critical_material_ids=bundle.critical_material_ids,
    )
    (
        supplier_ids,
        suppliers_by_id,
        supplier_materials,
        outgoing_edges,
        critical_suppliers,
        supplier_critical_flag_source,
    ) = build_supplier_context(
        supplier_rows,
        order_rows,
        supplier_network_rows,
        explicit_critical_supplier_ids=bundle.critical_supplier_ids,
    )
    material_suppliers_by_material = build_material_suppliers(supplier_materials)
    (
        edge_material_pairs,
        edge_monthly_active_counts,
        edge_activity_sources,
    ) = build_supplier_demand_edge_context(
        supplier_ids,
        outgoing_edges,
        supplier_materials,
        children_by_material,
        monthly_planned_demand_by_material,
        monthly_planned_production_by_material,
    )
    return StaticNetworkContext(
        material_ids=material_ids,
        materials_by_id=materials_by_id,
        children_by_material=children_by_material,
        parents_by_material=parents_by_material,
        supplier_ids=supplier_ids,
        suppliers_by_id=suppliers_by_id,
        supplier_materials=supplier_materials,
        outgoing_edges=outgoing_edges,
        critical_suppliers=critical_suppliers,
        supplier_critical_flag_source=supplier_critical_flag_source,
        material_suppliers_by_material=material_suppliers_by_material,
        edge_material_pairs=edge_material_pairs,
        edge_monthly_active_counts=edge_monthly_active_counts,
        edge_activity_sources=edge_activity_sources,
    )


def build_monthly_plan_context(
    bundle: StudyInputBundle,
    static_context: StaticNetworkContext,
) -> MonthlyPlanContext:
    month_labels = build_month_labels(bundle.source_tables)
    month_index_by_key = build_month_index(month_labels)

    (
        _material_ids,
        materials_by_id,
        children_by_material,
        _parents_by_material,
        initial_inventory_by_material,
        monthly_planned_production_by_material,
        monthly_output_efficiency_by_material,
        monthly_planned_demand_by_material,
    ) = build_material_context(
        bundle.source_tables["Material_Summary_Table"],
        bundle.source_tables["Order_Table"],
        bundle.source_tables["Material_BOM"],
        month_labels,
        month_index_by_key,
        explicit_critical_material_ids=bundle.critical_material_ids,
    )
    material_shocks = build_event_driven_material_shocks(
        bundle.source_tables,
        static_context.supplier_materials,
        materials_by_id,
        children_by_material,
        month_index_by_key,
    )
    forced_zero_demand_lookup = build_forced_zero_demand_lookup(bundle.scenario_tuning)

    return MonthlyPlanContext(
        month_labels=month_labels,
        month_index_by_key=month_index_by_key,
        initial_inventory_by_material=initial_inventory_by_material,
        monthly_planned_production_by_material=monthly_planned_production_by_material,
        monthly_output_efficiency_by_material=monthly_output_efficiency_by_material,
        monthly_planned_demand_by_material=monthly_planned_demand_by_material,
        material_shocks=material_shocks,
        forced_zero_demand_lookup=forced_zero_demand_lookup,
    )
