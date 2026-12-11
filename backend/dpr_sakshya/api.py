"""FastAPI backend for DPR-Sakshya."""

from __future__ import annotations

import json
import logging
import tempfile
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .models import ToleranceConfig
from .report import (
    ObservationStore,
    compare_runs,
    export_csv,
    export_html,
    export_pdf,
    export_xlsx,
    run_validation,
)
from .synthetic import generate_synthetic_demo

app = FastAPI(
    title="DPR-Sakshya API",
    version="0.1.0",
    description="Deterministic, evidence-linked validation engine for NHAI Detailed Project Reports.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

logger = logging.getLogger("dpr_sakshya.api")
MAX_FILES_PER_RUN = 20
MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB per PDF

store = ObservationStore()
SYNTHETIC_DIR = Path("synthetic_demo")


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
    logger.info("%s %s -> %d (%.2f ms)", request.method, request.url.path, response.status_code, elapsed_ms)
    return response


class DecisionRequest(BaseModel):
    decision: str  # "Accept" | "Reject" | "Needs clarification" | ""
    remarks: str = ""
    officer_role: str = "NHAI Reviewing Officer"


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "dpr-sakshya",
        "version": __version__,
        "store_writable": store.store_dir.exists(),
        "synthetic_demo_ready": (SYNTHETIC_DIR / "SYNTHETIC_Technical_Schedule.pdf").exists(),
    }


@app.post("/api/validate")
async def validate_pdfs(
    files: list[UploadFile] = File(...),
    doc_types: Optional[str] = Form(default=None),
    tolerances: Optional[str] = Form(default=None),
) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="No PDF files uploaded.")
    if len(files) > MAX_FILES_PER_RUN:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files ({len(files)}). Maximum {MAX_FILES_PER_RUN} PDFs per run.",
        )

    parsed_types: list[str] = []
    if doc_types:
        try:
            loaded = json.loads(doc_types)
            if isinstance(loaded, list):
                parsed_types = [str(x) for x in loaded]
        except json.JSONDecodeError:
            parsed_types = [x.strip() for x in doc_types.split(",") if x.strip()]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        pdf_inputs: list[tuple[Path, str, Optional[str]]] = []

        for idx, up in enumerate(files):
            fname = up.filename or f"document_{idx + 1}.pdf"
            if not fname.lower().endswith(".pdf"):
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported file '{fname}'. Only PDF files are accepted.",
                )
            raw_bytes = await up.read()
            if len(raw_bytes) > MAX_FILE_SIZE_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"File '{fname}' exceeds the 50 MB per-file upload limit.",
                )
            if not raw_bytes.startswith(b"%PDF-"):
                raise HTTPException(
                    status_code=400,
                    detail=f"File '{fname}' is not a valid PDF (missing %PDF- header).",
                )
            dest = tmp / f"{idx}_{Path(fname).name}"
            dest.write_bytes(raw_bytes)
            dtype = parsed_types[idx] if idx < len(parsed_types) else "Other"
            pdf_inputs.append((dest, dtype, Path(fname).name))

        tol_cfg = ToleranceConfig()
        if tolerances:
            try:
                tol_data = json.loads(tolerances)
                if isinstance(tol_data, dict):
                    tol_cfg = ToleranceConfig(
                        chainage_tol_m=float(tol_data.get("chainage_tol_m", 1.0)),
                        dimension_tol_m=float(tol_data.get("dimension_tol_m", 0.05)),
                        segment_length_tol_m=float(tol_data.get("segment_length_tol_m", 1.0)),
                        project_length_tol_km=float(tol_data.get("project_length_tol_km", 0.0005)),
                        max_plausible_width_m=float(tol_data.get("max_plausible_width_m", 100.0)),
                    )
            except (json.JSONDecodeError, TypeError, ValueError):
                pass

        try:
            result = run_validation(pdf_inputs, is_synthetic=False, tolerances=tol_cfg)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if result.stats.get("rows_checked", 0) == 0 and not result.observations:
            result.warnings.append(
                "No structured tables were extracted from the uploaded PDF(s). "
                "If the PDFs are scanned images, OCR preprocessing is required."
            )

        store.save(result)
        return {
            "run_id": result.run_id,
            "is_synthetic": result.is_synthetic,
            "stats": result.stats,
            "warnings": result.warnings,
        }


@app.post("/api/demo/synthetic")
def run_synthetic_demo_endpoint() -> dict:
    sched = SYNTHETIC_DIR / "SYNTHETIC_Technical_Schedule.pdf"
    rep = SYNTHETIC_DIR / "SYNTHETIC_DPR_Report.pdf"
    if not sched.exists() or not rep.exists():
        paths = generate_synthetic_demo(SYNTHETIC_DIR)
        sched = paths["schedule_pdf"]
        rep = paths["report_pdf"]

    pdf_inputs = [
        (sched, "Schedule A-D", "SYNTHETIC_Technical_Schedule.pdf"),
        (rep, "Main Report", "SYNTHETIC_DPR_Report.pdf"),
    ]
    result = run_validation(pdf_inputs, is_synthetic=True)
    store.save(result)
    return {
        "run_id": result.run_id,
        "is_synthetic": True,
        "stats": result.stats,
        "warnings": result.warnings,
    }


