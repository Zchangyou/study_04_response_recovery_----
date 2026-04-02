from __future__ import annotations

import json
from collections import defaultdict


TOTAL_MONTHS = 12
STATUS_PRIORITY = {"normal": 0, "affected": 1, "interrupted": 2}
STATUS_COLORS = {
    "normal": {"fill": "#78a9d1", "stroke": "#295f87"},
    "affected": {"fill": "#f2b366", "stroke": "#a96512"},
    "interrupted": {"fill": "#df5a49", "stroke": "#7e2015"},
}


def _entity_lookup(rows: list[dict], id_field: str) -> dict[int, dict[str, dict]]:
    lookup: dict[int, dict[str, dict]] = defaultdict(dict)
    for row in rows:
        lookup[int(row["Month_Index"])][row[id_field]] = row
    return lookup


def _status_rank(status: str) -> int:
    return STATUS_PRIORITY.get(status, 0)


def _merge_status(*statuses: str) -> str:
    final_status = "normal"
    for status in statuses:
        if _status_rank(status) > _status_rank(final_status):
            final_status = status
    return final_status


def _display_status(status: str) -> str:
    if status == "interrupted":
        return "interrupted"
    if status == "affected":
        return "affected"
    return "normal"


def _build_supplier_metadata(source_tables: dict[str, list[dict]]) -> dict[str, dict]:
    supplier_region = {
        row["Supplier_ID"]: row["Region_ID"]
        for row in source_tables.get("Supplier_Region_Table", [])
    }
    regions_by_id = {
        row["Region_ID"]: row
        for row in source_tables.get("Region_Table", [])
    }
    incidents_by_id = {
        row["Emergency_Incident_ID"]: row
        for row in source_tables.get("emergency_incident", [])
    }
    supplier_incidents: dict[str, list[dict]] = defaultdict(list)
    for row in source_tables.get("Supplier_Emergency_Incident_Table", []):
        incident = incidents_by_id.get(row["Emergency_Incident_ID"])
        if incident:
            supplier_incidents[row["Supplier_ID"]].append(incident)

    final_products_by_supplier: dict[str, list[str]] = defaultdict(list)
    for row in source_tables.get("Supplier_Final_Product_Table", []):
        final_products_by_supplier[row["Supplier_ID"]].append(row["Final_Product_ID"])

    metadata: dict[str, dict] = {}
    for row in source_tables.get("Supplier_Summary_Table", []):
        supplier_id = row["Supplier_ID"]
        region_id = supplier_region.get(supplier_id, "")
        metadata[supplier_id] = {
            "Supplier_Name": row.get("Supplier_Name", supplier_id),
            "Region_ID": region_id,
            "Region_Summary": regions_by_id.get(region_id, {}),
            "Incident_Count": len(supplier_incidents.get(supplier_id, [])),
            "Incident_Types": sorted(
                {incident.get("Event_Type", "") for incident in supplier_incidents.get(supplier_id, [])}
            ),
            "Linked_Final_Product_IDs": sorted(final_products_by_supplier.get(supplier_id, [])),
        }
    return metadata


def _compute_entity_tiers(
    entity_ids: list[str],
    edges: list[tuple[str, str]],
) -> dict[str, int]:
    outgoing: dict[str, list[str]] = {entity_id: [] for entity_id in entity_ids}
    indegree: dict[str, int] = {entity_id: 0 for entity_id in entity_ids}

    for source_id, target_id in edges:
        if source_id not in outgoing or target_id not in indegree:
            continue
        outgoing[source_id].append(target_id)
        indegree[target_id] += 1

    queue = sorted([entity_id for entity_id, degree in indegree.items() if degree == 0])
    if not queue:
        queue = sorted(entity_ids)

    tiers: dict[str, int] = {entity_id: 0 for entity_id in queue}
    cursor = 0
    while cursor < len(queue):
        entity_id = queue[cursor]
        for target_id in outgoing.get(entity_id, []):
            tiers[target_id] = max(tiers.get(target_id, 0), tiers.get(entity_id, 0) + 1)
            indegree[target_id] -= 1
            if indegree[target_id] == 0:
                queue.append(target_id)
        cursor += 1

    for entity_id in entity_ids:
        tiers.setdefault(entity_id, 0)
    return tiers


def _spread_positions_across_axis(
    ordered_ids: list[str],
    axis_start: float,
    axis_end: float,
) -> dict[str, float]:
    if not ordered_ids:
        return {}
    if len(ordered_ids) == 1:
        return {ordered_ids[0]: round((axis_start + axis_end) / 2, 2)}
    step = (axis_end - axis_start) / max(len(ordered_ids) - 1, 1)
    return {
        entity_id: round(axis_start + step * index, 2)
        for index, entity_id in enumerate(ordered_ids)
    }


def _compute_hierarchical_band_positions(
    entity_ids: list[str],
    edges: list[tuple[str, str]],
    x_start: float,
    x_end: float,
    band_top: float,
    band_bottom: float,
    alignment_hints: dict[str, float] | None = None,
) -> tuple[dict[str, tuple[float, float]], dict[str, int], list[dict]]:
    tiers = _compute_entity_tiers(entity_ids, edges)
    tier_groups: dict[int, list[str]] = defaultdict(list)
    for entity_id in entity_ids:
        tier_groups[tiers.get(entity_id, 0)].append(entity_id)

    max_tier = max(tiers.values(), default=0)
    tier_count = max_tier + 1
    if tier_count <= 1:
        tier_x_positions = {0: round((x_start + x_end) / 2, 2)}
    else:
        step = (x_end - x_start) / max(tier_count - 1, 1)
        tier_x_positions = {
            tier_index: round(x_start + step * tier_index, 2)
            for tier_index in range(tier_count)
        }

    usable_top = band_top + 92
    usable_bottom = band_bottom - 48
    positions: dict[str, tuple[float, float]] = {}
    for tier_index in range(tier_count):
        group = tier_groups.get(tier_index, [])
        if alignment_hints:
            group = sorted(
                group,
                key=lambda entity_id: (alignment_hints.get(entity_id, float("inf")), entity_id),
            )
        else:
            group = sorted(group)

        if len(group) <= 1:
            y_positions = {entity_id: round((usable_top + usable_bottom) / 2, 2) for entity_id in group}
        else:
            y_step = (usable_bottom - usable_top) / max(len(group) - 1, 1)
            y_positions = {
                entity_id: round(usable_top + y_step * row_index, 2)
                for row_index, entity_id in enumerate(group)
            }

        for entity_id in group:
            positions[entity_id] = (tier_x_positions[tier_index], y_positions[entity_id])

    for entity_id in entity_ids:
        positions.setdefault(entity_id, (round((x_start + x_end) / 2, 2), round((usable_top + usable_bottom) / 2, 2)))

    level_guides = [
        {
            "level_index": tier_index,
            "label": f"第{tier_index + 1}层",
            "x": tier_x_positions[tier_index],
            "top": band_top + 70,
            "bottom": band_bottom - 28,
        }
        for tier_index in range(tier_count)
    ]
    return positions, tiers, level_guides


