from __future__ import annotations

from collections import Counter, defaultdict

try:
    from xd_supply_chain.studies.study_04_response_recovery.monthly_data_builder import (
        HISTORY_MONTHS,
        TOTAL_MONTHS,
    )
    from xd_supply_chain.studies.study_04_response_recovery.analytics.research import (
        build_research_artifacts,
    )
    from xd_supply_chain.studies.study_04_response_recovery.engine.propagation import (
        active_supplier_rows,
    )
except ImportError:
    from monthly_data_builder import HISTORY_MONTHS, TOTAL_MONTHS
    from analytics.research import build_research_artifacts
    from engine.propagation import active_supplier_rows


def forecast_rows(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["Month_Index"] > HISTORY_MONTHS]


def count_interrupted_rows(rows: list[dict]) -> int:
    return sum(1 for row in rows if row["Final_Status"] == "interrupted")


def build_monthly_status_summary(rows: list[dict], id_field: str) -> list[dict]:
    grouped: dict[int, Counter] = {}
    interrupted_nodes_by_month: dict[int, set[str]] = {}
    for row in rows:
        month_index = row["Month_Index"]
        grouped.setdefault(month_index, Counter())
        grouped[month_index][row["Final_Status"]] += 1
        if row["Final_Status"] == "interrupted":
            interrupted_nodes_by_month.setdefault(month_index, set()).add(row[id_field])

    summary_rows = []
    for month_index in range(1, TOTAL_MONTHS + 1):
        counter = grouped.get(month_index, Counter())
        summary_rows.append(
            {
                "Month_Index": month_index,
                "Interrupted_Count": counter.get("interrupted", 0),
                "Affected_Count": counter.get("affected", 0),
                "Normal_Count": counter.get("normal", 0),
                "Interrupted_Node_IDs": sorted(interrupted_nodes_by_month.get(month_index, set())),
            }
        )
    return summary_rows


def monthly_interrupted_counts(rows: list[dict], key_field: str) -> dict[int, int]:
    counts: dict[int, set[str]] = {}
    for row in rows:
        if row["Final_Status"] != "interrupted":
            continue
        counts.setdefault(row["Month_Index"], set()).add(row[key_field])
    return {month_index: len(node_ids) for month_index, node_ids in counts.items()}


def monthly_metric_sum(rows: list[dict], metric_field: str) -> dict[int, float]:
    totals: dict[int, float] = {}
    for row in rows:
        month_index = row["Month_Index"]
        totals[month_index] = totals.get(month_index, 0.0) + float(row.get(metric_field, 0) or 0)
    return totals


def monthly_scope_counts(
    material_rows: list[dict],
    supplier_rows: list[dict],
) -> dict[int, dict[str, int]]:
    scope_lookup: dict[int, dict[str, set[str]]] = defaultdict(
        lambda: {"material": set(), "supplier": set()}
    )
    for row in material_rows:
        if row["Final_Status"] in {"affected", "interrupted"}:
            scope_lookup[row["Month_Index"]]["material"].add(row["Material_ID"])
    for row in supplier_rows:
        if row["Final_Status"] in {"affected", "interrupted"}:
            scope_lookup[row["Month_Index"]]["supplier"].add(row["Supplier_ID"])
    return {
        month_index: {
            "Material_Scope_Node_Count": len(bucket["material"]),
            "Supplier_Scope_Node_Count": len(bucket["supplier"]),
            "Scope_Node_Count": len(bucket["material"]) + len(bucket["supplier"]),
        }
        for month_index, bucket in scope_lookup.items()
    }


def continuous_interruption_stats(
    rows: list[dict],
    key_field: str,
    label_field: str,
    node_type: str,
) -> dict[str, dict]:
    forecast_rows_sorted = sorted(
        (row for row in rows if row["Month_Index"] > HISTORY_MONTHS),
        key=lambda row: (row[key_field], row["Month_Index"]),
    )
    current_runs: dict[str, int] = defaultdict(int)
    max_runs: dict[str, int] = defaultdict(int)
    interrupted_months: dict[str, int] = defaultdict(int)
    labels: dict[str, str] = {}

    for row in forecast_rows_sorted:
        node_id = row[key_field]
        labels[node_id] = row.get(label_field, node_id)
        if row["Final_Status"] == "interrupted":
            current_runs[node_id] += 1
            interrupted_months[node_id] += 1
            max_runs[node_id] = max(max_runs[node_id], current_runs[node_id])
        else:
            current_runs[node_id] = 0

    return {
        node_id: {
            "Node_ID": node_id,
            "Node_Name": labels.get(node_id, node_id),
            "Node_Type": node_type,
            "Max_Continuous_Interrupted_Months": max_runs.get(node_id, 0),
            "Interrupted_Months": interrupted_months.get(node_id, 0),
        }
        for node_id in labels
    }


