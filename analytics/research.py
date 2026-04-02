from __future__ import annotations

from collections import defaultdict


STATUS_WEIGHT = {"normal": 0.0, "affected": 1.0, "interrupted": 2.0}
TIME_PHASE_OFFSETS = {
    "seed": 0.05,
    "propagation": 0.22,
    "transition": 0.35,
    "recovery_decision": 0.55,
    "recovery_execution": 0.75,
    "month": 0.95,
}


def _active_supplier_rows(payload: dict) -> list[dict]:
    if payload["metadata"]["supplier_mode"] == "supply":
        return payload["supplier_monthly_supply_state"]
    return payload["supplier_monthly_demand_state"]


def _node_key(node_type: str, node_id: str) -> str:
    return f"{node_type}:{node_id}"


def _time_index(month_index: int, phase: str, sequence: int = 0) -> float:
    return round(float(month_index) + TIME_PHASE_OFFSETS[phase] + sequence * 0.0001, 4)


def _time_label(month_label: str, phase: str, sequence: int = 0) -> str:
    if sequence <= 0:
        return f"{month_label}@{phase}"
    return f"{month_label}@{phase}_{sequence:03d}"


def _inclusive_month_span(start_month_index: int, stop_month_index: int) -> int:
    if start_month_index <= 0 or stop_month_index <= 0:
        return 0
    if stop_month_index < start_month_index:
        return 0
    return stop_month_index - start_month_index + 1


def _month_lookup(rows: list[dict], id_field: str) -> dict[int, dict[str, dict]]:
    lookup: dict[int, dict[str, dict]] = defaultdict(dict)
    for row in rows:
        lookup[int(row["Month_Index"])][row[id_field]] = row
    return lookup


def _material_name_lookup(source_tables: dict[str, list[dict]]) -> dict[str, str]:
    return {
        row["Material_ID"]: row.get("Material_Name", row["Material_ID"])
        for row in source_tables.get("Material_Summary_Table", [])
    }


def _supplier_name_lookup(source_tables: dict[str, list[dict]]) -> dict[str, str]:
    return {
        row["Supplier_ID"]: row.get("Supplier_Name", row["Supplier_ID"])
        for row in source_tables.get("Supplier_Summary_Table", [])
    }


def _name_for_node(
    node_type: str,
    node_id: str,
    material_name_by_id: dict[str, str],
    supplier_name_by_id: dict[str, str],
) -> str:
    if node_type == "material":
        return material_name_by_id.get(node_id, node_id)
    return supplier_name_by_id.get(node_id, node_id)


def _max_value(rows: list[dict], field_name: str) -> float:
    return max((float(row.get(field_name, 0) or 0) for row in rows), default=0.0)


def _material_impact_severity(row: dict) -> float:
    planned_demand_qty = max(float(row.get("Planned_Demand_Qty", 0) or 0), 1.0)
    inventory_begin_qty = max(float(row.get("Inventory_Begin_Qty", 0) or 0), 0.0)
    inventory_end_qty = max(float(row.get("Inventory_End_Qty", 0) or 0), 0.0)
    unmet_ratio = float(row.get("Unmet_Demand_Qty", 0) or 0) / planned_demand_qty
    inventory_ratio = 0.0
    if inventory_begin_qty > 0:
        inventory_ratio = max(0.0, (inventory_begin_qty - inventory_end_qty) / inventory_begin_qty)
    return round(STATUS_WEIGHT.get(row.get("Final_Status", "normal"), 0.0) + unmet_ratio + inventory_ratio, 4)


def _supplier_impact_severity(row: dict, supplier_mode: str) -> float:
    status_score = STATUS_WEIGHT.get(row.get("Final_Status", "normal"), 0.0)
    if supplier_mode == "supply":
        supplied_material_count = max(float(row.get("Supplied_Material_Count", 0) or 0), 1.0)
        pressure_ratio = (
            float(row.get("Interrupted_Material_Count", 0) or 0)
            + 0.5 * float(row.get("Affected_Material_Count", 0) or 0)
        ) / supplied_material_count
    else:
        demand_edge_count = max(float(row.get("Demand_Edge_Count", 0) or 0), 1.0)
        pressure_ratio = float(row.get("Zero_Demand_Edge_Count", 0) or 0) / demand_edge_count
    return round(status_score + pressure_ratio, 4)


def _collect_relationships(source_tables: dict[str, list[dict]]) -> dict[str, object]:
    parent_materials: dict[str, dict[str, int]] = defaultdict(dict)
    downstream_materials: dict[str, dict[str, int]] = defaultdict(dict)
    for row in source_tables.get("Material_BOM", []):
        parent_id = row["Material_ID"]
        child_id = row["Downstream_Material_ID"]
        required_qty = int(float(row.get("Required_Qty", 0) or 0))
        parent_materials[child_id][parent_id] = required_qty
        downstream_materials[parent_id][child_id] = required_qty

    supplier_materials: dict[str, set[str]] = defaultdict(set)
    material_suppliers: dict[str, set[str]] = defaultdict(set)
    for row in source_tables.get("Order_Table", []):
        supplier_id = row["Supplier_ID"]
        material_id = row["Material_ID"]
        supplier_materials[supplier_id].add(material_id)
        material_suppliers[material_id].add(supplier_id)

    upstream_by_supplier: dict[str, set[str]] = defaultdict(set)
    downstream_by_supplier: dict[str, set[str]] = defaultdict(set)
    for row in source_tables.get("Supplier_Network", []):
        upstream_supplier_id = row["Supplier_ID"]
        downstream_supplier_id = row["Supplier_down_ID"]
        downstream_by_supplier[upstream_supplier_id].add(downstream_supplier_id)
        upstream_by_supplier[downstream_supplier_id].add(upstream_supplier_id)

    equivalent_materials: dict[str, set[str]] = defaultdict(set)
    for row in source_tables.get("Equivalent_Material_Table", []):
        equivalent_materials[row["Material_ID"]].add(row["Equivalent_Material_ID"])

    return {
        "parent_materials": {
            material_id: dict(parent_map)
            for material_id, parent_map in parent_materials.items()
        },
        "downstream_materials": {
            material_id: dict(child_map)
            for material_id, child_map in downstream_materials.items()
        },
        "supplier_materials": {
            supplier_id: sorted(material_ids)
            for supplier_id, material_ids in supplier_materials.items()
        },
        "material_suppliers": {
            material_id: sorted(supplier_ids)
            for material_id, supplier_ids in material_suppliers.items()
        },
        "upstream_by_supplier": {
            supplier_id: sorted(upstream_ids)
            for supplier_id, upstream_ids in upstream_by_supplier.items()
        },
        "downstream_by_supplier": {
            supplier_id: sorted(downstream_ids)
            for supplier_id, downstream_ids in downstream_by_supplier.items()
        },
        "equivalent_materials": {
            material_id: sorted(equivalent_ids)
            for material_id, equivalent_ids in equivalent_materials.items()
        },
    }


