"""Validation runner, JSON observation store, and CSV/XLSX/JSON/HTML/PDF exporters."""

from __future__ import annotations

import csv
import json
import os
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .extract import ExtractedBundle, extract_bundle
from .ingest import IngestedDocument, ingest_pdf
from .models import Observation, PositiveControl, ToleranceConfig, ValidationResult
from .real_adapter import run_pack_b_rules
from .rules import run_pack_a_rules

DEFAULT_STORE_DIR = Path(".dpr_sakshya_store") / "runs"


def run_validation(
    pdf_inputs: list[tuple[str | Path, str, Optional[str]]],
    is_synthetic: bool = False,
    run_id: Optional[str] = None,
    tolerances: Optional[ToleranceConfig] = None,
) -> ValidationResult:
    """Ingest PDFs, extract structured records, run Pack A & B rules, and return ValidationResult.

    pdf_inputs: list of (file_path, doc_type, optional_display_name)
    """
    t0 = time.perf_counter()
    tol = tolerances or ToleranceConfig()
    docs: list[IngestedDocument] = []
    warnings: list[str] = []

    for path, doc_type, display_name in pdf_inputs:
        doc = ingest_pdf(path, doc_type=doc_type, display_name=display_name)
        docs.append(doc)
        warnings.extend(doc.warnings)

    bundle: ExtractedBundle = extract_bundle(docs)
    obs_a, pos_a = run_pack_a_rules(bundle, tolerances=tol)
    obs_b, pos_b = run_pack_b_rules(bundle, tolerances=tol)

    all_obs = obs_a + obs_b
    all_pos = pos_a + pos_b

    # Sort observations by severity priority then rule_id
    sev_rank = {"Critical": 0, "Major": 1, "Minor": 2, "Advisory": 3}
    all_obs.sort(key=lambda o: (sev_rank.get(o.severity, 9), o.rule_id, o.entity))

    for idx, o in enumerate(all_obs, start=1):
        o.observation_id = f"OBS-{idx:03d}"

    for idx, p in enumerate(all_pos, start=1):
        p.control_id = f"PC-{idx:03d}"

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    sev_counts = Counter(o.severity for o in all_obs)
    rule_counts = Counter(o.rule_id for o in all_obs)

    total_pages = sum(d.num_pages for d in docs)
    rows_checked = bundle.total_rows_checked
    flagged_rows = min(rows_checked, len(all_obs))
    rows_passed = max(0, rows_checked - flagged_rows)

    stats = {
        "pages_processed": total_pages,
        "documents_count": len(docs),
        "rows_checked": rows_checked,
        "rows_passed": rows_passed,
        "total_observations": len(all_obs),
        "positive_controls_count": len(all_pos),
        "severity_counts": {
            "Critical": sev_counts.get("Critical", 0),
            "Major": sev_counts.get("Major", 0),
            "Minor": sev_counts.get("Minor", 0),
            "Advisory": sev_counts.get("Advisory", 0),
        },
        "rule_counts": dict(sorted(rule_counts.items())),
        "runtime_ms": elapsed_ms,
    }

    doc_summaries = [
        {
            "filename": d.filename,
            "doc_type": d.doc_type,
            "num_pages": d.num_pages,
            "total_chars": d.total_chars,
            "is_scanned_no_text": d.is_scanned_no_text,
        }
        for d in docs
    ]

    return ValidationResult(
        run_id=run_id or f"run-{uuid.uuid4().hex[:10]}",
        created_at=datetime.now(timezone.utc).isoformat(),
        is_synthetic=is_synthetic,
        documents=doc_summaries,
        observations=all_obs,
        positive_controls=all_pos,
        stats=stats,
        warnings=warnings,
        tolerances=tol.to_dict(),
    )


