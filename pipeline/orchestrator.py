from __future__ import annotations

try:
    from xd_supply_chain.studies.study_04_response_recovery.analytics.comparison import (
        build_monthly_status_summary,
        count_interrupted_rows,
        forecast_rows,
    )
    from xd_supply_chain.studies.study_04_response_recovery.core.contracts import ScenarioConfig
    from xd_supply_chain.studies.study_04_response_recovery.pipeline.input_pipeline import (
        build_monthly_plan_context,
        build_static_network_context,
        build_study_input_bundle,
    )
    from xd_supply_chain.studies.study_04_response_recovery.monthly_data_builder import (
        build_seed_summary,
    )
    from xd_supply_chain.studies.study_04_response_recovery.engine.propagation import (
        active_supplier_rows,
    )
    from xd_supply_chain.studies.study_04_response_recovery.engine.recognition import (
        run_material_recognition,
        run_supplier_demand_recognition,
    )
    from xd_supply_chain.studies.study_04_response_recovery.engine.recovery import (
        resolve_strategy_type,
    )
except ImportError:
    from analytics.comparison import build_monthly_status_summary, count_interrupted_rows, forecast_rows
    from core.contracts import ScenarioConfig
    from pipeline.input_pipeline import (
        build_monthly_plan_context,
        build_static_network_context,
        build_study_input_bundle,
    )
    from monthly_data_builder import build_seed_summary
    from engine.propagation import active_supplier_rows
    from engine.recognition import run_material_recognition, run_supplier_demand_recognition
    from engine.recovery import resolve_strategy_type


def scenario_key(node_scope: str, supplier_mode: str) -> str:
    return f"{node_scope}_{supplier_mode}"


def build_monthly_dataset_payload(
    source_tables: dict[str, list[dict]],
    allow_recovery_actions: bool = True,
    supplier_mode: str = "supply",
    node_scope: str = "critical",
    recovery_profile_key: str = "post_event_continuous_replenishment",
    critical_supplier_ids: set[str] | None = None,
    critical_material_ids: set[str] | None = None,
    scenario_tuning: dict | None = None,
) -> dict:
    bundle = build_study_input_bundle(
        source_tables=source_tables,
        critical_supplier_ids=critical_supplier_ids,
        critical_material_ids=critical_material_ids,
        scenario_tuning=scenario_tuning,
    )
    static_context = build_static_network_context(bundle)
    plan_context = build_monthly_plan_context(bundle, static_context)
    config = ScenarioConfig(
        scenario_key=scenario_key(node_scope, supplier_mode),
        node_scope=node_scope,
        supplier_mode=supplier_mode,
        allow_recovery_actions=allow_recovery_actions,
        recovery_profile_key=recovery_profile_key,
    )

    material_monthly_rows, recovery_rows, _material_lookup, supplier_supply_rows = run_material_recognition(
        config,
        static_context,
        plan_context,
    )
    if supplier_mode == "demand":
        supplier_supply_rows = []
        demand_edge_rows, supplier_demand_rows, demand_seed_rows = run_supplier_demand_recognition(
            config,
            static_context,
            plan_context,
        )
    else:
        demand_edge_rows = []
        supplier_demand_rows = []
        demand_seed_rows = []
    seed_rows = build_seed_summary(
        plan_context.material_shocks,
        demand_seed_rows,
        plan_context.month_labels,
    )

    return {
        "material_monthly_state": material_monthly_rows,
        "supplier_monthly_supply_state": supplier_supply_rows,
        "supplier_demand_edge_monthly_state": demand_edge_rows,
        "supplier_monthly_demand_state": supplier_demand_rows,
        "recovery_actions": recovery_rows,
        "scenario_seed_summary": seed_rows,
        "metadata": {
            "total_months": 12,
            "history_months": 6,
            "forecast_months": 6,
            "interruption_duration": 3,
            "allow_recovery_actions": allow_recovery_actions,
            "supplier_mode": supplier_mode,
            "node_scope": node_scope,
            "recovery_profile_key": recovery_profile_key,
            "critical_supplier_flag_source": static_context.supplier_critical_flag_source,
            "month_labels": plan_context.month_labels,
            "history_month_labels": plan_context.month_labels[:6],
            "forecast_month_labels": plan_context.month_labels[6:],
        },
    }