def _build_node_status_timeseries(
    scenario_key: str,
    run_type: str,
    payload: dict,
    source_tables: dict[str, list[dict]],
) -> list[dict]:
    material_rows = payload["material_monthly_state"]
    supplier_rows = _active_supplier_rows(payload)
    supplier_mode = payload["metadata"]["supplier_mode"]
    material_name_by_id = _material_name_lookup(source_tables)
    supplier_name_by_id = _supplier_name_lookup(source_tables)

    node_rows: list[dict] = []
    previous_status_by_key: dict[str, str] = {}

    for row in sorted(material_rows, key=lambda item: (int(item["Month_Index"]), item["Material_ID"])):
        node_key = _node_key("material", row["Material_ID"])
        previous_status = previous_status_by_key.get(node_key, "normal")
        current_status = row["Final_Status"]
        is_recovered = int(previous_status in {"affected", "interrupted"} and current_status == "normal")
        node_rows.append(
            {
                "Scenario_Key": scenario_key,
                "Run_Type": run_type,
                "Time_Index": float(row["Month_Index"]),
                "Time_Label": row["Month_Label"],
                "Time_Granularity": "month",
                "Month_Index": int(row["Month_Index"]),
                "Month_Label": row["Month_Label"],
                "Node_Type": "material",
                "Node_ID": row["Material_ID"],
                "Node_Name": material_name_by_id.get(row["Material_ID"], row["Material_Name"]),
                "Status": current_status,
                "Is_New_Interruption": int(row.get("Is_New_Interruption", 0) or 0),
                "Is_Recovered": is_recovered,
                "Trigger_Reason": row.get("Trigger_Reason", "none"),
                "Is_Scope_Target": int(row.get("Is_Scope_Target", 0) or 0),
                "Impact_Severity": _material_impact_severity(row),
                "Unmet_Demand_Qty": float(row.get("Unmet_Demand_Qty", 0) or 0),
                "Inventory_End_Qty": float(row.get("Inventory_End_Qty", 0) or 0),
            }
        )
        previous_status_by_key[node_key] = current_status

    for row in sorted(supplier_rows, key=lambda item: (int(item["Month_Index"]), item["Supplier_ID"])):
        node_key = _node_key("supplier", row["Supplier_ID"])
        previous_status = previous_status_by_key.get(node_key, "normal")
        current_status = row["Final_Status"]
        is_recovered = int(previous_status in {"affected", "interrupted"} and current_status == "normal")
        node_rows.append(
            {
                "Scenario_Key": scenario_key,
                "Run_Type": run_type,
                "Time_Index": float(row["Month_Index"]),
                "Time_Label": row["Month_Label"],
                "Time_Granularity": "month",
                "Month_Index": int(row["Month_Index"]),
                "Month_Label": row["Month_Label"],
                "Node_Type": "supplier",
                "Node_ID": row["Supplier_ID"],
                "Node_Name": supplier_name_by_id.get(row["Supplier_ID"], row["Supplier_Name"]),
                "Status": current_status,
                "Is_New_Interruption": int(row.get("Is_New_Interruption", 0) or 0),
                "Is_Recovered": is_recovered,
                "Trigger_Reason": row.get("Trigger_Reason", "none"),
                "Is_Scope_Target": int(row.get("Is_Scope_Target", 0) or 0),
                "Impact_Severity": _supplier_impact_severity(row, supplier_mode),
                "Unmet_Demand_Qty": 0.0,
                "Inventory_End_Qty": 0.0,
            }
        )
        previous_status_by_key[node_key] = current_status

    return node_rows


def _build_state_transition_log(
    scenario_key: str,
    run_type: str,
    node_status_timeseries: list[dict],
) -> list[dict]:
    rows_by_node: dict[str, list[dict]] = defaultdict(list)
    for row in node_status_timeseries:
        rows_by_node[_node_key(row["Node_Type"], row["Node_ID"])].append(row)

    transition_rows: list[dict] = []
    event_sequence = 1
    for node_key, rows in rows_by_node.items():
        rows.sort(key=lambda row: row["Time_Index"])
        previous_status = "normal"
        for row in rows:
            current_status = row["Status"]
            if current_status == previous_status and not row["Is_New_Interruption"] and not row["Is_Recovered"]:
                continue

            if previous_status == "normal" and current_status in {"affected", "interrupted"}:
                transition_type = "activation"
            elif current_status == "interrupted" and row["Is_New_Interruption"]:
                transition_type = "new_interruption"
            elif previous_status in {"affected", "interrupted"} and current_status == "normal":
                transition_type = "recovered"
            elif previous_status != current_status:
                transition_type = "status_change"
            else:
                transition_type = "state_update"

            transition_rows.append(
                {
                    "Scenario_Key": scenario_key,
                    "Run_Type": run_type,
                    "Transition_Event_ID": f"{scenario_key}_{run_type}_transition_{event_sequence:05d}",
                    "Time_Index": _time_index(int(row["Month_Index"]), "transition", event_sequence),
                    "Time_Label": _time_label(row["Month_Label"], "transition", event_sequence),
                    "Time_Granularity": "event",
                    "Month_Index": int(row["Month_Index"]),
                    "Month_Label": row["Month_Label"],
                    "Node_Type": row["Node_Type"],
                    "Node_ID": row["Node_ID"],
                    "Node_Name": row["Node_Name"],
                    "From_Status": previous_status,
                    "To_Status": current_status,
                    "Transition_Type": transition_type,
                    "Is_New_Interruption": int(row["Is_New_Interruption"]),
                    "Is_Recovered": int(row["Is_Recovered"]),
                    "Trigger_Reason": row["Trigger_Reason"],
                    "Impact_Severity": row["Impact_Severity"],
                }
            )
            previous_status = current_status
            event_sequence += 1

    return transition_rows


