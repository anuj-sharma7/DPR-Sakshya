# DPR-Sakshya

**Evidence-linked, deterministic automated review of National Highway Detailed Project Reports (DPRs).**

Built for the **NHAI Innovation Hackathon 8.0**.

**Live demo:** https://dpr-sakshya.onrender.com (free instance; first load may take ~50 seconds to wake)

> **Design Principle — Not a Chatbot:**  
> Mismatches are decided **solely by deterministic rules** comparing extracted values with page-level provenance, or by completeness checks. No LLM decides whether an inconsistency exists. Every observation is labelled **for officer review**, and IRC/MoRTH clause references are never fabricated.

---

## 1. Problem & Solution

NHAI reviews multi-volume DPR submissions spanning Main DPR Reports, Technical Schedules (A/B/C/D), Typical Cross Sections (TCS), and Pavement Design Reports. Manual sample-based checks frequently miss cross-document contradictions—such as culvert count mismatches, chainage shifts, segment length arithmetic errors, or conflicting bituminous layer thicknesses—leading to cost and time overruns during execution.

**DPR-Sakshya** ingests DPR PDFs, extracts tables and design parameters while preserving **document + page + raw text provenance**, normalises chainages (`km+m` ↔ metres) and context-specific terminology (`BC` as *Box Culvert* vs *Bituminous Concrete*), executes **24 deterministic validation rules (`R01–R12`, `N01–N12`)**, reports **positive controls** (checks that passed), and produces an officer-ready observation sheet with **Accept / Reject / Needs clarification** workflows and **CSV / Excel / JSON / PDF / HTML** exports.

---

## 2. Architecture

![DPR-Sakshya Architecture](docs/architecture.png)

1. **Ingestion (`ingest.py`)**: PyMuPDF (`fitz`) primary text & table extraction with `pdfplumber` secondary fallback; preserves 1-indexed page numbers and flags scanned image PDFs lacking a text layer.
2. **Normalisation (`normalise.py`)**: Parses `120+620`, `120.620`, `km 120.620`, `Ch. 120+620` to metres; handles Indian comma-formatted numbers and `mm/cm/m/km` conversions; resolves synonyms by explicit context (`structure` vs `pavement`).
3. **Extraction (`extract.py`)**: Extracts structure-ID tables, segment tables, summary counts, and design parameters with `ProvenanceValue(value, document, page, raw_text, confidence)`.
4. **Deterministic Rule Engine (`rules.py`, `real_adapter.py`)**: Runs Pack A (`R01–R12`) and Pack B (`N01–N12`) plus positive controls.
5. **Store & Exporters (`report.py`, `api.py`, `cli.py`)**: JSON-backed run & officer-decision store, FastAPI REST API, CLI, and CSV/XLSX/JSON/HTML/PDF exporters.
6. **Frontend Dashboard (`frontend/`)**: React + Vite + TypeScript dark-theme government-tech UI with upload, results dashboard, observation detail modal, and rule catalogue.

---

## 3. Rule Catalogue (24 Rules)

### Pack A — Structure-ID Tables & Design Parameters (`R01–R12`)
| Rule | Name | Default Severity | Check Description |
| :--- | :--- | :--- | :--- |
| `R01` | Structure count mismatch | Critical / Major | Count of culverts/bridges/underpasses in schedule vs report |
| `R02` | Chainage mismatch | Major | Same structure ID at different chainages across documents |
| `R03` | Dimension mismatch | Major | Span, width, or length of the same structure differs across documents |
| `R04` | Carriageway/shoulder width | Major | Carriageway or paved shoulder width differs across documents |
| `R05` | Design-speed inconsistency | Major | Ruling design speed differs across chapters/documents |
| `R06` | Missing mandatory field | Major | Schedule row with blank chainage, type, or dimension |
| `R07` | Orphan structure | Major | Structure ID present in one document but absent from the other |
| `R08` | Duplicate entry | Major | Same structure ID or same chainage + type repeated in one document |
| `R09` | Chainage sequence error | Minor | Out-of-order chainages within a single structure table |
| `R10` | Out-of-range value | Major | Chainage outside project length or implausible/non-positive dimensions |
| `R11` | Arithmetic error | Minor | Stated table totals that do not equal the sum of rows |
| `R12` | Unit/format anomaly | Advisory | Mixed units or malformed chainage notation (e.g. metres >= 1000) |