def run_study_scenarios(input_data: dict) -> dict:
    bundle = build_study_input_bundle(
        source_tables=input_data["source_tables"],
        critical_supplier_ids=set(input_data.get("critical_supplier_ids", [])),
        critical_material_ids=set(input_data.get("critical_material_ids", [])),
        scenario_tuning=input_data.get("scenario_tuning", {}),
    )
    static_context = build_static_network_context(bundle)
    plan_context = build_monthly_plan_context(bundle, static_context)

    scenario_results: dict[str, dict] = {}
    scenario_matrix_rows: list[dict] = []

    for node_scope in input_data["node_scopes"]:
        for supplier_mode in input_data["supplier_modes"]:
            config = ScenarioConfig(
                scenario_key=scenario_key(node_scope, supplier_mode),
                node_scope=node_scope,
                supplier_mode=supplier_mode,
                allow_recovery_actions=False,
            )
            baseline_payload = build_monthly_dataset_payload(
                source_tables=bundle.source_tables,
                allow_recovery_actions=False,
                supplier_mode=supplier_mode,
                node_scope=node_scope,
                recovery_profile_key="none",
                critical_supplier_ids=bundle.critical_supplier_ids,
                critical_material_ids=bundle.critical_material_ids,
                scenario_tuning=bundle.scenario_tuning,
            )
            strategy_payload = build_monthly_dataset_payload(
                source_tables=bundle.source_tables,
                allow_recovery_actions=True,
                supplier_mode=supplier_mode,
                node_scope=node_scope,
                recovery_profile_key="post_event_continuous_replenishment",
                critical_supplier_ids=bundle.critical_supplier_ids,
                critical_material_ids=bundle.critical_material_ids,
                scenario_tuning=bundle.scenario_tuning,
            )
            baseline_material_forecast = forecast_rows(baseline_payload["material_monthly_state"])
            strategy_material_forecast = forecast_rows(strategy_payload["material_monthly_state"])
            baseline_supplier_forecast = forecast_rows(active_supplier_rows(baseline_payload))
            strategy_supplier_forecast = forecast_rows(active_supplier_rows(strategy_payload))

            forecast_summary = {
                "scenario_key": config.scenario_key,
                "node_scope": node_scope,
                "supplier_mode": supplier_mode,
                "baseline_material_interruption_rows": count_interrupted_rows(
                    baseline_material_forecast
                ),
                "strategy_material_interruption_rows": count_interrupted_rows(
                    strategy_material_forecast
                ),
                "baseline_supplier_interruption_rows": count_interrupted_rows(
                    baseline_supplier_forecast
                ),
                "strategy_supplier_interruption_rows": count_interrupted_rows(
                    strategy_supplier_forecast
                ),
            }
            strategy_supplier_rows = active_supplier_rows(strategy_payload)
            scenario_results[config.scenario_key] = {
                "scenario_key": config.scenario_key,
                "node_scope": node_scope,
                "supplier_mode": supplier_mode,
                "baseline_payload": baseline_payload,
                "strategy_payload": strategy_payload,
                "material_monthly_summary": build_monthly_status_summary(
                    strategy_payload["material_monthly_state"],
                    "Material_ID",
                ),
                "supplier_monthly_summary": build_monthly_status_summary(
                    strategy_supplier_rows,
                    "Supplier_ID",
                ),
                "forecast_interruption_summary": forecast_summary,
            }
            scenario_matrix_rows.append(
                {
                    "Scenario_Key": config.scenario_key,
                    "Node_Scope": node_scope,
                    "Supplier_Mode": supplier_mode,
                    "Recovery_Strategy": resolve_strategy_type(
                        node_scope,
                        "post_event_continuous_replenishment",
                    ),
                    "Baseline_Material_Interrupted_Rows": forecast_summary[
                        "baseline_material_interruption_rows"
                    ],
                    "Strategy_Material_Interrupted_Rows": forecast_summary[
                        "strategy_material_interruption_rows"
                    ],
                    "Baseline_Supplier_Interrupted_Rows": forecast_summary[
                        "baseline_supplier_interruption_rows"
                    ],
                    "Strategy_Supplier_Interrupted_Rows": forecast_summary[
                        "strategy_supplier_interruption_rows"
                    ],
                }
            )

    default_scenario_key = input_data["default_scenario_key"]
    if default_scenario_key not in scenario_results:
        default_scenario_key = sorted(scenario_results)[0]
    default_result = scenario_results[default_scenario_key]

    return {
        "scenario_results": scenario_results,
        "scenario_strategy_matrix": scenario_matrix_rows,
        "default_scenario_key": default_scenario_key,
        "baseline_payload": default_result["baseline_payload"],
        "strategy_payload": default_result["strategy_payload"],
        "material_monthly_summary": default_result["material_monthly_summary"],
        "supplier_supply_monthly_summary": (
            default_result["supplier_monthly_summary"]
            if default_result["supplier_mode"] == "supply"
            else []
        ),
        "supplier_demand_monthly_summary": (
            default_result["supplier_monthly_summary"]
            if default_result["supplier_mode"] == "demand"
            else []
        ),
        "forecast_interruption_summary": default_result["forecast_interruption_summary"],
    }