def build_network_visualization_payload(
    source_tables: dict[str, list[dict]],
    baseline_payload: dict,
    strategy_payload: dict,
    monthly_recovery_comparison: list[dict],
) -> dict:
    month_labels = strategy_payload.get("metadata", {}).get(
        "month_labels",
        [f"2025-{month:02d}" for month in range(1, TOTAL_MONTHS + 1)],
    )
    supplier_rows = source_tables.get("Supplier_Summary_Table", [])
    material_rows = source_tables.get("Material_Summary_Table", [])
    order_rows = source_tables.get("Order_Table", [])
    supplier_network_rows = source_tables.get("Supplier_Network", [])
    bom_rows = source_tables.get("Material_BOM", [])

    supplier_ids = sorted({row["Supplier_ID"] for row in supplier_rows})
    material_ids = sorted({row["Material_ID"] for row in material_rows})
    material_by_id = {row["Material_ID"]: row for row in material_rows}
    supplier_by_id = {row["Supplier_ID"]: row for row in supplier_rows}
    supplier_meta = _build_supplier_metadata(source_tables)
    supplier_materials: dict[str, set[str]] = defaultdict(set)
    for row in order_rows:
        supplier_id = row.get("Supplier_ID")
        material_id = row.get("Material_ID")
        if supplier_id in supplier_by_id and material_id in material_by_id:
            supplier_materials[supplier_id].add(material_id)

    material_positions, material_tiers, material_level_guides = _compute_hierarchical_band_positions(
        entity_ids=material_ids,
        edges=[
            (row["Material_ID"], row["Downstream_Material_ID"])
            for row in bom_rows
            if row["Material_ID"] in material_by_id and row["Downstream_Material_ID"] in material_by_id
        ],
        x_start=140,
        x_end=2200,
        band_top=100,
        band_bottom=580,
    )
    supplier_alignment_hints = {
        supplier_id: sum(material_positions[material_id][1] for material_id in materials) / len(materials)
        for supplier_id, materials in supplier_materials.items()
        if materials
    }
    supplier_positions, supplier_tiers, supplier_level_guides = _compute_hierarchical_band_positions(
        entity_ids=supplier_ids,
        edges=[
            (row["Supplier_ID"], row["Supplier_down_ID"])
            for row in supplier_network_rows
            if row["Supplier_ID"] in supplier_by_id and row["Supplier_down_ID"] in supplier_by_id
        ],
        x_start=140,
        x_end=2200,
        band_top=720,
        band_bottom=1240,
        alignment_hints=supplier_alignment_hints,
    )

    nodes = []
    for material_id in material_ids:
        row = material_by_id[material_id]
        x_value, y_value = material_positions.get(material_id, (1300, 120))
        nodes.append(
            {
                "id": f"material:{material_id}",
                "entity_id": material_id,
                "node_type": "material",
                "layer": "material",
                "label": row.get("Material_Name", material_id),
                "x": x_value,
                "y": y_value,
                "tier_index": material_tiers.get(material_id, 0),
                "critical_flag": int(float(row.get("Is_Critical_Material", 0))),
                "meta": {
                    "Material_Name": row.get("Material_Name", material_id),
                    "Is_Critical_Material": int(float(row.get("Is_Critical_Material", 0))),
                    "Is_Final_Product": int(float(row.get("Is_Final_Product", 0))),
                    "Is_Equivalent_Material": int(float(row.get("Is_Equivalent_Material", 0))),
                    "Available_Inventory_Qty": row.get("Available_Inventory_Qty", 0),
                },
            }
        )
    for supplier_id in supplier_ids:
        meta = supplier_meta.get(supplier_id, {})
        x_value, y_value = supplier_positions.get(supplier_id, (140, 120))
        nodes.append(
            {
                "id": f"supplier:{supplier_id}",
                "entity_id": supplier_id,
                "node_type": "supplier",
                "layer": "supplier",
                "label": meta.get("Supplier_Name", supplier_id),
                "x": x_value,
                "y": y_value,
                "tier_index": supplier_tiers.get(supplier_id, 0),
                "critical_flag": int(float(supplier_by_id[supplier_id].get("Is_Chain_Owner_Supplier", 0))),
                "meta": meta,
            }
        )

    edge_set: set[tuple[str, str, str]] = set()
    for row in supplier_network_rows:
        edge_set.add(
            (f"supplier:{row['Supplier_ID']}", f"supplier:{row['Supplier_down_ID']}", "supplier_network")
        )
    for row in order_rows:
        if row["Supplier_ID"] in supplier_by_id and row["Material_ID"] in material_by_id:
            edge_set.add(
                (f"supplier:{row['Supplier_ID']}", f"material:{row['Material_ID']}", "supply")
            )
    for row in bom_rows:
        if row["Material_ID"] in material_by_id and row["Downstream_Material_ID"] in material_by_id:
            edge_set.add(
                (f"material:{row['Material_ID']}", f"material:{row['Downstream_Material_ID']}", "bom")
            )

    edges = [
        {"source": source_id, "target": target_id, "edge_type": edge_type}
        for source_id, target_id, edge_type in sorted(edge_set)
    ]

    def build_month_states(payload: dict) -> dict[str, dict[str, dict]]:
        material_lookup = _entity_lookup(payload["material_monthly_state"], "Material_ID")
        supplier_supply_lookup = _entity_lookup(payload["supplier_monthly_supply_state"], "Supplier_ID")
        supplier_demand_lookup = _entity_lookup(payload["supplier_monthly_demand_state"], "Supplier_ID")

        month_states: dict[str, dict[str, dict]] = {}
        for month_index in range(1, TOTAL_MONTHS + 1):
            node_states: dict[str, dict] = {}
            for material_id in material_ids:
                row = material_lookup.get(month_index, {}).get(material_id, {})
                raw_status = row.get("Final_Status", "normal")
                node_states[f"material:{material_id}"] = {
                    "status": _display_status(raw_status),
                    "raw_status": _display_status(raw_status),
                    "trigger_reason": row.get("Trigger_Reason", "none"),
                    "inventory_end_qty": row.get("Inventory_End_Qty", 0),
                    "planned_demand_qty": row.get("Planned_Demand_Qty", 0),
                    "unmet_demand_qty": row.get("Unmet_Demand_Qty", 0),
                }
            for supplier_id in supplier_ids:
                supply_row = supplier_supply_lookup.get(month_index, {}).get(supplier_id, {})
                demand_row = supplier_demand_lookup.get(month_index, {}).get(supplier_id, {})
                merged_raw_status = _merge_status(
                    supply_row.get("Final_Status", "normal"),
                    demand_row.get("Final_Status", "normal"),
                )
                node_states[f"supplier:{supplier_id}"] = {
                    "status": _display_status(merged_raw_status),
                    "raw_status": _display_status(merged_raw_status),
                    "supply_status": _display_status(supply_row.get("Final_Status", "normal")),
                    "supply_reason": supply_row.get("Trigger_Reason", "none"),
                    "demand_status": _display_status(demand_row.get("Final_Status", "normal")),
                    "demand_reason": demand_row.get("Trigger_Reason", "none"),
                    "interrupted_material_count": supply_row.get("Interrupted_Material_Count", 0),
                    "zero_demand_edge_count": demand_row.get("Zero_Demand_Edge_Count", 0),
                }
            month_states[str(month_index)] = node_states
        return month_states

    return {
        "canvas": {"width": 2340, "height": 1320},
        "bands": [
            {
                "key": "material",
                "label": "物料层",
                "description": "上半区按层级展示物料 BOM 关系与物料状态。",
                "top": 72,
                "bottom": 612,
            },
            {
                "key": "mapping",
                "label": "供料映射区",
                "description": "中间连线表示供应商与物料之间的供料映射。",
                "top": 630,
                "bottom": 690,
            },
            {
                "key": "supplier",
                "label": "供应商网络",
                "description": "下半区按层级展示供应商传播关系与节点状态。",
                "top": 708,
                "bottom": 1268,
            },
        ],
        "level_guides": {
            "material": material_level_guides,
            "supplier": supplier_level_guides,
        },
        "months": [
            {"month_index": month_index, "month_label": month_labels[month_index - 1]}
            for month_index in range(1, TOTAL_MONTHS + 1)
        ],
        "nodes": nodes,
        "edges": edges,
        "status_palette": STATUS_COLORS,
        "comparison_rows": monthly_recovery_comparison,
        "scenarios": {
            "baseline": {"month_states": build_month_states(baseline_payload)},
            "strategy": {"month_states": build_month_states(strategy_payload)},
        },
    }