def _build_seed_event_log(
    scenario_key: str,
    run_type: str,
    payload: dict,
    source_tables: dict[str, list[dict]],
) -> list[dict]:
    material_name_by_id = _material_name_lookup(source_tables)
    supplier_name_by_id = _supplier_name_lookup(source_tables)
    event_rows: list[dict] = []
    for index, row in enumerate(payload.get("scenario_seed_summary", []), start=1):
        node_type = "material" if row["Scenario_Type"] == "material_supply_seed" else "supplier"
        node_id = row["Target_ID"]
        event_rows.append(
            {
                "Scenario_Key": scenario_key,
                "Run_Type": run_type,
                "Seed_ID": f"{scenario_key}_{run_type}_seed_{index:03d}",
                "Seed_Type": row["Scenario_Type"],
                "Month_Index": int(row["Month_Index"]),
                "Month_Label": row["Month_Label"],
                "Time_Index": _time_index(int(row["Month_Index"]), "seed", index),
                "Time_Label": _time_label(row["Month_Label"], "seed", index),
                "Time_Granularity": "event",
                "Seed_Node_Type": node_type,
                "Seed_Node_ID": node_id,
                "Seed_Node_Name": _name_for_node(
                    node_type,
                    node_id,
                    material_name_by_id,
                    supplier_name_by_id,
                ),
                "Cause": row.get("Cause", ""),
                "Source_Supplier_ID": row.get("Source_Supplier_ID", ""),
                "Source_Incident_ID": row.get("Source_Incident_ID", ""),
                "Source_Event_Type": row.get("Source_Event_Type", ""),
                "Rule_Note": row.get("Rule_Note", ""),
            }
        )
    return event_rows


def _build_recovery_execution_event_log(
    scenario_key: str,
    run_type: str,
    payload: dict,
    source_tables: dict[str, list[dict]],
) -> list[dict]:
    equivalent_lookup = _collect_relationships(source_tables)["equivalent_materials"]
    event_rows: list[dict] = []
    for index, row in enumerate(payload.get("recovery_actions", []), start=1):
        decision_month = int(row["Decision_Month"])
        effective_month = int(row["Effective_Month"])
        target_material_id = row["Target_Material_ID"]
        event_rows.append(
            {
                "Scenario_Key": scenario_key,
                "Run_Type": run_type,
                "Recovery_Event_ID": f"{scenario_key}_{run_type}_recovery_{index:03d}",
                "Decision_Month": decision_month,
                "Effective_Month": effective_month,
                "Decision_Time_Index": _time_index(decision_month, "recovery_decision", index),
                "Decision_Time_Label": _time_label(row["Decision_Month_Label"], "recovery_decision", index),
                "Execution_Time_Index": _time_index(effective_month, "recovery_execution", index),
                "Execution_Time_Label": _time_label(row["Effective_Month_Label"], "recovery_execution", index),
                "Time_Granularity": "event",
                "Strategy_Type": row["Strategy_Type"],
                "Interruption_Scope": row["Interruption_Scope"],
                "Supplier_Mode": row["Supplier_Mode"],
                "Source_Node_Type": "material",
                "Source_Node_ID": row["Source_Material_ID"],
                "Target_Node_Type": "material",
                "Target_Node_ID": target_material_id,
                "Planned_Replenishment_Qty": float(row.get("Planned_Replenishment_Qty", 0) or 0),
                "Lead_Time_Months": max(0, effective_month - decision_month),
                "Equivalent_Candidate_Count": len(equivalent_lookup.get(target_material_id, [])),
                "Execution_Result": "success",
                "Execution_Success_Rate": 1.0,
                "Recovery_Cost": "",
                "Available_Recovery_Capacity": "",
                "Linked_Supplier_IDs": row.get("Linked_Supplier_IDs", ""),
                "Timing_Rule": row.get("Timing_Rule", ""),
            }
        )
    return event_rows


