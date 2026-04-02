from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

try:
    from xd_supply_chain.studies.study_04_response_recovery.core.contracts import (
        FIXED_RESULTS_ROOT,
        ScenarioExportPayload,
        StudyResultBundle,
    )
    from xd_supply_chain.studies.study_04_response_recovery.plot_figure import (
        export_plot_report,
    )
    from xd_supply_chain.studies.study_04_response_recovery.visualization import (
        build_dashboard_visualization_html,
        build_network_visualization_html,
    )
except ImportError:
    from core.contracts import FIXED_RESULTS_ROOT, ScenarioExportPayload, StudyResultBundle
    from plot_figure import export_plot_report
    from visualization import build_dashboard_visualization_html, build_network_visualization_html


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


def _write_table_pair(base_path: Path, name: str, rows: list[dict]) -> dict[str, str]:
    json_path = base_path / f"{name}.json"
    csv_path = base_path / f"{name}.csv"
    _dump_json(json_path, rows)
    _dump_csv(csv_path, rows)
    return {"json_path": str(json_path), "csv_path": str(csv_path)}


def _scenario_table_exports(
    root: Path,
    scenario: ScenarioExportPayload,
) -> dict[str, dict[str, str]]:
    exports: dict[str, dict[str, str]] = {}
    scenario_root = root / "scenarios" / scenario.scenario_key
    baseline_root = scenario_root / "baseline"
    strategy_root = scenario_root / "strategy"

    baseline_tables = {
        "material_monthly_state": scenario.baseline_payload["material_monthly_state"],
        "supplier_monthly_supply_state": scenario.baseline_payload["supplier_monthly_supply_state"],
        "supplier_demand_edge_monthly_state": scenario.baseline_payload[
            "supplier_demand_edge_monthly_state"
        ],
        "supplier_monthly_demand_state": scenario.baseline_payload["supplier_monthly_demand_state"],
        "scenario_seed_summary": scenario.baseline_payload["scenario_seed_summary"],
    }
    strategy_tables = {
        "material_monthly_state": scenario.strategy_payload["material_monthly_state"],
        "supplier_monthly_supply_state": scenario.strategy_payload["supplier_monthly_supply_state"],
        "supplier_demand_edge_monthly_state": scenario.strategy_payload[
            "supplier_demand_edge_monthly_state"
        ],
        "supplier_monthly_demand_state": scenario.strategy_payload["supplier_monthly_demand_state"],
        "recovery_actions": scenario.strategy_payload["recovery_actions"],
        "scenario_seed_summary": scenario.strategy_payload["scenario_seed_summary"],
    }
    for table_name, rows in baseline_tables.items():
        exports[f"baseline.{table_name}"] = _write_table_pair(baseline_root, table_name, rows)
    for table_name, rows in strategy_tables.items():
        exports[f"strategy.{table_name}"] = _write_table_pair(strategy_root, table_name, rows)

    extra_tables = {
        "monthly_recovery_comparison": scenario.monthly_recovery_comparison,
        "continuous_interruption_comparison": scenario.continuous_interruption_comparison,
        "scenario_recovery_summary": [scenario.scenario_summary],
        "response_playbooks": scenario.response_playbooks,
        "recovery_plans": scenario.recovery_plans,
        "recovery_comparison": scenario.recovery_comparison,
        "interruption_seed_event_log": scenario.interruption_seed_event_log,
        "propagation_edge_event_log": scenario.propagation_edge_event_log,
        "node_state_transition_log": scenario.node_state_transition_log,
        "recovery_execution_event_log": scenario.recovery_execution_event_log,
        "propagation_episode_summary": scenario.propagation_episode_summary,
        "node_status_timeseries": scenario.node_status_timeseries,
        "impact_severity_timeseries": scenario.impact_severity_timeseries,
        "strategy_effectiveness_summary": scenario.strategy_effectiveness_summary,
    }
    for table_name, rows in extra_tables.items():
        exports[table_name] = _write_table_pair(scenario_root, table_name, rows)
    return exports


def _export_default_tables(root: Path, scenario: ScenarioExportPayload) -> dict[str, dict[str, str]]:
    default_root = root / "default"
    exports: dict[str, dict[str, str]] = {}
    strategy_tables = {
        "material_monthly_state": scenario.strategy_payload["material_monthly_state"],
        "supplier_monthly_supply_state": scenario.strategy_payload["supplier_monthly_supply_state"],
        "supplier_demand_edge_monthly_state": scenario.strategy_payload[
            "supplier_demand_edge_monthly_state"
        ],
        "supplier_monthly_demand_state": scenario.strategy_payload["supplier_monthly_demand_state"],
        "recovery_actions": scenario.strategy_payload["recovery_actions"],
        "scenario_seed_summary": scenario.strategy_payload["scenario_seed_summary"],
    }
    extra_tables = {
        "scenario_recovery_summary": [scenario.scenario_summary],
        "response_playbooks": scenario.response_playbooks,
        "recovery_plans": scenario.recovery_plans,
        "recovery_comparison": scenario.recovery_comparison,
        "monthly_recovery_comparison": scenario.monthly_recovery_comparison,
        "continuous_interruption_comparison": scenario.continuous_interruption_comparison,
        "interruption_seed_event_log": scenario.interruption_seed_event_log,
        "propagation_edge_event_log": scenario.propagation_edge_event_log,
        "node_state_transition_log": scenario.node_state_transition_log,
        "recovery_execution_event_log": scenario.recovery_execution_event_log,
        "propagation_episode_summary": scenario.propagation_episode_summary,
        "node_status_timeseries": scenario.node_status_timeseries,
        "impact_severity_timeseries": scenario.impact_severity_timeseries,
        "strategy_effectiveness_summary": scenario.strategy_effectiveness_summary,
    }
    for table_name, rows in strategy_tables.items():
        exports[table_name] = _write_table_pair(default_root, table_name, rows)
    for table_name, rows in extra_tables.items():
        exports[table_name] = _write_table_pair(default_root, table_name, rows)
    return exports


