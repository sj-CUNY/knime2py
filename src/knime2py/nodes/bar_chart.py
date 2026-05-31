"""
knime2py node handler: Bar Chart
Factory: org.knime.base.views.node.barchart.BarChartNodeFactory

Place this file at:
  src/knime2py/nodes/bar_chart.py

knime2py auto-discovers it via FACTORY + handle().
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from lxml import etree as ET

from ..xml_utils import XML_PARSER
from .node_utils import collect_module_imports, normalize_in_ports, split_out_imports


FACTORY = "org.knime.base.views.node.barchart.BarChartNodeFactory"

HUB_URL = (
    "https://hub.knime.com/knime/extensions/org.knime.base.views/latest/"
    "org.knime.base.views.node.barchart.BarChartNodeFactory"
)

_AGG_MAP = {
    "AVG": "mean", "MEAN": "mean", "SUM": "sum",
    "COUNT": "count", "MIN": "min", "MAX": "max", "MEDIAN": "median",
}

_KNIME_ENC = {"%%00010": " ", "%%00009": " ", "%%00000": ""}


def _clean(s: str) -> str:
    for k, v in _KNIME_ENC.items():
        s = s.replace(k, v)
    return s.strip()


@dataclass
class BarChartSettings:
    category_col: str = ""
    agg_method: str = "AVG"
    value_cols: List[str] = field(default_factory=list)
    title: str = "Bar Chart"
    direction: str = "VERTICAL"
    width: int = 800
    height: int = 600


def _parse(node_dir: Optional[Path]) -> BarChartSettings:
    s = BarChartSettings()
    if not node_dir:
        return s
    p = Path(node_dir) / "settings.xml"
    if not p.exists():
        return s
    try:
        root = ET.parse(str(p), parser=XML_PARSER).getroot()

        def _entry(el, key):
            nodes = el.xpath(f".//*[local-name()='entry' and @key='{key}']")
            if not nodes:
                return None
            n = nodes[0]
            return None if n.get("isnull") == "true" else n.get("value")

        def _config(el, key):
            nodes = el.xpath(f"./*[local-name()='config' and @key='{key}']")
            return nodes[0] if nodes else None

        model = _config(root, "model")
        if model is None:
            return s

        s.category_col = _clean(
            _entry(model, "categoryColumnV3") or
            _entry(model, "categoryColumn") or ""
        )
        s.agg_method = _entry(model, "aggregationMethod") or "AVG"
        s.width      = int(_entry(model, "width") or 800)
        s.height     = int(_entry(model, "height") or 600)

        view = _config(root, "view")
        if view is not None:
            s.title     = _entry(view, "title") or "Bar Chart"
            s.direction = _entry(view, "direction") or "VERTICAL"

        freq = _config(model, "frequencyColumnsV2") or _config(model, "frequencyColumns")
        if freq is not None:
            sel_list = freq.xpath(".//*[local-name()='config' and @key='manuallySelected']")
            if sel_list:
                s.value_cols = [
                    _clean(n.get("value", ""))
                    for n in sel_list[0].xpath("./*[local-name()='entry']")
                    if n.get("key", "").isdigit() and n.get("isnull") != "true"
                ]
    except Exception:
        pass
    return s


def generate_imports() -> List[str]:
    return ["import matplotlib.pyplot as plt", "import pandas as pd"]


def generate_py_body(
    node_id: str,
    node_dir: Optional[str],
    in_ports: List[tuple],
    out_ports: Optional[List[str]] = None,
) -> List[str]:
    s = _parse(Path(node_dir) if node_dir else None)
    src_id, src_port = normalize_in_ports(in_ports)[0] if in_ports else ("UNKNOWN", "1")

    py_agg     = _AGG_MAP.get(s.agg_method.upper(), "mean")
    kind       = "barh" if s.direction == "HORIZONTAL" else "bar"
    width_in   = round(s.width / 100, 1)
    height_in  = round(s.height / 100, 1)
    fig_var    = f"fig_{node_id}"
    ax_var     = f"ax_{node_id}"

    lines: List[str] = [
        f"# {HUB_URL}",
        f"df = context['{src_id}:{src_port}']  # input table",
        f"# Bar Chart — category: {repr(s.category_col)}, aggregation: {s.agg_method}",
        f"{fig_var}, {ax_var} = plt.subplots(figsize=({width_in}, {height_in}))",
    ]

    if s.value_cols:
        lines += [
            f"_val_cols_{node_id} = {repr(s.value_cols)}",
            f"(",
            f"    df",
            f"    .groupby({repr(s.category_col)})[_val_cols_{node_id}]",
            f"    .{py_agg}()",
            f"    .plot(kind={repr(kind)}, ax={ax_var})",
            f")",
        ]
    else:
        lines.append(
            f"df.groupby({repr(s.category_col)}).{py_agg}(numeric_only=True)"
            f".plot(kind={repr(kind)}, ax={ax_var})"
        )

    lines += [
        f"{ax_var}.set_title({repr(s.title)})",
        f"{ax_var}.set_xlabel({repr(s.category_col)})",
        f"{ax_var}.set_ylabel({repr(s.agg_method)})",
        "plt.xticks(rotation=45, ha='right')",
        "plt.tight_layout()",
        "plt.show()",
    ]
    return lines


def get_name() -> str:
    return "Bar Chart"


def handle(ntype, nid, npath, incoming, outgoing):
    explicit_imports = collect_module_imports(generate_imports)
    in_ports  = [(str(src_id), str(getattr(e, "source_port", "") or "1")) for src_id, e in (incoming or [])]
    out_ports = [str(getattr(e, "source_port", "") or "1") for _, e in (outgoing or [])] or ["1"]
    node_lines = generate_py_body(nid, npath, in_ports, out_ports)
    found_imports, body = split_out_imports(node_lines)
    imports = sorted(set(explicit_imports) | set(found_imports))
    return imports, body