def _build_propagation_edge_event_log(
    scenario_key: str,
    run_type: str,
    payload: dict,
    source_tables: dict[str, list[dict]],
) -> list[dict]:
    supplier_mode = payload["metadata"]["supplier_mode"]
    material_rows = payload["material_monthly_state"]
    supplier_rows = _active_supplier_rows(payload)
    material_lookup = _month_lookup(material_rows, "Material_ID")
    supplier_lookup = _month_lookup(supplier_rows, "Supplier_ID")
    relationships = _collect_relationships(source_tables)
    parent_materials = relationships["parent_materials"]
    material_suppliers = relationships["material_suppliers"]
    supplier_materials = relationships["supplier_materials"]
    supplier_name_by_id = _supplier_name_lookup(source_tables)
    material_name_by_id = _material_name_lookup(source_tables)

    demand_edge_rows = payload.get("supplier_demand_edge_monthly_state", [])
    demand_edges_by_target: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for row in demand_edge_rows:
        demand_edges_by_target[(int(row["Month_Index"]), row["Supplier_ID"])].append(row)

    propagation_rows: list[dict] = []
    event_sequence = 1

    def append_event(
        month_index: int,
        month_label: str,
        source_node_type: str,
        source_node_id: str,
        target_node_type: str,
        target_node_id: str,
        source_status: str,
        target_status_before: str,
        target_status_after: str,
        propagation_channel: str,
        propagation_reason: str,
        is_newly_affected: int,
        is_newly_interrupted: int,
        required_qty: int | str = "",
    ) -> None:
        nonlocal event_sequence
        propagation_rows.append(
            {
                "Scenario_Key": scenario_key,
                "Run_Type": run_type,
                "Propagation_Event_ID": f"{scenario_key}_{run_type}_propagation_{event_sequence:05d}",
                "Time_Index": _time_index(month_index, "propagation", event_sequence),
                "Time_Label": _time_label(month_label, "propagation", event_sequence),
                "Time_Granularity": "event",
                "Month_Index": month_index,
                "Month_Label": month_label,
                "Source_Node_Type": source_node_type,
                "Source_Node_ID": source_node_id,
                "Source_Node_Name": _name_for_node(
                    source_node_type,
                    source_node_id,
                    material_name_by_id,
                    supplier_name_by_id,
                ),
                "Target_Node_Type": target_node_type,
                "Target_Node_ID": target_node_id,
                "Target_Node_Name": _name_for_node(
                    target_node_type,
                    target_node_id,
                    material_name_by_id,
                    supplier_name_by_id,
                ),
                "Propagation_Channel": propagation_channel,
                "Propagation_Triggered": 1,
                "Propagation_Reason": propagation_reason,
                "Source_Status": source_status,
                "Target_Status_Before": target_status_before,
                "Target_Status_After": target_status_after,
                "Is_Newly_Affected": is_newly_affected,
                "Is_Newly_Interrupted": is_newly_interrupted,
                "Required_Qty": required_qty,
            }
        )
        event_sequence += 1

    for row in sorted(material_rows, key=lambda item: (int(item["Month_Index"]), item["Material_ID"])):
        month_index = int(row["Month_Index"])
        current_status = row["Final_Status"]
        previous_status = material_lookup.get(month_index - 1, {}).get(row["Material_ID"], {}).get(
            "Final_Status",
            "normal",
        )
        if current_status not in {"affected", "interrupted"}:
            continue
        if previous_status == current_status and not int(row.get("Is_New_Interruption", 0) or 0):
            continue

        is_newly_affected = int(previous_status == "normal" and current_status == "affected")
        is_newly_interrupted = int(row.get("Is_New_Interruption", 0) or 0)
        if int(row.get("Upstream_Interrupted_Count", 0) or 0) > 0:
            for parent_id, required_qty in sorted(parent_materials.get(row["Material_ID"], {}).items()):
                source_status = material_lookup.get(month_index - 1, {}).get(parent_id, {}).get(
                    "Final_Status",
                    "normal",
                )
                if source_status not in {"affected", "interrupted"}:
                    continue
                append_event(
                    month_index,
                    row["Month_Label"],
                    "material",
                    parent_id,
                    "material",
                    row["Material_ID"],
                    source_status,
                    previous_status,
                    current_status,
                    "material_bom_dependency",
                    row.get("Trigger_Reason", "upstream_material_pressure"),
                    is_newly_affected,
                    is_newly_interrupted,
                    required_qty,
                )
        if supplier_mode == "supply" and int(row.get("Interrupted_Producing_Supplier_Count", 0) or 0) > 0:
            for supplier_id in material_suppliers.get(row["Material_ID"], []):
                source_status = supplier_lookup.get(month_index - 1, {}).get(supplier_id, {}).get(
                    "Final_Status",
                    "normal",
                )
                if source_status != "interrupted":
                    continue
                append_event(
                    month_index,
                    row["Month_Label"],
                    "supplier",
                    supplier_id,
                    "material",
                    row["Material_ID"],
                    source_status,
                    previous_status,
                    current_status,
                    "supplier_to_material_supply",
                    row.get("Trigger_Reason", "supplier_supply_pressure"),
                    is_newly_affected,
                    is_newly_interrupted,
                )

    if supplier_mode == "supply":
        for row in sorted(supplier_rows, key=lambda item: (int(item["Month_Index"]), item["Supplier_ID"])):
            month_index = int(row["Month_Index"])
            current_status = row["Final_Status"]
            previous_status = supplier_lookup.get(month_index - 1, {}).get(row["Supplier_ID"], {}).get(
                "Final_Status",
                "normal",
            )
            if current_status not in {"affected", "interrupted"}:
                continue
            if previous_status == current_status and not int(row.get("Is_New_Interruption", 0) or 0):
                continue

            material_month = month_index - 1 if current_status == "interrupted" else month_index
            is_newly_affected = int(previous_status == "normal" and current_status == "affected")
            is_newly_interrupted = int(row.get("Is_New_Interruption", 0) or 0)
            for material_id in supplier_materials.get(row["Supplier_ID"], []):
                source_status = material_lookup.get(material_month, {}).get(material_id, {}).get(
                    "Final_Status",
                    "normal",
                )
                if source_status not in {"affected", "interrupted"}:
                    continue
                append_event(
                    month_index,
                    row["Month_Label"],
                    "material",
                    material_id,
                    "supplier",
                    row["Supplier_ID"],
                    source_status,
                    previous_status,
                    current_status,
                    "material_to_supplier_supply",
                    row.get("Trigger_Reason", "material_supply_pressure"),
                    is_newly_affected,
                    is_newly_interrupted,
                )
    else:
        for row in sorted(supplier_rows, key=lambda item: (int(item["Month_Index"]), item["Supplier_ID"])):
            month_index = int(row["Month_Index"])
            current_status = row["Final_Status"]
            previous_status = supplier_lookup.get(month_index - 1, {}).get(row["Supplier_ID"], {}).get(
                "Final_Status",
                "normal",
            )
            if current_status not in {"affected", "interrupted"}:
                continue
            if previous_status == current_status and not int(row.get("Is_New_Interruption", 0) or 0):
                continue

            is_newly_affected = int(previous_status == "normal" and current_status == "affected")
            is_newly_interrupted = int(row.get("Is_New_Interruption", 0) or 0)
            for edge_row in demand_edges_by_target.get((month_index, row["Supplier_ID"]), []):
                if edge_row.get("Trigger_Reason") != "downstream_supplier_demand_interrupted_previous_month":
                    continue
                source_supplier_id = edge_row["Supplier_down_ID"]
                source_status = supplier_lookup.get(month_index - 1, {}).get(source_supplier_id, {}).get(
                    "Final_Status",
                    "normal",
                )
                if source_status not in {"affected", "interrupted"}:
                    continue
                append_event(
                    month_index,
                    row["Month_Label"],
                    "supplier",
                    source_supplier_id,
                    "supplier",
                    row["Supplier_ID"],
                    source_status,
                    previous_status,
                    current_status,
                    "supplier_network_demand",
                    row.get("Trigger_Reason", "downstream_supplier_demand_interrupted_previous_month"),
                    is_newly_affected,
                    is_newly_interrupted,
                )

    return propagation_rows


