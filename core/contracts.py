from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


PROJECT_DATA_ROOT = Path(__file__).resolve().parent.parent
FIXED_RESULTS_ROOT = PROJECT_DATA_ROOT / "中断结果数据"


@dataclass(frozen=True)
class ScenarioConfig:
    scenario_key: str
    node_scope: str
    supplier_mode: str
    allow_recovery_actions: bool
    recovery_profile_key: str = "post_event_continuous_replenishment"


@dataclass(frozen=True)
class StudyInputBundle:
    source_tables: dict[str, list[dict]]
    critical_supplier_ids: set[str]
    critical_material_ids: set[str]
    scenario_tuning: dict


@dataclass(frozen=True)
class StaticNetworkContext:
    material_ids: list[str]
    materials_by_id: dict[str, dict]
    children_by_material: dict[str, list[str]]
    parents_by_material: dict[str, list[str]]
    supplier_ids: list[str]
    suppliers_by_id: dict[str, dict]
    supplier_materials: dict[str, list[str]]
    outgoing_edges: dict[str, list[str]]
    critical_suppliers: set[str]
    supplier_critical_flag_source: str
    material_suppliers_by_material: dict[str, list[str]]
    edge_material_pairs: dict[tuple[str, str], list[tuple[str, str]]]
    edge_monthly_active_counts: dict[tuple[str, str], dict[int, int]]
    edge_activity_sources: dict[tuple[str, str], str]


@dataclass(frozen=True)
class MonthlyPlanContext:
    month_labels: list[str]
    month_index_by_key: dict[str, int]
    initial_inventory_by_material: dict[str, int]
    monthly_planned_production_by_material: dict[str, dict[int, int]]
    monthly_output_efficiency_by_material: dict[str, dict[int, float]]
    monthly_planned_demand_by_material: dict[str, dict[int, int]]
    material_shocks: list[dict]
    forced_zero_demand_lookup: dict[tuple[str, int], str]


@dataclass(frozen=True)
class ScenarioRuntimeData:
    baseline_payload: dict
    strategy_payload: dict
    material_monthly_summary: list[dict]
    supplier_monthly_summary: list[dict]
    forecast_interruption_summary: dict


@dataclass(frozen=True)
class ScenarioComputation:
    monthly_recovery_comparison: list[dict]
    continuous_interruption_comparison: list[dict]
    recovery_comparison: list[dict]
    scenario_summary: dict
    matrix_row: dict


@dataclass(frozen=True)
class ScenarioExportPayload:
    scenario_key: str
    node_scope: str
    supplier_mode: str
    baseline_payload: dict
    strategy_payload: dict
    monthly_recovery_comparison: list[dict]
    continuous_interruption_comparison: list[dict]
    recovery_comparison: list[dict]
    scenario_summary: dict
    network_visualization_payload: dict
    response_playbooks: list[dict]
    recovery_plans: list[dict]
    interruption_seed_event_log: list[dict]
    propagation_edge_event_log: list[dict]
    node_state_transition_log: list[dict]
    recovery_execution_event_log: list[dict]
    propagation_episode_summary: list[dict]
    node_status_timeseries: list[dict]
    impact_severity_timeseries: list[dict]
    strategy_effectiveness_summary: list[dict]


@dataclass
class StudyResultBundle:
    default_scenario_key: str
    scenario_strategy_matrix: list[dict]
    dashboard_payload: dict
    scenarios: dict[str, ScenarioExportPayload]
    ui_summary: dict
    figures_manifest: dict = field(default_factory=dict)
