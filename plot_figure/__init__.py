from __future__ import annotations

import csv
import html
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter
import numpy as np


_FONT_CONFIGURED = False


def _configure_matplotlib() -> None:
    global _FONT_CONFIGURED
    if _FONT_CONFIGURED:
        return

    font_candidates = [
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
        Path("/usr/share/fonts/truetype/arphic/ukai.ttc"),
    ]
    for font_path in font_candidates:
        if not font_path.exists():
            continue
        font_manager.fontManager.addfont(str(font_path))
        font_name = font_manager.FontProperties(fname=str(font_path)).get_name()
        plt.rcParams["font.family"] = font_name
        plt.rcParams["font.sans-serif"] = [font_name]
        break

    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.facecolor"] = "#ffffff"
    plt.rcParams["axes.facecolor"] = "#ffffff"
    plt.rcParams["axes.edgecolor"] = "#cbd5e1"
    plt.rcParams["axes.labelcolor"] = "#1f2937"
    plt.rcParams["xtick.color"] = "#475569"
    plt.rcParams["ytick.color"] = "#475569"
    plt.rcParams["axes.titleweight"] = "bold"
    _FONT_CONFIGURED = True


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


def _scenario_label(scenario_key: str) -> str:
    parts = scenario_key.split("_", maxsplit=1)
    node_scope = parts[0] if parts else scenario_key
    supplier_mode = parts[1] if len(parts) > 1 else ""
    node_scope_label = {"general": "一般节点", "critical": "关键节点"}.get(node_scope, node_scope)
    supplier_mode_label = {"supply": "供应传播", "demand": "需求传播"}.get(
        supplier_mode,
        supplier_mode,
    )
    return f"{node_scope_label} / {supplier_mode_label}"


def _sort_by_month(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda row: (int(row.get("Month_Index", 0)), float(row.get("Time_Index", 0))))


def _rows_by_run(rows: list[dict], run_type: str) -> list[dict]:
    return [row for row in rows if row.get("Run_Type") == run_type]


def _format_metric(value: object) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(number - round(number)) < 1e-9:
        return f"{int(round(number)):,}"
    return f"{number:,.2f}"


def _format_metric_cell(row: dict, field_name: str) -> str:
    return html.escape(_format_metric(row.get(field_name, "")))


def _series_max(series: list[dict]) -> float:
    return max((max(item["values"], default=0.0) for item in series), default=0.0)


def _save_placeholder_figure(path: Path, title: str, message: str) -> None:
    _configure_matplotlib()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 4.5), dpi=180)
    ax.axis("off")
    ax.text(
        0.5,
        0.6,
        title,
        ha="center",
        va="center",
        fontsize=18,
        fontweight="bold",
        color="#1f2937",
    )
    ax.text(
        0.5,
        0.42,
        message,
        ha="center",
        va="center",
        fontsize=12,
        color="#64748b",
    )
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
    if not months or not series:
        _save_placeholder_figure(path, title, "暂无可绘制的数据。")
        return

    _configure_matplotlib()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(12, 5.8), dpi=180)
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
    ax.set_xticklabels(months, rotation=0)
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", color="#e2e8f0", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", ncol=2, frameon=False)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _format_metric(value)))
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def _plot_dual_axis_chart(
    path: Path,
    title: str,
    subtitle: str,
    months: list[str],
    left_series: list[dict],
    right_series: list[dict],
    left_ylabel: str,
    right_ylabel: str,
) -> None:
    if not months or (not left_series and not right_series):
        _save_placeholder_figure(path, title, "暂无可绘制的数据。")
        return

    _configure_matplotlib()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax_left = plt.subplots(figsize=(12, 5.8), dpi=180)
    ax_right = ax_left.twinx()
    x = np.arange(len(months))

    legend_handles = []
    legend_labels = []
    for item in left_series:
        line, = ax_left.plot(
            x,
            item["values"],
            marker="o",
            linewidth=2.3,
            markersize=5,
            label=item["label"],
            color=item["color"],
        )
        legend_handles.append(line)
        legend_labels.append(item["label"])
    for item in right_series:
        line, = ax_right.plot(
            x,
            item["values"],
            marker="s",
            linewidth=2.1,
            markersize=4.5,
            linestyle="--",
            label=item["label"],
            color=item["color"],
        )
        legend_handles.append(line)
        legend_labels.append(item["label"])

    ax_left.set_title(f"{title}\n{subtitle}", loc="left", fontsize=16, pad=14)
    ax_left.set_xticks(x)
    ax_left.set_xticklabels(months, rotation=0)
    ax_left.set_ylabel(left_ylabel)
    ax_right.set_ylabel(right_ylabel)
    ax_left.grid(axis="y", color="#e2e8f0", linewidth=0.8)
    ax_left.set_axisbelow(True)
    ax_left.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _format_metric(value)))
    ax_right.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _format_metric(value)))
    ax_left.legend(legend_handles, legend_labels, loc="upper left", ncol=2, frameon=False)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def _plot_grouped_bar_chart(
    path: Path,
    title: str,
    subtitle: str,
    categories: list[str],
    series: list[dict],
    ylabel: str,
) -> None:
    if not categories or not series:
        _save_placeholder_figure(path, title, "暂无可绘制的数据。")
        return

    _configure_matplotlib()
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