def _build_impact_severity_timeseries(
    scenario_key: str,
    run_type: str,
    payload: dict,
    node_status_timeseries: list[dict],
) -> list[dict]:
    material_rows = payload["material_monthly_state"]
    month_labels = payload["metadata"]["month_labels"]
    rows_by_month: dict[int, list[dict]] = defaultdict(list)
    for row in node_status_timeseries:
        rows_by_month[int(row["Month_Index"])].append(row)

    material_rows_by_month: dict[int, list[dict]] = defaultdict(list)
    for row in material_rows:
        material_rows_by_month[int(row["Month_Index"])].append(row)

    severity_rows: list[dict] = []
    max_unmet_demand = 0.0
    max_inventory_loss = 0.0
    raw_rows: list[dict] = []
    for month_index, month_label in enumerate(month_labels, start=1):
        month_rows = rows_by_month.get(month_index, [])
        interrupted_rows = [row for row in month_rows if row["Status"] == "interrupted"]
        affected_rows = [row for row in month_rows if row["Status"] == "affected"]
        new_interrupted_rows = [row for row in month_rows if int(row["Is_New_Interruption"]) == 1]
        recovered_rows = [row for row in month_rows if int(row["Is_Recovered"]) == 1]
        unmet_demand_qty = sum(
            float(row.get("Unmet_Demand_Qty", 0) or 0)
            for row in material_rows_by_month.get(month_index, [])
        )
        inventory_loss_qty = sum(
            max(
                0.0,
                float(row.get("Inventory_Begin_Qty", 0) or 0)
                - float(row.get("Inventory_End_Qty", 0) or 0),
            )
            for row in material_rows_by_month.get(month_index, [])
            if row.get("Final_Status") in {"affected", "interrupted"}
        )
        max_unmet_demand = max(max_unmet_demand, unmet_demand_qty)
        max_inventory_loss = max(max_inventory_loss, inventory_loss_qty)
        raw_rows.append(
            {
                "Scenario_Key": scenario_key,
                "Run_Type": run_type,
                "Time_Index": float(month_index),
                "Time_Label": month_label,
                "Time_Granularity": "month",
                "Month_Index": month_index,
                "Month_Label": month_label,
                "Interrupted_Node_Count": len(interrupted_rows),
                "Affected_Node_Count": len(affected_rows),
                "New_Interrupted_Node_Count": len(new_interrupted_rows),
                "Recovered_Node_Count": len(recovered_rows),
                "Interrupted_Material_Count": sum(
                    1 for row in interrupted_rows if row["Node_Type"] == "material"
                ),
                "Interrupted_Supplier_Count": sum(
                    1 for row in interrupted_rows if row["Node_Type"] == "supplier"
                ),
                "Affected_Material_Count": sum(
                    1 for row in affected_rows if row["Node_Type"] == "material"
                ),
                "Affected_Supplier_Count": sum(
                    1 for row in affected_rows if row["Node_Type"] == "supplier"
                ),
                "Unmet_Demand_Qty": unmet_demand_qty,
                "Inventory_Loss_Qty": inventory_loss_qty,
            }
        )

    for row in raw_rows:
        unmet_ratio = row["Unmet_Demand_Qty"] / max_unmet_demand if max_unmet_demand > 0 else 0.0
        inventory_ratio = (
            row["Inventory_Loss_Qty"] / max_inventory_loss if max_inventory_loss > 0 else 0.0
        )
        row["Severity_Index"] = round(
            row["Interrupted_Node_Count"] * 1.5
            + row["Affected_Node_Count"] * 0.75
            + unmet_ratio * 4.0
            + inventory_ratio * 2.0,
            4,
        )
        severity_rows.append(row)

    return severity_rows