@app.get("/api/demo/synthetic/files/{filename}")
def download_synthetic_file(filename: str):
    allowed = {
        "SYNTHETIC_Technical_Schedule.pdf",
        "SYNTHETIC_DPR_Report.pdf",
        "ground_truth.json",
    }
    if filename not in allowed:
        raise HTTPException(status_code=404, detail="Synthetic demo file not found.")
    target = SYNTHETIC_DIR / filename
    if not target.exists():
        generate_synthetic_demo(SYNTHETIC_DIR)
    media = "application/pdf" if filename.endswith(".pdf") else "application/json"
    return FileResponse(target, media_type=media, filename=filename)


@app.get("/api/runs")
def list_runs() -> dict:
    return {"runs": store.list_runs()}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    data = store.load(run_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    return {
        "run_id": data["run_id"],
        "created_at": data["created_at"],
        "is_synthetic": data.get("is_synthetic", False),
        "documents": data.get("documents", []),
        "stats": data.get("stats", {}),
        "positive_controls": data.get("positive_controls", []),
        "warnings": data.get("warnings", []),
    }


@app.get("/api/runs/{run_id}/observations")
def get_observations(
    run_id: str,
    severity: str = Query(default=""),
    q: str = Query(default=""),
) -> dict:
    data = store.load(run_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

    items = data.get("observations", [])
    if severity and severity.lower() != "all":
        items = [o for o in items if o.get("severity", "").lower() == severity.lower()]
    if q.strip():
        needle = q.strip().lower()
        items = [
            o
            for o in items
            if needle in o.get("entity", "").lower()
            or needle in o.get("finding", "").lower()
            or needle in o.get("evidence_a", "").lower()
            or needle in o.get("evidence_b", "").lower()
            or needle in o.get("rule_id", "").lower()
            or needle in o.get("rule_name", "").lower()
            or needle in o.get("observation_id", "").lower()
        ]
    return {"run_id": run_id, "count": len(items), "observations": items}


@app.post("/api/runs/{run_id}/observations/{obs_id}/decision")
def set_officer_decision(run_id: str, obs_id: str, body: DecisionRequest) -> dict:
    allowed = {"", "Accept", "Reject", "Needs clarification"}
    if body.decision not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision '{body.decision}'. Must be one of {sorted(allowed)}.",
        )
    updated = store.update_decision(
        run_id, obs_id, body.decision, body.remarks, officer_role=body.officer_role
    )
    if updated is None:
        raise HTTPException(
            status_code=404, detail=f"Observation '{obs_id}' in run '{run_id}' not found."
        )
    return {"status": "updated", "observation": updated}


@app.get("/api/runs/{run_id}/compare/{other_run_id}")
def compare_two_runs(run_id: str, other_run_id: str) -> dict:
    base = store.load(run_id)
    rev = store.load(other_run_id)
    if base is None:
        raise HTTPException(status_code=404, detail=f"Baseline run '{run_id}' not found.")
    if rev is None:
        raise HTTPException(status_code=404, detail=f"Revised run '{other_run_id}' not found.")
    return compare_runs(base, rev)


@app.get("/api/runs/{run_id}/export")
def export_run(
    run_id: str,
    format: str = Query(default="json", pattern="^(csv|xlsx|json|pdf|html)$"),
):
    data = store.load(run_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

    export_dir = store.store_dir / f"{run_id}_exports"
    export_dir.mkdir(parents=True, exist_ok=True)

    if format == "json":
        return JSONResponse(content=data)
    if format == "csv":
        p = export_csv(data, export_dir / f"{run_id}_observations.csv")
        return FileResponse(p, media_type="text/csv", filename=p.name)
    if format == "xlsx":
        p = export_xlsx(data, export_dir / f"{run_id}_observations.xlsx")
        return FileResponse(
            p,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=p.name,
        )
    if format == "html":
        p = export_html(data, export_dir / f"{run_id}_report.html")
        return FileResponse(p, media_type="text/html", filename=p.name)
    if format == "pdf":
        p = export_pdf(data, export_dir / f"{run_id}_observations.pdf")
        return FileResponse(p, media_type="application/pdf", filename=p.name)

    raise HTTPException(status_code=400, detail=f"Unsupported export format: {format}")


# Serve built React dashboard at '/' when frontend/dist exists (single-command launch)
_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIST), html=True), name="frontend")
