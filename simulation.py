from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

try:
    from xd_supply_chain.studies.study_04_response_recovery.analytics.comparison import (
        build_scenario_simulation_artifacts,
    )
    from xd_supply_chain.studies.study_04_response_recovery.core.contracts import (
        FIXED_RESULTS_ROOT,
        ScenarioExportPayload,
    )
    from xd_supply_chain.studies.study_04_response_recovery.storage.result_store import (
        build_result_bundle,
        export_results,
    )
    from xd_supply_chain.studies.study_04_response_recovery.visualization import (
        build_dashboard_visualization_payload,
        build_network_visualization_payload,
    )
except ImportError:
    from analytics.comparison import build_scenario_simulation_artifacts
    from core.contracts import FIXED_RESULTS_ROOT, ScenarioExportPayload
    from storage.result_store import build_result_bundle, export_results
    from visualization import build_dashboard_visualization_payload, build_network_visualization_payload


def _dump_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _dump_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _active_supplier_rows(payload: dict) -> list[dict]:
    if payload["metadata"]["supplier_mode"] == "supply":
        return payload["supplier_monthly_supply_state"]
    return payload["supplier_monthly_demand_state"]


def _monthly_interrupted_counts(rows: list[dict], key_field: str) -> dict[int, int]:
    counts: dict[int, set[str]] = {}
    for row in rows:
        if row["Final_Status"] != "interrupted":
            continue
        counts.setdefault(row["Month_Index"], set()).add(row[key_field])
    return {month_index: len(node_ids) for month_index, node_ids in counts.items()}


def _monthly_metric_sum(rows: list[dict], metric_field: str) -> dict[int, float]:
    totals: dict[int, float] = {}
    for row in rows:
        month_index = row["Month_Index"]
        totals[month_index] = totals.get(month_index, 0.0) + float(row.get(metric_field, 0) or 0)
    return totals