def _build_propagation_episode_summary(
    scenario_key: str,
    run_type: str,
    payload: dict,
    source_tables: dict[str, list[dict]],
    interruption_seed_event_log: list[dict],
    propagation_edge_event_log: list[dict],
    node_status_timeseries: list[dict],
    impact_severity_timeseries: list[dict],
) -> list[dict]:
    material_rows = payload["material_monthly_state"]
    material_name_by_id = _material_name_lookup(source_tables)
    supplier_name_by_id = _supplier_name_lookup(source_tables)
    month_label_by_index = {
        int(index): label
        for index, label in enumerate(payload["metadata"]["month_labels"], start=1)
    }

    time_series_by_node: dict[str, list[dict]] = defaultdict(list)
    for row in node_status_timeseries:
        time_series_by_node[_node_key(row["Node_Type"], row["Node_ID"])].append(row)
    for rows in time_series_by_node.values():
        rows.sort(key=lambda row: row["Time_Index"])

    propagation_rows_sorted = sorted(propagation_edge_event_log, key=lambda row: row["Time_Index"])
    transition_rows: list[dict] = []
    previous_status_by_key: dict[str, str] = {}
    for row in node_status_timeseries:
        node_key = _node_key(row["Node_Type"], row["Node_ID"])
        previous_status = previous_status_by_key.get(node_key, "normal")
        if row["Status"] != previous_status or row["Is_New_Interruption"] or row["Is_Recovered"]:
            transition_rows.append(row)
        previous_status_by_key[node_key] = row["Status"]
    transition_rows.sort(key=lambda row: (row["Time_Index"], row["Node_Type"], row["Node_ID"]))

    def reachable_nodes(seed_key: str, start_time: float) -> tuple[set[str], list[float]]:
        reachable = {seed_key}
        event_times = [start_time]
        changed = True
        while changed:
            changed = False
            for row in propagation_rows_sorted:
                if row["Time_Index"] < start_time:
                    continue
                source_key = _node_key(row["Source_Node_Type"], row["Source_Node_ID"])
                target_key = _node_key(row["Target_Node_Type"], row["Target_Node_ID"])
                if source_key in reachable and target_key not in reachable:
                    reachable.add(target_key)
                    event_times.append(float(row["Time_Index"]))
                    changed = True
        return reachable, event_times

    def build_episode_row(
        episode_id: str,
        episode_level: str,
        seed_id: str,
        seed_type: str,
        seed_node_type: str,
        seed_node_id: str,
        start_time: float,
        start_month_index: int,
        start_month_label: str,
    ) -> dict:
        seed_key = _node_key(seed_node_type, seed_node_id)
        reachable, event_times = reachable_nodes(seed_key, start_time)
        related_time_rows = [
            row
            for node_key in reachable
            for row in time_series_by_node.get(node_key, [])
            if row["Month_Index"] >= start_month_index and row["Status"] in {"affected", "interrupted"}
        ]
        related_transition_rows = [
            row
            for row in transition_rows
            if _node_key(row["Node_Type"], row["Node_ID"]) in reachable
            and row["Month_Index"] >= start_month_index
            and row["Status"] in {"affected", "interrupted"}
        ]
        stop_time = max(
            event_times + [float(row["Time_Index"]) for row in related_transition_rows],
            default=start_time,
        )
        stop_month_index = max(start_month_index, int(stop_time))
        peak_rows = [
            row
            for row in impact_severity_timeseries
            if row["Month_Index"] >= start_month_index
        ]
        peak_row = max(
            peak_rows,
            key=lambda row: (row["Interrupted_Node_Count"], row["Affected_Node_Count"], row["Time_Index"]),
            default={
                "Time_Index": start_time,
                "Time_Label": start_month_label,
                "Interrupted_Node_Count": 0,
                "Affected_Node_Count": 0,
            },
        )
        cumulative_interrupted_node_count = len(
            {
                _node_key(row["Node_Type"], row["Node_ID"])
                for row in related_time_rows
                if row["Status"] == "interrupted"
            }
        )
        cumulative_affected_node_count = len(
            {
                _node_key(row["Node_Type"], row["Node_ID"])
                for row in related_time_rows
            }
        )
        reachable_material_ids = {
            row["Node_ID"]
            for row in related_time_rows
            if row["Node_Type"] == "material"
        }
        cumulative_unmet_demand_qty = sum(
            float(row.get("Unmet_Demand_Qty", 0) or 0)
            for row in material_rows
            if row["Material_ID"] in reachable_material_ids
            and int(row["Month_Index"]) >= start_month_index
        )
        return {
            "Scenario_Key": scenario_key,
            "Run_Type": run_type,
            "Episode_ID": episode_id,
            "Episode_Level": episode_level,
            "Seed_ID": seed_id,
            "Seed_Type": seed_type,
            "Seed_Node_Type": seed_node_type,
            "Seed_Node_ID": seed_node_id,
            "Seed_Node_Name": _name_for_node(
                seed_node_type,
                seed_node_id,
                material_name_by_id,
                supplier_name_by_id,
            ),
            "Propagation_Start_Time": start_time,
            "Propagation_Stop_Time": stop_time,
            "Propagation_Duration": round(max(0.0, stop_time - start_time), 4),
            "Propagation_Start_Month_Index": start_month_index,
            "Propagation_Start_Month_Label": start_month_label,
            "Propagation_Stop_Month_Index": stop_month_index,
            "Propagation_Stop_Month_Label": month_label_by_index.get(stop_month_index, ""),
            "Propagation_Duration_Months": _inclusive_month_span(
                start_month_index,
                stop_month_index,
            ),
            "Peak_Time": peak_row["Time_Index"],
            "Peak_Time_Label": peak_row["Time_Label"],
            "Peak_Interrupted_Node_Count": peak_row["Interrupted_Node_Count"],
            "Peak_Affected_Node_Count": peak_row["Affected_Node_Count"],
            "Cumulative_Interrupted_Node_Count": cumulative_interrupted_node_count,
            "Cumulative_Affected_Node_Count": cumulative_affected_node_count,
            "Cumulative_Unmet_Demand_Qty": round(cumulative_unmet_demand_qty, 4),
            "Reachable_Node_Count": len(reachable),
        }

    episode_rows: list[dict] = []
    for index, seed_row in enumerate(interruption_seed_event_log, start=1):
        episode_rows.append(
            build_episode_row(
                episode_id=f"{scenario_key}_{run_type}_episode_{index:03d}",
                episode_level="seed",
                seed_id=seed_row["Seed_ID"],
                seed_type=seed_row["Seed_Type"],
                seed_node_type=seed_row["Seed_Node_Type"],
                seed_node_id=seed_row["Seed_Node_ID"],
                start_time=float(seed_row["Time_Index"]),
                start_month_index=int(seed_row["Month_Index"]),
                start_month_label=seed_row["Month_Label"],
            )
        )

    if interruption_seed_event_log:
        first_seed = min(interruption_seed_event_log, key=lambda row: row["Time_Index"])
        episode_rows.append(
            build_episode_row(
                episode_id=f"{scenario_key}_{run_type}_episode_overall",
                episode_level="overall",
                seed_id="ALL_SEEDS",
                seed_type="scenario_cascade",
                seed_node_type=first_seed["Seed_Node_Type"],
                seed_node_id=first_seed["Seed_Node_ID"],
                start_time=float(first_seed["Time_Index"]),
                start_month_index=int(first_seed["Month_Index"]),
                start_month_label=first_seed["Month_Label"],
            )
        )
    else:
        episode_rows.append(
            {
                "Scenario_Key": scenario_key,
                "Run_Type": run_type,
                "Episode_ID": f"{scenario_key}_{run_type}_episode_overall",
                "Episode_Level": "overall",
                "Seed_ID": "NONE",
                "Seed_Type": "scenario_cascade",
                "Seed_Node_Type": "material",
                "Seed_Node_ID": "",
                "Seed_Node_Name": "",
                "Propagation_Start_Time": 0.0,
                "Propagation_Stop_Time": 0.0,
                "Propagation_Duration": 0.0,
                "Propagation_Start_Month_Index": 0,
                "Propagation_Start_Month_Label": "",
                "Propagation_Stop_Month_Index": 0,
                "Propagation_Stop_Month_Label": "",
                "Propagation_Duration_Months": 0,
                "Peak_Time": 0.0,
                "Peak_Time_Label": "",
                "Peak_Interrupted_Node_Count": 0,
                "Peak_Affected_Node_Count": 0,
                "Cumulative_Interrupted_Node_Count": 0,
                "Cumulative_Affected_Node_Count": 0,
                "Cumulative_Unmet_Demand_Qty": 0.0,
                "Reachable_Node_Count": 0,
            }
        )

    return episode_rows


