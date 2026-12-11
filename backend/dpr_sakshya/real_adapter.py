"""Pack B validation rules (N01-N12) for real-DPR segment tables and cross-document checks."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from .extract import ExtractedBundle, SegmentRecord
from .models import Observation, PositiveControl, ToleranceConfig
from .normalise import format_chainage, segment_span


def _add_obs(
    obs: list[Observation],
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
) -> None:
    obs.append(
        Observation(
            observation_id="",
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


def _check_n01_n02_n03_n04_n11_segments(
    bundle: ExtractedBundle,
    obs: list[Observation],
    pos: list[PositiveControl],
    tol: ToleranceConfig,
) -> None:
    """N01 (segment length), N02 (LHS+RHS & implausible width), N03 (ordering), N04 (totals), N11 (Sr. No.)."""
    if not bundle.segments:
        return

    by_doc_table: dict[tuple[str, str], list[SegmentRecord]] = defaultdict(list)
    for seg in bundle.segments:
        by_doc_table[(seg.document, seg.table_title)].append(seg)

    for (doc_name, table_title), rows in by_doc_table.items():
        data_rows = [r for r in rows if not r.is_total_row]
        total_rows = [r for r in rows if r.is_total_row]

        prev_from_m: float | None = None
        prev_row: SegmentRecord | None = None
        prev_sr: int | None = None
        sum_length_m = 0.0
        length_checked = 0
        length_passed = 0

        for r in data_rows:
            from_valid = r.from_parsed and r.from_parsed.is_valid
            to_valid = r.to_parsed and r.to_parsed.is_valid

            # N01: Segment length arithmetic (stated Length != To - From)
            if from_valid and to_valid:
                computed_span = segment_span(r.from_parsed.metres, r.to_parsed.metres)
                if r.stated_length_m and isinstance(r.stated_length_m.value, (int, float)):
                    stated = float(r.stated_length_m.value)
                    length_checked += 1
                    sum_length_m += stated
                    if abs(stated - computed_span) > tol.segment_length_tol_m:
                        _add_obs(
                            obs,
                            "N01",
                            "Segment length arithmetic",
                            "Major",
                            f"Segment Ch. {r.from_parsed.formatted} to {r.to_parsed.formatted}",
                            f"Stated segment length is {stated:g} m, whereas To - From ({r.to_parsed.formatted} - {r.from_parsed.formatted}) equals {computed_span:g} m.",
                            f"Stated Length: {stated:g} m",
                            f"Computed Span (To - From): {computed_span:g} m",
                            f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                            f"Arithmetic: {r.to_parsed.metres:g} - {r.from_parsed.metres:g} = {computed_span:g} m",
                            "Correct either the stated segment length or the From/To chainages in the schedule.",
                        )
                    else:
                        length_passed += 1
                else:
                    sum_length_m += max(0.0, computed_span)

            # N02: Row total arithmetic (Total != LHS + RHS) & implausible width
            if (
                r.lhs_width_m
                and isinstance(r.lhs_width_m.value, (int, float))
                and r.rhs_width_m
                and isinstance(r.rhs_width_m.value, (int, float))
                and r.total_width_m
                and isinstance(r.total_width_m.value, (int, float))
            ):
                lhs = float(r.lhs_width_m.value)
                rhs = float(r.rhs_width_m.value)
                tot = float(r.total_width_m.value)
                if abs(tot - (lhs + rhs)) > 0.05:
                    ch_lbl = (
                        f"Ch. {r.from_parsed.formatted}-{r.to_parsed.formatted}"
                        if from_valid and to_valid
                        else f"p.{r.page}"
                    )
                    _add_obs(
                        obs,
                        "N02",
                        "Row total arithmetic",
                        "Major",
                        f"Width total at {ch_lbl}",
                        f"Stated total width ({tot:g} m) does not equal LHS ({lhs:g} m) + RHS ({rhs:g} m) = {lhs + rhs:g} m.",
                        f"Stated Total: {tot:g} m",
                        f"LHS + RHS: {lhs + rhs:g} m",
                        f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                        f"Arithmetic: {lhs:g} + {rhs:g} = {lhs + rhs:g} m",
                        "Recompute and correct the Total width cell.",
                    )

            for side_lbl, pv in (
                ("LHS width", r.lhs_width_m),
                ("RHS width", r.rhs_width_m),
                ("Total width", r.total_width_m),
            ):
                if pv and isinstance(pv.value, (int, float)) and pv.value > tol.max_plausible_width_m:
                    ch_lbl = (
                        f"Ch. {r.from_parsed.formatted}-{r.to_parsed.formatted}"
                        if from_valid and to_valid
                        else f"p.{r.page}"
                    )
                    _add_obs(
                        obs,
                        "N02",
                        "Row total arithmetic",
                        "Major",
                        f"Implausible {side_lbl} at {ch_lbl}",
                        f"{side_lbl} is recorded as {pv.value:g} m (> 100 m), suggesting a segment length or misplaced value was copied into the width column.",
                        f"{side_lbl}: {pv.value:g} m",
                        "Expected highway width: <= 100 m",
                        f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                        "Engineering plausibility check for cross-section width",
                        f"Verify {side_lbl} at {ch_lbl} and replace with the actual cross-section width.",
                    )

            # N03: Chainage ordering within segment table
            if from_valid:
                cur_from = r.from_parsed.metres
                if prev_from_m is not None and cur_from < prev_from_m - 1e-6 and prev_row is not None:
                    _add_obs(
                        obs,
                        "N03",
                        "Chainage ordering",
                        "Minor",
                        f"Segment ordering at Ch. {r.from_parsed.formatted}",
                        f"Segment starting at Ch. {r.from_parsed.formatted} appears after Ch. {format_chainage(prev_from_m)} in {doc_name}.",
                        f"Previous From: {format_chainage(prev_from_m)}",
                        f"Current From: {r.from_parsed.formatted}",
                        f'{doc_name}, p.{prev_row.page}: "{prev_row.raw_row}"',
                        f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                        "Reorder the segment table in ascending chainage order.",
                    )
                prev_from_m = cur_from
                prev_row = r

            # N11: Serial-number sequence
            if r.sr_no and isinstance(r.sr_no.value, int):
                cur_sr = r.sr_no.value
                if prev_sr is not None and cur_sr != prev_sr + 1:
                    _add_obs(
                        obs,
                        "N11",
                        "Serial-number sequence",
                        "Advisory",
                        f"Serial number sequence in {doc_name}",
                        f"Serial number jumps from {prev_sr} to {cur_sr} in {doc_name} (p.{r.page}).",
                        f"Previous Sr. No.: {prev_sr}",
                        f"Current Sr. No.: {cur_sr}",
                        f'{doc_name}, p.{r.page}: "{r.raw_row}"',
                        f"Expected Sr. No.: {prev_sr + 1}",
                        "Renumber serial numbers sequentially or check if a row was omitted.",
                    )
                prev_sr = cur_sr

        if length_checked > 0 and length_checked == length_passed:
            pos.append(
                PositiveControl(
                    control_id="",
                    rule_id="N01",
                    check_name="Segment length arithmetic",
                    summary=f"{doc_name}: {length_checked} segment(s) checked; all stated lengths equal (To - From), totalling {sum_length_m / 1000.0:.3f} km.",
                    evidence=f"{doc_name} ({table_title})",
                )
            )

        # N04: Stated total vs sum of rows
        for tot_r in total_rows:
            if tot_r.stated_length_m and isinstance(tot_r.stated_length_m.value, (int, float)):
                stated_tot = float(tot_r.stated_length_m.value)
                if abs(stated_tot - sum_length_m) > 1.0:
                    _add_obs(
                        obs,
                        "N04",
                        "Stated total vs sum of rows",
                        "Minor",
                        f"{doc_name} total segment length",
                        f"Table total row states {stated_tot:g} m, whereas the sum of segment rows is {sum_length_m:g} m (difference {abs(stated_tot - sum_length_m):g} m).",
                        f"Stated Total: {stated_tot:g} m",
                        f"Sum of Rows: {sum_length_m:g} m",
                        f'{doc_name}, p.{tot_r.page}: "{tot_r.raw_row}"',
                        f"Computed sum of {len(data_rows)} segment rows = {sum_length_m:g} m",
                        "Recompute and update the table total row.",
                    )


def _check_n06_n07_n09_params(
    bundle: ExtractedBundle, obs: list[Observation], pos: list[PositiveControl]
) -> None:
    """N06 (design-parameter consistency), N07 (project-length consistency), N09 (wrong manual)."""
    # N06: Pavement layer thicknesses & parameters
    pavement_checks = [
        ("bc_thickness_mm", "BC (bituminous concrete) layer thickness"),
        ("dbm_thickness_mm", "DBM (dense bituminous macadam) layer thickness"),
        ("wmm_thickness_mm", "WMM (wet mix macadam) layer thickness"),
        ("gsb_thickness_mm", "GSB (granular sub-base) layer thickness"),
    ]
    for key, label in pavement_checks:
        vals = bundle.parameters.get(key, [])
        if len(vals) < 2:
            continue
        buckets = {}
        for pv in vals:
            buckets.setdefault(round(float(pv.value), 1), pv)
        if len(buckets) > 1:
            items = list(buckets.values())
            a, b = items[0], items[1]
            _add_obs(
                obs,
                "N06",
                "Design-parameter consistency",
                "Critical",
                label,
                f"{label} is {a.value:g} mm in {a.document} (p.{a.page}) vs {b.value:g} mm in {b.document} (p.{b.page}).",
                f"{a.document}: {a.value:g} mm",
                f"{b.document}: {b.value:g} mm",
                a.format_evidence(),
                b.format_evidence(),
                f"Confirm designed {label} from pavement design report and align all documents.",
            )
        else:
            a = vals[0]
            pos.append(
                PositiveControl(
                    control_id="",
                    rule_id="N06",
                    check_name=f"{label} consistency",
                    summary=f"{label} reconciles across {len(vals)} citations ({a.value:g} mm).",
                    evidence=a.format_evidence(),
                )
            )

    # N07: Project-length consistency
    plen_vals = bundle.parameters.get("project_length_km", [])
    if len(plen_vals) >= 2:
        buckets = {}
        for pv in plen_vals:
            buckets.setdefault(round(float(pv.value), 4), pv)
        if len(buckets) > 1:
            items = list(buckets.values())
            a, b = items[0], items[1]
            _add_obs(
                obs,
                "N07",
                "Project-length consistency",
                "Major",
                "Total project length",
                f"Project length is stated as {a.value:.3f} km in {a.document} (p.{a.page}) vs {b.value:.3f} km in {b.document} (p.{b.page}).",
                f"{a.document}: {a.value:.3f} km",
                f"{b.document}: {b.value:.3f} km",
                a.format_evidence(),
                b.format_evidence(),
                "Reconcile exact project start/end chainages and update project length across all schedules and reports.",
            )
        else:
            a = plen_vals[0]
            pos.append(
                PositiveControl(
                    control_id="",
                    rule_id="N07",
                    check_name="Project-length consistency",
                    summary=f"Project length reconciles across {len(plen_vals)} citations ({a.value:.3f} km).",
                    evidence=a.format_evidence(),
                )
            )

    # N09: Wrong-manual / template leftover
    lanings = bundle.parameters.get("project_laning", [])
    citations = bundle.parameters.get("manual_citation", [])
    if lanings and citations:
        primary_lane = lanings[0]
        for cit in citations:
            if cit.value != primary_lane.value:
                _add_obs(
                    obs,
                    "N09",
                    "Wrong-manual / template leftover",
                    "Advisory",
                    f"Manual citation in {cit.document}",
                    f"{cit.document} (p.{cit.page}) cites the {cit.value} manual, whereas the project configuration is {primary_lane.value} ({primary_lane.document}, p.{primary_lane.page}).",
                    f"Project configuration: {primary_lane.value}",
                    f"Manual cited: {cit.value}",
                    primary_lane.format_evidence(),
                    cit.format_evidence(),
                    f"Remove template leftover and update manual reference to {primary_lane.value}.",
                )


def _check_n08_n10_n12(bundle: ExtractedBundle, obs: list[Observation]) -> None:
    """N08 (missing mandatory info), N10 (summary-statistic recomputation), N12 (companion segment)."""
    # N08: Blank annexures, missing toll plaza, empty tables
    for pv in bundle.empty_tables:
        _add_obs(
            obs,
            "N08",
            "Missing mandatory information",
            "Major",
            f"{pv.value} in {pv.document}",
            f"{pv.value} detected in {pv.document} (p.{pv.page}).",
            f"{pv.document}: {pv.value}",
            "Expected: Populated schedule/annexure",
            pv.format_evidence(),
            "Completeness requirement",
            f"Populate the missing {str(pv.value).lower()} in {pv.document} prior to approval.",
        )

    # N10: Narrative ROW claim vs segment table
    row_segments = [
        s
        for s in bundle.segments
        if not s.is_total_row
        and s.row_width_m
        and isinstance(s.row_width_m.value, (int, float))
        and s.from_parsed
        and s.from_parsed.is_valid
        and s.to_parsed
        and s.to_parsed.is_valid
    ]
    if row_segments and bundle.narrative_claims:
        for claim in bundle.narrative_claims:
            if claim.get("type") == "row_below_threshold":
                thresh = claim["threshold_m"]
                claimed_km = claim["claimed_km"]
                pv = claim["provenance"]
                recomputed_m = sum(
                    max(0.0, segment_span(s.from_parsed.metres, s.to_parsed.metres))
                    for s in row_segments
                    if float(s.row_width_m.value) < thresh
                )
                recomputed_km = recomputed_m / 1000.0
                if abs(recomputed_km - claimed_km) > 0.1:
                    _add_obs(
                        obs,
                        "N10",
                        "Summary-statistic recomputation",
                        "Major",
                        f"Length with ROW < {thresh:g} m",
                        f"Narrative states ROW < {thresh:g} m for {claimed_km:.2f} km, but recomputing from the segment table yields {recomputed_km:.2f} km.",
                        f"Narrative claim: {claimed_km:.2f} km",
                        f"Recomputed from table: {recomputed_km:.2f} km",
                        pv.format_evidence(),
                        f"Recomputed across {len(row_segments)} ROW segment rows",
                        "Align narrative summary statistics with the verified segment table.",
                    )

    # N12: Companion-segment omission (TCS implies service/slip road missing from service road schedule)
    tcs_sr_segments = [
        s
        for s in bundle.segments
        if not s.is_total_row
        and s.service_road_present
        and s.from_parsed
        and s.from_parsed.is_valid
        and s.to_parsed
        and s.to_parsed.is_valid
        and "service" not in s.table_title.lower()
    ]
    explicit_sr_tables = [
        s
        for s in bundle.segments
        if not s.is_total_row and "service" in s.table_title.lower()
    ]
    if tcs_sr_segments and explicit_sr_tables:
        for tcs_seg in tcs_sr_segments:
            a_from, a_to = tcs_seg.from_parsed.metres, tcs_seg.to_parsed.metres
            covered = any(
                sr.from_parsed
                and sr.from_parsed.is_valid
                and sr.to_parsed
                and sr.to_parsed.is_valid
                and sr.from_parsed.metres <= a_from + 10
                and sr.to_parsed.metres >= a_to - 10
                for sr in explicit_sr_tables
            )
            if not covered:
                _add_obs(
                    obs,
                    "N12",
                    "Companion-segment omission",
                    "Major",
                    f"Service/slip road at Ch. {tcs_seg.from_parsed.formatted}-{tcs_seg.to_parsed.formatted}",
                    f"TCS table specifies a service/slip road cross-section at Ch. {tcs_seg.from_parsed.formatted}-{tcs_seg.to_parsed.formatted}, but no matching entry exists in the Service Road schedule.",
                    f"{tcs_seg.document}: TCS indicates service road",
                    "Service Road schedule: Missing segment",
                    f'{tcs_seg.document}, p.{tcs_seg.page}: "{tcs_seg.raw_row}"',
                    "Service Road schedule table: no overlapping chainage",
                    "Add the missing service/slip road segment to the schedule or correct the TCS type.",
                )


def run_pack_b_rules(
    bundle: ExtractedBundle,
    tolerances: Optional[ToleranceConfig] = None,
) -> tuple[list[Observation], list[PositiveControl]]:
    """Run all Pack B rules (N01-N12) deterministically on an ExtractedBundle."""
    tol = tolerances or ToleranceConfig()
    obs: list[Observation] = []
    pos: list[PositiveControl] = []

    _check_n01_n02_n03_n04_n11_segments(bundle, obs, pos, tol)
    _check_n06_n07_n09_params(bundle, obs, pos)
    _check_n08_n10_n12(bundle, obs)

    return obs, pos
