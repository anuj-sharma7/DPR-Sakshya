"""Pack A validation rules (R01-R12) for structure-ID tables and DPR design parameters."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Callable, Optional

from .extract import ExtractedBundle, StructureRecord
from .models import Observation, PositiveControl, ToleranceConfig
from .normalise import format_chainage


def _make_obs(
    obs_list: list[Observation],
    rule_id: str,
    rule_name: str,
    severity: str,
    entity: str,
    finding: str,
    value_a: str,
    value_b: str,
    evidence_a: str,
    evidence_b: str,
    suggested_action: str,
    confidence: float = 1.0,
) -> None:
    if confidence < 0.7:
        finding = f"[Needs manual verification] {finding}"
    obs_list.append(
        Observation(
            observation_id="",  # assigned sequentially later
            rule_id=rule_id,
            rule_name=rule_name,
            severity=severity,
            entity=entity,
            finding=finding,
            value_a=value_a,
            value_b=value_b,
            evidence_a=evidence_a,
            evidence_b=evidence_b,
            suggested_action=suggested_action,
        )
    )


def _check_r01_structure_counts(
    bundle: ExtractedBundle, obs: list[Observation], pos: list[PositiveControl]
) -> None:
    """R01: Structure count mismatch across documents (detail vs detail or detail vs summary)."""
    detail_rows = [r for r in bundle.structures if not r.is_total_row and r.structure_type]
    if not detail_rows:
        return

    by_doc_type: dict[str, dict[str, list[StructureRecord]]] = defaultdict(lambda: defaultdict(list))
    for r in detail_rows:
        by_doc_type[r.document][str(r.structure_type.value)].append(r)

    # Also gather summary counts per doc & category
    summary_by_doc_cat: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for item in bundle.count_summaries:
        if item.category != "TOTAL":
            summary_by_doc_cat[item.count.document][item.category].append(item.count)

    all_docs = [d.filename for d in bundle.documents]
    all_cats = sorted(
        {str(r.structure_type.value) for r in detail_rows}
        | {c.category for c in bundle.count_summaries if c.category != "TOTAL"}
    )

    for cat in all_cats:
        doc_counts: list[tuple[str, int, str]] = []
        for doc_name in all_docs:
            recs = by_doc_type.get(doc_name, {}).get(cat, [])
            if recs:
                ev = f"{doc_name}, p.{recs[0].page}..{recs[-1].page}: {len(recs)} {cat} row(s) in table"
                doc_counts.append((doc_name, len(recs), ev))
            elif cat in summary_by_doc_cat.get(doc_name, {}):
                pv = summary_by_doc_cat[doc_name][cat][0]
                doc_counts.append((doc_name, int(pv.value), pv.format_evidence()))

        if len(doc_counts) < 2:
            continue

        counts_set = {c for _, c, _ in doc_counts}
        if len(counts_set) > 1:
            a_doc, a_cnt, a_ev = doc_counts[0]
            b_doc, b_cnt, b_ev = doc_counts[1]
            sev = "Critical" if cat in {"Box Culvert", "Minor Bridge", "Major Bridge", "Vehicular Underpass"} else "Major"
            _make_obs(
                obs,
                "R01",
                "Structure count mismatch",
                sev,
                f"{cat} count",
                f"{a_doc} records {a_cnt} {cat}(s), whereas {b_doc} states {b_cnt} {cat}(s) (difference of {abs(a_cnt - b_cnt)}).",
                f"{a_doc}: {a_cnt}",
                f"{b_doc}: {b_cnt}",
                a_ev,
                b_ev,
                f"Reconcile the {cat} inventory between {a_doc} and {b_doc} and update summary tables.",
            )
        else:
            val = doc_counts[0][1]
            docs_str = " = ".join(f"{d} ({c})" for d, c, _ in doc_counts)
            pos.append(
                PositiveControl(
                    control_id="",
                    rule_id="R01",
                    check_name=f"{cat} count reconciliation",
                    summary=f"{cat} counts reconcile across documents: {docs_str}.",
                    evidence=doc_counts[0][2],
                )
            )


def _check_r02_r03_r07_cross_doc_structures(
    bundle: ExtractedBundle,
    obs: list[Observation],
    pos: list[PositiveControl],
    tol: ToleranceConfig,
) -> None:
    """R02 (chainage mismatch), R03 (dimension mismatch), R07 (orphan structure)."""
    by_id: dict[str, list[StructureRecord]] = defaultdict(list)
    docs_with_ids: set[str] = set()

    for r in bundle.structures:
        if r.is_total_row or not r.structure_id:
            continue
        sid = str(r.structure_id.value).strip()
        if sid:
            by_id[sid].append(r)
            docs_with_ids.add(r.document)

    if len(docs_with_ids) < 2:
        return

    ordered_docs = sorted(docs_with_ids)
    matched_ids = 0

    for sid, recs in sorted(by_id.items()):
        docs_present = {r.document for r in recs}
        # R07: Orphan structure when multiple docs have structure ID tables
        if len(docs_present) == 1:
            present_doc = next(iter(docs_present))
            missing_docs = [d for d in ordered_docs if d not in docs_present]
            sample = recs[0]
            stype = sample.structure_type.value if sample.structure_type else "Structure"
            ch_str = (
                sample.chainage_parsed.formatted
                if sample.chainage_parsed and sample.chainage_parsed.formatted
                else "unknown chainage"
            )
            _make_obs(
                obs,
                "R07",
                "Orphan structure",
                "Major",
                f"{sid} ({stype} at Ch. {ch_str})",
                f"Structure {sid} ({stype}) appears in {present_doc} but is absent from {', '.join(missing_docs)}.",
                f"{present_doc}: Present ({sid})",
                f"{missing_docs[0]}: Absent",
                f'{present_doc}, p.{sample.page}: "{sample.raw_row}"',
                f"{missing_docs[0]}: No row found for {sid}",
                f"Verify whether {sid} is part of the approved scope and add or remove it consistently across all documents.",
            )
            continue

        # Compare first record per document
        per_doc: dict[str, StructureRecord] = {}
        for r in recs:
            per_doc.setdefault(r.document, r)
        pair_docs = sorted(per_doc.keys())
        ra = per_doc[pair_docs[0]]
        rb = per_doc[pair_docs[1]]
        matched_ids += 1

        # R02: Chainage mismatch
        if (
            ra.chainage_parsed
            and ra.chainage_parsed.is_valid
            and rb.chainage_parsed
            and rb.chainage_parsed.is_valid
        ):
            diff_m = abs(ra.chainage_parsed.metres - rb.chainage_parsed.metres)
            if diff_m > tol.chainage_tol_m:
                _make_obs(
                    obs,
                    "R02",
                    "Chainage mismatch",
                    "Major",
                    f"{sid} chainage",
                    f"Structure {sid} is located at Ch. {ra.chainage_parsed.formatted} in {ra.document} but at Ch. {rb.chainage_parsed.formatted} in {rb.document} (shift of {diff_m:.0f} m).",
                    f"{ra.document}: Ch. {ra.chainage_parsed.formatted}",
                    f"{rb.document}: Ch. {rb.chainage_parsed.formatted}",
                    f'{ra.document}, p.{ra.page}: "{ra.raw_row}"',
                    f'{rb.document}, p.{rb.page}: "{rb.raw_row}"',
                    f"Verify exact chainage of {sid} from alignment drawings and update both documents.",
                )

        # R03: Dimension mismatch (span, width, length)
        for dim_label, attr in (("Span", "span_m"), ("Width", "width_m"), ("Length", "length_m")):
            pa = getattr(ra, attr)
            pb = getattr(rb, attr)
            if pa and pb and isinstance(pa.value, (int, float)) and isinstance(pb.value, (int, float)):
                if abs(pa.value - pb.value) > tol.dimension_tol_m:
                    _make_obs(
                        obs,
                        "R03",
                        "Dimension mismatch",
                        "Major",
                        f"{sid} {dim_label.lower()}",
                        f"Structure {sid} has {dim_label.lower()} {pa.value:.2f} m in {ra.document} vs {pb.value:.2f} m in {rb.document}.",
                        f"{ra.document}: {pa.value:.2f} m",
                        f"{rb.document}: {pb.value:.2f} m",
                        f'{ra.document}, p.{ra.page}: "{ra.raw_row}"',
                        f'{rb.document}, p.{rb.page}: "{rb.raw_row}"',
                        f"Confirm structural {dim_label.lower()} of {sid} against GAD drawings and harmonise tables.",
                    )

    if matched_ids > 0:
        pos.append(
            PositiveControl(
                control_id="",
                rule_id="R02/R03",
                check_name="Cross-document structure ID matching",
                summary=f"Checked {matched_ids} matched structure ID(s) across {', '.join(ordered_docs)}.",
            )
        )


def _check_r04_r05_design_params(
    bundle: ExtractedBundle, obs: list[Observation], pos: list[PositiveControl]
) -> None:
    """R04 (carriageway/shoulder width) and R05 (design-speed inconsistency)."""
    checks = [
        ("carriageway_width_m", "R04", "Carriageway/shoulder width inconsistency", "Main carriageway width", "m", 0.05, "Major"),
        ("paved_shoulder_m", "R04", "Carriageway/shoulder width inconsistency", "Paved shoulder width", "m", 0.05, "Major"),
        ("design_speed_kmph", "R05", "Design-speed inconsistency", "Ruling design speed", "kmph", 0.5, "Major"),
    ]
    for key, rule_id, rule_name, entity, unit, tol, sev in checks:
        vals = bundle.parameters.get(key, [])
        if len(vals) < 2:
            continue
        # Compare distinct numeric values across documents (or chapters)
        unique_rounded = {}
        for pv in vals:
            bucket = round(float(pv.value), 2)
            unique_rounded.setdefault(bucket, pv)
        if len(unique_rounded) > 1:
            items = list(unique_rounded.values())
            a, b = items[0], items[1]
            _make_obs(
                obs,
                rule_id,
                rule_name,
                sev,
                entity,
                f"{entity} is stated as {a.value:g} {unit} in {a.document} (p.{a.page}) but {b.value:g} {unit} in {b.document} (p.{b.page}).",
                f"{a.document}: {a.value:g} {unit}",
                f"{b.document}: {b.value:g} {unit}",
                a.format_evidence(),
                b.format_evidence(),
                f"Confirm {entity.lower()} from approved cross-section/alignment standards and align all chapters.",
            )
        else:
            a = vals[0]
            pos.append(
                PositiveControl(
                    control_id="",
                    rule_id=rule_id,
                    check_name=f"{entity} consistency",
                    summary=f"{entity} is consistent across {len(vals)} citations ({a.value:g} {unit}).",
                    evidence=a.format_evidence(),
                )
            )


def _check_r06_missing_mandatory(bundle: ExtractedBundle, obs: list[Observation]) -> None:
    """R06: Schedule row with blank chainage, type, or dimension."""
    for r in bundle.structures:
        if r.is_total_row:
            continue
        missing = []
        if not r.chainage or r.chainage.value in (None, ""):
            missing.append("Chainage")
        if not r.structure_type or not r.structure_type.value:
            missing.append("Structure Type")
        if (not r.span_m or r.span_m.value is None) and (not r.width_m or r.width_m.value is None):
            missing.append("Span/Width dimension")
        if missing:
            sid = r.structure_id.value if r.structure_id else f"Row on p.{r.page}"
            _make_obs(
                obs,
                "R06",
                "Missing mandatory field",
                "Major",
                f"{sid} ({', '.join(missing)})",
                f"Structure row {sid} in {r.document} is missing mandatory field(s): {', '.join(missing)}.",
                f"{r.document}: Missing {', '.join(missing)}",
                "Expected: Non-empty Chainage, Type, and Dimension",
                f'{r.document}, p.{r.page}: "{r.raw_row}"',
                "Schema requirement: mandatory schedule fields",
                f"Populate the missing {', '.join(missing)} field(s) in {r.document}.",
            )


def _check_r08_r09_r10_r12_table_integrity(
    bundle: ExtractedBundle, obs: list[Observation]
) -> None:
    """R08 (duplicates), R09 (sequence), R10 (out-of-range), R12 (unit/format anomaly)."""
    by_doc: dict[str, list[StructureRecord]] = defaultdict(list)
    for r in bundle.structures:
        if not r.is_total_row:
            by_doc[r.document].append(r)

    # Determine project length upper bound if available
    max_proj_m: float | None = None
    if bundle.parameters.get("project_end_m"):
        max_proj_m = max(float(pv.value) for pv in bundle.parameters["project_end_m"])
    elif bundle.parameters.get("project_length_km"):
        max_proj_m = max(float(pv.value) * 1000.0 for pv in bundle.parameters["project_length_km"])

    for doc_name, rows in by_doc.items():
        seen_ids: dict[str, StructureRecord] = {}
        seen_ch_type: dict[tuple[float, str], StructureRecord] = {}
        prev_ch_m: float | None = None
        prev_rec: StructureRecord | None = None
        span_units: Counter[str] = Counter()

        for r in rows:
            sid = str(r.structure_id.value).strip() if r.structure_id else ""
            stype = str(r.structure_type.value) if r.structure_type else ""

            # R08: Duplicate structure ID or (chainage + type)
            if sid and sid in seen_ids:
                first = seen_ids[sid]
                _make_obs(
                    obs,
                    "R08",
                    "Duplicate entry",
                    "Major",
                    f"Duplicate structure ID {sid}",
                    f"Structure ID {sid} appears multiple times in {doc_name} (p.{first.page} and p.{r.page}).",
                    f"First occurrence (p.{first.page}): {sid}",
                    f"Duplicate occurrence (p.{r.page}): {sid}",
                    f'{doc_name}, p.{first.page}: "{first.raw_row}"',
                    f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                    f"Remove the duplicate entry or assign a distinct Structure ID in {doc_name}.",
                )
            elif sid:
                seen_ids[sid] = r

            if r.chainage_parsed and r.chainage_parsed.is_valid and stype:
                key = (round(r.chainage_parsed.metres, 1), stype)
                if key in seen_ch_type and seen_ch_type[key] is not r:
                    first = seen_ch_type[key]
                    if not (sid and first.structure_id and sid == first.structure_id.value):
                        _make_obs(
                            obs,
                            "R08",
                            "Duplicate entry",
                            "Major",
                            f"Duplicate {stype} at Ch. {r.chainage_parsed.formatted}",
                            f"{stype} at Ch. {r.chainage_parsed.formatted} is repeated in {doc_name} (p.{first.page} and p.{r.page}).",
                            f"p.{first.page}: {stype} @ {r.chainage_parsed.formatted}",
                            f"p.{r.page}: {stype} @ {r.chainage_parsed.formatted}",
                            f'{doc_name}, p.{first.page}: "{first.raw_row}"',
                            f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                            f"Consolidate or clarify the repeated {stype} entry at Ch. {r.chainage_parsed.formatted}.",
                        )
                else:
                    seen_ch_type[key] = r

            # R09: Chainage sequence error
            if r.chainage_parsed and r.chainage_parsed.is_valid:
                cur_m = r.chainage_parsed.metres
                if prev_ch_m is not None and cur_m < prev_ch_m - 1e-6 and prev_rec is not None:
                    _make_obs(
                        obs,
                        "R09",
                        "Chainage sequence error",
                        "Minor",
                        f"{sid or stype} chainage order",
                        f"Chainage {r.chainage_parsed.formatted} ({sid or stype}) is out of ascending order after {format_chainage(prev_ch_m)} in {doc_name}.",
                        f"Previous row: Ch. {format_chainage(prev_ch_m)}",
                        f"Current row: Ch. {r.chainage_parsed.formatted}",
                        f'{doc_name}, p.{prev_rec.page}: "{prev_rec.raw_row}"',
                        f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                        f"Sort the structure table in ascending chainage order or verify chainage typo.",
                    )
                prev_ch_m = cur_m
                prev_rec = r

            # R10: Out-of-range value
            if r.chainage_parsed and r.chainage_parsed.is_valid:
                cur_m = r.chainage_parsed.metres
                if cur_m < 0 or (max_proj_m is not None and cur_m > max_proj_m + 500.0):
                    _make_obs(
                        obs,
                        "R10",
                        "Out-of-range value",
                        "Major",
                        f"{sid or stype} chainage range",
                        f"Structure {sid or stype} chainage {r.chainage_parsed.formatted} falls outside project limit ({format_chainage(max_proj_m) if max_proj_m else '0+000'}).",
                        f"{doc_name}: Ch. {r.chainage_parsed.formatted}",
                        f"Project limit: {format_chainage(max_proj_m) if max_proj_m else '>= 0+000'}",
                        f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                        "Project stretch boundary",
                        "Verify whether the structure chainage has a km typo or lies outside the project scope.",
                    )

            for dim_label, attr, max_plausible in (
                ("Span", "span_m", 500.0),
                ("Width", "width_m", 100.0),
            ):
                pv = getattr(r, attr)
                if pv and isinstance(pv.value, (int, float)):
                    if pv.value <= 0 or pv.value > max_plausible:
                        _make_obs(
                            obs,
                            "R10",
                            "Out-of-range value",
                            "Major",
                            f"{sid or stype} {dim_label.lower()}",
                            f"{sid or stype} has an implausible {dim_label.lower()} of {pv.value:g} m in {doc_name}.",
                            f"{doc_name}: {pv.value:g} m",
                            f"Plausible range: (0, {max_plausible:g}] m",
                            f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                            "Engineering plausibility bounds",
                            f"Check for unit error or misplaced cell value in {dim_label.lower()} column.",
                        )

            # R12: Unit/format anomaly
            if r.chainage_parsed and r.chainage_parsed.is_anomalous:
                _make_obs(
                    obs,
                    "R12",
                    "Unit/format anomaly",
                    "Advisory",
                    f"{sid or stype} chainage format",
                    f"Malformed chainage notation in {doc_name}: {r.chainage_parsed.anomaly_reason}.",
                    f"Raw notation: '{r.chainage_parsed.raw_text}'",
                    "Expected canonical format: km+mmm (e.g. 120+620)",
                    f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                    "Standard NHAI chainage notation",
                    "Standardise chainage formatting to km+mmm (3-digit metres).",
                )

            for tok in r.unit_tokens:
                if tok.startswith("span:"):
                    span_units[tok.split(":", 1)[1]] += 1

        if len(span_units) > 1:
            units_desc = ", ".join(f"{u} ({c} rows)" for u, c in span_units.items())
            _make_obs(
                obs,
                "R12",
                "Unit/format anomaly",
                "Advisory",
                f"{doc_name} span units",
                f"Mixed units detected in span column of {doc_name}: {units_desc}.",
                units_desc,
                "Consistent single unit (m)",
                f"{doc_name}: structure table span column",
                "Consistent table unit convention",
                "Standardise all span values in the table to metres (m).",
            )


def _check_r11_arithmetic_totals(bundle: ExtractedBundle, obs: list[Observation]) -> None:
    """R11: Stated totals that do not equal the sum of rows."""
    by_doc_detail_count: Counter[str] = Counter()
    for r in bundle.structures:
        if not r.is_total_row:
            by_doc_detail_count[r.document] += 1

    # Check summary tables that have both category rows and a TOTAL row
    summary_cats_by_doc: dict[str, list] = defaultdict(list)
    totals_by_doc: dict[str, list] = defaultdict(list)
    for item in bundle.count_summaries:
        if item.category == "TOTAL":
            totals_by_doc[item.count.document].append(item.count)
        elif item.source_kind == "summary_table":
            summary_cats_by_doc[item.count.document].append(item.count)

    for doc_name, tot_pvs in totals_by_doc.items():
        tot_pv = tot_pvs[0]
        stated = int(tot_pv.value)
        if summary_cats_by_doc.get(doc_name):
            computed = sum(int(pv.value) for pv in summary_cats_by_doc[doc_name])
            src_ev = f"{doc_name}: sum of summary rows = {computed}"
        elif by_doc_detail_count.get(doc_name, 0) > 0:
            computed = by_doc_detail_count[doc_name]
            src_ev = f"{doc_name}: {computed} detail structure rows"
        else:
            continue

        if stated != computed:
            _make_obs(
                obs,
                "R11",
                "Arithmetic error",
                "Minor",
                f"{doc_name} stated total structures",
                f"Stated total in {doc_name} is {stated}, whereas the sum of individual rows is {computed} (difference {abs(stated - computed)}).",
                f"Stated total: {stated}",
                f"Computed sum: {computed}",
                tot_pv.format_evidence(),
                src_ev,
                f"Recalculate and correct the total row in {doc_name}.",
            )


def run_pack_a_rules(
    bundle: ExtractedBundle,
    tolerances: Optional[ToleranceConfig] = None,
) -> tuple[list[Observation], list[PositiveControl]]:
    """Run all Pack A rules (R01-R12) deterministically on an ExtractedBundle."""
    tol = tolerances or ToleranceConfig()
    obs: list[Observation] = []
    pos: list[PositiveControl] = []

    _check_r01_structure_counts(bundle, obs, pos)
    _check_r02_r03_r07_cross_doc_structures(bundle, obs, pos, tol)
    _check_r04_r05_design_params(bundle, obs, pos)
    _check_r06_missing_mandatory(bundle, obs)
    _check_r08_r09_r10_r12_table_integrity(bundle, obs)
    _check_r11_arithmetic_totals(bundle, obs)

    return obs, pos