def _time_to_stabilization(
    impact_severity_timeseries: list[dict],
    start_month_index: int,
) -> float:
    candidate_rows = [
        row
        for row in impact_severity_timeseries
        if row["Month_Index"] >= start_month_index
        and (row["Interrupted_Node_Count"] > 0 or row["Affected_Node_Count"] > 0)
    ]
    if not candidate_rows:
        return 0.0
    return round(max(row["Time_Index"] for row in candidate_rows) - float(start_month_index), 4)


def _time_to_stabilization_months(
    impact_severity_timeseries: list[dict],
    start_month_index: int,
) -> int:
    candidate_rows = [
        row
        for row in impact_severity_timeseries
        if row["Month_Index"] >= start_month_index
        and (row["Interrupted_Node_Count"] > 0 or row["Affected_Node_Count"] > 0)
    ]
    if not candidate_rows:
        return 0
    stop_month_index = max(int(row["Month_Index"]) for row in candidate_rows)
    return _inclusive_month_span(start_month_index, stop_month_index)


def _build_strategy_effectiveness_summary(
    scenario_key: str,
    strategy_type: str,
    baseline_artifacts: dict,
    strategy_artifacts: dict,
) -> list[dict]:
    baseline_overall = next(
        row
        for row in baseline_artifacts["propagation_episode_summary"]
        if row["Episode_Level"] == "overall"
    )
    strategy_overall = next(
        row
        for row in strategy_artifacts["propagation_episode_summary"]
        if row["Episode_Level"] == "overall"
    )
    baseline_seed_start = min(
        (row["Month_Index"] for row in baseline_artifacts["interruption_seed_event_log"]),
        default=1,
    )
    strategy_seed_start = min(
        (row["Month_Index"] for row in strategy_artifacts["interruption_seed_event_log"]),
        default=1,
    )
    baseline_unmet_total = sum(
        row["Unmet_Demand_Qty"]
        for row in baseline_artifacts["impact_severity_timeseries"]
    )
    strategy_unmet_total = sum(
        row["Unmet_Demand_Qty"]
        for row in strategy_artifacts["impact_severity_timeseries"]
    )
    baseline_time_to_stabilization = _time_to_stabilization(
        baseline_artifacts["impact_severity_timeseries"],
        baseline_seed_start,
    )
    strategy_time_to_stabilization = _time_to_stabilization(
        strategy_artifacts["impact_severity_timeseries"],
        strategy_seed_start,
    )
    baseline_time_to_stabilization_months = _time_to_stabilization_months(
        baseline_artifacts["impact_severity_timeseries"],
        baseline_seed_start,
    )
    strategy_time_to_stabilization_months = _time_to_stabilization_months(
        strategy_artifacts["impact_severity_timeseries"],
        strategy_seed_start,
    )
    return [
        {
            "Scenario_Key": scenario_key,
            "Strategy_Type": strategy_type,
            "Baseline_Propagation_Duration": baseline_overall["Propagation_Duration"],
            "Strategy_Propagation_Duration": strategy_overall["Propagation_Duration"],
            "Propagation_Duration_Reduction": round(
                baseline_overall["Propagation_Duration"] - strategy_overall["Propagation_Duration"],
                4,
            ),
            "Baseline_Propagation_Duration_Months": baseline_overall[
                "Propagation_Duration_Months"
            ],
            "Strategy_Propagation_Duration_Months": strategy_overall[
                "Propagation_Duration_Months"
            ],
            "Propagation_Duration_Months_Reduction": baseline_overall[
                "Propagation_Duration_Months"
            ]
            - strategy_overall["Propagation_Duration_Months"],
            "Baseline_Peak_Interrupted_Node_Count": baseline_overall["Peak_Interrupted_Node_Count"],
            "Strategy_Peak_Interrupted_Node_Count": strategy_overall["Peak_Interrupted_Node_Count"],
            "Peak_Interrupted_Node_Reduction": baseline_overall["Peak_Interrupted_Node_Count"]
            - strategy_overall["Peak_Interrupted_Node_Count"],
            "Baseline_Cumulative_Interrupted_Node_Count": baseline_overall[
                "Cumulative_Interrupted_Node_Count"
            ],
            "Strategy_Cumulative_Interrupted_Node_Count": strategy_overall[
                "Cumulative_Interrupted_Node_Count"
            ],
            "Cumulative_Interrupted_Node_Reduction": baseline_overall[
                "Cumulative_Interrupted_Node_Count"
            ]
            - strategy_overall["Cumulative_Interrupted_Node_Count"],
            "Baseline_Cumulative_Affected_Node_Count": baseline_overall[
                "Cumulative_Affected_Node_Count"
            ],
            "Strategy_Cumulative_Affected_Node_Count": strategy_overall[
                "Cumulative_Affected_Node_Count"
            ],
            "Cumulative_Affected_Node_Reduction": baseline_overall[
                "Cumulative_Affected_Node_Count"
            ]
            - strategy_overall["Cumulative_Affected_Node_Count"],
            "Baseline_Unmet_Demand_Total": round(baseline_unmet_total, 4),
            "Strategy_Unmet_Demand_Total": round(strategy_unmet_total, 4),
            "Unmet_Demand_Reduction": round(baseline_unmet_total - strategy_unmet_total, 4),
            "Baseline_Time_To_Stabilization": baseline_time_to_stabilization,
            "Strategy_Time_To_Stabilization": strategy_time_to_stabilization,
            "Time_To_Stabilization": strategy_time_to_stabilization,
            "Time_To_Stabilization_Reduction": round(
                baseline_time_to_stabilization - strategy_time_to_stabilization,
                4,
            ),
            "Baseline_Time_To_Stabilization_Months": baseline_time_to_stabilization_months,
            "Strategy_Time_To_Stabilization_Months": strategy_time_to_stabilization_months,
            "Time_To_Stabilization_Months": strategy_time_to_stabilization_months,
            "Time_To_Stabilization_Months_Reduction": baseline_time_to_stabilization_months
            - strategy_time_to_stabilization_months,
        }
    ]