class ObservationStore:
    """Thread-safe, atomic JSON-backed store for validation runs and officer decisions."""

    def __init__(self, store_dir: Path = DEFAULT_STORE_DIR) -> None:
        self.store_dir = Path(store_dir)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, run_id: str) -> Path:
        safe_id = "".join(c for c in run_id if c.isalnum() or c in "-_")
        return self.store_dir / f"{safe_id}.json"

    def _atomic_write(self, target: Path, payload: dict[str, Any]) -> None:
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, target)

    def save(self, result: ValidationResult) -> Path:
        p = self._path(result.run_id)
        with self._lock:
            self._atomic_write(p, result.to_dict())
        return p

    def load(self, run_id: str) -> Optional[dict[str, Any]]:
        p = self._path(run_id)
        if not p.exists():
            return None
        with self._lock:
            return json.loads(p.read_text(encoding="utf-8"))

    def list_runs(self, limit: int = 15) -> list[dict[str, Any]]:
        """List recent validation runs sorted newest-first."""
        items: list[dict[str, Any]] = []
        with self._lock:
            files = list(self.store_dir.glob("*.json"))
        for p in files:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                items.append(
                    {
                        "run_id": data.get("run_id", p.stem),
                        "created_at": data.get("created_at", ""),
                        "is_synthetic": data.get("is_synthetic", False),
                        "documents_count": data.get("stats", {}).get("documents_count", 0),
                        "total_observations": data.get("stats", {}).get("total_observations", 0),
                        "severity_counts": data.get("stats", {}).get("severity_counts", {}),
                    }
                )
            except Exception:
                continue
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items[:limit]

    def update_decision(
        self,
        run_id: str,
        obs_id: str,
        decision: str,
        remarks: str = "",
        officer_role: str = "NHAI Reviewing Officer",
    ) -> Optional[dict[str, Any]]:
        p = self._path(run_id)
        with self._lock:
            if not p.exists():
                return None
            data = json.loads(p.read_text(encoding="utf-8"))
            updated = None
            for obs in data.get("observations", []):
                if obs.get("observation_id") == obs_id:
                    obs["officer_decision"] = decision
                    obs["officer_remarks"] = remarks
                    history = obs.setdefault("decision_history", [])
                    history.append(
                        {
                            "decision": decision or "Cleared",
                            "remarks": remarks,
                            "officer_role": officer_role,
                            "updated_at": datetime.now(timezone.utc).isoformat(),
                        }
                    )
                    updated = obs
                    break
            if updated is None:
                return None
            self._atomic_write(p, data)
            return updated


def compare_runs(baseline: dict[str, Any], revised: dict[str, Any]) -> dict[str, Any]:
    """Compare two validation runs (e.g. Draft DPR R1 vs Revised R2) deterministically."""
    def _sig(obs: dict[str, Any]) -> tuple[str, str]:
        return (str(obs.get("rule_id", "")), str(obs.get("entity", "")).strip().lower())

    base_obs = baseline.get("observations", [])
    rev_obs = revised.get("observations", [])

    base_map: dict[tuple[str, str], dict[str, Any]] = {}
    for o in base_obs:
        base_map.setdefault(_sig(o), o)

    rev_map: dict[tuple[str, str], dict[str, Any]] = {}
    for o in rev_obs:
        rev_map.setdefault(_sig(o), o)

    resolved = [o for sig, o in base_map.items() if sig not in rev_map]
    persistent = [o for sig, o in rev_map.items() if sig in base_map]
    new_issues = [o for sig, o in rev_map.items() if sig not in base_map]

    return {
        "baseline_run_id": baseline.get("run_id"),
        "revised_run_id": revised.get("run_id"),
        "summary": {
            "baseline_total": len(base_obs),
            "revised_total": len(rev_obs),
            "resolved_count": len(resolved),
            "persistent_count": len(persistent),
            "new_issues_count": len(new_issues),
        },
        "resolved": resolved,
        "persistent": persistent,
        "new_issues": new_issues,
    }