### Pack B — Real-DPR Segment Tables & Cross-Document Checks (`N01–N12`)
| Rule | Name | Default Severity | Check Description |
| :--- | :--- | :--- | :--- |
| `N01` | Segment length arithmetic | Major | Stated Length != To - From chainage span |
| `N02` | Row total arithmetic | Major | Stated Total != LHS + RHS; implausible width (> 100 m) |
| `N03` | Chainage ordering | Minor | Segment rows out of ascending chainage order |
| `N04` | Stated total vs sum of rows | Minor | Recomputed sum of segment lengths differs from stated total row |
| `N05` | Count reconciliation | Critical | Summary vs detail list vs cross-document count reconciliation |
| `N06` | Design-parameter consistency | Critical | Pavement layer thickness (BC/DBM/WMM/GSB) differs across documents |
| `N07` | Project-length consistency | Major | Total project length or end chainage differs across documents |
| `N08` | Missing mandatory information | Major | Blank annexure, missing toll-plaza chainage, or empty schedule table |
| `N09` | Wrong-manual / template leftover | Advisory | Document cites Two-Laning manual for a Four-Laning project |
| `N10` | Summary-statistic recomputation | Major | Narrative claim (e.g. ROW < 20 m length) disagrees with segment table |
| `N11` | Serial-number sequence | Advisory | Skipped Sr. No. in a summary or segment table |
| `N12` | Companion-segment omission | Major | TCS type implies service/slip road missing from service road schedule |

---

## 4. How to Run Locally

### Prerequisites
- Python 3.11+ (tested on Python 3.12)
- Node.js 18+ & npm

### Install Dependencies
```powershell
# Backend
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

# Frontend
cd frontend
npm install
cd ..
```

### One-Command Full App Launch (Backend + Built Frontend)
```powershell
$env:PYTHONPATH="backend"; .\.venv\Scripts\python.exe -m dpr_sakshya serve
```
Open **`http://127.0.0.1:8000`** (serves both the React dashboard and FastAPI `/api/*` + `/docs`).

### Development Mode (Separate Frontend Hot-Reload)
```powershell
cd frontend; npm run dev
```
Frontend dev server runs at `http://localhost:5173` (proxying `/api` to `:8000`).

### CLI Usage (No Frontend Required)
```powershell
# Run synthetic demo (generates synthetic PDFs + outputs/)
$env:PYTHONPATH="backend"; .\.venv\Scripts\python.exe -m dpr_sakshya demo-synthetic --out sample_outputs

# Validate real DPR PDFs
$env:PYTHONPATH="backend"; .\.venv\Scripts\python.exe -m dpr_sakshya validate path\to\Schedule.pdf path\to\Report.pdf --out outputs
```

### Run Tests
```powershell
$env:PYTHONPATH="backend"; .\.venv\Scripts\pytest.exe backend\tests\test_dpr_sakshya.py -v
```

---

## 5. Synthetic Demo & Data Policy

- `synthetic_demo/` contains 100% synthetic test PDFs (`SYNTHETIC_Technical_Schedule.pdf`, `SYNTHETIC_DPR_Report.pdf`) with **16 planted errors** (2 Critical, 10 Major, 3 Minor, 1 Advisory) and `ground_truth.json`.
- **Real NHAI sample DPR PDFs are never committed** to this repository (enforced in `.gitignore`).

---

## 6. Screenshots

> Run the app locally and capture screenshots of Screen 1 (Upload), Screen 2 (Results Dashboard), Screen 3 (Observation Detail Modal), and Screen 4 (Rule Catalogue) into `docs/screenshots/` before submission.

---

## 7. Limitations & Roadmap

### Current Limitations
- Requires text-layer PDFs; scanned image-only PDFs are detected and flagged for OCR preprocessing.
- Engineering CAD/GAD drawings and scanned sketches are not parsed in this prototype.
- IRC/MoRTH clause mapping is intentionally left as a domain-expert placeholder to prevent fabricated citations.

### Roadmap
- OCR pipeline integration (PaddleOCR / Tesseract) for legacy scanned annexures
- BOQ & cost-estimate unit-rate reconciliation
- GAD / Typical Cross Section drawing intelligence
- Verified, expert-curated IRC/MoRTH clause knowledge base
- GIS / KML alignment cross-checks

---

## 8. Team

- **Team Leader:** Anuj Sharma — Birla Institute of Technology, Mesra
- **Team Members:** *[Add team member names & roles here]*
