from __future__ import annotations

import csv
import html
import importlib.util
import json
import sys
import types
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter
import numpy as np


def _load_json(path: Path) -> object:
    for encoding in ("utf-8", "utf-8-sig"):
        try:
            return json.loads(path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _configure_matplotlib() -> None:
    font_candidates = [
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
    ]
    for font_path in font_candidates:
        if font_path.exists():
            font_manager.fontManager.addfont(str(font_path))
            font_name = font_manager.FontProperties(fname=str(font_path)).get_name()
            plt.rcParams["font.family"] = font_name
            plt.rcParams["font.sans-serif"] = [font_name]
            break
    plt.rcParams["axes.unicode_minus"] = False


_configure_matplotlib()

try:
    from xd_supply_chain.studies.study_04_response_recovery.analytics.comparison import (
        build_scenario_simulation_artifacts,
        count_interrupted_rows,
        forecast_rows,
    )
    from xd_supply_chain.studies.study_04_response_recovery.engine.propagation import (
        active_supplier_rows,
    )
    from xd_supply_chain.studies.study_04_response_recovery.engine.recovery import (
        DEFAULT_PHASE_STRATEGY_PROFILE_KEYS,
        get_phase_strategy_profile,
        resolve_strategy_type,
    )
    from xd_supply_chain.studies.study_04_response_recovery.pipeline.orchestrator import (
        build_monthly_dataset_payload,
        scenario_key,
    )
except ImportError:
    from analytics.comparison import build_scenario_simulation_artifacts, count_interrupted_rows, forecast_rows
    from engine.propagation import active_supplier_rows
    from engine.recovery import (
        DEFAULT_PHASE_STRATEGY_PROFILE_KEYS,
        get_phase_strategy_profile,
        resolve_strategy_type,
    )
    from pipeline.orchestrator import build_monthly_dataset_payload, scenario_key


def _load_local_io_module(module_dir: Path):
    try:
        from xd_supply_chain.studies.study_04_response_recovery.io import _apply_demo_augmentations

        return _apply_demo_augmentations
    except Exception:
        if "xd_supply_chain.core.utils" not in sys.modules:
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

        io_path = module_dir / "io.py"
        spec = importlib.util.spec_from_file_location("study04_io_local_for_phase_tests", io_path)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        return module._apply_demo_augmentations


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


def _format_metric(value: object) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(number - round(number)) < 1e-9:
        return f"{int(round(number)):,}"
    return f"{number:,.2f}"


def _scenario_label(scenario_key_value: str) -> str:
    node_scope, supplier_mode = (scenario_key_value.split("_", maxsplit=1) + [""])[:2]
    node_scope_label = {"general": "一般节点", "critical": "关键节点"}.get(node_scope, node_scope)
    supplier_mode_label = {"supply": "供应传播", "demand": "需求传播"}.get(
        supplier_mode,
        supplier_mode,
    )
    return f"{node_scope_label} / {supplier_mode_label}"


def _plot_grouped_bar_chart(
    path: Path,
    title: str,
    subtitle: str,
    categories: list[str],
    series: list[dict],
    ylabel: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11.5, 5.6), dpi=180)
    x = np.arange(len(categories))
    width = 0.8 / max(len(series), 1)
    for index, item in enumerate(series):
        offset = (index - (len(series) - 1) / 2) * width
        bars = ax.bar(
            x + offset,
            item["values"],
            width=width * 0.88,
            label=item["label"],
            color=item["color"],
        )
        for bar in bars:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                _format_metric(bar.get_height()),
                ha="center",
                va="bottom",
                fontsize=9,
                color="#334155",
            )
    ax.set_title(f"{title}\n{subtitle}", loc="left", fontsize=16, pad=14)
    ax.set_xticks(x)
    ax.set_xticklabels(categories)
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", color="#e2e8f0", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", frameon=False)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _format_metric(value)))
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def _plot_line_chart(
    path: Path,
    title: str,
    subtitle: str,
    months: list[str],
    series: list[dict],
    ylabel: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11.8, 5.6), dpi=180)
    x = np.arange(len(months))
    for item in series:
        ax.plot(
            x,
            item["values"],
            marker="o",
            linewidth=2.4,
            markersize=5,
            label=item["label"],
            color=item["color"],
        )
    ax.set_title(f"{title}\n{subtitle}", loc="left", fontsize=16, pad=14)
    ax.set_xticks(x)
    ax.set_xticklabels(months)
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", color="#e2e8f0", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", frameon=False)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _format_metric(value)))
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def _html_table(rows: list[dict], columns: list[tuple[str, str]]) -> str:
    headers = "".join(f"<th>{html.escape(label)}</th>" for label, _ in columns)
    body = []
    for row in rows:
        cells = "".join(
            f"<td>{html.escape(_format_metric(row.get(field_name, '')))}</td>"
            for _, field_name in columns
        )
        body.append(f"<tr>{cells}</tr>")
    if not body:
        body.append(f"<tr><td colspan=\"{len(columns)}\">暂无数据。</td></tr>")
    return f"<table><thead><tr>{headers}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _write_report(path: Path, title: str, intro: str, sections: list[dict]) -> None:
    section_html = []
    for section in sections:
        media_html = ""
        if section.get("image"):
            media_html = f"<div class=\"figure\"><img src=\"{html.escape(section['image'])}\" alt=\"\" /></div>"
        if section.get("table_html"):
            media_html = f"<div class=\"table-wrap\">{section['table_html']}</div>"
        section_html.append(
            f"""
            <section class="panel">
              <div class="step">步骤 {html.escape(str(section['index']))}</div>
              <h2>{html.escape(section['title'])}</h2>
              <p class="desc">{html.escape(section['description'])}</p>
              {media_html}
            </section>
            """
        )
    html_text = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)}</title>
  <style>
    body{{margin:0;background:#f3f6f9;color:#1f2937;font-family:"Noto Sans CJK SC","Microsoft YaHei",sans-serif;line-height:1.7}}
    .page{{max-width:1240px;margin:0 auto;padding:28px 22px 56px}}
    .hero{{background:linear-gradient(135deg,#0f3d63 0%,#1f6aa5 100%);color:#fff;border-radius:22px;padding:28px 30px}}
    .hero h1{{margin:0 0 8px;font-size:30px}}
    .hero p{{margin:0;color:rgba(255,255,255,.9)}}
    .panel{{margin-top:18px;background:#fff;border:1px solid #dbe4ee;border-radius:18px;padding:20px 22px;box-shadow:0 10px 28px rgba(15,23,42,.06)}}
    .step{{display:inline-block;padding:4px 10px;border-radius:999px;background:#e7f0ff;color:#1d4ed8;font-size:12px;font-weight:700}}
    h2{{margin:10px 0 8px;font-size:22px}}
    .desc{{margin:0 0 16px;color:#475569}}
    .figure{{background:#f8fafc;border:1px solid #e2e8f0;border-radius:16px;padding:14px}}
    img{{display:block;width:100%;height:auto;border-radius:10px}}
    .table-wrap{{overflow:auto;border:1px solid #e2e8f0;border-radius:16px}}
    table{{width:100%;border-collapse:collapse;font-size:14px}}
    th,td{{border-bottom:1px solid #e5edf4;padding:10px 12px;text-align:left;white-space:nowrap}}
    th{{background:#f8fafc}}
    a{{color:#1d4ed8;text-decoration:none}}
    .link-list{{display:grid;gap:8px}}
  </style>
</head>
<body>
  <div class="page">
    <section class="hero">
      <h1>{html.escape(title)}</h1>
      <p>{html.escape(intro)}</p>
    </section>
    {''.join(section_html)}
  </div>
</body>
</html>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html_text, encoding="utf-8")


def _forecast_summary(baseline_payload: dict, strategy_payload: dict, node_scope: str, supplier_mode: str) -> dict:
    baseline_material_forecast = forecast_rows(baseline_payload["material_monthly_state"])
    strategy_material_forecast = forecast_rows(strategy_payload["material_monthly_state"])
    baseline_supplier_forecast = forecast_rows(active_supplier_rows(baseline_payload))
    strategy_supplier_forecast = forecast_rows(active_supplier_rows(strategy_payload))
    return {
        "node_scope": node_scope,
        "supplier_mode": supplier_mode,
        "baseline_material_interruption_rows": count_interrupted_rows(baseline_material_forecast),
        "strategy_material_interruption_rows": count_interrupted_rows(strategy_material_forecast),
        "baseline_supplier_interruption_rows": count_interrupted_rows(baseline_supplier_forecast),
        "strategy_supplier_interruption_rows": count_interrupted_rows(strategy_supplier_forecast),
    }


def _scenario_experiment_rows(scenario_key_value: str, profile_results: dict[str, dict]) -> list[dict]:
    rows = []
    for profile_key in DEFAULT_PHASE_STRATEGY_PROFILE_KEYS:
        result = profile_results[profile_key]
        profile = result["profile"]
        effectiveness = result["comparison_artifacts"]["strategy_effectiveness_summary"][0]
        summary = result["comparison_artifacts"]["scenario_summary"]
        rows.append(
            {
                "场景": _scenario_label(scenario_key_value),
                "阶段": profile["stage_label"],
                "策略": profile["action_label"],
                "传播历时（月）": effectiveness["Strategy_Propagation_Duration_Months"],
                "传播历时改善（月）": effectiveness["Propagation_Duration_Months_Reduction"],
                "稳定化时长（月）": effectiveness["Strategy_Time_To_Stabilization_Months"],
                "稳定化改善（月）": effectiveness["Time_To_Stabilization_Months_Reduction"],
                "恢复波及节点数": summary["forecast_recovered_scope_node_count"],
                "恢复未满足需求量": summary["forecast_recovered_unmet_demand_qty"],
                "恢复期末库存": summary["forecast_recovered_end_inventory_qty"],
                "策略物料中断行数": summary["forecast_material_interruption_rows_strategy"],
                "策略供应商中断行数": summary["forecast_supplier_interruption_rows_strategy"],
            }
        )
    return rows


def _export_scenario_report(
    root: Path,
    scenario_key_value: str,
    profile_results: dict[str, dict],
) -> dict:
    scenario_root = root / scenario_key_value
    scenario_root.mkdir(parents=True, exist_ok=True)
    summary_rows = _scenario_experiment_rows(scenario_key_value, profile_results)
    summary_csv_path = scenario_root / "01_三阶段策略效果汇总.csv"
    _dump_csv(summary_csv_path, summary_rows)

    profile_labels = [row["策略"] for row in summary_rows]
    effectiveness_chart_path = scenario_root / "02_传播与稳定化改善.png"
    _plot_grouped_bar_chart(
        effectiveness_chart_path,
        "三阶段策略的传播控制效果",
        "先比较传播历时和稳定化时长的缩短程度，判断哪一个阶段对级联传播压制更明显。",
        profile_labels,
        [
            {
                "label": "传播历时改善（月）",
                "values": [float(row["传播历时改善（月）"]) for row in summary_rows],
                "color": "#1d4ed8",
            },
            {
                "label": "稳定化改善（月）",
                "values": [float(row["稳定化改善（月）"]) for row in summary_rows],
                "color": "#0f766e",
            },
            {
                "label": "恢复波及节点数",
                "values": [float(row["恢复波及节点数"]) for row in summary_rows],
                "color": "#7c3aed",
            },
        ],
        "改善量",
    )

    business_chart_path = scenario_root / "03_业务恢复改善.png"
    _plot_grouped_bar_chart(
        business_chart_path,
        "三阶段策略的业务恢复效果",
        "再比较未满足需求减少量和期末库存改善量，判断哪一个阶段更能修复业务结果。",
        profile_labels,
        [
            {
                "label": "恢复未满足需求量",
                "values": [float(row["恢复未满足需求量"]) for row in summary_rows],
                "color": "#dc2626",
            },
            {
                "label": "恢复期末库存",
                "values": [float(row["恢复期末库存"]) for row in summary_rows],
                "color": "#16a34a",
            },
        ],
        "数量",
    )

    first_profile = profile_results[DEFAULT_PHASE_STRATEGY_PROFILE_KEYS[0]]
    months = [row["Month_Label"] for row in first_profile["comparison_artifacts"]["monthly_recovery_comparison"]]

    unmet_demand_chart_path = scenario_root / "04_月度未满足需求恢复.png"
    _plot_line_chart(
        unmet_demand_chart_path,
        "月度未满足需求恢复曲线",
        "继续逐月查看三种策略分别在什么月份释放恢复效果。",
        months,
        [
            {
                "label": profile_results[profile_key]["profile"]["action_label"],
                "values": [
                    float(row["Recovered_Unmet_Demand_Qty"])
                    for row in profile_results[profile_key]["comparison_artifacts"]["monthly_recovery_comparison"]
                ],
                "color": color,
            }
            for profile_key, color in [
                ("pre_event_safety_stock", "#b45309"),
                ("in_event_emergency_transfer", "#1d4ed8"),
                ("post_event_continuous_replenishment", "#15803d"),
            ]
        ],
        "恢复未满足需求量",
    )

    scope_chart_path = scenario_root / "05_月度波及节点恢复.png"
    _plot_line_chart(
        scope_chart_path,
        "月度波及节点恢复曲线",
        "最后看各策略对波及范围的逐月压缩效果，帮助判断恢复动作是快见效还是慢见效。",
        months,
        [
            {
                "label": profile_results[profile_key]["profile"]["action_label"],
                "values": [
                    float(row["Recovered_Scope_Node_Count"])
                    for row in profile_results[profile_key]["comparison_artifacts"]["monthly_recovery_comparison"]
                ],
                "color": color,
            }
            for profile_key, color in [
                ("pre_event_safety_stock", "#b45309"),
                ("in_event_emergency_transfer", "#1d4ed8"),
                ("post_event_continuous_replenishment", "#15803d"),
            ]
        ],
        "恢复波及节点数",
    )

    report_path = scenario_root / "阶段策略测试报告.html"
    _write_report(
        report_path,
        f"{_scenario_label(scenario_key_value)} 场景三阶段策略测试报告",
        "本次从事前、事中、事后三个阶段各选一个最容易解释和最容易仿真的策略，分别单独测试恢复效果，避免把不同阶段动作混在一起看不清贡献。",
        [
            {
                "index": 1,
                "title": "三阶段策略汇总表",
                "description": "先看三种策略在同一场景下的关键指标对比，快速判断哪一种策略更值得深入展开。",
                "table_html": _html_table(
                    summary_rows,
                    [
                        ("阶段", "阶段"),
                        ("策略", "策略"),
                        ("传播历时（月）", "传播历时（月）"),
                        ("传播历时改善（月）", "传播历时改善（月）"),
                        ("稳定化时长（月）", "稳定化时长（月）"),
                        ("稳定化改善（月）", "稳定化改善（月）"),
                        ("恢复波及节点数", "恢复波及节点数"),
                        ("恢复未满足需求量", "恢复未满足需求量"),
                        ("恢复期末库存", "恢复期末库存"),
                    ],
                ),
            },
            {
                "index": 2,
                "title": "传播与稳定化改善",
                "description": "先看传播过程层面的改善量，回答哪一种策略更能压住传播。",
                "image": effectiveness_chart_path.name,
            },
            {
                "index": 3,
                "title": "业务恢复改善",
                "description": "再看未满足需求和库存改善，回答哪一种策略更能修复业务结果。",
                "image": business_chart_path.name,
            },
            {
                "index": 4,
                "title": "月度未满足需求恢复",
                "description": "逐月观察三种策略什么时候开始见效，避免只看累计值。",
                "image": unmet_demand_chart_path.name,
            },
            {
                "index": 5,
                "title": "月度波及节点恢复",
                "description": "最后回到传播范围，观察策略到底是在前期压住传播，还是在后期慢慢收敛。",
                "image": scope_chart_path.name,
            },
        ],
    )

    return {
        "report_html_path": str(report_path),
        "summary_csv_path": str(summary_csv_path),
        "charts": {
            "effectiveness_path": str(effectiveness_chart_path),
            "business_path": str(business_chart_path),
            "unmet_demand_path": str(unmet_demand_chart_path),
            "scope_path": str(scope_chart_path),
        },
    }


def run_phase_strategy_experiments(
    source_tables: dict[str, list[dict]],
    node_scopes: list[str],
    supplier_modes: list[str],
    critical_material_ids: list[str],
    critical_supplier_ids: list[str],
    scenario_tuning: dict,
    output_root: Path,
) -> dict:
    experiment_root = output_root / "plot_figure" / "phase_strategy_tests"
    experiment_root.mkdir(parents=True, exist_ok=True)

    all_rows: list[dict] = []
    scenario_manifests: dict[str, dict] = {}

    for node_scope in node_scopes:
        for supplier_mode in supplier_modes:
            current_scenario_key = scenario_key(node_scope, supplier_mode)
            baseline_payload = build_monthly_dataset_payload(
                source_tables=source_tables,
                allow_recovery_actions=False,
                supplier_mode=supplier_mode,
                node_scope=node_scope,
                recovery_profile_key="none",
                critical_supplier_ids=set(critical_supplier_ids),
                critical_material_ids=set(critical_material_ids),
                scenario_tuning=scenario_tuning,
            )
            profile_results: dict[str, dict] = {}
            for profile_key in DEFAULT_PHASE_STRATEGY_PROFILE_KEYS:
                profile = get_phase_strategy_profile(profile_key)
                strategy_payload = build_monthly_dataset_payload(
                    source_tables=source_tables,
                    allow_recovery_actions=True,
                    supplier_mode=supplier_mode,
                    node_scope=node_scope,
                    recovery_profile_key=profile_key,
                    critical_supplier_ids=set(critical_supplier_ids),
                    critical_material_ids=set(critical_material_ids),
                    scenario_tuning=scenario_tuning,
                )
                forecast_summary = _forecast_summary(
                    baseline_payload,
                    strategy_payload,
                    node_scope,
                    supplier_mode,
                )
                comparison_artifacts = build_scenario_simulation_artifacts(
                    scenario_key=current_scenario_key,
                    scenario_result={
                        "scenario_key": current_scenario_key,
                        "node_scope": node_scope,
                        "supplier_mode": supplier_mode,
                        "baseline_payload": baseline_payload,
                        "strategy_payload": strategy_payload,
                        "forecast_interruption_summary": forecast_summary,
                    },
                    strategy_matrix_row={
                        "Scenario_Key": current_scenario_key,
                        "Node_Scope": node_scope,
                        "Supplier_Mode": supplier_mode,
                        "Recovery_Strategy": resolve_strategy_type(node_scope, profile_key),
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
                    },
                    response_target_hours=12,
                    source_tables=source_tables,
                )
                profile_results[profile_key] = {
                    "profile": profile,
                    "strategy_payload": strategy_payload,
                    "comparison_artifacts": comparison_artifacts,
                }

            all_rows.extend(_scenario_experiment_rows(current_scenario_key, profile_results))
            scenario_manifests[current_scenario_key] = _export_scenario_report(
                experiment_root / "scenarios",
                current_scenario_key,
                profile_results,
            )

    summary_csv_path = experiment_root / "phase_strategy_summary.csv"
    _dump_csv(summary_csv_path, all_rows)

    links_html = "".join(
        f"<a href=\"scenarios/{html.escape(scenario_key_value)}/阶段策略测试报告.html\">进入 {_scenario_label(scenario_key_value)} 场景测试报告</a>"
        for scenario_key_value in sorted(scenario_manifests)
    )
    report_path = experiment_root / "index.html"
    _write_report(
        report_path,
        "三阶段恢复策略单独测试总报告",
        "本次固定选取三种策略进行单独测试：事前预防用“增加安全库存”，事中控制用“当月紧急调拨”，事后恢复用“连续补货修复”。这样可以把三个阶段的恢复效果拆开看清楚。",
        [
            {
                "index": 1,
                "title": "本次测试策略",
                "description": "先明确每个阶段选了什么策略，确保后面的图表解释不混淆。",
                "table_html": _html_table(
                    [
                        {"阶段": get_phase_strategy_profile(key)["stage_label"], "策略": get_phase_strategy_profile(key)["action_label"]}
                        for key in DEFAULT_PHASE_STRATEGY_PROFILE_KEYS
                    ],
                    [("阶段", "阶段"), ("策略", "策略")],
                ),
            },
            {
                "index": 2,
                "title": "全部测试结果汇总表",
                "description": "再把所有场景和三种策略的关键恢复指标汇总到一张表里，便于横向比较。",
                "table_html": _html_table(
                    all_rows,
                    [
                        ("场景", "场景"),
                        ("阶段", "阶段"),
                        ("策略", "策略"),
                        ("传播历时改善（月）", "传播历时改善（月）"),
                        ("稳定化改善（月）", "稳定化改善（月）"),
                        ("恢复波及节点数", "恢复波及节点数"),
                        ("恢复未满足需求量", "恢复未满足需求量"),
                        ("恢复期末库存", "恢复期末库存"),
                    ],
                )
                + f"<div class=\"link-list\">{links_html}</div>",
            },
        ],
    )

    manifest = {
        "index_html_path": str(report_path),
        "summary_csv_path": str(summary_csv_path),
        "scenario_manifests": scenario_manifests,
    }
    _dump_json(experiment_root / "manifest.json", manifest)
    return manifest


def load_local_source_tables(module_dir: Path) -> tuple[dict[str, list[dict]], dict]:
    input_dir = module_dir / "Input_data"
    source_tables = {
        path.stem: _load_json(path)
        for path in sorted(input_dir.glob("*.json"))
    }
    tuning_path = module_dir / "scenario_tuning.json"
    scenario_tuning = _load_json(tuning_path) if tuning_path.exists() else {}
    apply_demo_augmentations = _load_local_io_module(module_dir)
    return apply_demo_augmentations(source_tables, scenario_tuning), scenario_tuning


def main() -> int:
    module_dir = Path(__file__).resolve().parent
    output_root = module_dir / "中断结果数据"
    source_tables, scenario_tuning = load_local_source_tables(module_dir)
    manifest = run_phase_strategy_experiments(
        source_tables=source_tables,
        node_scopes=list(scenario_tuning.get("node_scopes", ["general", "critical"])),
        supplier_modes=list(scenario_tuning.get("supplier_modes", ["supply", "demand"])),
        critical_material_ids=list(scenario_tuning.get("critical_material_ids", [])),
        critical_supplier_ids=list(scenario_tuning.get("critical_supplier_ids", [])),
        scenario_tuning=scenario_tuning,
        output_root=output_root,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
