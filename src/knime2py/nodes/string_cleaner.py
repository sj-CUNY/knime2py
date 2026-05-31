"""
knime2py node handler: String Cleaner
Factory: org.knime.base.node.preproc.stringcleaner.StringCleanerNodeFactory

Place this file at:
  src/knime2py/nodes/string_cleaner.py

knime2py auto-discovers it via FACTORY + handle().
"""

from __future__ import annotations

import re as _re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from lxml import etree as ET

from ..xml_utils import XML_PARSER
from .node_utils import collect_module_imports, normalize_in_ports, split_out_imports


FACTORY = "org.knime.base.node.preproc.stringcleaner.StringCleanerNodeFactory"

HUB_URL = (
    "https://hub.knime.com/knime/extensions/org.knime.base/latest/"
    "org.knime.base.node.preproc.stringcleaner.StringCleanerNodeFactory"
)

_KNIME_ENC = {"%%00010": " ", "%%00009": " ", "%%00000": ""}


def _clean(s: str) -> str:
    for k, v in _KNIME_ENC.items():
        s = s.replace(k, v)
    return s.strip()


@dataclass
class StringCleanerSettings:
    columns: List[str] = field(default_factory=list)
    remove_leading_ws: bool = False
    remove_trailing_ws: bool = False
    remove_duplicate_ws: bool = False
    remove_all_ws: bool = False
    remove_custom_chars: str = ""
    remove_numbers: bool = False
    remove_punctuation: bool = False
    remove_non_ascii: bool = False
    remove_non_printable: bool = False
    replace_linebreak: str = "KEEP"
    replace_special_ws: str = "REPLACE_WITH_STANDARDSPACE"
    change_casing: str = "NO"
    output_mode: str = "REPLACE"
    output_suffix: str = " (Cleaned)"


def _bool(val: Optional[str]) -> bool:
    return str(val or "").strip().lower() in {"true", "1", "yes"}


def _parse(node_dir: Optional[Path]) -> StringCleanerSettings:
    s = StringCleanerSettings()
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

        # Selected columns
        cols_cfg = _config(model, "columnsToClean")
        if cols_cfg is not None:
            sel_list = cols_cfg.xpath(".//*[local-name()='config' and @key='manuallySelected']")
            if sel_list:
                s.columns = [
                    _clean(n.get("value", ""))
                    for n in sel_list[0].xpath("./*[local-name()='entry']")
                    if n.get("key", "").isdigit() and n.get("isnull") != "true"
                ]

        s.remove_leading_ws   = _bool(_entry(model, "removeLeadingWhitespace"))
        s.remove_trailing_ws  = _bool(_entry(model, "removeTrailingWhitespace"))
        s.remove_duplicate_ws = _bool(_entry(model, "removeDuplicateWhitespace"))
        s.remove_all_ws       = _bool(_entry(model, "removeAllWhitespace"))
        s.remove_numbers      = _bool(_entry(model, "removeNumbers"))
        s.remove_punctuation  = _bool(_entry(model, "removePunctuation"))
        s.remove_non_ascii    = _bool(_entry(model, "removeNonASCII"))
        s.remove_non_printable= _bool(_entry(model, "removeNonPrintableChars"))
        s.replace_linebreak   = _entry(model, "replaceLinebreakStrategy") or "KEEP"
        s.replace_special_ws  = _entry(model, "replaceSpecialWhitespaceStrategy") or "REPLACE_WITH_STANDARDSPACE"
        s.change_casing       = _entry(model, "changeCasing") or "NO"
        s.output_mode         = _entry(model, "output") or "REPLACE"
        s.output_suffix       = _entry(model, "outputSuffix") or " (Cleaned)"

        custom = _entry(model, "removeCustomCharactersString") or ""
        s.remove_custom_chars = _clean(custom).strip('"').strip("'")

    except Exception:
        pass
    return s


