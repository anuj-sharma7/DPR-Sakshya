"""Command-line interface for DPR-Sakshya."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .report import (
    export_csv,
    export_html,
    export_json,
    export_xlsx,
    run_validation,
)
from .synthetic import generate_synthetic_demo


def _write_all_outputs(result_dict: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    export_json(result_dict, out_dir)
    export_csv(result_dict, out_dir / "observations.csv")
    export_xlsx(result_dict, out_dir / "observations.xlsx")
    export_html(result_dict, out_dir / "report.html")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dpr_sakshya",
        description="DPR-Sakshya: Deterministic evidence-linked DPR validation engine",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate one or more DPR PDF files")
    p_val.add_argument("pdfs", nargs="+", help="Paths to PDF files")
    p_val.add_argument(
        "--types",
        nargs="*",
        default=None,
        help="Optional document types matching each PDF (e.g. 'Schedule A-D' 'Main Report')",
    )
    p_val.add_argument("--out", default="outputs", help="Output directory")

    p_syn = sub.add_parser("demo-synthetic", help="Generate and validate synthetic demo PDFs")
    p_syn.add_argument("--out", default="sample_outputs", help="Output directory")
    p_syn.add_argument(
        "--synthetic-dir",
        default="synthetic_demo",
        help="Directory for synthetic demo PDFs and ground truth",
    )

    p_srv = sub.add_parser("serve", help="Start the FastAPI backend server")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8000)

    args = parser.parse_args(argv)

    if args.command == "validate":
        pdf_inputs = []
        types = args.types or []
        for idx, p in enumerate(args.pdfs):
            dtype = types[idx] if idx < len(types) else "Other"
            pdf_inputs.append((Path(p), dtype, Path(p).name))
        res = run_validation(pdf_inputs, is_synthetic=False)
        res_dict = res.to_dict()
        _write_all_outputs(res_dict, Path(args.out))
        print(
            json.dumps(
                {
                    "run_id": res.run_id,
                    "stats": res.stats,
                    "warnings": res.warnings,
                    "out_dir": str(Path(args.out).resolve()),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "demo-synthetic":
        paths = generate_synthetic_demo(args.synthetic_dir)
        pdf_inputs = [
            (paths["schedule_pdf"], "Schedule A-D", "SYNTHETIC_Technical_Schedule.pdf"),
            (paths["report_pdf"], "Main Report", "SYNTHETIC_DPR_Report.pdf"),
        ]
        res = run_validation(pdf_inputs, is_synthetic=True, run_id="synthetic-demo")
        res_dict = res.to_dict()
        _write_all_outputs(res_dict, Path(args.out))
        print(
            json.dumps(
                {
                    "run_id": res.run_id,
                    "is_synthetic": True,
                    "stats": res.stats,
                    "positive_controls": len(res.positive_controls),
                    "out_dir": str(Path(args.out).resolve()),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "serve":
        import uvicorn

        uvicorn.run("dpr_sakshya.api:app", host=args.host, port=args.port, reload=False)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