def build_continuous_comparison_rows(
    baseline_material_rows: list[dict],
    strategy_material_rows: list[dict],
    baseline_supplier_rows: list[dict],
    strategy_supplier_rows: list[dict],
    scenario_key: str,
    node_scope: str,
    supplier_mode: str,
) -> list[dict]:
    baseline_stats = {}
    baseline_stats.update(
        continuous_interruption_stats(
            baseline_material_rows,
            "Material_ID",
            "Material_Name",
            "material",
        )
    )
    baseline_stats.update(
        continuous_interruption_stats(
            baseline_supplier_rows,
            "Supplier_ID",
            "Supplier_Name",
            "supplier",
        )
    )
    strategy_stats = {}
    strategy_stats.update(
        continuous_interruption_stats(
            strategy_material_rows,
            "Material_ID",
            "Material_Name",
            "material",
        )
    )
    strategy_stats.update(
        continuous_interruption_stats(
            strategy_supplier_rows,
            "Supplier_ID",
            "Supplier_Name",
            "supplier",
        )
    )

    rows = []
    for node_id in sorted(set(baseline_stats) | set(strategy_stats)):
        baseline_row = baseline_stats.get(node_id, {})
        strategy_row = strategy_stats.get(node_id, {})
        rows.append(
            {
                "Scenario_Key": scenario_key,
                "Node_Scope": node_scope,
                "Supplier_Mode": supplier_mode,
                "Node_ID": node_id,
                "Node_Label": strategy_row.get("Node_Name", baseline_row.get("Node_Name", node_id)),
                "Node_Name": strategy_row.get("Node_Name", baseline_row.get("Node_Name", node_id)),
                "Node_Type": strategy_row.get("Node_Type", baseline_row.get("Node_Type", "")),
                "Baseline_Max_Continuous_Interrupted_Months": baseline_row.get(
                    "Max_Continuous_Interrupted_Months",
                    0,
                ),
                "Strategy_Max_Continuous_Interrupted_Months": strategy_row.get(
                    "Max_Continuous_Interrupted_Months",
                    0,
                ),
                "Recovered_Continuous_Interrupted_Months": baseline_row.get(
                    "Max_Continuous_Interrupted_Months",
                    0,
                )
                - strategy_row.get("Max_Continuous_Interrupted_Months", 0),
                "Baseline_Interrupted_Months": baseline_row.get("Interrupted_Months", 0),
                "Strategy_Interrupted_Months": strategy_row.get("Interrupted_Months", 0),
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            -row["Baseline_Max_Continuous_Interrupted_Months"],
            -row["Strategy_Max_Continuous_Interrupted_Months"],
            row["Node_Type"],
            row["Node_ID"],
        ),
    )