def _build_chain(s: StringCleanerSettings) -> List[str]:
    ops = []
    if s.replace_special_ws == "REPLACE_WITH_STANDARDSPACE":
        ops.append(".str.replace(r'[\\xa0\\u2000-\\u200b\\u202f\\u205f\\u3000]', ' ', regex=True)")
    if s.replace_linebreak == "REMOVE":
        ops.append(".str.replace(r'[\\r\\n]', '', regex=True)")
    elif s.replace_linebreak == "REPLACE_WITH_SPACE":
        ops.append(".str.replace(r'[\\r\\n]', ' ', regex=True)")
    if s.remove_non_printable:
        ops.append(".str.replace(r'[\\x00-\\x1f\\x7f-\\x9f]', '', regex=True)")
    if s.remove_non_ascii:
        ops.append(".str.encode('ascii', errors='ignore').str.decode('ascii')")
    if s.remove_numbers:
        ops.append(".str.replace(r'\\d', '', regex=True)")
    if s.remove_punctuation:
        ops.append(".str.replace(r'[^\\w\\s]', '', regex=True)")
    if s.remove_custom_chars:
        ops.append(f".str.replace({repr(s.remove_custom_chars)}, '', regex=False)")
    if s.remove_all_ws:
        ops.append(".str.replace(r'\\s+', '', regex=True)")
    else:
        if s.remove_duplicate_ws:
            ops.append(".str.replace(r'\\s+', ' ', regex=True)")
        if s.remove_leading_ws and s.remove_trailing_ws:
            ops.append(".str.strip()")
        elif s.remove_leading_ws:
            ops.append(".str.lstrip()")
        elif s.remove_trailing_ws:
            ops.append(".str.rstrip()")
    casing_map = {
        "UPPERCASE": ".str.upper()",
        "LOWERCASE": ".str.lower()",
        "CAPITALIZE": ".str.capitalize()",
        "TITLECASE": ".str.title()",
    }
    if s.change_casing in casing_map:
        ops.append(casing_map[s.change_casing])
    return ops


def generate_imports() -> List[str]:
    return ["import pandas as pd"]


def generate_py_body(
    node_id: str,
    node_dir: Optional[str],
    in_ports: List[tuple],
    out_ports: Optional[List[str]] = None,
) -> List[str]:
    s = _parse(Path(node_dir) if node_dir else None)
    src_id, src_port = normalize_in_ports(in_ports)[0] if in_ports else ("UNKNOWN", "1")
    out_port = (out_ports or ["1"])[0]
    chain = "".join(_build_chain(s))
    # Final strip of any surviving KNIME encoding artifacts
    for _k, _v in {"%%00010": " ", "%%00009": " ", "%%00000": ""}.items():
        chain = chain.replace(_k, _v)
    chain = chain.strip()

    lines: List[str] = [
        f"# {HUB_URL}",
        f"df = context['{src_id}:{src_port}']  # input table",
        f"# String Cleaner: {len(s.columns)} columns",
        f"out_df = df.copy()",
    ]

    _enc = {"%%00010": " ", "%%00009": " ", "%%00000": ""}

    def _scrub(s: str) -> str:
        for k, v in _enc.items():
            s = s.replace(k, v)
        return s.strip()

    for col in s.columns:
        col = _scrub(col)
        if s.output_mode == "REPLACE":
            lines.append(f"out_df[{repr(col)}] = df[{repr(col)}]{chain}")
        else:
            new_col = _scrub(col + s.output_suffix)
            lines.append(f"out_df[{repr(new_col)}] = df[{repr(col)}]{chain}")

    lines.append(f"context['{node_id}:{out_port}'] = out_df")
    return lines


def get_name() -> str:
    return "String Cleaner"


def handle(ntype, nid, npath, incoming, outgoing):
    explicit_imports = collect_module_imports(generate_imports)
    in_ports  = [(str(src_id), str(getattr(e, "source_port", "") or "1")) for src_id, e in (incoming or [])]
    out_ports = [str(getattr(e, "source_port", "") or "1") for _, e in (outgoing or [])] or ["1"]
    node_lines = generate_py_body(nid, npath, in_ports, out_ports)
    found_imports, body = split_out_imports(node_lines)
    imports = sorted(set(explicit_imports) | set(found_imports))
    return imports, body