def _plot_heatmap(
    path: Path,
    title: str,
    subtitle: str,
    months: list[str],
    row_labels: list[str],
    matrix: list[list[float]],
) -> None:
    if not months or not row_labels or not matrix:
        _save_placeholder_figure(path, title, "暂无传播前沿热力图数据。")
        return

    _configure_matplotlib()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.array(matrix, dtype=float)
    fig_height = max(4.8, 1.1 + len(row_labels) * 0.6)
    fig, ax = plt.subplots(figsize=(12.5, fig_height), dpi=180)
    im = ax.imshow(data, cmap="YlOrRd", aspect="auto")
    ax.set_title(f"{title}\n{subtitle}", loc="left", fontsize=16, pad=14)
    ax.set_xticks(np.arange(len(months)))
    ax.set_xticklabels(months)
    ax.set_yticks(np.arange(len(row_labels)))
    ax.set_yticklabels(row_labels)
    plt.setp(ax.get_xticklabels(), rotation=0, ha="center")

    max_value = float(data.max()) if data.size else 0.0
    for row_index in range(data.shape[0]):
        for column_index in range(data.shape[1]):
            value = int(round(data[row_index, column_index]))
            text_color = "#111827" if max_value == 0 or value <= max_value * 0.6 else "#ffffff"
            ax.text(
                column_index,
                row_index,
                str(value),
                ha="center",
                va="center",
                fontsize=9,
                color=text_color,
            )

    colorbar = fig.colorbar(im, ax=ax, fraction=0.024, pad=0.02)
    colorbar.ax.set_ylabel("触发次数", rotation=90)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def _html_table(title: str, rows: list[dict], columns: list[tuple[str, str]]) -> str:
    headers = "".join(f"<th>{html.escape(label)}</th>" for label, _ in columns)
    body_rows: list[str] = []
    for row in rows:
        cells = "".join(
            f"<td>{_format_metric_cell(row, field_name)}</td>"
            for _, field_name in columns
        )
        body_rows.append(f"<tr>{cells}</tr>")

    if not body_rows:
        body_rows.append(
            f"<tr><td colspan=\"{len(columns)}\">暂无 {html.escape(title)} 数据。</td></tr>"
        )

    return (
        "<table>"
        f"<thead><tr>{headers}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table>"
    )