def build_scenario_simulation_artifacts(
    scenario_key: str,
    scenario_result: dict,
    strategy_matrix_row: dict,
    response_target_hours: int,
    source_tables: dict[str, list[dict]],
) -> dict:
    baseline_payload = scenario_result["baseline_payload"]
    strategy_payload = scenario_result["strategy_payload"]
    supplier_mode = scenario_result["supplier_mode"]
    node_scope = scenario_result["node_scope"]
    baseline_supplier_rows = active_supplier_rows(baseline_payload)
    strategy_supplier_rows = active_supplier_rows(strategy_payload)

    baseline_material_counts = monthly_interrupted_counts(
        baseline_payload["material_monthly_state"],
        "Material_ID",
    )
    strategy_material_counts = monthly_interrupted_counts(
        strategy_payload["material_monthly_state"],
        "Material_ID",
    )
    baseline_supplier_counts = monthly_interrupted_counts(
        baseline_supplier_rows,
        "Supplier_ID",
    )
    strategy_supplier_counts = monthly_interrupted_counts(
        strategy_supplier_rows,
        "Supplier_ID",
    )
    baseline_unmet_demand = monthly_metric_sum(
        baseline_payload["material_monthly_state"],
        "Unmet_Demand_Qty",
    )
    strategy_unmet_demand = monthly_metric_sum(
        strategy_payload["material_monthly_state"],
        "Unmet_Demand_Qty",
    )
    baseline_end_inventory = monthly_metric_sum(
        baseline_payload["material_monthly_state"],
        "Inventory_End_Qty",
    )
    strategy_end_inventory = monthly_metric_sum(
        strategy_payload["material_monthly_state"],
        "Inventory_End_Qty",
    )
    baseline_scope = monthly_scope_counts(
        baseline_payload["material_monthly_state"],
        baseline_supplier_rows,
    )
    strategy_scope = monthly_scope_counts(
        strategy_payload["material_monthly_state"],
        strategy_supplier_rows,
    )
    continuous_comparison_rows = build_continuous_comparison_rows(
        baseline_payload["material_monthly_state"],
        strategy_payload["material_monthly_state"],
        baseline_supplier_rows,
        strategy_supplier_rows,
        scenario_key,
        node_scope,
        supplier_mode,
    )

    monthly_recovery_comparison: list[dict] = []
    for month_index in range(HISTORY_MONTHS + 1, TOTAL_MONTHS + 1):
        baseline_unmet_demand_qty = baseline_unmet_demand.get(month_index, 0.0)
        strategy_unmet_demand_qty = strategy_unmet_demand.get(month_index, 0.0)
        baseline_end_inventory_qty = baseline_end_inventory.get(month_index, 0.0)
        strategy_end_inventory_qty = strategy_end_inventory.get(month_index, 0.0)
        baseline_scope_row = baseline_scope.get(month_index, {})
        strategy_scope_row = strategy_scope.get(month_index, {})
        monthly_recovery_comparison.append(
            {
                "Scenario_Key": scenario_key,
                "Node_Scope": node_scope,
                "Supplier_Mode": supplier_mode,
                "Month_Index": month_index,
                "Month_Label": strategy_payload["metadata"]["month_labels"][month_index - 1],
                "Baseline_Material_Interrupted_Count": baseline_material_counts.get(month_index, 0),
                "Strategy_Material_Interrupted_Count": strategy_material_counts.get(month_index, 0),
                "Baseline_Supplier_Interrupted_Count": baseline_supplier_counts.get(month_index, 0),
                "Strategy_Supplier_Interrupted_Count": strategy_supplier_counts.get(month_index, 0),
                "Baseline_Scope_Node_Count": baseline_scope_row.get("Scope_Node_Count", 0),
                "Strategy_Scope_Node_Count": strategy_scope_row.get("Scope_Node_Count", 0),
                "Recovered_Scope_Node_Count": baseline_scope_row.get("Scope_Node_Count", 0)
                - strategy_scope_row.get("Scope_Node_Count", 0),
                "Baseline_Unmet_Demand_Qty": baseline_unmet_demand_qty,
                "Strategy_Unmet_Demand_Qty": strategy_unmet_demand_qty,
                "Recovered_Unmet_Demand_Qty": baseline_unmet_demand_qty
                - strategy_unmet_demand_qty,
                "Baseline_End_Inventory_Qty": baseline_end_inventory_qty,
                "Strategy_End_Inventory_Qty": strategy_end_inventory_qty,
                "Recovered_End_Inventory_Qty": strategy_end_inventory_qty
                - baseline_end_inventory_qty,
            }
        )

    recovery_comparison_rows = []
    for row in monthly_recovery_comparison:
        baseline_load = row["Baseline_Material_Interrupted_Count"] + row["Baseline_Supplier_Interrupted_Count"]
        strategy_load = row["Strategy_Material_Interrupted_Count"] + row["Strategy_Supplier_Interrupted_Count"]
        sequential_recovery_hours = baseline_load * response_target_hours
        priority_recovery_hours = strategy_load * response_target_hours
        recovery_comparison_rows.append(
            {
                "scenario_id": f"{scenario_key}_forecast_m{row['Month_Index']:02d}",
                "scenario_key": scenario_key,
                "month_index": row["Month_Index"],
                "sequential_recovery_hours": sequential_recovery_hours,
                "priority_recovery_hours": priority_recovery_hours,
                "time_saved_hours": sequential_recovery_hours - priority_recovery_hours,
                "baseline_scope_node_count": row["Baseline_Scope_Node_Count"],
                "strategy_scope_node_count": row["Strategy_Scope_Node_Count"],
                "recovered_scope_node_count": row["Recovered_Scope_Node_Count"],
                "baseline_unmet_demand_qty": row["Baseline_Unmet_Demand_Qty"],
                "strategy_unmet_demand_qty": row["Strategy_Unmet_Demand_Qty"],
                "recovered_unmet_demand_qty": row["Recovered_Unmet_Demand_Qty"],
                "baseline_end_inventory_qty": row["Baseline_End_Inventory_Qty"],
                "strategy_end_inventory_qty": row["Strategy_End_Inventory_Qty"],
                "recovered_end_inventory_qty": row["Recovered_End_Inventory_Qty"],
            }
        )

    forecast_unmet_demand_qty_baseline = sum(
        row["Baseline_Unmet_Demand_Qty"] for row in monthly_recovery_comparison
    )
    forecast_unmet_demand_qty_strategy = sum(
        row["Strategy_Unmet_Demand_Qty"] for row in monthly_recovery_comparison
    )
    forecast_end_inventory_qty_baseline = sum(
        row["Baseline_End_Inventory_Qty"] for row in monthly_recovery_comparison
    )
    forecast_end_inventory_qty_strategy = sum(
        row["Strategy_End_Inventory_Qty"] for row in monthly_recovery_comparison
    )
    forecast_scope_node_count_baseline = sum(
        row["Baseline_Scope_Node_Count"] for row in monthly_recovery_comparison
    )
    forecast_scope_node_count_strategy = sum(
        row["Strategy_Scope_Node_Count"] for row in monthly_recovery_comparison
    )
    max_baseline_continuous = max(
        (row["Baseline_Max_Continuous_Interrupted_Months"] for row in continuous_comparison_rows),
        default=0,
    )
    max_strategy_continuous = max(
        (row["Strategy_Max_Continuous_Interrupted_Months"] for row in continuous_comparison_rows),
        default=0,
    )
    scenario_summary = {
        "scenario_key": scenario_key,
        "node_scope": node_scope,
        "supplier_mode": supplier_mode,
        "forecast_material_interruption_rows_baseline": scenario_result["forecast_interruption_summary"][
            "baseline_material_interruption_rows"
        ],
        "forecast_material_interruption_rows_strategy": scenario_result["forecast_interruption_summary"][
            "strategy_material_interruption_rows"
        ],
        "forecast_supplier_interruption_rows_baseline": scenario_result["forecast_interruption_summary"][
            "baseline_supplier_interruption_rows"
        ],
        "forecast_supplier_interruption_rows_strategy": scenario_result["forecast_interruption_summary"][
            "strategy_supplier_interruption_rows"
        ],
        "forecast_scope_node_count_baseline": forecast_scope_node_count_baseline,
        "forecast_scope_node_count_strategy": forecast_scope_node_count_strategy,
        "forecast_recovered_scope_node_count": forecast_scope_node_count_baseline
        - forecast_scope_node_count_strategy,
        "forecast_unmet_demand_qty_baseline": forecast_unmet_demand_qty_baseline,
        "forecast_unmet_demand_qty_strategy": forecast_unmet_demand_qty_strategy,
        "forecast_recovered_unmet_demand_qty": forecast_unmet_demand_qty_baseline
        - forecast_unmet_demand_qty_strategy,
        "forecast_end_inventory_qty_baseline": forecast_end_inventory_qty_baseline,
        "forecast_end_inventory_qty_strategy": forecast_end_inventory_qty_strategy,
        "forecast_recovered_end_inventory_qty": forecast_end_inventory_qty_strategy
        - forecast_end_inventory_qty_baseline,
        "max_continuous_interrupted_months_baseline": max_baseline_continuous,
        "max_continuous_interrupted_months_strategy": max_strategy_continuous,
    }
    matrix_row = {
        **strategy_matrix_row,
        "Forecast_Scope_Node_Count_Baseline": forecast_scope_node_count_baseline,
        "Forecast_Scope_Node_Count_Strategy": forecast_scope_node_count_strategy,
        "Forecast_Unmet_Demand_Qty_Baseline": forecast_unmet_demand_qty_baseline,
        "Forecast_Unmet_Demand_Qty_Strategy": forecast_unmet_demand_qty_strategy,
        "Forecast_End_Inventory_Qty_Baseline": forecast_end_inventory_qty_baseline,
        "Forecast_End_Inventory_Qty_Strategy": forecast_end_inventory_qty_strategy,
        "Max_Continuous_Interrupted_Months_Baseline": max_baseline_continuous,
        "Max_Continuous_Interrupted_Months_Strategy": max_strategy_continuous,
    }
    research_artifacts = build_research_artifacts(
        scenario_key=scenario_key,
        strategy_type=strategy_matrix_row.get("Recovery_Strategy", ""),
        source_tables=source_tables,
        baseline_payload=baseline_payload,
        strategy_payload=strategy_payload,
    )
    return {
        "monthly_recovery_comparison": monthly_recovery_comparison,
        "continuous_interruption_comparison": continuous_comparison_rows,
        "recovery_comparison": recovery_comparison_rows,
        "scenario_summary": scenario_summary,
        "matrix_row": matrix_row,
        **research_artifacts,
    }
