"""Comprehensive unit and end-to-end tests for DPR-Sakshya."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dpr_sakshya import STANDARD_CLAUSE_REF
from dpr_sakshya.api import app
from dpr_sakshya.extract import CountSummaryItem, ExtractedBundle, SegmentRecord
from dpr_sakshya.ingest import ProvenanceValue
from dpr_sakshya.normalise import (
    format_chainage,
    normalise_term,
    parse_chainage,
    parse_indian_number,
    parse_length_to_metres,
    parse_thickness_to_mm,
    segment_span,
)
from dpr_sakshya.real_adapter import run_pack_b_rules
from dpr_sakshya.report import export_csv, export_html, export_json, export_xlsx, run_validation
from dpr_sakshya.synthetic import generate_synthetic_demo


# ---------------------------------------------------------------------------
# 1. Normalisation & Chainage Tests
# ---------------------------------------------------------------------------

def test_chainage_parsing_formats():
    for raw, expected_m, expected_fmt in [
        ("120+620", 120620.0, "120+620"),
        ("120.620", 120620.0, "120+620"),
        ("km 120.620", 120620.0, "120+620"),
        ("Ch. 120+620", 120620.0, "120+620"),
        ("0+000", 0.0, "0+000"),
    ]:
        res = parse_chainage(raw)
        assert res.is_valid
        assert not res.is_anomalous
        assert res.metres == pytest.approx(expected_m)
        assert res.formatted == expected_fmt
        assert format_chainage(expected_m) == expected_fmt


def test_chainage_anomalies():
    res = parse_chainage("21+1250")
    assert res.is_valid
    assert res.is_anomalous
    assert res.metres == pytest.approx(22250.0)

    bad = parse_chainage("120++620")
    assert not bad.is_valid
    assert bad.is_anomalous


def test_segment_span_and_units():
    a = parse_chainage("120+620")
    b = parse_chainage("121+220")
    assert segment_span(a.metres, b.metres) == pytest.approx(600.0)

    assert parse_indian_number("1,25,000.50") == pytest.approx(125000.5)
    assert parse_length_to_metres("50 mm").value_in_base == pytest.approx(0.05)
    assert parse_length_to_metres("2.5 km").value_in_base == pytest.approx(2500.0)
    assert parse_thickness_to_mm("5 cm").value_in_base == pytest.approx(50.0)


def test_context_aware_synonyms():
    assert normalise_term("BC", context="structure") == "Box Culvert"
    assert normalise_term("BC", context="pavement") == "Bituminous Concrete"
    assert normalise_term("VUP", context="structure") == "Vehicular Underpass"
    assert normalise_term("LVUP", context="structure") == "Light Vehicular Underpass"
    assert normalise_term("PUP", context="structure") == "Pedestrian Underpass"
    assert normalise_term("ROB", context="structure") == "Road Over Bridge"


# ---------------------------------------------------------------------------
# 2. Synthetic End-to-End Test (16/16 detected, 0 false positives)
# ---------------------------------------------------------------------------

def test_synthetic_demo_16_of_16_zero_false_positives(tmp_path: Path):
    paths = generate_synthetic_demo(tmp_path / "syn")
    gt = json.loads(paths["ground_truth"].read_text(encoding="utf-8"))
    assert gt["total_planted_errors"] == 16

    res = run_validation(
        [
            (paths["schedule_pdf"], "Schedule A-D", "SYNTHETIC_Technical_Schedule.pdf"),
            (paths["report_pdf"], "Main Report", "SYNTHETIC_DPR_Report.pdf"),
        ],
        is_synthetic=True,
    )

    assert res.stats["total_observations"] == 16
    assert res.stats["severity_counts"] == {
        "Critical": 2,
        "Major": 10,
        "Minor": 3,
        "Advisory": 1,
    }
    observed_rules = {o.rule_id for o in res.observations}
    expected_rules = {f"R{i:02d}" for i in range(1, 13)}
    assert expected_rules.issubset(observed_rules)

    # Positive controls must exist
    assert len(res.positive_controls) >= 3

    # Every observation has provenance & non-fabricated clause ref
    for obs in res.observations:
        assert obs.evidence_a
        assert obs.evidence_b
        assert obs.clause_reference == STANDARD_CLAUSE_REF

    # Exports work cleanly
    out_dir = tmp_path / "out"
    export_json(res.to_dict(), out_dir)
    csv_p = export_csv(res.to_dict(), out_dir / "observations.csv")
    xlsx_p = export_xlsx(res.to_dict(), out_dir / "observations.xlsx")
    html_p = export_html(res.to_dict(), out_dir / "report.html")
    assert csv_p.exists() and csv_p.stat().st_size > 100
    assert xlsx_p.exists() and xlsx_p.stat().st_size > 1000
    assert html_p.exists() and "SYNTHETIC" in html_p.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 3. Pack B Rules (N01-N12) Unit Tests
# ---------------------------------------------------------------------------

def _seg(
    doc: str,
    page: int,
    sr: int,
    f_str: str,
    t_str: str,
    stated_len: float,
    lhs: float = 7.0,
    rhs: float = 7.0,
    tot: float = 14.0,
    tcs: str = "4-Lane Open",
    row_w: float = 30.0,
    title: str = "Sr | From | To | Length | LHS | RHS | Total | TCS | ROW",
    is_total: bool = False,
) -> SegmentRecord:
    fp = parse_chainage(f_str)
    tp = parse_chainage(t_str)
    raw = f"{sr} | {f_str} | {t_str} | {stated_len} | {lhs} | {rhs} | {tot} | {tcs} | {row_w}"
    return SegmentRecord(
        document=doc,
        doc_type="Schedule A-D",
        page=page,
        raw_row=raw,
        table_title=title,
        sr_no=ProvenanceValue(sr, doc, page, raw),
        from_ch=ProvenanceValue(fp.metres, doc, page, raw),
        from_parsed=fp,
        to_ch=ProvenanceValue(tp.metres, doc, page, raw),
        to_parsed=tp,
        stated_length_m=ProvenanceValue(stated_len, doc, page, raw),
        lhs_width_m=ProvenanceValue(lhs, doc, page, raw),
        rhs_width_m=ProvenanceValue(rhs, doc, page, raw),
        total_width_m=ProvenanceValue(tot, doc, page, raw),
        tcs_type=ProvenanceValue(tcs, doc, page, raw),
        row_width_m=ProvenanceValue(row_w, doc, page, raw),
        service_road_present=("service" in tcs.lower()),
        is_total_row=is_total,
    )


def test_pack_b_rules_n01_through_n12():
    bundle = ExtractedBundle()
    # N01: 120+620 to 121+220 = 600 m, stated 400 m
    bundle.segments.append(_seg("Sched.pdf", 1, 1, "120+620", "121+220", 400.0))
    # N02: LHS 7.0 + RHS 7.0 = 14.0, stated Total = 16.0; also implausible width 285.0
    bundle.segments.append(_seg("Sched.pdf", 1, 2, "121+220", "121+505", 285.0, lhs=7.0, rhs=7.0, tot=16.0))
    bundle.segments.append(_seg("Sched.pdf", 1, 3, "121+505", "122+000", 495.0, lhs=285.0, rhs=7.0, tot=292.0))
    # N03 + N11: out-of-order chainage (120+000 after 121+505) & skipped Sr. No (5 after 3)
    bundle.segments.append(
        _seg("Sched.pdf", 2, 5, "120+000", "120+500", 500.0, tcs="4-Lane with Service Road", row_w=18.0)
    )
    # N04: Total row mismatch (stated 9999 vs sum 1680)
    bundle.segments.append(_seg("Sched.pdf", 2, 6, "0+000", "0+000", 9999.0, is_total=True))
    # N12: Service Road table missing Ch. 120+000-120+500
    bundle.segments.append(
        _seg("Sched.pdf", 3, 1, "125+000", "126+000", 1000.0, title="Service Road Schedule | From | To | Length")
    )

    # N06: BC thickness 50 mm vs 40 mm
    bundle.add_param("bc_thickness_mm", ProvenanceValue(50.0, "SchedB.pdf", 25, "DBM | 50 | BC | 50"))
    bundle.add_param("bc_thickness_mm", ProvenanceValue(40.0, "Main.pdf", 31, "BC layer: 40 mm"))
    # N07: Project length 56.230 vs 56.228
    bundle.add_param("project_length_km", ProvenanceValue(56.230, "SchedB.pdf", 2, "Total project length: 56.230 km"))
    bundle.add_param("project_length_km", ProvenanceValue(56.228, "Main.pdf", 4, "Total project length: 56.228 km"))
    # N08: Blank annexure
    bundle.empty_tables.append(ProvenanceValue("Blank Annexure", "SchedB.pdf", 40, "Annexure IV: Blank"))
    # N09: Wrong manual
    bundle.add_param("project_laning", ProvenanceValue("Four-Laning", "Main.pdf", 1, "Four-Laning of NH"))
    bundle.add_param("manual_citation", ProvenanceValue("Two-Laning", "SchedB.pdf", 5, "As per Two-Laning Manual"))
    # N10: Narrative ROW < 20 m for 13.00 km (table only has 0.50 km)
    bundle.narrative_claims.append(
        {
            "type": "row_below_threshold",
            "threshold_m": 20.0,
            "claimed_km": 13.0,
            "provenance": ProvenanceValue(13.0, "Main.pdf", 12, "ROW < 20 m for 13.00 km"),
        }
    )

    obs, _ = run_pack_b_rules(bundle)
    rule_ids = {o.rule_id for o in obs}
    for expected in ("N01", "N02", "N03", "N04", "N06", "N07", "N08", "N09", "N10", "N11", "N12"):
        assert expected in rule_ids, f"Missing rule {expected} in {rule_ids}"


# ---------------------------------------------------------------------------
# 4. FastAPI Endpoints Test
# ---------------------------------------------------------------------------

def test_api_synthetic_and_decisions():
    client = TestClient(app)
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert "version" in r_health.json()
    assert r_health.json()["store_writable"] is True
    assert "X-Process-Time-Ms" in r_health.headers

    r_syn = client.post("/api/demo/synthetic")
    assert r_syn.status_code == 200
    run_id = r_syn.json()["run_id"]
    assert r_syn.json()["stats"]["total_observations"] == 16

    r_run = client.get(f"/api/runs/{run_id}")
    assert r_run.status_code == 200
    assert len(r_run.json()["positive_controls"]) >= 3

    r_obs = client.get(f"/api/runs/{run_id}/observations?severity=Critical")
    assert r_obs.status_code == 200
    assert r_obs.json()["count"] == 2

    obs_id = r_obs.json()["observations"][0]["observation_id"]
    r_dec = client.post(
        f"/api/runs/{run_id}/observations/{obs_id}/decision",
        json={"decision": "Accept", "remarks": "Confirmed by RO", "officer_role": "Regional Officer (RO)"},
    )
    assert r_dec.status_code == 200
    assert r_dec.json()["observation"]["officer_decision"] == "Accept"
    assert len(r_dec.json()["observation"]["decision_history"]) >= 1
    assert r_dec.json()["observation"]["decision_history"][-1]["officer_role"] == "Regional Officer (RO)"

    # Revision diff endpoint (compare run against itself -> 0 resolved, 0 new)
    r_cmp = client.get(f"/api/runs/{run_id}/compare/{run_id}")
    assert r_cmp.status_code == 200
    assert r_cmp.json()["summary"]["resolved_count"] == 0
    assert r_cmp.json()["summary"]["new_issues_count"] == 0

    for fmt in ("json", "csv", "xlsx", "pdf"):
        r_exp = client.get(f"/api/runs/{run_id}/export?format={fmt}")
        assert r_exp.status_code == 200

    r_runs = client.get("/api/runs")
    assert r_runs.status_code == 200
    assert any(item["run_id"] == run_id for item in r_runs.json()["runs"])

    r_syn_pdf = client.get("/api/demo/synthetic/files/SYNTHETIC_Technical_Schedule.pdf")
    assert r_syn_pdf.status_code == 200
    assert r_syn_pdf.content.startswith(b"%PDF-")

    # Non-PDF upload rejected cleanly
    r_bad = client.post(
        "/api/validate",
        files=[("files", ("notes.txt", b"not a pdf", "text/plain"))],
    )
    assert r_bad.status_code == 400