def _monthly_scope_counts(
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


def _continuous_interruption_stats(
    rows: list[dict],
    key_field: str,
    label_field: str,
    node_type: str,
) -> dict[str, dict]:
    forecast_rows = sorted(
        (row for row in rows if row["Month_Index"] > 6),
        key=lambda row: (row[key_field], row["Month_Index"]),
    )
    current_runs: dict[str, int] = defaultdict(int)
    max_runs: dict[str, int] = defaultdict(int)
    interrupted_months: dict[str, int] = defaultdict(int)
    labels: dict[str, str] = {}

    for row in forecast_rows:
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


def _build_continuous_comparison_rows(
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
        _continuous_interruption_stats(
            baseline_material_rows,
            "Material_ID",
            "Material_Name",
            "material",
        )
    )
    baseline_stats.update(
        _continuous_interruption_stats(
            baseline_supplier_rows,
            "Supplier_ID",
            "Supplier_Name",
            "supplier",
        )
    )
    strategy_stats = {}
    strategy_stats.update(
        _continuous_interruption_stats(
            strategy_material_rows,
            "Material_ID",
            "Material_Name",
            "material",
        )
    )
    strategy_stats.update(
        _continuous_interruption_stats(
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


class ResponseRecoverySimulator:
    def simulate(
        self,
        input_data: dict,
        intermediate_data: dict,
        output_data: dict,
        dependency_payloads: dict[str, dict],
    ) -> dict:
        response_target_hours = input_data["response_target_hours"]
        study_root = Path(input_data["study_root"])
        default_scenario_key = intermediate_data["default_scenario_key"]
        scenario_summaries: dict[str, dict] = {}
        scenario_monthly_comparison_rows: dict[str, list[dict]] = {}
        scenario_continuous_rows: dict[str, list[dict]] = {}
        scenario_recovery_rows: dict[str, list[dict]] = {}
        scenario_research_tables: dict[str, dict[str, list[dict]]] = {}
        matrix_rows: list[dict] = []
        scenario_export_payloads: dict[str, ScenarioExportPayload] = {}
        strategy_matrix_lookup = {
            row["Scenario_Key"]: row for row in intermediate_data["scenario_strategy_matrix"]
        }
        scenario_models = output_data.get("scenario_models", {})

        for scenario_key, scenario_result in intermediate_data["scenario_results"].items():
            comparison_artifacts = build_scenario_simulation_artifacts(
                scenario_key=scenario_key,
                scenario_result=scenario_result,
                strategy_matrix_row=strategy_matrix_lookup[scenario_key],
                response_target_hours=response_target_hours,
                source_tables=input_data["source_tables"],
            )
            visualization_payload = build_network_visualization_payload(
                source_tables=input_data["source_tables"],
                baseline_payload=scenario_result["baseline_payload"],
                strategy_payload=scenario_result["strategy_payload"],
                monthly_recovery_comparison=comparison_artifacts["monthly_recovery_comparison"],
            )
            scenario_model = scenario_models.get(scenario_key, {})
            scenario_export_payloads[scenario_key] = ScenarioExportPayload(
                scenario_key=scenario_key,
                node_scope=scenario_result["node_scope"],
                supplier_mode=scenario_result["supplier_mode"],
                baseline_payload=scenario_result["baseline_payload"],
                strategy_payload=scenario_result["strategy_payload"],
                monthly_recovery_comparison=comparison_artifacts["monthly_recovery_comparison"],
                continuous_interruption_comparison=comparison_artifacts[
                    "continuous_interruption_comparison"
                ],
                recovery_comparison=comparison_artifacts["recovery_comparison"],
                scenario_summary=comparison_artifacts["scenario_summary"],
                network_visualization_payload=visualization_payload,
                response_playbooks=scenario_model.get("response_playbooks", []),
                recovery_plans=scenario_model.get("recovery_plans", []),
                interruption_seed_event_log=comparison_artifacts["interruption_seed_event_log"],
                propagation_edge_event_log=comparison_artifacts["propagation_edge_event_log"],
                node_state_transition_log=comparison_artifacts["node_state_transition_log"],
                recovery_execution_event_log=comparison_artifacts["recovery_execution_event_log"],
                propagation_episode_summary=comparison_artifacts["propagation_episode_summary"],
                node_status_timeseries=comparison_artifacts["node_status_timeseries"],
                impact_severity_timeseries=comparison_artifacts["impact_severity_timeseries"],
                strategy_effectiveness_summary=comparison_artifacts[
                    "strategy_effectiveness_summary"
                ],
            )
            scenario_summaries[scenario_key] = comparison_artifacts["scenario_summary"]
            scenario_monthly_comparison_rows[scenario_key] = comparison_artifacts[
                "monthly_recovery_comparison"
            ]
            scenario_continuous_rows[scenario_key] = comparison_artifacts[
                "continuous_interruption_comparison"
            ]
            scenario_recovery_rows[scenario_key] = comparison_artifacts["recovery_comparison"]
            scenario_research_tables[scenario_key] = {
                "interruption_seed_event_log": comparison_artifacts["interruption_seed_event_log"],
                "propagation_edge_event_log": comparison_artifacts["propagation_edge_event_log"],
                "node_state_transition_log": comparison_artifacts["node_state_transition_log"],
                "recovery_execution_event_log": comparison_artifacts["recovery_execution_event_log"],
                "propagation_episode_summary": comparison_artifacts[
                    "propagation_episode_summary"
                ],
                "node_status_timeseries": comparison_artifacts["node_status_timeseries"],
                "impact_severity_timeseries": comparison_artifacts["impact_severity_timeseries"],
                "strategy_effectiveness_summary": comparison_artifacts[
                    "strategy_effectiveness_summary"
                ],
            }
            matrix_rows.append(comparison_artifacts["matrix_row"])

        dashboard_payload = build_dashboard_visualization_payload(
            scenario_summaries=scenario_summaries,
            scenario_monthly_comparison_rows=scenario_monthly_comparison_rows,
            scenario_continuous_rows=scenario_continuous_rows,
            scenario_strategy_matrix=matrix_rows,
            scenario_research_tables=scenario_research_tables,
            default_scenario_key=default_scenario_key,
        )
        result_bundle = build_result_bundle(
            default_scenario_key=default_scenario_key,
            scenario_strategy_matrix=matrix_rows,
            dashboard_payload=dashboard_payload,
            scenarios=scenario_export_payloads,
        )
        workspace_manifest = export_results(result_bundle, study_root)
        fixed_manifest = export_results(result_bundle, FIXED_RESULTS_ROOT)
        export_manifest = {
            "study_root": str(study_root),
            "fixed_results_root": str(FIXED_RESULTS_ROOT),
            "scenario_manifests": workspace_manifest["web"]["scenario_manifests"],
            "dashboard_json_path": workspace_manifest["web"]["dashboard_json_path"],
            "dashboard_html_path": workspace_manifest["web"]["dashboard_html_path"],
            "matrix_json_path": workspace_manifest["tables"]["scenario_strategy_matrix"]["json_path"],
            "matrix_csv_path": workspace_manifest["tables"]["scenario_strategy_matrix"]["csv_path"],
            "tables_manifest_path": workspace_manifest["tables_manifest_path"],
            "web_manifest_path": workspace_manifest["web_manifest_path"],
            "figures_manifest_path": workspace_manifest["figures_manifest_path"],
            "fixed_results_manifest_path": str(FIXED_RESULTS_ROOT / "manifest.json"),
        }

        return {
            "scenario_recovery_comparison": scenario_recovery_rows,
            "recovery_comparison": scenario_recovery_rows[default_scenario_key],
            "recovery_comparison_summary": scenario_summaries[default_scenario_key],
            "scenario_recovery_summaries": scenario_summaries,
            "strategy_effectiveness_summary": scenario_research_tables[default_scenario_key][
                "strategy_effectiveness_summary"
            ],
            "scenario_strategy_effectiveness": {
                scenario_key: tables["strategy_effectiveness_summary"]
                for scenario_key, tables in scenario_research_tables.items()
            },
            "fixed_results_manifest": fixed_manifest,
            "export_manifest": export_manifest,
        }
