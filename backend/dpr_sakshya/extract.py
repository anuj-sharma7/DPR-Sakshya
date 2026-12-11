"""Structured field extraction from ingested DPR PDFs with page-level provenance."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .ingest import ExtractedTable, IngestedDocument, ProvenanceValue
from .normalise import (
    ChainageResult,
    normalise_term,
    parse_chainage,
    parse_indian_number,
    parse_length_to_metres,
    parse_thickness_to_mm,
)


@dataclass
class StructureRecord:
    """A structure row extracted from a schedule or report table."""

    document: str
    doc_type: str
    page: int
    raw_row: str
    structure_id: Optional[ProvenanceValue] = None
    structure_type: Optional[ProvenanceValue] = None
    chainage: Optional[ProvenanceValue] = None
    chainage_parsed: Optional[ChainageResult] = None
    span_m: Optional[ProvenanceValue] = None
    width_m: Optional[ProvenanceValue] = None
    length_m: Optional[ProvenanceValue] = None
    sr_no: Optional[ProvenanceValue] = None
    is_total_row: bool = False
    unit_tokens: list[str] = field(default_factory=list)


@dataclass
class SegmentRecord:
    """A highway segment row (no structure ID; identity = type + chainage)."""

    document: str
    doc_type: str
    page: int
    raw_row: str
    table_title: str = ""
    sr_no: Optional[ProvenanceValue] = None
    from_ch: Optional[ProvenanceValue] = None
    from_parsed: Optional[ChainageResult] = None
    to_ch: Optional[ProvenanceValue] = None
    to_parsed: Optional[ChainageResult] = None
    stated_length_m: Optional[ProvenanceValue] = None
    lhs_width_m: Optional[ProvenanceValue] = None
    rhs_width_m: Optional[ProvenanceValue] = None
    total_width_m: Optional[ProvenanceValue] = None
    tcs_type: Optional[ProvenanceValue] = None
    row_width_m: Optional[ProvenanceValue] = None
    design_speed_kmph: Optional[ProvenanceValue] = None
    service_road_present: Optional[bool] = None
    is_total_row: bool = False


@dataclass
class CountSummaryItem:
    """A summary count or stated total for a structure/item category."""

    category: str
    count: ProvenanceValue
    source_kind: str  # "summary_table" | "narrative" | "total_row"


@dataclass
class ExtractedBundle:
    """All structured records and parameters extracted from one or more documents."""

    documents: list[IngestedDocument] = field(default_factory=list)
    structures: list[StructureRecord] = field(default_factory=list)
    segments: list[SegmentRecord] = field(default_factory=list)
    count_summaries: list[CountSummaryItem] = field(default_factory=list)
    parameters: dict[str, list[ProvenanceValue]] = field(default_factory=dict)
    empty_tables: list[ProvenanceValue] = field(default_factory=list)
    narrative_claims: list[dict] = field(default_factory=list)
    total_rows_checked: int = 0

    def add_param(self, key: str, pv: ProvenanceValue) -> None:
        self.parameters.setdefault(key, []).append(pv)


def _norm_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", h.lower()).strip()


def _find_col(headers: list[str], candidates: tuple[str, ...]) -> Optional[int]:
    normed = [_norm_header(h) for h in headers]
    for cand in candidates:
        for idx, h in enumerate(normed):
            if cand == h or cand in h.split() or cand in h:
                return idx
    return None


def _is_structure_table(headers: list[str]) -> bool:
    normed = " ".join(_norm_header(h) for h in headers)
    has_struct_col = any(
        k in normed for k in ("structure id", "str id", "struct id", "structure type", "type of structure", "culvert", "bridge")
    )
    has_ch = "chainage" in normed or "ch" in normed.split()
    return has_struct_col or (has_ch and any(k in normed for k in ("span", "type", "structure")))


def _is_segment_table(headers: list[str]) -> bool:
    normed = " ".join(_norm_header(h) for h in headers)
    has_from_to = ("from" in normed and "to" in normed) or ("start" in normed and "end" in normed)
    return has_from_to


def _extract_structure_row(
    table: ExtractedTable, row: list[str], raw_row: str, doc_type: str
) -> Optional[StructureRecord]:
    headers = table.headers
    col_sr = _find_col(headers, ("sr no", "sl no", "s no", "sr"))
    col_id = _find_col(headers, ("structure id", "str id", "struct id", "id"))
    col_type = _find_col(headers, ("structure type", "type of structure", "type", "category"))
    col_ch = _find_col(headers, ("chainage", "ch", "location"))
    col_span = _find_col(headers, ("span", "vent", "opening"))
    col_width = _find_col(headers, ("width", "overall width", "deck width"))
    col_len = _find_col(headers, ("length",))

    joined_lower = raw_row.lower()
    is_total = any(tok in joined_lower for tok in ("total", "grand total", "sub total"))

    def _cell(idx: Optional[int]) -> str:
        if idx is None or idx >= len(row):
            return ""
        return row[idx].strip()

    rec = StructureRecord(
        document=table.document,
        doc_type=doc_type,
        page=table.page,
        raw_row=raw_row,
        is_total_row=is_total,
    )

    if col_sr is not None and _cell(col_sr):
        num = parse_indian_number(_cell(col_sr))
        rec.sr_no = ProvenanceValue(
            int(num) if num is not None else _cell(col_sr),
            table.document,
            table.page,
            raw_row,
            0.95 if num is not None else 0.7,
        )

    if col_id is not None and _cell(col_id):
        val = _cell(col_id)
        if not is_total:
            rec.structure_id = ProvenanceValue(val.upper(), table.document, table.page, raw_row, 0.98)

    if col_type is not None and _cell(col_type):
        raw_t = _cell(col_type)
        norm_t = normalise_term(raw_t, context="structure")
        rec.structure_type = ProvenanceValue(norm_t, table.document, table.page, raw_row, 0.95)

    if col_ch is not None and _cell(col_ch):
        ch_raw = _cell(col_ch)
        ch_res = parse_chainage(ch_raw)
        rec.chainage_parsed = ch_res
        rec.chainage = ProvenanceValue(
            ch_res.metres if ch_res.is_valid else ch_raw,
            table.document,
            table.page,
            raw_row,
            0.95 if ch_res.is_valid and not ch_res.is_anomalous else 0.6,
        )

    # Check header unit hints
    span_default_unit = "mm" if (col_span is not None and "(mm)" in headers[col_span].lower()) else "m"
    width_default_unit = "mm" if (col_width is not None and "(mm)" in headers[col_width].lower()) else "m"

    if col_span is not None and _cell(col_span):
        uv = parse_length_to_metres(_cell(col_span), default_unit=span_default_unit)
        if uv.original_unit:
            rec.unit_tokens.append(f"span:{uv.original_unit}")
        rec.span_m = ProvenanceValue(
            uv.value_in_base,
            table.document,
            table.page,
            raw_row,
            0.95 if uv.value_in_base is not None else 0.5,
        )

    if col_width is not None and _cell(col_width):
        uv = parse_length_to_metres(_cell(col_width), default_unit=width_default_unit)
        if uv.original_unit:
            rec.unit_tokens.append(f"width:{uv.original_unit}")
        rec.width_m = ProvenanceValue(
            uv.value_in_base,
            table.document,
            table.page,
            raw_row,
            0.95 if uv.value_in_base is not None else 0.5,
        )

    if col_len is not None and _cell(col_len):
        uv = parse_length_to_metres(_cell(col_len), default_unit="m")
        rec.length_m = ProvenanceValue(
            uv.value_in_base,
            table.document,
            table.page,
            raw_row,
            0.95 if uv.value_in_base is not None else 0.5,
        )

    return rec


def _extract_segment_row(
    table: ExtractedTable, row: list[str], raw_row: str, doc_type: str
) -> SegmentRecord:
    headers = table.headers
    col_sr = _find_col(headers, ("sr no", "sl no", "s no", "sr"))
    col_from = _find_col(headers, ("from", "start chainage", "from ch"))
    col_to = _find_col(headers, ("to", "end chainage", "to ch"))
    col_len = _find_col(headers, ("length", "len"))
    col_lhs = _find_col(headers, ("lhs", "left"))
    col_rhs = _find_col(headers, ("rhs", "right"))
    col_total = _find_col(headers, ("total", "total width", "formation width"))
    col_tcs = _find_col(headers, ("tcs", "cross section", "type", "section"))
    col_row_w = _find_col(headers, ("row", "right of way"))
    col_speed = _find_col(headers, ("design speed", "speed"))

    joined_lower = raw_row.lower()
    is_total = any(tok in joined_lower for tok in ("total", "grand total"))

    def _cell(idx: Optional[int]) -> str:
        if idx is None or idx >= len(row):
            return ""
        return row[idx].strip()

    rec = SegmentRecord(
        document=table.document,
        doc_type=doc_type,
        page=table.page,
        raw_row=raw_row,
        table_title=" | ".join(headers),
        is_total_row=is_total,
    )

    if col_sr is not None and _cell(col_sr):
        num = parse_indian_number(_cell(col_sr))
        rec.sr_no = ProvenanceValue(
            int(num) if num is not None else _cell(col_sr),
            table.document,
            table.page,
            raw_row,
            0.95 if num is not None else 0.6,
        )

    if col_from is not None and _cell(col_from):
        p = parse_chainage(_cell(col_from))
        rec.from_parsed = p
        rec.from_ch = ProvenanceValue(
            p.metres if p.is_valid else _cell(col_from),
            table.document,
            table.page,
            raw_row,
            0.95 if p.is_valid else 0.6,
        )

    if col_to is not None and _cell(col_to):
        p = parse_chainage(_cell(col_to))
        rec.to_parsed = p
        rec.to_ch = ProvenanceValue(
            p.metres if p.is_valid else _cell(col_to),
            table.document,
            table.page,
            raw_row,
            0.95 if p.is_valid else 0.6,
        )

    len_default = "km" if (col_len is not None and "km" in headers[col_len].lower()) else "m"
    if col_len is not None and _cell(col_len):
        uv = parse_length_to_metres(_cell(col_len), default_unit=len_default)
        rec.stated_length_m = ProvenanceValue(
            uv.value_in_base, table.document, table.page, raw_row, 0.95 if uv.value_in_base is not None else 0.5
        )

    if col_lhs is not None and _cell(col_lhs):
        uv = parse_length_to_metres(_cell(col_lhs), default_unit="m")
        rec.lhs_width_m = ProvenanceValue(uv.value_in_base, table.document, table.page, raw_row, 0.95)

    if col_rhs is not None and _cell(col_rhs):
        uv = parse_length_to_metres(_cell(col_rhs), default_unit="m")
        rec.rhs_width_m = ProvenanceValue(uv.value_in_base, table.document, table.page, raw_row, 0.95)

    if col_total is not None and _cell(col_total):
        uv = parse_length_to_metres(_cell(col_total), default_unit="m")
        rec.total_width_m = ProvenanceValue(uv.value_in_base, table.document, table.page, raw_row, 0.95)

    if col_tcs is not None and _cell(col_tcs):
        tcs_val = _cell(col_tcs)
        rec.tcs_type = ProvenanceValue(tcs_val, table.document, table.page, raw_row, 0.95)
        if any(k in tcs_val.lower() for k in ("service road", "slip road", "sr")):
            rec.service_road_present = True

    if col_row_w is not None and _cell(col_row_w):
        uv = parse_length_to_metres(_cell(col_row_w), default_unit="m")
        rec.row_width_m = ProvenanceValue(uv.value_in_base, table.document, table.page, raw_row, 0.95)

    if col_speed is not None and _cell(col_speed):
        spd = parse_indian_number(_cell(col_speed))
        rec.design_speed_kmph = ProvenanceValue(spd, table.document, table.page, raw_row, 0.95)

    return rec


def _extract_parameters_from_text(
    doc: IngestedDocument, page_num: int, text: str, bundle: ExtractedBundle
) -> None:
    """Extract key DPR design parameters and summary counts from page text with provenance."""
    # Collapse single soft line-wraps within sentences while preserving sentence/paragraph boundaries
    normalized_text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    lines = [ln.strip() for ln in re.split(r"(?<=[.;])\s+|\n+", normalized_text) if ln.strip()]

    for line in lines:
        low = line.lower()

        # 1. Project length (km)
        m_plen = re.search(
            r"(?:total\s+)?project\s+length\s*(?:is|=|:|-)?\s*(\d+(?:\.\d+)?)\s*km",
            low,
        )
        if m_plen:
            bundle.add_param(
                "project_length_km",
                ProvenanceValue(float(m_plen.group(1)), doc.filename, page_num, line, 0.95),
            )

        # 2. End chainage / stretch from Ch. X to Ch. Y
        m_stretch = re.search(
            r"(?:from\s+)?(?:ch\.?|km)\s*(\d+\+\d+|\d+\.\d{3})\s+to\s+(?:ch\.?|km)?\s*(\d+\+\d+|\d+\.\d{3})",
            low,
        )
        if m_stretch:
            p_from = parse_chainage(m_stretch.group(1))
            p_to = parse_chainage(m_stretch.group(2))
            if p_from.is_valid:
                bundle.add_param(
                    "project_start_m",
                    ProvenanceValue(p_from.metres, doc.filename, page_num, line, 0.9),
                )
            if p_to.is_valid:
                bundle.add_param(
                    "project_end_m",
                    ProvenanceValue(p_to.metres, doc.filename, page_num, line, 0.9),
                )

        # 3. Carriageway width
        m_cw = re.search(
            r"(?:main\s+)?carriageway\s+width\s*(?:is|=|:|-)?\s*(\d+(?:\.\d+)?)\s*(m|mm|mtr)?",
            low,
        )
        if m_cw:
            uv = parse_length_to_metres(f"{m_cw.group(1)} {m_cw.group(2) or 'm'}", default_unit="m")
            if uv.value_in_base is not None:
                bundle.add_param(
                    "carriageway_width_m",
                    ProvenanceValue(uv.value_in_base, doc.filename, page_num, line, 0.92),
                )

        # 4. Paved shoulder width
        m_sh = re.search(
            r"paved\s+shoulder\s*(?:width)?\s*(?:is|=|:|-)?\s*(\d+(?:\.\d+)?)\s*(m|mm)?",
            low,
        )
        if m_sh:
            uv = parse_length_to_metres(f"{m_sh.group(1)} {m_sh.group(2) or 'm'}", default_unit="m")
            if uv.value_in_base is not None:
                bundle.add_param(
                    "paved_shoulder_m",
                    ProvenanceValue(uv.value_in_base, doc.filename, page_num, line, 0.92),
                )

        # 5. Design speed
        m_spd = re.search(
            r"(?:ruling\s+)?design\s+speed\s*(?:is|=|:|-|of)?\s*(\d+(?:\.\d+)?)\s*(?:kmph|km/h|km\s*/\s*hr)",
            low,
        )
        if m_spd:
            bundle.add_param(
                "design_speed_kmph",
                ProvenanceValue(float(m_spd.group(1)), doc.filename, page_num, line, 0.95),
            )

        # 6. Pavement layer thicknesses (BC, DBM, WMM, GSB)
        for layer, key in (
            (r"(?:bc|bituminous\s+concrete)", "bc_thickness_mm"),
            (r"(?:dbm|dense\s+bituminous\s+macadam)", "dbm_thickness_mm"),
            (r"(?:wmm|wet\s+mix\s+macadam)", "wmm_thickness_mm"),
            (r"(?:gsb|granular\s+sub[\-\s]?base)", "gsb_thickness_mm"),
        ):
            m_lyr = re.search(
                rf"\b{layer}\b(?:\s+layer)?(?:\s+thickness)?\s*(?:is|=|:|-|\|)?\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?",
                low,
            )
            if m_lyr:
                # Avoid matching "BC" when it's a structure context line like "Box Culvert (BC)"
                if layer.startswith("(?:bc") and any(
                    w in low for w in ("culvert", "chainage", "span", "str-", "structure")
                ):
                    continue
                uv = parse_thickness_to_mm(
                    f"{m_lyr.group(1)} {m_lyr.group(2) or 'mm'}", default_unit="mm"
                )
                if uv.value_in_base is not None and 10 <= uv.value_in_base <= 1000:
                    bundle.add_param(
                        key,
                        ProvenanceValue(uv.value_in_base, doc.filename, page_num, line, 0.9),
                    )

        # 7. Laning configuration & Manual citations (N09)
        if re.search(r"\b(four[\-\s]?laning|4[\-\s]?lane)\b", low):
            bundle.add_param(
                "project_laning",
                ProvenanceValue("Four-Laning", doc.filename, page_num, line, 0.95),
            )
        if re.search(r"\b(two[\-\s]?laning|2[\-\s]?lane)\b", low):
            if "manual" in low or "irc" in low or "specification" in low or "schedule" in low:
                bundle.add_param(
                    "manual_citation",
                    ProvenanceValue("Two-Laning", doc.filename, page_num, line, 0.9),
                )
            else:
                bundle.add_param(
                    "project_laning",
                    ProvenanceValue("Two-Laning", doc.filename, page_num, line, 0.85),
                )

        # 8. Narrative structure counts (e.g. "Box Culverts: 10", "Proposed 10 Box Culverts")
        for stype in (
            "Box Culvert",
            "Pipe Culvert",
            "Slab Culvert",
            "Minor Bridge",
            "Major Bridge",
            "Vehicular Underpass",
            "Light Vehicular Underpass",
            "Pedestrian Underpass",
            "Road Over Bridge",
            "Bus Shelter",
        ):
            pat1 = re.search(
                rf"\b{re.escape(stype.lower())}s?\b\s*(?::|=|-|count|nos\.?)?\s*(\d+)\b",
                low,
            )
            pat2 = re.search(
                rf"\b(\d+)\s+(?:nos\.?\s+(?:of\s+)?)?{re.escape(stype.lower())}s?\b",
                low,
            )
            m_cnt = pat1 or pat2
            if m_cnt:
                cnt = int(m_cnt.group(1))
                bundle.count_summaries.append(
                    CountSummaryItem(
                        category=stype,
                        count=ProvenanceValue(cnt, doc.filename, page_num, line, 0.9),
                        source_kind="narrative",
                    )
                )

        # 9. Narrative ROW / length claims (N10)
        m_row_claim = re.search(
            r"row\s*(?:width)?\s*<\s*(\d+(?:\.\d+)?)\s*m\s*(?:for|over)?\s*(\d+(?:\.\d+)?)\s*km",
            low,
        )
        if m_row_claim:
            bundle.narrative_claims.append(
                {
                    "type": "row_below_threshold",
                    "threshold_m": float(m_row_claim.group(1)),
                    "claimed_km": float(m_row_claim.group(2)),
                    "provenance": ProvenanceValue(
                        float(m_row_claim.group(2)), doc.filename, page_num, line, 0.92
                    ),
                }
            )

        # 10. Blank annexure / missing toll plaza check (N08)
        if "annexure" in low and any(w in low for w in ("blank", "to be submitted", "not enclosed", "tbd", "nil")):
            bundle.empty_tables.append(
                ProvenanceValue("Blank Annexure", doc.filename, page_num, line, 0.9)
            )
        if "toll plaza" in low and any(w in low for w in ("tbd", "blank", "not finalised", "missing", "to be decided")):
            bundle.empty_tables.append(
                ProvenanceValue("Missing Toll Plaza Chainage", doc.filename, page_num, line, 0.9)
            )


def _extract_summary_table(table: ExtractedTable, bundle: ExtractedBundle) -> bool:
    """Detect and extract summary count tables (e.g. Structure Type | Count)."""
    normed = [_norm_header(h) for h in table.headers]
    col_cat = _find_col(table.headers, ("structure type", "type", "item", "category", "description"))
    col_cnt = _find_col(table.headers, ("count", "nos", "no of structures", "number", "quantity", "proposed"))
    if col_cat is None or col_cnt is None:
        return False
    if "chainage" in " ".join(normed) or "from" in " ".join(normed):
        return False

    for idx, row in enumerate(table.rows):
        raw_row = table.raw_rows[idx] if idx < len(table.raw_rows) else " | ".join(row)
        cat_raw = row[col_cat].strip() if col_cat < len(row) else ""
        cnt_raw = row[col_cnt].strip() if col_cnt < len(row) else ""
        if not cat_raw:
            continue
        cnt = parse_indian_number(cnt_raw)
        if cnt is None:
            continue
        is_total = "total" in cat_raw.lower()
        norm_cat = "TOTAL" if is_total else normalise_term(cat_raw, context="structure")
        bundle.count_summaries.append(
            CountSummaryItem(
                category=norm_cat,
                count=ProvenanceValue(int(round(cnt)), table.document, table.page, raw_row, 0.95),
                source_kind="total_row" if is_total else "summary_table",
            )
        )
    return True


def extract_bundle(docs: list[IngestedDocument]) -> ExtractedBundle:
    """Extract all structured records, counts, and parameters from ingested documents."""
    bundle = ExtractedBundle(documents=docs)

    for doc in docs:
        for page in doc.pages:
            _extract_parameters_from_text(doc, page.page, page.text, bundle)

            for table in page.tables:
                # Check for completely blank/placeholder table rows (N08)
                non_empty_cells = sum(1 for r in table.rows for c in r if c.strip() and c.strip() != "-")
                if non_empty_cells == 0:
                    bundle.empty_tables.append(
                        ProvenanceValue(
                            "Empty Table",
                            doc.filename,
                            page.page,
                            " | ".join(table.headers),
                            0.95,
                        )
                    )
                    continue

                if _is_segment_table(table.headers):
                    for idx, row in enumerate(table.rows):
                        raw_row = table.raw_rows[idx] if idx < len(table.raw_rows) else " | ".join(row)
                        seg = _extract_segment_row(table, row, raw_row, doc.doc_type)
                        bundle.segments.append(seg)
                        bundle.total_rows_checked += 1
                elif _is_structure_table(table.headers):
                    for idx, row in enumerate(table.rows):
                        raw_row = table.raw_rows[idx] if idx < len(table.raw_rows) else " | ".join(row)
                        rec = _extract_structure_row(table, row, raw_row, doc.doc_type)
                        if rec is not None:
                            bundle.structures.append(rec)
                            bundle.total_rows_checked += 1
                            if rec.is_total_row:
                                for cell in row:
                                    num = parse_indian_number(cell)
                                    if num is not None and num >= 0:
                                        bundle.count_summaries.append(
                                            CountSummaryItem(
                                                category="TOTAL",
                                                count=ProvenanceValue(
                                                    int(round(num)),
                                                    table.document,
                                                    table.page,
                                                    raw_row,
                                                    0.95,
                                                ),
                                                source_kind="total_row",
                                            )
                                        )
                                        break
                else:
                    if _extract_summary_table(table, bundle):
                        bundle.total_rows_checked += len(table.rows)

    return bundle
