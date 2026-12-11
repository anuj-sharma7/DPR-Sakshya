# DPR-Sakshya — 3–5 Minute Hackathon Demo Script

## Setup Before Presenting
1. Start backend: `.\.venv\Scripts\python.exe -m dpr_sakshya serve` (from `backend/` or with `PYTHONPATH=backend`)
2. Start frontend: `cd frontend && npm run dev`
3. Open `http://localhost:5173` at `1366x768` resolution.

## 0:00 – 0:45 | The Problem
- Show Screen 1 (**Upload & Run**).
- Explain: NHAI reviews thousands of pages of DPR PDFs (Main Report, Technical Schedules A-D, TCS, Pavement Design). Manual sample-based reviews miss cross-document contradictions (e.g., culvert counts, chainage shifts, layer thickness mismatches) that surface later during execution.
- Point out the core principle banner: **"Not a chatbot. Mismatches are decided by deterministic rules. Every flag carries page-level evidence."**

## 0:45 – 2:00 | One-Click Synthetic Demo
- Click **"Try Synthetic Demo (16 Planted Errors)"**.
- Show the progress strip (`ingesting -> extracting -> validating -> done`) transitioning to Screen 2 (**Results Dashboard**).
- Point out the yellow **SYNTHETIC DEMO MODE** banner at the top (clearly separating synthetic fixtures from real NHAI DPRs).
- Highlight the KPI cards: 2 documents, 16/16 planted errors detected (2 Critical, 10 Major, 3 Minor, 1 Advisory), plus **Positive Controls** confirming consistent items (Pipe Culverts 3 = 3, Major Bridge 1 = 1, Project Length 25.000 km).

## 2:00 – 3:30 | Evidence-Linked Observation Review
- Filter by **Critical** -> show `R01` Structure count mismatch (`Box Culvert` 5 vs 4, `Minor Bridge` 2 vs 1).
- Switch to **All** and search `BC-002` or `VUP-001` -> show side-by-side **Value A vs Value B** with exact document name, page number, and quoted row text.
- Click **Inspect & Remarks** on `OBS-001` -> show the **Observation Detail Modal**, point out the non-fabricated clause reference (`Applicable IRC/MoRTH provision to be mapped by domain expert (not asserted by this prototype)`), enter an officer remark, and click **Accept**.

## 3:30 – 4:15 | Exports & Method Transparency
- Click **CSV** or **XLSX** export to show the officer-ready observation sheet download.
- Open **Method & Rules (24)** tab -> show the 24-rule catalogue (`R01–R12` + `N01–N12`), anti-hallucination design, and roadmap.
