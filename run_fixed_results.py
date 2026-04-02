from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import types
from pathlib import Path


def _load_json(path: Path) -> object:
    for encoding in ("utf-8", "utf-8-sig"):
        try:
            return json.loads(path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _install_local_utils_stub() -> None:
    if "xd_supply_chain.core.utils" in sys.modules:
        return

    xd_pkg = types.ModuleType("xd_supply_chain")
    core_pkg = types.ModuleType("xd_supply_chain.core")
    utils_pkg = types.ModuleType("xd_supply_chain.core.utils")

    def load_json(path):
        return _load_json(Path(path))

    def resolve_path(project_root, raw):
        raw_path = Path(raw)
        return raw_path if raw_path.is_absolute() else Path(project_root) / raw_path

    utils_pkg.load_json = load_json
    utils_pkg.resolve_path = resolve_path
    sys.modules["xd_supply_chain"] = xd_pkg
    sys.modules["xd_supply_chain.core"] = core_pkg
    sys.modules["xd_supply_chain.core.utils"] = utils_pkg


def _load_local_io_module(module_dir: Path):
    _install_local_utils_stub()
    io_path = module_dir / "io.py"
    spec = importlib.util.spec_from_file_location("study04_io_local_fixed_runner", io_path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def run_standard_results(module_dir: Path) -> dict:
    sys.path.insert(0, str(module_dir))
    import monthly_data_builder
    import algorithms
    import models
    import simulation
    from core.contracts import FIXED_RESULTS_ROOT

    io_module = _load_local_io_module(module_dir)
    source_tables = {
        path.stem: monthly_data_builder.load_json(path)
        for path in sorted((module_dir / "Input_data").glob("*.json"))
    }
    tuning = monthly_data_builder.load_json(module_dir / "scenario_tuning.json")
    source_tables = io_module._apply_demo_augmentations(source_tables, tuning)

    input_data = {
        "response_target_hours": 12,
        "source_tables": source_tables,
        "node_scopes": tuning.get("node_scopes", ["general", "critical"]),
        "supplier_modes": tuning.get("supplier_modes", ["supply", "demand"]),
        "critical_material_ids": list(tuning.get("critical_material_ids", [])),
        "critical_supplier_ids": list(tuning.get("critical_supplier_ids", [])),
        "default_scenario_key": tuning.get("default_scenario_key", "critical_supply"),
        "scenario_tuning": tuning,
        "study_root": str(FIXED_RESULTS_ROOT),
    }

    intermediate_data = algorithms.ResponseRecoveryAlgorithm().run(input_data, {})
    output_data = models.ResponseRecoveryModel().build(input_data, intermediate_data, {})
    simulation_data = simulation.ResponseRecoverySimulator().simulate(
        input_data,
        intermediate_data,
        output_data,
        {},
    )
    return {
        "results_root": str(FIXED_RESULTS_ROOT),
        "dashboard_html_path": simulation_data["export_manifest"]["dashboard_html_path"],
        "plot_figure_index_path": str(FIXED_RESULTS_ROOT / "plot_figure" / "index.html"),
        "default_scenario_key": output_data["default_scenario_key"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run study_04 and save all outputs into 中断结果数据.",
    )
    parser.add_argument(
        "--with-phase-tests",
        action="store_true",
        help="Also run the three-phase recovery strategy experiments into 中断结果数据/plot_figure/phase_strategy_tests.",
    )
    args = parser.parse_args()

    module_dir = Path(__file__).resolve().parent
    result = {
        "standard_results": run_standard_results(module_dir),
    }
    if args.with_phase_tests:
        import phase_strategy_experiments

        source_tables, scenario_tuning = phase_strategy_experiments.load_local_source_tables(module_dir)
        phase_manifest = phase_strategy_experiments.run_phase_strategy_experiments(
            source_tables=source_tables,
            node_scopes=list(scenario_tuning.get("node_scopes", ["general", "critical"])),
            supplier_modes=list(scenario_tuning.get("supplier_modes", ["supply", "demand"])),
            critical_material_ids=list(scenario_tuning.get("critical_material_ids", [])),
            critical_supplier_ids=list(scenario_tuning.get("critical_supplier_ids", [])),
            scenario_tuning=scenario_tuning,
            output_root=module_dir / "中断结果数据",
        )
        result["phase_strategy_tests"] = phase_manifest

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