def _export_web(
    root: Path,
    bundle: StudyResultBundle,
) -> dict:
    dashboard_root = root / "dashboard"
    scenario_root = root / "scenarios"
    dashboard_json_path = dashboard_root / "scenario_dashboard.json"
    dashboard_html_path = dashboard_root / "scenario_dashboard.html"
    ui_summary_path = dashboard_root / "ui_summary.json"

    _dump_json(dashboard_json_path, bundle.dashboard_payload)
    dashboard_html_path.write_text(
        build_dashboard_visualization_html(bundle.dashboard_payload),
        encoding="utf-8",
    )
    _dump_json(ui_summary_path, bundle.ui_summary)

    scenario_manifest: dict[str, dict] = {}
    for scenario_key, scenario in bundle.scenarios.items():
        scenario_dir = scenario_root / scenario_key
        network_json_path = scenario_dir / "network_visualization.json"
        network_html_path = scenario_dir / "network_visualization.html"
        _dump_json(network_json_path, scenario.network_visualization_payload)
        network_html_path.write_text(
            build_network_visualization_html(scenario.network_visualization_payload),
            encoding="utf-8",
        )
        scenario_manifest[scenario_key] = {
            "network_visualization_json_path": str(network_json_path),
            "network_visualization_html_path": str(network_html_path),
        }

    manifest = {
        "default_scenario_key": bundle.default_scenario_key,
        "dashboard_json_path": str(dashboard_json_path),
        "dashboard_html_path": str(dashboard_html_path),
        "ui_summary_path": str(ui_summary_path),
        "scenario_manifests": scenario_manifest,
    }
    _dump_json(root / "manifest.json", manifest)
    return manifest


def _export_figures(root: Path, bundle: StudyResultBundle) -> dict:
    return export_plot_report(root, bundle)


def build_result_bundle(
    default_scenario_key: str,
    scenario_strategy_matrix: list[dict],
    dashboard_payload: dict,
    scenarios: dict[str, ScenarioExportPayload],
) -> StudyResultBundle:
    scenario_cards = [
        {
            "scenario_key": scenario.scenario_key,
            "node_scope": scenario.node_scope,
            "supplier_mode": scenario.supplier_mode,
            "summary": scenario.scenario_summary,
        }
        for scenario in scenarios.values()
    ]
    ui_summary = {
        "default_scenario_key": default_scenario_key,
        "scenario_count": len(scenarios),
        "scenario_cards": sorted(scenario_cards, key=lambda row: row["scenario_key"]),
        "scenario_strategy_matrix": scenario_strategy_matrix,
    }
    return StudyResultBundle(
        default_scenario_key=default_scenario_key,
        scenario_strategy_matrix=scenario_strategy_matrix,
        dashboard_payload=dashboard_payload,
        scenarios=scenarios,
        ui_summary=ui_summary,
    )


def export_results(
    bundle: StudyResultBundle,
    output_root: Path | None = None,
) -> dict:
    results_root = output_root or FIXED_RESULTS_ROOT
    tables_root = results_root / "中断tables"
    web_root = results_root / "中断web"
    figures_root = results_root / "plot_figure"

    tables_manifest = {
        "default_scenario_key": bundle.default_scenario_key,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scenario_strategy_matrix": _write_table_pair(
            tables_root,
            "scenario_strategy_matrix",
            bundle.scenario_strategy_matrix,
        ),
        "scenarios": {},
    }
    for scenario_key, scenario in bundle.scenarios.items():
        tables_manifest["scenarios"][scenario_key] = _scenario_table_exports(
            tables_root,
            scenario,
        )
    default_scenario = bundle.scenarios[bundle.default_scenario_key]
    tables_manifest["default"] = _export_default_tables(tables_root, default_scenario)
    _dump_json(tables_root / "manifest.json", tables_manifest)

    web_manifest = _export_web(web_root, bundle)
    figures_manifest = _export_figures(figures_root, bundle)

    manifest = {
        "results_root": str(results_root),
        "tables_manifest_path": str(tables_root / "manifest.json"),
        "web_manifest_path": str(web_root / "manifest.json"),
        "figures_manifest_path": str(figures_root / "manifest.json"),
        "default_scenario_key": bundle.default_scenario_key,
        "tables": tables_manifest,
        "web": web_manifest,
        "figures": figures_manifest,
    }
    _dump_json(results_root / "manifest.json", manifest)
    return manifest
