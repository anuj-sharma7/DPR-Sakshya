"""Synthetic demo PDF generator with 16 planted errors (R01-R12) and ground_truth.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _header_footer(canvas: Any, doc: Any, title: str) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica-Bold", 8)
    canvas.setFillColor(colors.HexColor("#991B1B"))
    canvas.drawString(36, A4[1] - 24, f"SYNTHETIC DEMO DOCUMENT — {title} — NOT REAL NHAI DATA")
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.grey)
    canvas.drawRightString(A4[0] - 36, 20, f"Page {doc.page} | Synthetic Test Fixture")
    canvas.restoreState()


def generate_synthetic_demo(out_dir: str | Path = "synthetic_demo") -> dict[str, Path]:
    """Generate SYNTHETIC_Technical_Schedule.pdf, SYNTHETIC_DPR_Report.pdf, ground_truth.json, README_SYNTHETIC.md."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    sched_path = out / "SYNTHETIC_Technical_Schedule.pdf"
    report_path = out / "SYNTHETIC_DPR_Report.pdf"
    gt_path = out / "ground_truth.json"
    readme_path = out / "README_SYNTHETIC.md"

    styles = getSampleStyleSheet()

    # 1. SYNTHETIC_Technical_Schedule.pdf
    sched_doc = SimpleDocTemplate(str(sched_path), pagesize=A4, topMargin=42, bottomMargin=36)
    s_story = [
        Paragraph("SYNTHETIC Technical Schedule — NH-999 Demo Corridor", styles["Title"]),
        Paragraph(
            "SYNTHETIC DATA FOR AUTOMATED VALIDATION TESTING ONLY. "
            "Project Stretch: From Ch. 0+000 to Ch. 25+000. Total Project Length: 25.000 km.",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Paragraph(
            "Design Parameters: Main Carriageway Width: 7.0 m. Paved Shoulder Width: 1.5 m. "
            "Ruling Design Speed: 100 kmph. Bituminous Concrete (BC) thickness: 40 mm.",
            styles["Normal"],
        ),
        Spacer(1, 12),
        Paragraph("Schedule of Structures (Synthetic)", styles["Heading2"]),
    ]

    sched_rows = [
        ["Structure ID", "Structure Type", "Chainage", "Span (m)", "Width (m)"],
        ["PC-001", "Pipe Culvert", "1+200", "1.2", "12.0"],
        ["BC-001", "Box Culvert", "2+500", "4.0", "12.0"],
        ["BC-002", "Box Culvert", "4+200", "4.0", "12.0"],
        ["PC-002", "Pipe Culvert", "6+100", "1.2", "12.0"],
        ["BC-003", "Box Culvert", "8+400", "6.0", "12.0"],
        ["MNB-001", "Minor Bridge", "10+500", "18.0", "12.0"],
        ["BC-004", "Box Culvert", "12+300", "4.0", "12.0"],
        ["BC-004", "Box Culvert", "12+300", "4.0", "12.0"],  # R08 duplicate + R01 count
        ["MNB-002", "Minor Bridge", "14+800", "24.0", "12.0"],  # R07 orphan (absent in report)
        ["PC-003", "Pipe Culvert", "18+500", "1.2", "12.0"],  # R09 out of order (before 16+000)
        ["VUP-001", "Vehicular Underpass", "16+000", "", ""],  # R06 missing mandatory span/width
        ["MJB-001", "Major Bridge", "20+100", "60.0", "12.0"],
        ["ROB-001", "Road Over Bridge", "21+1250", "30.0", "12.0"],  # R12 malformed chainage (=22+250)
        ["PUP-001", "Pedestrian Underpass", "28+500", "4.0", "10.0"],  # R10 out-of-range (>25+000)
        ["TOTAL", "Total Structures", "-", "15", "-"],  # R11 arithmetic error (actual=14 rows)
    ]

    t_sched = Table(sched_rows, colWidths=[85, 130, 85, 75, 75], repeatRows=1)
    t_sched.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B2A4A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E2E8F0")),
            ]
        )
    )
    s_story.append(t_sched)
    sched_doc.build(
        s_story,
        onFirstPage=lambda c, d: _header_footer(c, d, "SYNTHETIC_Technical_Schedule.pdf"),
        onLaterPages=lambda c, d: _header_footer(c, d, "SYNTHETIC_Technical_Schedule.pdf"),
    )

    # 2. SYNTHETIC_DPR_Report.pdf
    rep_doc = SimpleDocTemplate(str(report_path), pagesize=A4, topMargin=42, bottomMargin=36)
    r_story = [
        Paragraph("SYNTHETIC Main DPR Report — NH-999 Demo Corridor", styles["Title"]),
        Paragraph(
            "SYNTHETIC DATA FOR AUTOMATED VALIDATION TESTING ONLY. "
            "Project Stretch: From Ch. 0+000 to Ch. 25+000. Total Project Length: 25.000 km.",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Paragraph(
            "Chapter 3 Design Standards: Main Carriageway Width: 7.5 m. Paved Shoulder Width: 1.5 m. "
            "Ruling Design Speed: 80 kmph. Bituminous Concrete (BC) thickness: 40 mm.",
            styles["Normal"],
        ),
        Spacer(1, 12),
        Paragraph("Summary Inventory of Proposed Structures (Synthetic)", styles["Heading2"]),
    ]

    rep_rows = [
        ["Structure ID", "Structure Type", "Chainage", "Span (m)", "Width (m)"],
        ["PC-001", "Pipe Culvert", "1+200", "1.2", "12.0"],
        ["BC-001", "Box Culvert", "2+500", "4.0", "12.0"],
        ["BC-002", "Box Culvert", "4+550", "4.0", "12.0"],  # R02 chainage mismatch
        ["PC-002", "Pipe Culvert", "6+100", "1.2", "12.0"],
        ["BC-003", "Box Culvert", "8+400", "4.0", "12.0"],  # R03 span mismatch (6.0 vs 4.0)
        ["MNB-001", "Minor Bridge", "10+500", "18.0", "10.5"],  # R03 width mismatch (12.0 vs 10.5)
        ["BC-004", "Box Culvert", "12+300", "4.0", "12.0"],
        ["VUP-001", "Vehicular Underpass", "16+000", "20.0", "12.0"],
        ["PC-003", "Pipe Culvert", "18+500", "1.2", "12.0"],
        ["MJB-001", "Major Bridge", "20+100", "60.0", "12.0"],
        ["ROB-001", "Road Over Bridge", "22+250", "30.0", "12.0"],
        ["PUP-001", "Pedestrian Underpass", "28+500", "4.0", "10.0"],  # R10 out-of-range
        ["TOTAL", "Total Structures", "-", "10", "-"],  # R11 arithmetic error (actual=12 rows)
    ]

    t_rep = Table(rep_rows, colWidths=[85, 130, 85, 75, 75], repeatRows=1)
    t_rep.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B2A4A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E2E8F0")),
            ]
        )
    )
    r_story.append(t_rep)
    rep_doc.build(
        r_story,
        onFirstPage=lambda c, d: _header_footer(c, d, "SYNTHETIC_DPR_Report.pdf"),
        onLaterPages=lambda c, d: _header_footer(c, d, "SYNTHETIC_DPR_Report.pdf"),
    )

    # 3. ground_truth.json (16 planted errors: 2 Critical, 10 Major, 3 Minor, 1 Advisory)
    ground_truth = {
        "dataset": "SYNTHETIC_DEMO",
        "disclaimer": "Synthetic test fixtures only. Never present as real NHAI DPR findings.",
        "total_planted_errors": 16,
        "severity_breakdown": {"Critical": 2, "Major": 10, "Minor": 3, "Advisory": 1},
        "planted_errors": [
            {"id": 1, "rule_id": "R01", "severity": "Critical", "entity": "Box Culvert count", "description": "Schedule has 5 Box Culvert rows vs Report 4 rows."},
            {"id": 2, "rule_id": "R01", "severity": "Critical", "entity": "Minor Bridge count", "description": "Schedule has 2 Minor Bridge rows vs Report 1 row."},
            {"id": 3, "rule_id": "R07", "severity": "Major", "entity": "MNB-002", "description": "Orphan structure MNB-002 present in Schedule, absent in Report."},
            {"id": 4, "rule_id": "R02", "severity": "Major", "entity": "BC-002 chainage", "description": "BC-002 at 4+200 in Schedule vs 4+550 in Report."},
            {"id": 5, "rule_id": "R03", "severity": "Major", "entity": "BC-003 span", "description": "BC-003 span 6.00 m in Schedule vs 4.00 m in Report."},
            {"id": 6, "rule_id": "R03", "severity": "Major", "entity": "MNB-001 width", "description": "MNB-001 width 12.00 m in Schedule vs 10.50 m in Report."},
            {"id": 7, "rule_id": "R04", "severity": "Major", "entity": "Main carriageway width", "description": "7.0 m in Schedule vs 7.5 m in Report."},
            {"id": 8, "rule_id": "R05", "severity": "Major", "entity": "Ruling design speed", "description": "100 kmph in Schedule vs 80 kmph in Report."},
            {"id": 9, "rule_id": "R06", "severity": "Major", "entity": "VUP-001", "description": "Missing mandatory Span/Width in Schedule."},
            {"id": 10, "rule_id": "R08", "severity": "Major", "entity": "BC-004", "description": "Duplicate entry BC-004 in Schedule."},
            {"id": 11, "rule_id": "R10", "severity": "Major", "entity": "PUP-001 (Schedule)", "description": "Chainage 28+500 exceeds 25+000 project length in Schedule."},
            {"id": 12, "rule_id": "R10", "severity": "Major", "entity": "PUP-001 (Report)", "description": "Chainage 28+500 exceeds 25+000 project length in Report."},
            {"id": 13, "rule_id": "R09", "severity": "Minor", "entity": "VUP-001 chainage order", "description": "16+000 appears after 18+500 in Schedule."},
            {"id": 14, "rule_id": "R11", "severity": "Minor", "entity": "Schedule stated total", "description": "Stated total 15 vs 14 detail rows in Schedule."},
            {"id": 15, "rule_id": "R11", "severity": "Minor", "entity": "Report stated total", "description": "Stated total 10 vs 12 detail rows in Report."},
            {"id": 16, "rule_id": "R12", "severity": "Advisory", "entity": "ROB-001 chainage format", "description": "Malformed chainage '21+1250' (metres >= 1000) in Schedule."},
        ],
    }
    gt_path.write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")

    readme_path.write_text(
        "# Synthetic Demo Dataset\n\n"
        "> **IMPORTANT:** All files in this folder (`SYNTHETIC_Technical_Schedule.pdf`, "
        "`SYNTHETIC_DPR_Report.pdf`, `ground_truth.json`) are **100% synthetic** test fixtures "
        "generated by `dpr_sakshya.synthetic`. They do NOT represent any real NHAI project.\n\n"
        "- **Total planted errors:** 16 (2 Critical, 10 Major, 3 Minor, 1 Advisory)\n"
        "- **Rules covered:** R01 through R12\n"
        "- **Positive controls:** Pipe Culvert count (3 = 3), Major Bridge count (1 = 1), "
        "Project length (25.000 km), Paved shoulder width (1.5 m), BC thickness (40 mm).\n",
        encoding="utf-8",
    )

    return {
        "schedule_pdf": sched_path,
        "report_pdf": report_path,
        "ground_truth": gt_path,
        "readme": readme_path,
    }