def build_network_visualization_html(payload: dict) -> str:
    canvas_width = int(payload.get("canvas", {}).get("width", 2340))
    canvas_height = int(payload.get("canvas", {}).get("height", 920))
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>Study 04 Monthly Interruption Network</title>
  <style>
    :root {
      --bg: #f4f6f8;
      --card: #ffffff;
      --text: #173042;
      --muted: #607486;
      --line: #d7dee6;
      --normal: #78a9d1;
      --affected: #f2b366;
      --interrupted: #df5a49;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
      background: linear-gradient(180deg, #eef3f7 0%, #f8fafc 100%);
      color: var(--text);
    }
    .page {
      display: grid;
      grid-template-columns: 340px 1fr;
      gap: 16px;
      padding: 16px;
    }
    .panel {
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 16px;
      padding: 16px;
      box-shadow: 0 10px 30px rgba(26, 54, 93, 0.08);
    }
    .title {
      margin: 0 0 8px;
      font-size: 20px;
      font-weight: 700;
    }
    .subtle {
      color: var(--muted);
      font-size: 13px;
      line-height: 1.5;
      margin: 0 0 12px;
    }
    .controls {
      display: grid;
      gap: 12px;
      margin-bottom: 16px;
    }
    label {
      display: grid;
      gap: 6px;
      font-size: 13px;
      color: var(--muted);
    }
    select, input[type="range"] {
      width: 100%;
    }
    .legend {
      display: grid;
      gap: 8px;
      margin: 16px 0;
    }
    .legend-item {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 13px;
    }
    .swatch {
      width: 14px;
      height: 14px;
      border-radius: 999px;
      border: 1px solid rgba(0,0,0,0.2);
    }
    .metrics {
      display: grid;
      gap: 10px;
      margin-top: 12px;
    }
    .metric {
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 10px 12px;
      background: #fbfdff;
    }
    .metric strong {
      display: block;
      font-size: 18px;
      margin-top: 2px;
      color: var(--text);
    }
    .detail {
      margin-top: 16px;
      border-top: 1px solid var(--line);
      padding-top: 16px;
      font-size: 13px;
      line-height: 1.55;
    }
    .detail-title {
      font-weight: 700;
      margin-bottom: 8px;
      font-size: 15px;
    }
    .detail pre {
      white-space: pre-wrap;
      word-break: break-word;
      margin: 0;
      font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
    }
    .canvas-wrap {
      overflow: auto;
      background: radial-gradient(circle at top left, rgba(120, 169, 209, 0.14), transparent 28%),
                  radial-gradient(circle at bottom right, rgba(242, 179, 102, 0.16), transparent 22%),
                  #f9fbfd;
    }
    svg {
      width: 100%;
      min-width: __CANVAS_WIDTH__px;
      min-height: __CANVAS_HEIGHT__px;
    }
    .band {
      fill: rgba(255, 255, 255, 0.76);
      stroke: #d7dee6;
      stroke-width: 1.4;
    }
    .band.band-material {
      fill: rgba(120, 169, 209, 0.08);
    }
    .band.band-mapping {
      fill: rgba(223, 90, 73, 0.04);
      stroke-dasharray: 8 6;
    }
    .band.band-supplier {
      fill: rgba(242, 179, 102, 0.08);
    }
    .band-title {
      font-size: 18px;
      font-weight: 700;
      fill: #173042;
    }
    .band-subtitle {
      font-size: 12px;
      fill: #607486;
    }
    .level-line {
      stroke-width: 1.2;
      stroke-dasharray: 5 6;
      opacity: 0.7;
    }
    .level-line.level-material {
      stroke: #7b9cb8;
    }
    .level-line.level-supplier {
      stroke: #c18a53;
    }
    .level-pill {
      fill: rgba(255, 255, 255, 0.92);
      stroke: rgba(96, 116, 134, 0.35);
      stroke-width: 1;
    }
    .level-text {
      font-size: 11px;
      font-weight: 700;
      fill: #516779;
    }
    .edge {
      stroke: #b9c5d1;
      stroke-width: 1.6;
      opacity: 0.18;
    }
    .edge.edge-bom {
      stroke-dasharray: 6 4;
    }
    .edge.edge-supplier_network {
      stroke: #8aa3b7;
    }
    .edge.edge-supply {
      stroke: #67849b;
      stroke-width: 1.8;
    }
    .node text {
      font-size: 11px;
      fill: #244861;
      pointer-events: none;
    }
    .node circle {
      stroke-width: 2;
      cursor: pointer;
      transition: transform 120ms ease;
    }
    .node.selected circle {
      stroke-width: 4;
      transform: scale(1.05);
    }
    .node.supplier circle {
      r: 20;
    }
    .node.material circle {
      r: 18;
    }
  </style>
</head>
<body>
  <div class="page">
    <aside class="panel">
      <h1 class="title">月度中断网络图</h1>
      <p class="subtle">红色表示中断，橙色表示受影响，蓝色表示正常。上半区和下半区都按层级分栏展示，中间映射线连接供应商与其供给物料。</p>
      <div class="controls">
        <label>场景
          <select id="scenario-select">
            <option value="strategy">恢复策略</option>
            <option value="baseline">基线对照</option>
          </select>
        </label>
        <label>月份
          <input id="month-range" type="range" min="1" max="12" step="1" value="7" />
        </label>
        <div id="month-label" class="subtle"></div>
      </div>
      <div class="legend">
        <div class="legend-item"><span class="swatch" style="background: var(--interrupted)"></span>中断</div>
        <div class="legend-item"><span class="swatch" style="background: var(--affected)"></span>受影响</div>
        <div class="legend-item"><span class="swatch" style="background: var(--normal)"></span>正常</div>
      </div>
      <div class="metrics">
        <div class="metric">中断节点数<strong id="metric-interrupted">0</strong></div>
        <div class="metric">受影响节点数<strong id="metric-affected">0</strong></div>
        <div class="metric">正常节点数<strong id="metric-normal">0</strong></div>
        <div class="metric">恢复未满足需求量<strong id="metric-recovered-demand">0</strong></div>
        <div class="metric">恢复期末库存<strong id="metric-recovered-inventory">0</strong></div>
      </div>
      <div class="detail">
        <div class="detail-title">节点详情</div>
        <pre id="detail-box">点击节点后，这里会展示该节点在当前月份的状态和辅助信息。</pre>
      </div>
    </aside>
    <section class="panel canvas-wrap">
      <svg id="network-svg" viewBox="0 0 __CANVAS_WIDTH__ __CANVAS_HEIGHT__" preserveAspectRatio="xMinYMin meet"></svg>
    </section>
  </div>
  <script>
    const payload = __PAYLOAD_JSON__;
    const svg = document.getElementById("network-svg");
    const scenarioSelect = document.getElementById("scenario-select");
    const monthRange = document.getElementById("month-range");
    const monthLabel = document.getElementById("month-label");
    const detailBox = document.getElementById("detail-box");
    const metricInterrupted = document.getElementById("metric-interrupted");
    const metricAffected = document.getElementById("metric-affected");
    const metricNormal = document.getElementById("metric-normal");
    const metricRecoveredDemand = document.getElementById("metric-recovered-demand");
    const metricRecoveredInventory = document.getElementById("metric-recovered-inventory");

    const nodeById = Object.fromEntries(payload.nodes.map((node) => [node.id, node]));
    const nodeElements = new Map();
    const edgeElements = [];
    const comparisonByMonth = Object.fromEntries(payload.comparison_rows.map((row) => [String(row.Month_Index), row]));
    let selectedNodeId = null;
    monthRange.max = String(payload.months.length || 12);
    monthRange.value = String(Math.min(Number(monthRange.value || 1), payload.months.length || 12));

    function createSvgElement(tagName, attrs) {
      const element = document.createElementNS("http://www.w3.org/2000/svg", tagName);
      Object.entries(attrs || {}).forEach(([key, value]) => element.setAttribute(key, value));
      return element;
    }

    function renderBands() {
      (payload.bands || []).forEach((band) => {
        const bandGroup = createSvgElement("g", { class: `band-group band-${band.key}` });
        const rect = createSvgElement("rect", {
          class: `band band-${band.key}`,
          x: 52,
          y: band.top,
          width: (payload.canvas && payload.canvas.width ? payload.canvas.width : 2340) - 104,
          height: band.bottom - band.top,
          rx: 24,
          ry: 24,
        });
        const title = createSvgElement("text", {
          class: "band-title",
          x: 88,
          y: band.top + 34,
        });
        title.textContent = band.label;
        const subtitle = createSvgElement("text", {
          class: "band-subtitle",
          x: 88,
          y: band.top + 56,
        });
        subtitle.textContent = band.description || "";
        bandGroup.appendChild(rect);
        bandGroup.appendChild(title);
        bandGroup.appendChild(subtitle);
        svg.appendChild(bandGroup);
      });
    }

    function renderLevelGuides() {
      Object.entries(payload.level_guides || {}).forEach(([bandKey, guides]) => {
        (guides || []).forEach((guide) => {
          const guideGroup = createSvgElement("g", { class: `level-guide level-${bandKey}` });
          const line = createSvgElement("line", {
            class: `level-line level-${bandKey}`,
            x1: guide.x,
            y1: guide.top,
            x2: guide.x,
            y2: guide.bottom,
          });
          const pill = createSvgElement("rect", {
            class: "level-pill",
            x: guide.x - 26,
            y: guide.top - 18,
            width: 52,
            height: 18,
            rx: 9,
            ry: 9,
          });
          const text = createSvgElement("text", {
            class: "level-text",
            x: guide.x,
            y: guide.top - 5,
            "text-anchor": "middle",
          });
          text.textContent = guide.label;
          guideGroup.appendChild(line);
          guideGroup.appendChild(pill);
          guideGroup.appendChild(text);
          svg.appendChild(guideGroup);
        });
      });
    }

    function renderGraph() {
      renderBands();
      renderLevelGuides();

      payload.edges.forEach((edge) => {
        const source = nodeById[edge.source];
        const target = nodeById[edge.target];
        if (!source || !target) return;
        const line = createSvgElement("line", {
          x1: source.x,
          y1: source.y,
          x2: target.x,
          y2: target.y,
          class: `edge edge-${edge.edge_type}`,
        });
        svg.appendChild(line);
        edgeElements.push({ edge, line });
      });

      payload.nodes.forEach((node) => {
        const group = createSvgElement("g", {
          class: `node ${node.node_type}`,
          transform: `translate(${node.x}, ${node.y})`,
        });
        const circle = createSvgElement("circle", {
          cx: 0,
          cy: 0,
          r: node.node_type === "supplier" ? 20 : 18,
        });
        const title = createSvgElement("title");
        title.textContent = `${node.label} (${node.entity_id})`;
        const text = createSvgElement("text", {
          x: 0,
          y: node.node_type === "supplier" ? 38 : 34,
          "text-anchor": "middle",
        });
        text.textContent = node.label;

        circle.addEventListener("click", () => {
          selectedNodeId = node.id;
          updateGraph();
        });

        group.appendChild(circle);
        group.appendChild(title);
        group.appendChild(text);
        svg.appendChild(group);
        nodeElements.set(node.id, { node, group, circle, text });
      });
    }

    function currentMonthStates() {
      return payload.scenarios[scenarioSelect.value].month_states[String(monthRange.value)] || {};
    }

    function formatNumber(value) {
      return Number(value || 0).toLocaleString("zh-CN");
    }

    function updateDetail(nodeState, node) {
      if (!node) {
        detailBox.textContent = "点击节点后，这里会展示该节点在当前月份的状态和辅助信息。";
        return;
      }
      const lines = [
        `节点: ${node.label}`,
        `类型: ${node.node_type}`,
        `层级: 第${Number(node.tier_index || 0) + 1}层`,
        `ID: ${node.entity_id}`,
        `状态: ${nodeState.status || "normal"}`,
      ];
      if (node.node_type === "material") {
        lines.push(`触发原因: ${nodeState.trigger_reason || "none"}`);
        lines.push(`未满足需求量: ${formatNumber(nodeState.unmet_demand_qty)}`);
        lines.push(`计划需求量: ${formatNumber(nodeState.planned_demand_qty)}`);
        lines.push(`月末库存量: ${formatNumber(nodeState.inventory_end_qty)}`);
      } else {
        lines.push(`供给状态: ${nodeState.supply_status || "normal"}`);
        lines.push(`供给原因: ${nodeState.supply_reason || "none"}`);
        lines.push(`需求状态: ${nodeState.demand_status || "normal"}`);
        lines.push(`需求原因: ${nodeState.demand_reason || "none"}`);
        lines.push(`中断物料数: ${formatNumber(nodeState.interrupted_material_count)}`);
        lines.push(`零需求边数: ${formatNumber(nodeState.zero_demand_edge_count)}`);
      }
      Object.entries(node.meta || {}).forEach(([key, value]) => {
        if (value === "" || value === null) return;
        lines.push(`${key}: ${typeof value === "object" ? JSON.stringify(value, null, 2) : value}`);
      });
      detailBox.textContent = lines.join("\\n");
    }

    function updateGraph() {
      const monthIndex = String(monthRange.value);
      const monthInfo = payload.months[Number(monthRange.value) - 1];
      const states = currentMonthStates();
      let interrupted = 0;
      let affected = 0;
      let normal = 0;

      monthLabel.textContent = `当前月份: 第${monthInfo.month_index}月（${monthInfo.month_label}）`;

      nodeElements.forEach((entry, nodeId) => {
        const nodeState = states[nodeId] || { status: "normal" };
        const palette = payload.status_palette[nodeState.status] || payload.status_palette.normal;
        entry.circle.setAttribute("fill", palette.fill);
        entry.circle.setAttribute("stroke", palette.stroke);
        entry.group.classList.toggle("selected", selectedNodeId === nodeId);

        if (nodeState.status === "interrupted") interrupted += 1;
        else if (nodeState.status === "affected") affected += 1;
        else normal += 1;
      });

      edgeElements.forEach(({ edge, line }) => {
        const sourceStatus = (states[edge.source] || { status: "normal" }).status;
        const targetStatus = (states[edge.target] || { status: "normal" }).status;
        const isActive = selectedNodeId
          ? edge.source === selectedNodeId || edge.target === selectedNodeId
          : sourceStatus !== "normal" || targetStatus !== "normal";
        const activeOpacity = edge.edge_type === "supply" ? "0.76" : "0.62";
        const restingOpacity = edge.edge_type === "supply" ? "0.28" : "0.18";
        line.setAttribute("opacity", isActive ? activeOpacity : restingOpacity);
      });

      metricInterrupted.textContent = formatNumber(interrupted);
      metricAffected.textContent = formatNumber(affected);
      metricNormal.textContent = formatNumber(normal);

      const comparison = comparisonByMonth[monthIndex];
      if (comparison) {
        metricRecoveredDemand.textContent = formatNumber(comparison.Recovered_Unmet_Demand_Qty);
        metricRecoveredInventory.textContent = formatNumber(comparison.Recovered_End_Inventory_Qty);
      } else {
        metricRecoveredDemand.textContent = "0";
        metricRecoveredInventory.textContent = "0";
      }

      const selectedNode = nodeById[selectedNodeId];
      updateDetail(states[selectedNodeId] || { status: "normal" }, selectedNode || null);
    }

    scenarioSelect.addEventListener("change", updateGraph);
    monthRange.addEventListener("input", updateGraph);
    renderGraph();
    updateGraph();
  </script>
</body>
</html>"""
    return (
        html.replace("__PAYLOAD_JSON__", payload_json)
        .replace("__CANVAS_WIDTH__", str(canvas_width))
        .replace("__CANVAS_HEIGHT__", str(canvas_height))
    )

def build_dashboard_visualization_payload(
    scenario_summaries: dict[str, dict],
    scenario_monthly_comparison_rows: dict[str, list[dict]],
    scenario_continuous_rows: dict[str, list[dict]],
    scenario_strategy_matrix: list[dict],
    scenario_research_tables: dict[str, dict[str, list[dict]]],
    default_scenario_key: str,
) -> dict:
    scenario_labels = {}
    for scenario_key in scenario_summaries:
        node_scope, supplier_mode = (scenario_key.split("_", maxsplit=1) + [""])[:2]
        node_scope_label = {"general": "一般节点", "critical": "关键节点"}.get(node_scope, node_scope)
        supplier_mode_label = {"supply": "供应传播", "demand": "需求传播"}.get(
            supplier_mode,
            supplier_mode,
        )
        scenario_labels[scenario_key] = f"{node_scope_label} / {supplier_mode_label}"
    return {
        "default_scenario_key": default_scenario_key,
        "scenario_keys": list(scenario_summaries.keys()),
        "scenario_labels": scenario_labels,
        "scenario_summaries": scenario_summaries,
        "scenario_monthly_comparison_rows": scenario_monthly_comparison_rows,
        "scenario_continuous_rows": scenario_continuous_rows,
        "scenario_strategy_matrix": scenario_strategy_matrix,
        "scenario_research_tables": scenario_research_tables,
    }


def build_dashboard_visualization_html(payload: dict) -> str:
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>中断传播与恢复顺序分析看板</title>
  <style>
    :root{
      --bg:#eef3f7;
      --card:#ffffff;
      --line:#d7dee6;
      --muted:#607486;
      --text:#173042;
      --baseline:#b45309;
      --strategy:#15803d;
      --accent:#1d4ed8;
      --danger:#dc2626;
    }
    body{margin:0;font-family:"Microsoft YaHei","Segoe UI",sans-serif;background:linear-gradient(180deg,#eef3f7 0%,#f8fafc 100%);color:var(--text)}
    .page{max-width:1180px;margin:0 auto;padding:20px;display:grid;gap:16px}
    .panel{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px;box-shadow:0 10px 30px rgba(26,54,93,.08)}
    .head{display:flex;justify-content:space-between;gap:16px;align-items:end;flex-wrap:wrap}
    .title{margin:0;font-size:28px}
    .subtle{margin:6px 0 0;color:var(--muted);font-size:13px;line-height:1.5}
    .cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
    .card{border:1px solid var(--line);border-radius:12px;padding:12px;background:#fbfdff}
    .card strong{display:block;margin-top:4px;font-size:18px}
    .grid{display:grid;grid-template-columns:1fr;gap:16px}
    .grid-3{display:grid;grid-template-columns:1fr;gap:16px}
    .chart-title{margin:0 0 8px;font-size:16px}
    .chart-subtle{margin:0 0 12px;color:var(--muted);font-size:12px}
    .chart-shell{border:1px solid #e7edf3;border-radius:12px;background:#fbfdff;padding:12px}
    .legend{display:flex;flex-wrap:wrap;gap:10px;margin-top:8px;font-size:12px;color:var(--muted)}
    .legend-item{display:inline-flex;align-items:center;gap:6px}
    .legend-swatch{width:12px;height:12px;border-radius:999px}
    .svg-wrap{width:100%;overflow:auto}
    svg{display:block;width:100%;height:auto}
    .axis-label{font-size:11px;fill:#6b7f90}
    .axis-line{stroke:#cbd5e1;stroke-width:1}
    .series-line{fill:none;stroke-width:2.5}
    .series-point{stroke:#fff;stroke-width:1.5}
    .heatmap{width:100%;border-collapse:collapse;font-size:12px}
    .heatmap th,.heatmap td{border:1px solid #e3ebf1;padding:6px 8px;text-align:center}
    .heatmap th:first-child,.heatmap td:first-child{text-align:left;background:#f8fafc}
    table{width:100%;border-collapse:collapse;font-size:13px}
    th,td{border-bottom:1px solid #e3ebf1;padding:8px 10px;text-align:left}
    th{background:#f7fafc}
    select{min-width:260px;padding:8px 10px;border:1px solid #cdd9e3;border-radius:10px;background:#fff}
    .metric-good{color:#166534}
    .metric-bad{color:#b91c1c}
    .step{display:inline-flex;align-items:center;gap:8px;padding:4px 10px;border-radius:999px;background:#e7f0ff;color:#1d4ed8;font-size:12px;font-weight:700;margin-bottom:8px}
    @media (max-width:900px){.cards{grid-template-columns:1fr}}
  </style>
</head>
<body>
  <div class="page">
    <section class="panel">
      <div class="head">
        <div>
          <h1 class="title">中断传播与恢复顺序分析看板</h1>
          <p class="subtle">阅读顺序按照“先看核心指标，再看时间演化，再看传播范围与业务影响，最后回到月度明细与跨场景比较”的逻辑组织，不再把所有结果并排堆在同一屏。</p>
        </div>
        <label>场景
          <select id="scenario-select"></select>
        </label>
      </div>
    </section>
    <section class="panel">
      <div class="step">场景摘要</div>
      <div class="cards">
        <div class="card">预测期物料中断<strong id="metric-material"></strong></div>
        <div class="card">预测期供应商中断<strong id="metric-supplier"></strong></div>
        <div class="card">恢复波及节点数<strong id="metric-scope"></strong></div>
        <div class="card">恢复未满足需求量<strong id="metric-demand"></strong></div>
        <div class="card">恢复期末库存<strong id="metric-inventory"></strong></div>
        <div class="card">传播历时（整月）<strong id="metric-duration"></strong></div>
        <div class="card">传播峰值中断节点<strong id="metric-peak"></strong></div>
        <div class="card">稳定化时长（整月）<strong id="metric-stabilization"></strong></div>
      </div>
    </section>
    <section class="grid-3">
      <section class="panel">
        <div class="step">步骤 1</div>
        <h2 class="chart-title">中断节点数量随时间变化</h2>
        <p class="chart-subtle">先看 `impact_severity_timeseries`，观察传播从哪个月份开始、在哪个月份达到峰值。</p>
        <div class="chart-shell">
          <div class="svg-wrap" id="interrupted-chart"></div>
          <div class="legend" id="interrupted-legend"></div>
        </div>
      </section>
      <section class="panel">
        <div class="step">步骤 2</div>
        <h2 class="chart-title">传播范围与恢复节点</h2>
        <p class="chart-subtle">再看受影响节点、新增中断节点与恢复节点，判断策略是否真正压缩了波及面。</p>
        <div class="chart-shell">
          <div class="svg-wrap" id="range-chart"></div>
          <div class="legend" id="range-legend"></div>
        </div>
      </section>
      <section class="panel">
        <div class="step">步骤 3</div>
        <h2 class="chart-title">中断影响程度</h2>
        <p class="chart-subtle">接着看未满足需求量与严重度指数，确认传播是否已经转化为真实业务损失。</p>
        <div class="chart-shell">
          <div class="svg-wrap" id="impact-chart"></div>
          <div class="legend" id="impact-legend"></div>
        </div>
      </section>
    </section>
    <section class="grid">
      <section class="panel">
        <div class="step">附录 A</div>
        <h2 class="chart-title">跨场景传播历时对比</h2>
        <p class="chart-subtle">这里改用“整月传播历时”口径，对比四类场景下 baseline 与 strategy 的持续时间。</p>
        <div class="chart-shell">
          <div class="svg-wrap" id="duration-chart"></div>
          <div class="legend" id="duration-legend"></div>
        </div>
      </section>
      <section class="panel">
        <div class="step">附录 B</div>
        <h2 class="chart-title">跨场景策略改善对比</h2>
        <p class="chart-subtle">比较传播历时缩短、稳定化缩短和累计受影响节点下降，帮助快速定位最有效的策略场景。</p>
        <div class="chart-shell">
          <div class="svg-wrap" id="effectiveness-chart"></div>
          <div class="legend" id="effectiveness-legend"></div>
        </div>
      </section>
    </section>
    <section class="panel">
      <div class="step">步骤 4</div>
      <h2 class="chart-title">传播前沿热力图</h2>
      <p class="chart-subtle">按传播通道与月份汇总传播触发次数，回溯传播链最活跃的时间窗口与关键通道。</p>
      <div id="frontier-heatmap"></div>
    </section>
    <section class="grid">
      <section class="panel">
        <div class="step">步骤 5</div>
        <h2>月度恢复对比</h2>
        <table>
          <thead>
            <tr>
              <th>月份</th>
              <th>基线中断</th>
              <th>策略中断</th>
              <th>恢复未满足需求</th>
              <th>恢复期末库存</th>
            </tr>
          </thead>
          <tbody id="monthly-body"></tbody>
        </table>
      </section>
      <section class="panel">
        <div class="step">步骤 6</div>
        <h2>连续中断对比</h2>
        <table>
          <thead>
            <tr>
              <th>节点</th>
              <th>基线最长连续中断</th>
              <th>策略最长连续中断</th>
            </tr>
          </thead>
          <tbody id="continuous-body"></tbody>
        </table>
      </section>
    </section>
    <section class="panel">
      <div class="step">附录 C</div>
      <h2>场景矩阵</h2>
      <table>
        <thead>
          <tr>
            <th>场景</th>
            <th>节点范围</th>
            <th>供应商模式</th>
            <th>恢复波及节点</th>
            <th>恢复未满足需求</th>
            <th>恢复期末库存</th>
            <th>策略最长连续中断</th>
          </tr>
        </thead>
        <tbody id="matrix-body"></tbody>
      </table>
    </section>
  </div>
  <script>
    const payload = __PAYLOAD_JSON__;
    const scenarioSelect = document.getElementById("scenario-select");
    const monthlyBody = document.getElementById("monthly-body");
    const continuousBody = document.getElementById("continuous-body");
    const matrixBody = document.getElementById("matrix-body");
    const metricMaterial = document.getElementById("metric-material");
    const metricSupplier = document.getElementById("metric-supplier");
    const metricScope = document.getElementById("metric-scope");
    const metricDemand = document.getElementById("metric-demand");
    const metricInventory = document.getElementById("metric-inventory");
    const metricDuration = document.getElementById("metric-duration");
    const metricPeak = document.getElementById("metric-peak");
    const metricStabilization = document.getElementById("metric-stabilization");

    function formatNumber(value) {
      const numeric = Number(value || 0);
      return Number.isInteger(numeric) ? numeric.toLocaleString("zh-CN") : numeric.toFixed(2);
    }

    function sortByMonth(rows) {
      return [...rows].sort((left, right) => Number(left.Month_Index || 0) - Number(right.Month_Index || 0));
    }

    function buildLegend(targetId, series) {
      const legend = document.getElementById(targetId);
      legend.innerHTML = "";
      series.forEach((item) => {
        const wrapper = document.createElement("span");
        wrapper.className = "legend-item";
        wrapper.innerHTML = `<span class="legend-swatch" style="background:${item.color}"></span><span>${item.label}</span>`;
        legend.appendChild(wrapper);
      });
    }

    function renderLineChart(targetId, series, labels, yLabel) {
      const width = 560;
      const height = 280;
      const padding = { top: 16, right: 18, bottom: 42, left: 42 };
      const chartWidth = width - padding.left - padding.right;
      const chartHeight = height - padding.top - padding.bottom;
      const values = series.flatMap((item) => item.values);
      const maxValue = Math.max(...values, 1);
      const xStep = labels.length > 1 ? chartWidth / (labels.length - 1) : chartWidth;
      const y = (value) => padding.top + chartHeight - (value / maxValue) * chartHeight;
      const x = (index) => padding.left + index * xStep;
      const gridLines = Array.from({ length: 5 }, (_, index) => maxValue * index / 4);
      const html = `
        <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
          ${gridLines.map((value) => `
            <line class="axis-line" x1="${padding.left}" y1="${y(value)}" x2="${width - padding.right}" y2="${y(value)}"></line>
            <text class="axis-label" x="${padding.left - 8}" y="${y(value) + 4}" text-anchor="end">${formatNumber(value)}</text>
          `).join("")}
          <line class="axis-line" x1="${padding.left}" y1="${padding.top}" x2="${padding.left}" y2="${height - padding.bottom}"></line>
          <line class="axis-line" x1="${padding.left}" y1="${height - padding.bottom}" x2="${width - padding.right}" y2="${height - padding.bottom}"></line>
          ${labels.map((label, index) => `
            <text class="axis-label" x="${x(index)}" y="${height - padding.bottom + 18}" text-anchor="middle">${label}</text>
          `).join("")}
          <text class="axis-label" x="${padding.left}" y="${padding.top - 2}">${yLabel}</text>
          ${series.map((item) => {
            const points = item.values.map((value, index) => `${x(index)},${y(value)}`).join(" ");
            return `
              <polyline class="series-line" stroke="${item.color}" points="${points}"></polyline>
              ${item.values.map((value, index) => `
                <circle class="series-point" cx="${x(index)}" cy="${y(value)}" r="3.5" fill="${item.color}"></circle>
              `).join("")}
            `;
          }).join("")}
        </svg>
      `;
      document.getElementById(targetId).innerHTML = html;
    }

    function renderGroupedBarChart(targetId, categoryLabels, series, yLabel) {
      const width = 560;
      const height = 280;
      const padding = { top: 16, right: 18, bottom: 54, left: 42 };
      const chartWidth = width - padding.left - padding.right;
      const chartHeight = height - padding.top - padding.bottom;
      const categoryWidth = chartWidth / Math.max(categoryLabels.length, 1);
      const values = series.flatMap((item) => item.values);
      const minValue = Math.min(...values, 0);
      const maxValue = Math.max(...values, 1);
      const span = Math.max(maxValue - minValue, 1);
      const y = (value) => padding.top + chartHeight - ((value - minValue) / span) * chartHeight;
      const zeroY = y(0);
      const barWidth = Math.max(12, (categoryWidth - 18) / Math.max(series.length, 1));
      const gridLines = Array.from({ length: 5 }, (_, index) => minValue + (span * index / 4));
      const html = `
        <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
          ${gridLines.map((value) => `
            <line class="axis-line" x1="${padding.left}" y1="${y(value)}" x2="${width - padding.right}" y2="${y(value)}"></line>
            <text class="axis-label" x="${padding.left - 8}" y="${y(value) + 4}" text-anchor="end">${formatNumber(value)}</text>
          `).join("")}
          <line class="axis-line" x1="${padding.left}" y1="${padding.top}" x2="${padding.left}" y2="${height - padding.bottom}"></line>
          <line class="axis-line" x1="${padding.left}" y1="${zeroY}" x2="${width - padding.right}" y2="${zeroY}"></line>
          <text class="axis-label" x="${padding.left}" y="${padding.top - 2}">${yLabel}</text>
          ${categoryLabels.map((label, categoryIndex) => `
            <text class="axis-label" x="${padding.left + categoryWidth * categoryIndex + categoryWidth / 2}" y="${height - padding.bottom + 20}" text-anchor="middle">${label}</text>
          `).join("")}
          ${series.map((item, seriesIndex) => item.values.map((value, categoryIndex) => {
            const x = padding.left + categoryWidth * categoryIndex + 10 + seriesIndex * barWidth;
            const yValue = value >= 0 ? y(value) : zeroY;
            const barHeight = Math.abs(y(value) - zeroY);
            return `
              <rect x="${x}" y="${yValue}" width="${barWidth - 4}" height="${barHeight}" rx="3" fill="${item.color}"></rect>
            `;
          }).join("")).join("")}
        </svg>
      `;
      document.getElementById(targetId).innerHTML = html;
    }

    function collectResearchRows(scenarioKey, tableName, runType = null) {
      const rows = (payload.scenario_research_tables[scenarioKey] || {})[tableName] || [];
      if (!runType) {
        return rows;
      }
      return rows.filter((row) => row.Run_Type === runType);
    }

    function scenarioPaperData(scenarioKey) {
      const baselineSeverity = sortByMonth(collectResearchRows(scenarioKey, "impact_severity_timeseries", "baseline"));
      const strategySeverity = sortByMonth(collectResearchRows(scenarioKey, "impact_severity_timeseries", "strategy"));
      const episodeRows = collectResearchRows(scenarioKey, "propagation_episode_summary");
      const baselineEpisode = episodeRows.find((row) => row.Run_Type === "baseline" && row.Episode_Level === "overall") || {};
      const strategyEpisode = episodeRows.find((row) => row.Run_Type === "strategy" && row.Episode_Level === "overall") || {};
      const researchTables = payload.scenario_research_tables[scenarioKey] || {};
      const effectiveness = (researchTables.strategy_effectiveness_summary || [])[0] || {};
      const frontierRows = collectResearchRows(scenarioKey, "propagation_edge_event_log");
      return { baselineSeverity, strategySeverity, baselineEpisode, strategyEpisode, effectiveness, frontierRows };
    }

    function renderMatrix() {
      matrixBody.innerHTML = "";
      payload.scenario_strategy_matrix.forEach((row) => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${payload.scenario_labels[row.Scenario_Key] || row.Scenario_Key}</td>
          <td>${row.Node_Scope === "critical" ? "关键节点" : "一般节点"}</td>
          <td>${row.Supplier_Mode === "demand" ? "需求传播" : "供应传播"}</td>
          <td>${formatNumber((row.Forecast_Scope_Node_Count_Baseline || 0) - (row.Forecast_Scope_Node_Count_Strategy || 0))}</td>
          <td>${formatNumber((row.Forecast_Unmet_Demand_Qty_Baseline || 0) - (row.Forecast_Unmet_Demand_Qty_Strategy || 0))}</td>
          <td>${formatNumber((row.Forecast_End_Inventory_Qty_Strategy || 0) - (row.Forecast_End_Inventory_Qty_Baseline || 0))}</td>
          <td>${formatNumber(row.Max_Continuous_Interrupted_Months_Strategy || 0)}</td>`;
        matrixBody.appendChild(tr);
      });
    }

    function renderInterruptedChart(data) {
      const labels = data.baselineSeverity.map((row) => row.Month_Label);
      const series = [
        { label: "Baseline 物料中断", color: "#b91c1c", values: data.baselineSeverity.map((row) => Number(row.Interrupted_Material_Count || 0)) },
        { label: "Baseline 供应商中断", color: "#ea580c", values: data.baselineSeverity.map((row) => Number(row.Interrupted_Supplier_Count || 0)) },
        { label: "Baseline 总中断", color: "#7c2d12", values: data.baselineSeverity.map((row) => Number(row.Interrupted_Node_Count || 0)) },
        { label: "Strategy 物料中断", color: "#16a34a", values: data.strategySeverity.map((row) => Number(row.Interrupted_Material_Count || 0)) },
        { label: "Strategy 供应商中断", color: "#0f766e", values: data.strategySeverity.map((row) => Number(row.Interrupted_Supplier_Count || 0)) },
        { label: "Strategy 总中断", color: "#166534", values: data.strategySeverity.map((row) => Number(row.Interrupted_Node_Count || 0)) },
      ];
      renderLineChart("interrupted-chart", series, labels, "中断节点数");
      buildLegend("interrupted-legend", series);
    }

    function renderRangeChart(data) {
      const labels = data.baselineSeverity.map((row) => row.Month_Label);
      const series = [
        { label: "Baseline 受影响节点", color: "#1d4ed8", values: data.baselineSeverity.map((row) => Number(row.Affected_Node_Count || 0)) },
        { label: "Strategy 受影响节点", color: "#059669", values: data.strategySeverity.map((row) => Number(row.Affected_Node_Count || 0)) },
        { label: "Baseline 新增中断", color: "#dc2626", values: data.baselineSeverity.map((row) => Number(row.New_Interrupted_Node_Count || 0)) },
        { label: "Strategy 新增中断", color: "#16a34a", values: data.strategySeverity.map((row) => Number(row.New_Interrupted_Node_Count || 0)) },
        { label: "Baseline 恢复节点", color: "#7c3aed", values: data.baselineSeverity.map((row) => Number(row.Recovered_Node_Count || 0)) },
        { label: "Strategy 恢复节点", color: "#0ea5e9", values: data.strategySeverity.map((row) => Number(row.Recovered_Node_Count || 0)) },
      ];
      renderLineChart("range-chart", series, labels, "节点数");
      buildLegend("range-legend", series);
    }

    function renderImpactChart(data) {
      const labels = data.baselineSeverity.map((row) => row.Month_Label);
      const series = [
        { label: "Baseline 未满足需求", color: "#c2410c", values: data.baselineSeverity.map((row) => Number(row.Unmet_Demand_Qty || 0)) },
        { label: "Strategy 未满足需求", color: "#15803d", values: data.strategySeverity.map((row) => Number(row.Unmet_Demand_Qty || 0)) },
        { label: "Baseline 严重度指数", color: "#1d4ed8", values: data.baselineSeverity.map((row) => Number(row.Severity_Index || 0)) },
        { label: "Strategy 严重度指数", color: "#7c3aed", values: data.strategySeverity.map((row) => Number(row.Severity_Index || 0)) },
      ];
      renderLineChart("impact-chart", series, labels, "影响值 / 指数");
      buildLegend("impact-legend", series);
    }

    function renderDurationChart() {
      const labels = payload.scenario_keys.map((scenarioKey) => payload.scenario_labels[scenarioKey] || scenarioKey);
      const effectivenessRows = payload.scenario_keys.map((scenarioKey) => ((payload.scenario_research_tables[scenarioKey] || {}).strategy_effectiveness_summary || [])[0] || {});
      const series = [
        { label: "基线传播历时（月）", color: "#b45309", values: effectivenessRows.map((row) => Number(row.Baseline_Propagation_Duration_Months || 0)) },
        { label: "策略传播历时（月）", color: "#15803d", values: effectivenessRows.map((row) => Number(row.Strategy_Propagation_Duration_Months || 0)) },
      ];
      renderGroupedBarChart("duration-chart", labels, series, "月份数");
      buildLegend("duration-legend", series);
    }

    function renderEffectivenessChart() {
      const labels = payload.scenario_keys.map((scenarioKey) => payload.scenario_labels[scenarioKey] || scenarioKey);
      const effectivenessRows = payload.scenario_keys.map((scenarioKey) => ((payload.scenario_research_tables[scenarioKey] || {}).strategy_effectiveness_summary || [])[0] || {});
      const series = [
        { label: "传播历时缩短（月）", color: "#1d4ed8", values: effectivenessRows.map((row) => Number(row.Propagation_Duration_Months_Reduction || 0)) },
        { label: "稳定化时长缩短（月）", color: "#0f766e", values: effectivenessRows.map((row) => Number(row.Time_To_Stabilization_Months_Reduction || 0)) },
        { label: "累计受影响节点下降", color: "#7c3aed", values: effectivenessRows.map((row) => Number(row.Cumulative_Affected_Node_Reduction || 0)) },
      ];
      renderGroupedBarChart("effectiveness-chart", labels, series, "改善量");
      buildLegend("effectiveness-legend", series);
    }

    function renderFrontierHeatmap(scenarioKey) {
      const rows = collectResearchRows(scenarioKey, "propagation_edge_event_log");
      const months = [...new Set(rows.map((row) => row.Month_Label))];
      const channelRows = [...new Set(rows.map((row) => `${row.Run_Type}:${row.Propagation_Channel}`))];
      const counts = {};
      rows.forEach((row) => {
        const key = `${row.Run_Type}:${row.Propagation_Channel}::${row.Month_Label}`;
        counts[key] = (counts[key] || 0) + 1;
      });
      const maxCount = Math.max(...Object.values(counts), 1);
      const html = `
        <table class="heatmap">
          <thead>
            <tr>
              <th>传播通道</th>
              ${months.map((month) => `<th>${month}</th>`).join("")}
            </tr>
          </thead>
          <tbody>
            ${channelRows.map((channelKey) => `
              <tr>
                <td>${channelKey}</td>
                ${months.map((month) => {
                  const value = counts[`${channelKey}::${month}`] || 0;
                  const alpha = value > 0 ? (0.18 + (value / maxCount) * 0.72) : 0.06;
                  return `<td style="background:rgba(29,78,216,${alpha})">${value}</td>`;
                }).join("")}
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;
      document.getElementById("frontier-heatmap").innerHTML = html;
    }

    function renderScenario() {
      const scenarioKey = scenarioSelect.value;
      const summary = payload.scenario_summaries[scenarioKey] || {};
      const monthlyRows = payload.scenario_monthly_comparison_rows[scenarioKey] || [];
      const continuousRows = payload.scenario_continuous_rows[scenarioKey] || [];
      const paperData = scenarioPaperData(scenarioKey);

      metricMaterial.textContent = `${formatNumber(summary.forecast_material_interruption_rows_baseline)} -> ${formatNumber(summary.forecast_material_interruption_rows_strategy)}`;
      metricSupplier.textContent = `${formatNumber(summary.forecast_supplier_interruption_rows_baseline)} -> ${formatNumber(summary.forecast_supplier_interruption_rows_strategy)}`;
      metricScope.textContent = formatNumber(summary.forecast_recovered_scope_node_count);
      metricDemand.textContent = formatNumber(summary.forecast_recovered_unmet_demand_qty);
      metricInventory.textContent = formatNumber(summary.forecast_recovered_end_inventory_qty);
      metricDuration.textContent = `${formatNumber(paperData.effectiveness.Baseline_Propagation_Duration_Months || 0)} -> ${formatNumber(paperData.effectiveness.Strategy_Propagation_Duration_Months || 0)}`;
      metricPeak.textContent = `${formatNumber(paperData.baselineEpisode.Peak_Interrupted_Node_Count || 0)} -> ${formatNumber(paperData.strategyEpisode.Peak_Interrupted_Node_Count || 0)}`;
      metricStabilization.textContent = `${formatNumber(paperData.effectiveness.Baseline_Time_To_Stabilization_Months || 0)} -> ${formatNumber(paperData.effectiveness.Strategy_Time_To_Stabilization_Months || 0)}`;

      renderInterruptedChart(paperData);
      renderRangeChart(paperData);
      renderImpactChart(paperData);
      renderFrontierHeatmap(scenarioKey);

      monthlyBody.innerHTML = "";
      monthlyRows.forEach((row) => {
        const interruptedBaseline = (row.Baseline_Material_Interrupted_Count || 0) + (row.Baseline_Supplier_Interrupted_Count || 0);
        const interruptedStrategy = (row.Strategy_Material_Interrupted_Count || 0) + (row.Strategy_Supplier_Interrupted_Count || 0);
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${row.Month_Label || row.Month_Index}</td>
          <td>${formatNumber(interruptedBaseline)}</td>
          <td>${formatNumber(interruptedStrategy)}</td>
          <td>${formatNumber(row.Recovered_Unmet_Demand_Qty || 0)}</td>
          <td>${formatNumber(row.Recovered_End_Inventory_Qty || 0)}</td>`;
        monthlyBody.appendChild(tr);
      });

      continuousBody.innerHTML = "";
      continuousRows.slice(0, 16).forEach((row) => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${row.Node_Label || row.Node_ID}</td>
          <td>${formatNumber(row.Baseline_Max_Continuous_Interrupted_Months || 0)}</td>
          <td>${formatNumber(row.Strategy_Max_Continuous_Interrupted_Months || 0)}</td>`;
        continuousBody.appendChild(tr);
      });
    }

    payload.scenario_keys.forEach((scenarioKey) => {
      const option = document.createElement("option");
      option.value = scenarioKey;
      option.textContent = payload.scenario_labels[scenarioKey] || scenarioKey;
      scenarioSelect.appendChild(option);
    });
    scenarioSelect.value = payload.default_scenario_key;
    scenarioSelect.addEventListener("change", renderScenario);
    renderMatrix();
    renderDurationChart();
    renderEffectivenessChart();
    renderScenario();
  </script>
</body>
</html>
"""
    return html.replace("__PAYLOAD_JSON__", payload_json)