def export_json(result_dict: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    obs_path = out_dir / "observations.json"
    sum_path = out_dir / "summary.json"
    obs_path.write_text(
        json.dumps(result_dict.get("observations", []), indent=2), encoding="utf-8"
    )
    summary_payload = {
        "run_id": result_dict.get("run_id"),
        "created_at": result_dict.get("created_at"),
        "is_synthetic": result_dict.get("is_synthetic"),
        "documents": result_dict.get("documents", []),
        "stats": result_dict.get("stats", {}),
        "positive_controls": result_dict.get("positive_controls", []),
        "warnings": result_dict.get("warnings", []),
    }
    sum_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
    return obs_path, sum_path


def export_csv(result_dict: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "observation_id",
        "rule_id",
        "rule_name",
        "severity",
        "entity",
        "finding",
        "value_a",
        "value_b",
        "evidence_a",
        "evidence_b",
        "suggested_action",
        "clause_reference",
        "officer_decision",
        "officer_remarks",
    ]
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for obs in result_dict.get("observations", []):
            writer.writerow({k: obs.get(k, "") for k in fields})
    return out_path


def export_xlsx(result_dict: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()

    # Sheet 1: Observations
    ws = wb.active
    ws.title = "Observations"
    headers = [
        "Observation ID",
        "Rule ID",
        "Rule Name",
        "Severity",
        "Entity",
        "Finding (For Officer Review)",
        "Value A",
        "Value B",
        "Evidence A",
        "Evidence B",
        "Suggested Action",
        "Clause Reference",
        "Officer Decision",
        "Officer Remarks",
    ]
    header_fill = PatternFill(start_color="0B2A4A", end_color="0B2A4A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    sev_fills = {
        "Critical": PatternFill(start_color="FDE8E8", end_color="FDE8E8", fill_type="solid"),
        "Major": PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
        "Minor": PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid"),
        "Advisory": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
    }

    keys = [
        "observation_id",
        "rule_id",
        "rule_name",
        "severity",
        "entity",
        "finding",
        "value_a",
        "value_b",
        "evidence_a",
        "evidence_b",
        "suggested_action",
        "clause_reference",
        "officer_decision",
        "officer_remarks",
    ]
    for obs in result_dict.get("observations", []):
        row = [obs.get(k, "") for k in keys]
        ws.append(row)
        r_idx = ws.max_row
        fill = sev_fills.get(obs.get("severity", ""))
        if fill:
            ws.cell(row=r_idx, column=4).fill = fill
        for c_idx in range(1, len(keys) + 1):
            ws.cell(row=r_idx, column=c_idx).alignment = Alignment(vertical="top", wrap_text=True)

    col_widths = [14, 10, 26, 12, 28, 42, 24, 24, 36, 36, 36, 38, 18, 28]
    for idx, w in enumerate(col_widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w

    # Sheet 2: Positive Controls
    ws_pc = wb.create_sheet("Positive Controls")
    ws_pc.append(["Control ID", "Rule ID", "Check Name", "Verified Summary", "Evidence"])
    for cell in ws_pc[1]:
        cell.fill = header_fill
        cell.font = header_font
    for pc in result_dict.get("positive_controls", []):
        ws_pc.append(
            [
                pc.get("control_id", ""),
                pc.get("rule_id", ""),
                pc.get("check_name", ""),
                pc.get("summary", ""),
                pc.get("evidence", ""),
            ]
        )
    for idx, w in enumerate([14, 12, 30, 55, 45], start=1):
        ws_pc.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w

    # Sheet 3: Run Summary
    ws_sum = wb.create_sheet("Summary")
    stats = result_dict.get("stats", {})
    ws_sum.append(["Metric", "Value"])
    for cell in ws_sum[1]:
        cell.fill = header_fill
        cell.font = header_font
    ws_sum.append(["Run ID", result_dict.get("run_id", "")])
    ws_sum.append(["Created At", result_dict.get("created_at", "")])
    ws_sum.append(["Synthetic Demo", str(result_dict.get("is_synthetic", False))])
    ws_sum.append(["Pages Processed", stats.get("pages_processed", 0)])
    ws_sum.append(["Documents Count", stats.get("documents_count", 0)])
    ws_sum.append(["Rows Checked", stats.get("rows_checked", 0)])
    ws_sum.append(["Rows Passed", stats.get("rows_passed", 0)])
    ws_sum.append(["Total Observations", stats.get("total_observations", 0)])
    ws_sum.append(["Runtime (ms)", stats.get("runtime_ms", 0)])
    for idx, w in enumerate([28, 40], start=1):
        ws_sum.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w

    wb.save(out_path)
    return out_path


def export_html(result_dict: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    stats = result_dict.get("stats", {})
    is_syn = result_dict.get("is_synthetic", False)
    banner = (
        '<div style="background:#FFD166;color:#0B1220;padding:10px 16px;font-weight:700;border-radius:6px;margin-bottom:16px;">'
        "SYNTHETIC DEMO OUTPUT — Generated from synthetic test PDFs for demonstration only. Not real NHAI DPR data."
        "</div>"
        if is_syn
        else ""
    )
    rows_html = []
    for obs in result_dict.get("observations", []):
        rows_html.append(
            f"""
            <tr>
              <td><strong>{obs['observation_id']}</strong><br><small>{obs['rule_id']} - {obs['rule_name']}</small></td>
              <td><span class="sev sev-{obs['severity'].lower()}">{obs['severity']}</span></td>
              <td><strong>{obs['entity']}</strong><br>{obs['finding']}</td>
              <td><strong>A:</strong> {obs['value_a']}<br><small>{obs['evidence_a']}</small><br><br>
                  <strong>B:</strong> {obs['value_b']}<br><small>{obs['evidence_b']}</small></td>
              <td>{obs['suggested_action']}<br><small><em>{obs['clause_reference']}</em></small></td>
              <td>{obs.get('officer_decision') or 'Pending review'}</td>
            </tr>
            """
        )

    pc_html = "".join(
        f"<li><strong>{pc['control_id']} ({pc['rule_id']})</strong>: {pc['summary']}</li>"
        for pc in result_dict.get("positive_controls", [])
    )

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>DPR-Sakshya Observation Sheet — {result_dict.get('run_id')}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 24px; color: #0B1220; background: #f8fafc; }}
    h1 {{ color: #0B2A4A; margin-bottom: 4px; }}
    .meta {{ color: #475569; margin-bottom: 16px; font-size: 14px; }}
    .stats {{ display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 20px; }}
    .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px 16px; min-width: 140px; }}
    .card strong {{ display: block; font-size: 20px; color: #0B2A4A; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; font-size: 13px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 10px; text-align: left; vertical-align: top; }}
    th {{ background: #0B2A4A; color: #fff; }}
    .sev {{ padding: 3px 8px; border-radius: 4px; font-weight: 700; font-size: 11px; text-transform: uppercase; }}
    .sev-critical {{ background: #fee2e2; color: #991b1b; }}
    .sev-major {{ background: #ffedd5; color: #9a3412; }}
    .sev-minor {{ background: #fef9c3; color: #854d0e; }}
    .sev-advisory {{ background: #dcfce7; color: #166534; }}
  </style>
</head>
<body>
  <h1>DPR-Sakshya Observation Sheet (For Officer Review)</h1>
  <div class="meta">Run ID: {result_dict.get('run_id')} | Generated: {result_dict.get('created_at')}</div>
  {banner}
  <div class="stats">
    <div class="card"><span>Documents</span><strong>{stats.get('documents_count', 0)}</strong></div>
    <div class="card"><span>Pages</span><strong>{stats.get('pages_processed', 0)}</strong></div>
    <div class="card"><span>Rows Checked</span><strong>{stats.get('rows_checked', 0)}</strong></div>
    <div class="card"><span>Observations</span><strong>{stats.get('total_observations', 0)}</strong></div>
    <div class="card"><span>Positive Controls</span><strong>{stats.get('positive_controls_count', 0)}</strong></div>
  </div>
  <h2>Positive Controls (Verified Consistent)</h2>
  <ul>{pc_html or '<li>None recorded</li>'}</ul>
  <h2>Observations</h2>
  <table>
    <thead>
      <tr><th>ID / Rule</th><th>Severity</th><th>Entity &amp; Finding</th><th>Conflicting Values &amp; Evidence</th><th>Suggested Action &amp; Clause Note</th><th>Officer Decision</th></tr>
    </thead>
    <tbody>
      {''.join(rows_html)}
    </tbody>
  </table>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")
    return out_path


def export_pdf(result_dict: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(out_path), pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    story = []
    title = "DPR-Sakshya Observation Sheet (For Officer Review)"
    if result_dict.get("is_synthetic"):
        title += " [SYNTHETIC DEMO]"
    story.append(Paragraph(title, styles["Title"]))
    story.append(
        Paragraph(
            f"Run ID: {result_dict.get('run_id')} | Observations: {result_dict.get('stats', {}).get('total_observations', 0)}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    data = [["ID / Rule", "Severity", "Entity", "Finding", "Evidence A vs B", "Decision"]]
    for obs in result_dict.get("observations", []):
        data.append(
            [
                Paragraph(f"<b>{obs['observation_id']}</b><br/>{obs['rule_id']}", styles["Normal"]),
                Paragraph(obs["severity"], styles["Normal"]),
                Paragraph(obs["entity"], styles["Normal"]),
                Paragraph(obs["finding"], styles["Normal"]),
                Paragraph(
                    f"<b>A:</b> {obs['evidence_a']}<br/><b>B:</b> {obs['evidence_b']}",
                    styles["Normal"],
                ),
                Paragraph(obs.get("officer_decision") or "Pending", styles["Normal"]),
            ]
        )

    tbl = Table(data, colWidths=[65, 58, 120, 210, 240, 75], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B2A4A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(tbl)
    doc.build(story)
    return out_path