def _build_run_research_artifacts(
    scenario_key: str,
    run_type: str,
    payload: dict,
    source_tables: dict[str, list[dict]],
) -> dict:
    node_status_timeseries = _build_node_status_timeseries(
        scenario_key,
        run_type,
        payload,
        source_tables,
    )
    interruption_seed_event_log = _build_seed_event_log(
        scenario_key,
        run_type,
        payload,
        source_tables,
    )
    node_state_transition_log = _build_state_transition_log(
        scenario_key,
        run_type,
        node_status_timeseries,
    )
    propagation_edge_event_log = _build_propagation_edge_event_log(
        scenario_key,
        run_type,
        payload,
        source_tables,
    )
    recovery_execution_event_log = _build_recovery_execution_event_log(
        scenario_key,
        run_type,
        payload,
        source_tables,
    )
    impact_severity_timeseries = _build_impact_severity_timeseries(
        scenario_key,
        run_type,
        payload,
        node_status_timeseries,
    )
    propagation_episode_summary = _build_propagation_episode_summary(
        scenario_key,
        run_type,
        payload,
        source_tables,
        interruption_seed_event_log,
        propagation_edge_event_log,
        node_status_timeseries,
        impact_severity_timeseries,
    )
    return {
        "interruption_seed_event_log": interruption_seed_event_log,
        "propagation_edge_event_log": propagation_edge_event_log,
        "node_state_transition_log": node_state_transition_log,
        "recovery_execution_event_log": recovery_execution_event_log,
        "propagation_episode_summary": propagation_episode_summary,
        "node_status_timeseries": node_status_timeseries,
        "impact_severity_timeseries": impact_severity_timeseries,
    }


def build_research_artifacts(
    scenario_key: str,
    strategy_type: str,
    source_tables: dict[str, list[dict]],
    baseline_payload: dict,
    strategy_payload: dict,
) -> dict:
    baseline_artifacts = _build_run_research_artifacts(
        scenario_key,
        "baseline",
        baseline_payload,
        source_tables,
    )
    strategy_artifacts = _build_run_research_artifacts(
        scenario_key,
        "strategy",
        strategy_payload,
        source_tables,
    )
    return {
        "interruption_seed_event_log": baseline_artifacts["interruption_seed_event_log"]
        + strategy_artifacts["interruption_seed_event_log"],
        "propagation_edge_event_log": baseline_artifacts["propagation_edge_event_log"]
        + strategy_artifacts["propagation_edge_event_log"],
        "node_state_transition_log": baseline_artifacts["node_state_transition_log"]
        + strategy_artifacts["node_state_transition_log"],
        "recovery_execution_event_log": baseline_artifacts["recovery_execution_event_log"]
        + strategy_artifacts["recovery_execution_event_log"],
        "propagation_episode_summary": baseline_artifacts["propagation_episode_summary"]
        + strategy_artifacts["propagation_episode_summary"],
        "node_status_timeseries": baseline_artifacts["node_status_timeseries"]
        + strategy_artifacts["node_status_timeseries"],
        "impact_severity_timeseries": baseline_artifacts["impact_severity_timeseries"]
        + strategy_artifacts["impact_severity_timeseries"],
        "strategy_effectiveness_summary": _build_strategy_effectiveness_summary(
            scenario_key,
            strategy_type,
            baseline_artifacts,
            strategy_artifacts,
        ),
    }