def _write_report_html(path: Path, title: str, intro: str, sections: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    section_html: list[str] = []
    for section in sections:
        media_html = ""
        if section.get("image"):
            media_html = (
                f"<div class=\"figure\"><img src=\"{html.escape(section['image'])}\" "
                f"alt=\"{html.escape(section['title'])}\" /></div>"
            )
        elif section.get("table_html"):
            media_html = f"<div class=\"table-wrap\">{section['table_html']}</div>"

        section_html.append(
            f"""
            <section class="panel">
              <div class="step">步骤 {html.escape(str(section["index"]))}</div>
              <h2>{html.escape(section["title"])}</h2>
              <p class="desc">{html.escape(section["description"])}</p>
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
    .hero{{background:linear-gradient(135deg,#0f3d63 0%,#1f6aa5 100%);color:#fff;border-radius:22px;padding:28px 30px;box-shadow:0 16px 36px rgba(15,61,99,.18)}}
    .hero h1{{margin:0 0 8px;font-size:30px}}
    .hero p{{margin:0;max-width:960px;color:rgba(255,255,255,.88)}}
    .panel{{margin-top:18px;background:#fff;border:1px solid #dbe4ee;border-radius:18px;padding:20px 22px;box-shadow:0 10px 28px rgba(15,23,42,.06)}}
    .step{{display:inline-block;padding:4px 10px;border-radius:999px;background:#e0ecff;color:#1d4ed8;font-size:12px;font-weight:700}}
    h2{{margin:10px 0 8px;font-size:22px}}
    .desc{{margin:0 0 16px;color:#475569}}
    .figure{{background:#f8fafc;border:1px solid #e2e8f0;border-radius:16px;padding:14px}}
    img{{display:block;width:100%;height:auto;border-radius:10px}}
    .table-wrap{{overflow:auto;border:1px solid #e2e8f0;border-radius:16px;background:#fff}}
    table{{width:100%;border-collapse:collapse;font-size:14px}}
    th,td{{border-bottom:1px solid #e5edf4;padding:10px 12px;text-align:left;white-space:nowrap}}
    th{{background:#f8fafc;color:#0f172a}}
    .links{{display:grid;gap:10px;margin-top:16px}}
    a{{color:#1d4ed8;text-decoration:none}}
    a:hover{{text-decoration:underline}}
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
    path.write_text(html_text, encoding="utf-8")


def _build_metrics_rows(scenario) -> list[dict]:
    effectiveness = scenario.strategy_effectiveness_summary[0] if scenario.strategy_effectiveness_summary else {}
    episode_rows = scenario.propagation_episode_summary
    baseline_episode = next(
        (row for row in episode_rows if row["Run_Type"] == "baseline" and row["Episode_Level"] == "overall"),
        {},
    )
    strategy_episode = next(
        (row for row in episode_rows if row["Run_Type"] == "strategy" and row["Episode_Level"] == "overall"),
        {},
    )
    return [
        {
            "指标": "传播历时（研究时序）",
            "基线": effectiveness.get("Baseline_Propagation_Duration", 0),
            "策略": effectiveness.get("Strategy_Propagation_Duration", 0),
            "改善": effectiveness.get("Propagation_Duration_Reduction", 0),
            "说明": "保留阶段偏移后的细粒度时长，便于研究型事件分析。",
        },
        {
            "指标": "传播历时（整月）",
            "基线": effectiveness.get("Baseline_Propagation_Duration_Months", 0),
            "策略": effectiveness.get("Strategy_Propagation_Duration_Months", 0),
            "改善": effectiveness.get("Propagation_Duration_Months_Reduction", 0),
            "说明": "按起止月份的包含区间统计，更适合业务解释。",
        },
        {
            "指标": "传播峰值中断节点数",
            "基线": effectiveness.get("Baseline_Peak_Interrupted_Node_Count", 0),
            "策略": effectiveness.get("Strategy_Peak_Interrupted_Node_Count", 0),
            "改善": effectiveness.get("Peak_Interrupted_Node_Reduction", 0),
            "说明": "级联传播期间的最大中断节点数。",
        },
        {
            "指标": "累计受影响节点数",
            "基线": effectiveness.get("Baseline_Cumulative_Affected_Node_Count", 0),
            "策略": effectiveness.get("Strategy_Cumulative_Affected_Node_Count", 0),
            "改善": effectiveness.get("Cumulative_Affected_Node_Reduction", 0),
            "说明": "传播过程中进入 affected / interrupted 的节点总数。",
        },
        {
            "指标": "未满足需求总量",
            "基线": effectiveness.get("Baseline_Unmet_Demand_Total", 0),
            "策略": effectiveness.get("Strategy_Unmet_Demand_Total", 0),
            "改善": effectiveness.get("Unmet_Demand_Reduction", 0),
            "说明": "预测期所有月份累计未满足需求量。",
        },
        {
            "指标": "稳定化时长（整月）",
            "基线": effectiveness.get("Baseline_Time_To_Stabilization_Months", 0),
            "策略": effectiveness.get("Strategy_Time_To_Stabilization_Months", 0),
            "改善": effectiveness.get("Time_To_Stabilization_Months_Reduction", 0),
            "说明": "从种子发生到系统回落为无新增影响阶段所经历的月份数。",
        },
        {
            "指标": "传播起止月份",
            "基线": f"{baseline_episode.get('Propagation_Start_Month_Label', '')} -> {baseline_episode.get('Propagation_Stop_Month_Label', '')}",
            "策略": f"{strategy_episode.get('Propagation_Start_Month_Label', '')} -> {strategy_episode.get('Propagation_Stop_Month_Label', '')}",
            "改善": "",
            "说明": "用于说明整月传播时长的起点和终点。",
        },
    ]


def _plot_scenario_assets(scenario_key: str, scenario, scenario_root: Path) -> dict:
    scenario_root.mkdir(parents=True, exist_ok=True)
    baseline_severity = _sort_by_month(_rows_by_run(scenario.impact_severity_timeseries, "baseline"))
    strategy_severity = _sort_by_month(_rows_by_run(scenario.impact_severity_timeseries, "strategy"))
    months = [row["Month_Label"] for row in baseline_severity] or [row["Month_Label"] for row in strategy_severity]

    metrics_rows = _build_metrics_rows(scenario)
    metrics_csv_path = scenario_root / "01_关键指标总表.csv"
    _dump_csv(metrics_csv_path, metrics_rows)

    interrupted_chart_path = scenario_root / "02_中断节点数量变化.png"
    _plot_line_chart(
        interrupted_chart_path,
        "中断节点数量变化图",
        "先看物料、供应商和总中断节点在时间轴上的变化，识别传播峰值出现在哪个月份。",
        months,
        [
            {
                "label": "基线 总中断节点",
                "values": [float(row.get("Interrupted_Node_Count", 0) or 0) for row in baseline_severity],
                "color": "#b91c1c",
            },
            {
                "label": "策略 总中断节点",
                "values": [float(row.get("Interrupted_Node_Count", 0) or 0) for row in strategy_severity],
                "color": "#15803d",
            },
            {
                "label": "基线 物料中断",
                "values": [float(row.get("Interrupted_Material_Count", 0) or 0) for row in baseline_severity],
                "color": "#f97316",
            },
            {
                "label": "策略 物料中断",
                "values": [float(row.get("Interrupted_Material_Count", 0) or 0) for row in strategy_severity],
                "color": "#0f766e",
            },
        ],
        "中断节点数",
    )

    range_chart_path = scenario_root / "03_传播范围与恢复节点.png"
    _plot_line_chart(
        range_chart_path,
        "传播范围与恢复节点图",
        "再看传播范围、新增中断和恢复节点，判断策略是否真正压缩了波及面。",
        months,
        [
            {
                "label": "基线 受影响节点",
                "values": [float(row.get("Affected_Node_Count", 0) or 0) for row in baseline_severity],
                "color": "#1d4ed8",
            },
            {
                "label": "策略 受影响节点",
                "values": [float(row.get("Affected_Node_Count", 0) or 0) for row in strategy_severity],
                "color": "#059669",
            },
            {
                "label": "基线 新增中断节点",
                "values": [float(row.get("New_Interrupted_Node_Count", 0) or 0) for row in baseline_severity],
                "color": "#dc2626",
            },
            {
                "label": "策略 新增中断节点",
                "values": [float(row.get("New_Interrupted_Node_Count", 0) or 0) for row in strategy_severity],
                "color": "#16a34a",
            },
            {
                "label": "基线 恢复节点",
                "values": [float(row.get("Recovered_Node_Count", 0) or 0) for row in baseline_severity],
                "color": "#7c3aed",
            },
            {
                "label": "策略 恢复节点",
                "values": [float(row.get("Recovered_Node_Count", 0) or 0) for row in strategy_severity],
                "color": "#0ea5e9",
            },
        ],
        "节点数",
    )

    impact_chart_path = scenario_root / "04_中断影响程度.png"
    _plot_dual_axis_chart(
        impact_chart_path,
        "中断影响程度图",
        "最后看需求损失和严重度指数，判断恢复策略是否实质降低了业务影响。",
        months,
        [
            {
                "label": "基线 未满足需求量",
                "values": [float(row.get("Unmet_Demand_Qty", 0) or 0) for row in baseline_severity],
                "color": "#c2410c",
            },
            {
                "label": "策略 未满足需求量",
                "values": [float(row.get("Unmet_Demand_Qty", 0) or 0) for row in strategy_severity],
                "color": "#15803d",
            },
        ],
        [
            {
                "label": "基线 严重度指数",
                "values": [float(row.get("Severity_Index", 0) or 0) for row in baseline_severity],
                "color": "#1d4ed8",
            },
            {
                "label": "策略 严重度指数",
                "values": [float(row.get("Severity_Index", 0) or 0) for row in strategy_severity],
                "color": "#7c3aed",
            },
        ],
        "未满足需求量",
        "严重度指数",
    )

    heatmap_rows = scenario.propagation_edge_event_log
    month_labels = sorted({row["Month_Label"] for row in heatmap_rows})
    channel_labels = sorted({f"{row['Run_Type']} / {row['Propagation_Channel']}" for row in heatmap_rows})
    heatmap_counts: dict[tuple[str, str], int] = defaultdict(int)
    for row in heatmap_rows:
        heatmap_counts[(f"{row['Run_Type']} / {row['Propagation_Channel']}", row["Month_Label"])] += 1
    heatmap_matrix = [
        [heatmap_counts[(channel_label, month_label)] for month_label in month_labels]
        for channel_label in channel_labels
    ]
    heatmap_chart_path = scenario_root / "05_传播前沿热力图.png"
    _plot_heatmap(
        heatmap_chart_path,
        "传播前沿热力图",
        "按传播通道与月份汇总触发次数，用来观察传播链何时最活跃。",
        month_labels,
        channel_labels,
        heatmap_matrix,
    )

    monthly_table_rows = [
        {
            "月份": row["Month_Label"],
            "基线物料中断数": row["Baseline_Material_Interrupted_Count"],
            "策略物料中断数": row["Strategy_Material_Interrupted_Count"],
            "基线供应商中断数": row["Baseline_Supplier_Interrupted_Count"],
            "策略供应商中断数": row["Strategy_Supplier_Interrupted_Count"],
            "恢复波及节点数": row["Recovered_Scope_Node_Count"],
            "恢复未满足需求量": row["Recovered_Unmet_Demand_Qty"],
            "恢复期末库存": row["Recovered_End_Inventory_Qty"],
        }
        for row in scenario.monthly_recovery_comparison
    ]
    monthly_csv_path = scenario_root / "06_月度恢复对比表.csv"
    _dump_csv(monthly_csv_path, monthly_table_rows)

    continuous_table_rows = [
        {
            "节点": row["Node_Label"] or row["Node_ID"],
            "节点类型": row["Node_Type"],
            "基线最长连续中断月数": row["Baseline_Max_Continuous_Interrupted_Months"],
            "策略最长连续中断月数": row["Strategy_Max_Continuous_Interrupted_Months"],
            "修复的连续中断月数": row["Recovered_Continuous_Interrupted_Months"],
        }
        for row in scenario.continuous_interruption_comparison[:20]
    ]
    continuous_csv_path = scenario_root / "07_连续中断对比表.csv"
    _dump_csv(continuous_csv_path, continuous_table_rows)

    report_path = scenario_root / "场景分析报告.html"
    scenario_title = _scenario_label(scenario_key)
    _write_report_html(
        report_path,
        f"{scenario_title}场景逐步分析报告",
        "展示顺序按照“先看整体结论，再看时间演化，再看传播范围，再看业务影响，最后落回明细表”的逻辑组织，避免把所有结果平铺在同一屏里。",
        [
            {
                "index": 1,
                "title": "先看核心指标总表",
                "description": "先把传播时长、峰值、累计受影响节点和稳定化时长放到一张表里，快速判断这个场景是否值得深入展开。",
                "table_html": _html_table(
                    "关键指标总表",
                    metrics_rows,
                    [
                        ("指标", "指标"),
                        ("基线", "基线"),
                        ("策略", "策略"),
                        ("改善", "改善"),
                        ("说明", "说明"),
                    ],
                ),
            },
            {
                "index": 2,
                "title": "中断节点数量变化",
                "description": "先观察中断节点总量如何随月份变化，识别传播什么时候开始、什么时候达到峰值。",
                "image": interrupted_chart_path.name,
            },
            {
                "index": 3,
                "title": "传播范围与恢复节点",
                "description": "再看传播范围和恢复节点数量，判断恢复策略是否有效压缩了波及范围。",
                "image": range_chart_path.name,
            },
            {
                "index": 4,
                "title": "中断影响程度",
                "description": "然后把未满足需求量和严重度指数放在同一张图里，直接对应业务损失和系统严重程度。",
                "image": impact_chart_path.name,
            },
            {
                "index": 5,
                "title": "传播前沿热力图",
                "description": "继续追踪传播链最活跃的月份与通道，确认传播究竟集中在哪些链路。",
                "image": heatmap_chart_path.name,
            },
            {
                "index": 6,
                "title": "月度恢复对比表",
                "description": "最后回到月度明细，逐月查看恢复波及节点、未满足需求和库存改善量。",
                "table_html": _html_table(
                    "月度恢复对比表",
                    monthly_table_rows,
                    [
                        ("月份", "月份"),
                        ("基线物料中断数", "基线物料中断数"),
                        ("策略物料中断数", "策略物料中断数"),
                        ("基线供应商中断数", "基线供应商中断数"),
                        ("策略供应商中断数", "策略供应商中断数"),
                        ("恢复波及节点数", "恢复波及节点数"),
                        ("恢复未满足需求量", "恢复未满足需求量"),
                        ("恢复期末库存", "恢复期末库存"),
                    ],
                ),
            },
            {
                "index": 7,
                "title": "连续中断对比表",
                "description": "补充查看哪些节点仍然存在连续中断风险，避免只看平均值忽略长尾问题。",
                "table_html": _html_table(
                    "连续中断对比表",
                    continuous_table_rows,
                    [
                        ("节点", "节点"),
                        ("节点类型", "节点类型"),
                        ("基线最长连续中断月数", "基线最长连续中断月数"),
                        ("策略最长连续中断月数", "策略最长连续中断月数"),
                        ("修复的连续中断月数", "修复的连续中断月数"),
                    ],
                ),
            },
        ],
    )

    return {
        "report_html_path": str(report_path),
        "metrics_csv_path": str(metrics_csv_path),
        "monthly_table_csv_path": str(monthly_csv_path),
        "continuous_table_csv_path": str(continuous_csv_path),
        "charts": {
            "interrupted_nodes_path": str(interrupted_chart_path),
            "range_recovery_path": str(range_chart_path),
            "impact_path": str(impact_chart_path),
            "frontier_heatmap_path": str(heatmap_chart_path),
        },
    }


def _plot_summary_assets(root: Path, bundle) -> dict:
    summary_root = root / "summary"
    summary_root.mkdir(parents=True, exist_ok=True)
    scenario_rows = []
    for row in bundle.scenario_strategy_matrix:
        scenario_key = row["Scenario_Key"]
        scenario = bundle.scenarios[scenario_key]
        effectiveness = scenario.strategy_effectiveness_summary[0] if scenario.strategy_effectiveness_summary else {}
        scenario_rows.append(
            {
                "场景": _scenario_label(scenario_key),
                "场景键": scenario_key,
                "恢复策略": row.get("Recovery_Strategy", ""),
                "基线传播历时（月）": effectiveness.get("Baseline_Propagation_Duration_Months", 0),
                "策略传播历时（月）": effectiveness.get("Strategy_Propagation_Duration_Months", 0),
                "传播历时改善（月）": effectiveness.get("Propagation_Duration_Months_Reduction", 0),
                "基线稳定化时长（月）": effectiveness.get("Baseline_Time_To_Stabilization_Months", 0),
                "策略稳定化时长（月）": effectiveness.get("Strategy_Time_To_Stabilization_Months", 0),
                "稳定化改善（月）": effectiveness.get("Time_To_Stabilization_Months_Reduction", 0),
                "基线传播峰值节点数": effectiveness.get("Baseline_Peak_Interrupted_Node_Count", 0),
                "策略传播峰值节点数": effectiveness.get("Strategy_Peak_Interrupted_Node_Count", 0),
                "峰值节点改善数": effectiveness.get("Peak_Interrupted_Node_Reduction", 0),
                "恢复未满足需求量": row.get("Forecast_Unmet_Demand_Qty_Baseline", 0)
                - row.get("Forecast_Unmet_Demand_Qty_Strategy", 0),
                "恢复波及节点数": row.get("Forecast_Scope_Node_Count_Baseline", 0)
                - row.get("Forecast_Scope_Node_Count_Strategy", 0),
                "恢复期末库存": row.get("Forecast_End_Inventory_Qty_Strategy", 0)
                - row.get("Forecast_End_Inventory_Qty_Baseline", 0),
            }
        )

    overview_csv_path = summary_root / "01_场景总览表.csv"
    _dump_csv(overview_csv_path, scenario_rows)

    categories = [row["场景"] for row in scenario_rows]

    duration_chart_path = summary_root / "02_传播历时场景对比.png"
    _plot_grouped_bar_chart(
        duration_chart_path,
        "传播历时场景对比图",
        "使用整月时长口径对四类场景进行横向比较，先回答哪个场景更难恢复。",
        categories,
        [
            {
                "label": "基线传播历时（月）",
                "values": [float(row["基线传播历时（月）"] or 0) for row in scenario_rows],
                "color": "#b45309",
            },
            {
                "label": "策略传播历时（月）",
                "values": [float(row["策略传播历时（月）"] or 0) for row in scenario_rows],
                "color": "#15803d",
            },
        ],
        "月份数",
    )

    stabilization_chart_path = summary_root / "03_稳定化时长场景对比.png"
    _plot_grouped_bar_chart(
        stabilization_chart_path,
        "稳定化时长场景对比图",
        "在传播历时之后，再比较系统回到稳定状态分别用了多久。",
        categories,
        [
            {
                "label": "基线稳定化时长（月）",
                "values": [float(row["基线稳定化时长（月）"] or 0) for row in scenario_rows],
                "color": "#1d4ed8",
            },
            {
                "label": "策略稳定化时长（月）",
                "values": [float(row["策略稳定化时长（月）"] or 0) for row in scenario_rows],
                "color": "#0f766e",
            },
        ],
        "月份数",
    )

    peak_chart_path = summary_root / "04_传播峰值节点场景对比.png"
    _plot_grouped_bar_chart(
        peak_chart_path,
        "传播峰值节点场景对比图",
        "最后比较峰值时刻的中断节点数，判断不同场景的传播冲击强弱。",
        categories,
        [
            {
                "label": "基线传播峰值节点数",
                "values": [float(row["基线传播峰值节点数"] or 0) for row in scenario_rows],
                "color": "#dc2626",
            },
            {
                "label": "策略传播峰值节点数",
                "values": [float(row["策略传播峰值节点数"] or 0) for row in scenario_rows],
                "color": "#16a34a",
            },
        ],
        "节点数",
    )

    links_html = "".join(
        (
            "<div class=\"links\">"
            + "".join(
                f"<a href=\"../scenarios/{html.escape(row['场景键'])}/场景分析报告.html\">进入 {html.escape(row['场景'])} 场景分析报告</a>"
                for row in scenario_rows
            )
            + "</div>"
        )
    )
    summary_table_html = _html_table(
        "场景总览表",
        scenario_rows,
        [
            ("场景", "场景"),
            ("恢复策略", "恢复策略"),
            ("基线传播历时（月）", "基线传播历时（月）"),
            ("策略传播历时（月）", "策略传播历时（月）"),
            ("传播历时改善（月）", "传播历时改善（月）"),
            ("恢复未满足需求量", "恢复未满足需求量"),
            ("恢复波及节点数", "恢复波及节点数"),
            ("恢复期末库存", "恢复期末库存"),
        ],
    )
    index_path = root / "index.html"
    _write_report_html(
        index_path,
        "中断传播与恢复图表总报告",
        "阅读顺序建议是：先看四类场景的横向强弱，再进入每个场景内部看时间演化、传播范围、业务影响和月度明细。",
        [
            {
                "index": 1,
                "title": "场景总览表",
                "description": "先把四类场景的重要结果汇总到一张表里，快速比较恢复策略在哪些场景更有效。",
                "table_html": summary_table_html + links_html,
            },
            {
                "index": 2,
                "title": "传播历时场景对比",
                "description": "先横向比较传播历时，快速判断哪一类场景的级联传播更难压缩。",
                "image": "summary/02_传播历时场景对比.png",
            },
            {
                "index": 3,
                "title": "稳定化时长场景对比",
                "description": "传播停止之后，系统要花多久才能稳定下来，这张图给出跨场景对比。",
                "image": "summary/03_稳定化时长场景对比.png",
            },
            {
                "index": 4,
                "title": "传播峰值节点场景对比",
                "description": "最后比较传播峰值，确认最剧烈的冲击究竟发生在哪一类场景。",
                "image": "summary/04_传播峰值节点场景对比.png",
            },
        ],
    )

    return {
        "index_html_path": str(index_path),
        "overview_csv_path": str(overview_csv_path),
        "charts": {
            "duration_path": str(duration_chart_path),
            "stabilization_path": str(stabilization_chart_path),
            "peak_path": str(peak_chart_path),
        },
    }


def export_plot_report(root: Path, bundle) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    summary_manifest = _plot_summary_assets(root, bundle)
    scenario_manifest = {
        scenario_key: _plot_scenario_assets(
            scenario_key,
            scenario,
            root / "scenarios" / scenario_key,
        )
        for scenario_key, scenario in bundle.scenarios.items()
    }
    manifest = {
        "status": "generated",
        "default_scenario_key": bundle.default_scenario_key,
        "index_html_path": summary_manifest["index_html_path"],
        "summary": summary_manifest,
        "scenarios": scenario_manifest,
    }
    _dump_json(root / "manifest.json", manifest)
    return manifest
