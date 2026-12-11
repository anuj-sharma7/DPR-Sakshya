import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Download,
  FileCheck2,
  FileText,
  Filter,
  GitCompare,
  Info,
  Play,
  Search,
  ShieldCheck,
  Sliders,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import {
  DocType,
  Observation,
  OfficerDecision,
  RULE_CATALOGUE,
  Severity,
  ToleranceConfig,
  ValidationRun,
} from "./types";

type Screen = "upload" | "dashboard" | "about";
type ProgressStage = "idle" | "ingesting" | "extracting" | "validating" | "done";

interface SelectedFile {
  file: File;
  docType: DocType;
}

interface RecentRunItem {
  run_id: string;
  created_at: string;
  is_synthetic: boolean;
  documents_count: number;
  total_observations: number;
}

const API_BASE = "";

function guessDocType(name: string): DocType {
  const low = name.toLowerCase();
  if (low.includes("schedule")) return "Schedule A-D";
  if (low.includes("tcs") || low.includes("cross")) return "TCS";
  if (low.includes("report") || low.includes("dpr")) return "Main Report";
  return "Other";
}

function decisionClass(dec: OfficerDecision): string {
  if (dec === "Accept") return "selected-Accept";
  if (dec === "Reject") return "selected-Reject";
  if (dec === "Needs clarification") return "selected-Clarify";
  return "";
}

export default function App() {
  const [screen, setScreen] = useState<Screen>("upload");
  const [files, setFiles] = useState<SelectedFile[]>([]);
  const [dragOver, setDragOver] = useState(false);
  const [stage, setStage] = useState<ProgressStage>("idle");
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [runData, setRunData] = useState<ValidationRun | null>(null);

  // Dashboard filters
  const [sevFilter, setSevFilter] = useState<Severity | "All">("All");
  const [pendingOnly, setPendingOnly] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [detailObs, setDetailObs] = useState<Observation | null>(null);
  const [modalRemarks, setModalRemarks] = useState("");
  const [recentRuns, setRecentRuns] = useState<RecentRunItem[]>([]);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [showTolerances, setShowTolerances] = useState(false);
  const [tolerances, setTolerances] = useState<ToleranceConfig>({
    chainage_tol_m: 1.0,
    dimension_tol_m: 0.05,
    segment_length_tol_m: 1.0,
    max_plausible_width_m: 100.0,
  });
  const [officerRole, setOfficerRole] = useState("Project Director (PD)");
  const [compareTargetId, setCompareTargetId] = useState("");
  const [compareResult, setCompareResult] = useState<{
    summary: { resolved_count: number; persistent_count: number; new_issues_count: number };
    resolved: Observation[];
    new_issues: Observation[];
  } | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const loadRecentRuns = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/runs`);
      if (res.ok) {
        const data = await res.json();
        setRecentRuns(data.runs || []);
      }
    } catch {
      // backend may still be starting
    }
  };

  useEffect(() => {
    loadRecentRuns();
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && detailObs) {
        setDetailObs(null);
      } else if (
        e.key === "/" &&
        screen === "dashboard" &&
        !detailObs &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [detailObs, screen]);

  const addFiles = (incoming: FileList | null) => {
    if (!incoming) return;
    const next: SelectedFile[] = [];
    for (let i = 0; i < incoming.length; i++) {
      const f = incoming[i];
      next.push({ file: f, docType: guessDocType(f.name) });
    }
    setFiles((prev) => [...prev, ...next]);
    setErrorMsg("");
  };

  const removeFile = (idx: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const updateDocType = (idx: number, docType: DocType) => {
    setFiles((prev) => prev.map((item, i) => (i === idx ? { ...item, docType } : item)));
  };

  const fetchFullRun = async (runId: string) => {
    const [rMeta, rObs] = await Promise.all([
      fetch(`${API_BASE}/api/runs/${runId}`),
      fetch(`${API_BASE}/api/runs/${runId}/observations`),
    ]);
    if (!rMeta.ok || !rObs.ok) {
      throw new Error("Failed to load validation results from server.");
    }
    const meta = await rMeta.json();
    const obsData = await rObs.json();
    const full: ValidationRun = {
      ...meta,
      observations: obsData.observations || [],
    };
    setRunData(full);
    setSevFilter("All");
    setPendingOnly(false);
    setSearchQuery("");
    setStage("done");
    setScreen("dashboard");
    loadRecentRuns();
  };

  const copyObservationSummary = async (obs: Observation) => {
    const text = [
      `[${obs.severity.toUpperCase()}] ${obs.observation_id} (${obs.rule_id}: ${obs.rule_name})`,
      `Entity: ${obs.entity}`,
      `Finding: ${obs.finding}`,
      `Evidence A: ${obs.value_a} — ${obs.evidence_a}`,
      `Evidence B: ${obs.value_b} — ${obs.evidence_b}`,
      `Action: ${obs.suggested_action}`,
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(obs.observation_id);
      setTimeout(() => setCopiedId((prev) => (prev === obs.observation_id ? null : prev)), 1500);
    } catch {
      // clipboard blocked
    }
  };

  const handleRunValidation = async () => {
    if (files.length === 0) return;
    setErrorMsg("");
    setStage("ingesting");
    try {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f.file));
      fd.append("doc_types", JSON.stringify(files.map((f) => f.docType)));
      fd.append("tolerances", JSON.stringify(tolerances));

      setTimeout(() => setStage((s) => (s === "ingesting" ? "extracting" : s)), 350);
      setTimeout(() => setStage((s) => (s === "extracting" ? "validating" : s)), 750);

      const res = await fetch(`${API_BASE}/api/validate`, { method: "POST", body: fd });
      const payload = await res.json();
      if (!res.ok) {
        throw new Error(payload.detail || "Validation failed.");
      }
      await fetchFullRun(payload.run_id);
    } catch (err) {
      setStage("idle");
      setErrorMsg(err instanceof Error ? err.message : "Validation request failed.");
    }
  };

  const handleSyntheticDemo = async () => {
    setErrorMsg("");
    setStage("ingesting");
    try {
      setTimeout(() => setStage((s) => (s === "ingesting" ? "extracting" : s)), 250);
      setTimeout(() => setStage((s) => (s === "extracting" ? "validating" : s)), 550);
      const res = await fetch(`${API_BASE}/api/demo/synthetic`, { method: "POST" });
      const payload = await res.json();
      if (!res.ok) {
        throw new Error(payload.detail || "Synthetic demo failed.");
      }
      await fetchFullRun(payload.run_id);
    } catch (err) {
      setStage("idle");
      setErrorMsg(
        err instanceof Error
          ? `${err.message} — Make sure the FastAPI backend is running on port 8000.`
          : "Synthetic demo failed."
      );
    }
  };

  const handleDecision = async (
    obsId: string,
    decision: OfficerDecision,
    remarks: string
  ) => {
    if (!runData) return;
    try {
      const res = await fetch(
        `${API_BASE}/api/runs/${runData.run_id}/observations/${obsId}/decision`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision, remarks, officer_role: officerRole }),
        }
      );
      if (!res.ok) return;
      const data = await res.json();
      const updatedObs: Observation = data.observation;
      setRunData((prev) =>
        prev
          ? {
              ...prev,
              observations: prev.observations.map((o) =>
                o.observation_id === obsId ? updatedObs : o
              ),
            }
          : prev
      );
      if (detailObs && detailObs.observation_id === obsId) {
        setDetailObs(updatedObs);
      }
    } catch {
      // ignore transient network failure
    }
  };

  const filteredObservations = useMemo(() => {
    if (!runData) return [];
    const needle = searchQuery.trim().toLowerCase();
    return runData.observations.filter((o) => {
      if (sevFilter !== "All" && o.severity !== sevFilter) return false;
      if (pendingOnly && o.officer_decision) return false;
      if (!needle) return true;
      return (
        o.entity.toLowerCase().includes(needle) ||
        o.finding.toLowerCase().includes(needle) ||
        o.evidence_a.toLowerCase().includes(needle) ||
        o.evidence_b.toLowerCase().includes(needle) ||
        o.rule_id.toLowerCase().includes(needle) ||
        o.rule_name.toLowerCase().includes(needle) ||
        o.observation_id.toLowerCase().includes(needle)
      );
    });
  }, [runData, sevFilter, pendingOnly, searchQuery]);

  const reviewStats = useMemo(() => {
    if (!runData) return { total: 0, reviewed: 0, accept: 0, reject: 0, clarify: 0, pending: 0 };
    let accept = 0;
    let reject = 0;
    let clarify = 0;
    for (const o of runData.observations) {
      if (o.officer_decision === "Accept") accept++;
      else if (o.officer_decision === "Reject") reject++;
      else if (o.officer_decision === "Needs clarification") clarify++;
    }
    const total = runData.observations.length;
    const reviewed = accept + reject + clarify;
    return { total, reviewed, accept, reject, clarify, pending: total - reviewed };
  }, [runData]);

  const ruleChartEntries = useMemo(() => {
    if (!runData) return [];
    return Object.entries(runData.stats.rule_counts || {}).sort((a, b) => b[1] - a[1]);
  }, [runData]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <button
            type="button"
            className="brand"
            onClick={() => setScreen("upload")}
            aria-label="Go to DPR-Sakshya home"
          >
            <div className="brand-mark">
              <ShieldCheck size={20} />
            </div>
            <div>
              <div className="brand-title">
                DPR-Sakshya
                <span className="hackathon-badge">NHAI Innovation Hackathon 8.0</span>
              </div>
              <div className="brand-sub">
                Deterministic, Evidence-Linked DPR Cross-Verification Engine
              </div>
            </div>
          </button>

          <nav className="nav-tabs" aria-label="Main navigation">
            <button
              type="button"
              className={`nav-btn ${screen === "upload" ? "active" : ""}`}
              onClick={() => setScreen("upload")}
            >
              <Upload size={15} /> Upload &amp; Run
            </button>
            <button
              type="button"
              className={`nav-btn ${screen === "dashboard" ? "active" : ""}`}
              onClick={() => setScreen("dashboard")}
              disabled={!runData}
            >
              <FileCheck2 size={15} /> Results Dashboard
              {runData ? ` (${runData.stats.total_observations})` : ""}
            </button>
            <button
              type="button"
              className={`nav-btn ${screen === "about" ? "active" : ""}`}
              onClick={() => setScreen("about")}
            >
              <BookOpen size={15} /> Method &amp; Rules (24)
            </button>
          </nav>
        </div>
      </header>

      <main className="main-content">
        {/* SCREEN 1: UPLOAD & LANDING */}
        {screen === "upload" && (
          <section aria-label="Upload DPR Documents">
            <div className="hero-card">
              <div className="hero-top">
                <div>
                  <span className="hackathon-badge">NHAI Innovation Hackathon 8.0 Prototype</span>
                  <h1 className="hero-h1">DPR-Sakshya</h1>
                  <p className="hero-pitch">
                    Evidence-linked automated review of National Highway DPRs. Extract tables and
                    design parameters with page-level provenance, run 24 deterministic cross-checks,
                    and generate an officer-ready observation sheet.
                  </p>
                  <div className="principle-pill">
                    <Info size={16} />
                    Not a chatbot. Mismatches are decided by deterministic rules. Every flag carries
                    page-level evidence.
                  </div>
                </div>
              </div>

              <div className="upload-grid">
                <div>
                  <div
                    role="button"
                    tabIndex={0}
                    aria-label="Drop DPR PDF files here or click to browse"
                    className={`dropzone ${dragOver ? "drag-over" : ""}`}
                    onClick={() => fileInputRef.current?.click()}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") fileInputRef.current?.click();
                    }}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDragOver(true);
                    }}
                    onDragLeave={() => setDragOver(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragOver(false);
                      addFiles(e.dataTransfer.files);
                    }}
                  >
                    <Upload size={30} color="#FFD166" />
                    <div style={{ fontWeight: 700, marginTop: 10 }}>
                      Drag &amp; drop DPR PDFs here, or click to select
                    </div>
                    <div style={{ fontSize: 12.5, color: "#7E91B0", marginTop: 4 }}>
                      Upload Main Report, Technical Schedules (A-D), TCS, or Pavement Design PDFs
                    </div>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".pdf,application/pdf"
                      multiple
                      hidden
                      onChange={(e) => addFiles(e.target.files)}
                    />
                  </div>

                  {files.length > 0 && (
                    <div className="file-list" aria-label="Selected PDF files">
                      {files.map((item, idx) => (
                        <div className="file-row" key={`${item.file.name}-${idx}`}>
                          <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
                            <FileText size={16} color="#10B981" />
                            <span
                              style={{
                                overflow: "hidden",
                                textOverflow: "ellipsis",
                                whiteSpace: "nowrap",
                              }}
                            >
                              {item.file.name}
                            </span>
                            <span style={{ color: "#7E91B0", fontSize: 11.5 }}>
                              ({(item.file.size / 1024).toFixed(1)} KB)
                            </span>
                          </div>
                          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <select
                              className="file-select"
                              aria-label={`Document type for ${item.file.name}`}
                              value={item.docType}
                              onChange={(e) => updateDocType(idx, e.target.value as DocType)}
                            >
                              <option value="Main Report">Main Report</option>
                              <option value="Schedule A-D">Schedule A-D</option>
                              <option value="TCS">TCS</option>
                              <option value="Other">Other</option>
                            </select>
                            <button
                              type="button"
                              className="btn-ghost"
                              aria-label={`Remove ${item.file.name}`}
                              onClick={() => removeFile(idx)}
                            >
                              <X size={14} />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {errorMsg && (
                    <div className="error-banner" role="alert">
                      {errorMsg}
                    </div>
                  )}
                </div>

                <div className="action-panel">
                  <div>
                    <h2 style={{ fontSize: 16, margin: "0 0 6px" }}>Run Validation Pipeline</h2>
                    <p style={{ fontSize: 13, color: "#B6C3D9", margin: 0 }}>
                      All findings are labelled <strong>for officer review</strong>. Low-confidence
                      extractions are flagged for manual verification rather than asserted as errors.
                    </p>

                    {stage !== "idle" && (
                      <div className="progress-strip" aria-live="polite">
                        {(["ingesting", "extracting", "validating", "done"] as const).map((s) => {
                          const order = ["ingesting", "extracting", "validating", "done"];
                          const curIdx = order.indexOf(stage);
                          const thisIdx = order.indexOf(s);
                          const cls =
                            thisIdx < curIdx ? "done" : thisIdx === curIdx ? "active" : "";
                          return (
                            <span key={s} className={`step-pill ${cls}`}>
                              {s}
                            </span>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    <button
                      type="button"
                      className="btn-ghost"
                      style={{ justifyContent: "space-between", fontSize: 12.5 }}
                      onClick={() => setShowTolerances((s) => !s)}
                    >
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <Sliders size={14} /> Validation Tolerances
                      </span>
                      <span>{showTolerances ? "Hide" : "Configure"}</span>
                    </button>

                    {showTolerances && (
                      <div
                        style={{
                          display: "grid",
                          gridTemplateColumns: "1fr 1fr",
                          gap: 8,
                          background: "#0B1220",
                          border: "1px solid #233454",
                          borderRadius: 10,
                          padding: 10,
                          fontSize: 12,
                        }}
                      >
                        <label>
                          Chainage tol (m)
                          <input
                            type="number"
                            step="0.5"
                            className="file-select"
                            style={{ width: "100%", marginTop: 4 }}
                            value={tolerances.chainage_tol_m}
                            onChange={(e) =>
                              setTolerances((t) => ({
                                ...t,
                                chainage_tol_m: Number(e.target.value) || 0,
                              }))
                            }
                          />
                        </label>
                        <label>
                          Dimension tol (m)
                          <input
                            type="number"
                            step="0.01"
                            className="file-select"
                            style={{ width: "100%", marginTop: 4 }}
                            value={tolerances.dimension_tol_m}
                            onChange={(e) =>
                              setTolerances((t) => ({
                                ...t,
                                dimension_tol_m: Number(e.target.value) || 0,
                              }))
                            }
                          />
                        </label>
                        <label>
                          Segment len tol (m)
                          <input
                            type="number"
                            step="0.5"
                            className="file-select"
                            style={{ width: "100%", marginTop: 4 }}
                            value={tolerances.segment_length_tol_m}
                            onChange={(e) =>
                              setTolerances((t) => ({
                                ...t,
                                segment_length_tol_m: Number(e.target.value) || 0,
                              }))
                            }
                          />
                        </label>
                        <label>
                          Max width (m)
                          <input
                            type="number"
                            step="10"
                            className="file-select"
                            style={{ width: "100%", marginTop: 4 }}
                            value={tolerances.max_plausible_width_m}
                            onChange={(e) =>
                              setTolerances((t) => ({
                                ...t,
                                max_plausible_width_m: Number(e.target.value) || 100,
                              }))
                            }
                          />
                        </label>
                      </div>
                    )}

                    <button
                      type="button"
                      className="btn-primary"
                      disabled={files.length === 0 || (stage !== "idle" && stage !== "done")}
                      onClick={handleRunValidation}
                    >
                      <Play size={16} /> Run Validation ({files.length} PDF
                      {files.length === 1 ? "" : "s"})
                    </button>

                    <button
                      type="button"
                      className="btn-amber"
                      disabled={stage !== "idle" && stage !== "done"}
                      onClick={handleSyntheticDemo}
                    >
                      <Sparkles size={16} /> Try Synthetic Demo (16 Planted Errors)
                    </button>

                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "center" }}>
                      <a
                        href={`${API_BASE}/api/demo/synthetic/files/SYNTHETIC_Technical_Schedule.pdf`}
                        target="_blank"
                        rel="noreferrer"
                        className="btn-ghost"
                        style={{ fontSize: 11.5, textDecoration: "none" }}
                      >
                        <Download size={12} /> Sample Schedule PDF
                      </a>
                      <a
                        href={`${API_BASE}/api/demo/synthetic/files/SYNTHETIC_DPR_Report.pdf`}
                        target="_blank"
                        rel="noreferrer"
                        className="btn-ghost"
                        style={{ fontSize: 11.5, textDecoration: "none" }}
                      >
                        <Download size={12} /> Sample Report PDF
                      </a>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {recentRuns.length > 0 && (
              <div className="panel-card" style={{ marginBottom: 20 }}>
                <h2 className="panel-title">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                    <Clock size={15} color="#FFD166" /> Recent Validation Runs (Click to Reopen)
                  </span>
                </h2>
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  {recentRuns.slice(0, 6).map((r) => (
                    <button
                      key={r.run_id}
                      type="button"
                      className="btn-ghost"
                      onClick={() => fetchFullRun(r.run_id)}
                    >
                      <span className="mono" style={{ color: "#FFD166" }}>{r.run_id}</span>
                      <span>· {r.total_observations} obs</span>
                      {r.is_synthetic && (
                        <span style={{ fontSize: 10.5, color: "#6EE7B7" }}>(Synthetic)</span>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="how-strip" aria-label="How DPR-Sakshya works">
              <div className="how-card">
                <div className="how-num">Step 01</div>
                <div className="how-title">Upload PDFs</div>
                <p className="how-desc">
                  Ingest DPR reports, technical schedules, and TCS tables via PyMuPDF &amp;
                  pdfplumber.
                </p>
              </div>
              <div className="how-card">
                <div className="how-num">Step 02</div>
                <div className="how-title">Extract with Provenance</div>
                <p className="how-desc">
                  Normalise chainages (km+m), units, and terms while retaining document, page, and
                  raw text.
                </p>
              </div>
              <div className="how-card">
                <div className="how-num">Step 03</div>
                <div className="how-title">Deterministic Cross-Checks</div>
                <p className="how-desc">
                  Execute Pack A (R01-R12) &amp; Pack B (N01-N12) rules plus positive controls.
                </p>
              </div>
              <div className="how-card">
                <div className="how-num">Step 04</div>
                <div className="how-title">Observation Sheet</div>
                <p className="how-desc">
                  Review side-by-side evidence, record officer decisions, and export CSV/XLSX/PDF.
                </p>
              </div>
            </div>
          </section>
        )}

        {/* SCREEN 2: RESULTS DASHBOARD */}
        {screen === "dashboard" && runData && (
          <section aria-label="Validation Results Dashboard">
            {runData.is_synthetic && (
              <div className="synthetic-banner" role="status">
                <AlertTriangle size={18} />
                SYNTHETIC DEMO MODE — Results below are from bundled synthetic test PDFs
                (16 planted errors across R01-R12). Never present as real NHAI DPR findings.
              </div>
            )}

            {runData.warnings.length > 0 && (
              <div className="warning-banner" role="status">
                <strong>Ingestion / Extraction Notices:</strong>
                <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>
                  {runData.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="stats-grid">
              <div className="stat-card">
                <div className="stat-label">Documents</div>
                <div className="stat-val">{runData.stats.documents_count}</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Pages Processed</div>
                <div className="stat-val">{runData.stats.pages_processed}</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Rows Checked</div>
                <div className="stat-val">{runData.stats.rows_checked}</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Rows Passed Cleanly</div>
                <div className="stat-val" style={{ color: "#6EE7B7" }}>
                  {runData.stats.rows_passed}
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Observations (Review)</div>
                <div className="stat-val" style={{ color: "#FFD166" }}>
                  {runData.stats.total_observations}
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Runtime</div>
                <div className="stat-val">{runData.stats.runtime_ms} ms</div>
              </div>
            </div>

            {/* Charts */}
            <div className="charts-grid">
              <div className="panel-card">
                <h3 className="panel-title">Severity Distribution</h3>
                {(
                  [
                    ["Critical", "#EF4444"],
                    ["Major", "#F97316"],
                    ["Minor", "#EAB308"],
                    ["Advisory", "#10B981"],
                  ] as const
                ).map(([sev, color]) => {
                  const cnt = runData.stats.severity_counts[sev] || 0;
                  const pct =
                    runData.stats.total_observations > 0
                      ? (cnt / runData.stats.total_observations) * 100
                      : 0;
                  return (
                    <div className="bar-row" key={sev}>
                      <span>{sev}</span>
                      <div className="bar-track">
                        <div className="bar-fill" style={{ width: `${pct}%`, background: color }} />
                      </div>
                      <span className="mono" style={{ textAlign: "right" }}>
                        {cnt}
                      </span>
                    </div>
                  );
                })}
              </div>

              <div className="panel-card">
                <h3 className="panel-title">Observations by Rule</h3>
                {ruleChartEntries.length === 0 ? (
                  <p style={{ fontSize: 13, color: "#7E91B0" }}>No rule flags raised.</p>
                ) : (
                  ruleChartEntries.slice(0, 6).map(([rule, cnt]) => {
                    const maxCnt = ruleChartEntries[0][1] || 1;
                    return (
                      <div className="bar-row" key={rule}>
                        <span className="mono">{rule}</span>
                        <div className="bar-track">
                          <div
                            className="bar-fill"
                            style={{ width: `${(cnt / maxCnt) * 100}%`, background: "#FFD166" }}
                          />
                        </div>
                        <span className="mono" style={{ textAlign: "right" }}>
                          {cnt}
                        </span>
                      </div>
                    );
                  })
                )}
              </div>

              <div className="panel-card">
                <h3 className="panel-title">Rows Passed vs Flagged</h3>
                {(() => {
                  const total = Math.max(1, runData.stats.rows_checked);
                  const passedPct = Math.round((runData.stats.rows_passed / total) * 100);
                  const flaggedPct = 100 - passedPct;
                  return (
                    <div>
                      <div className="bar-row">
                        <span>Passed</span>
                        <div className="bar-track">
                          <div
                            className="bar-fill"
                            style={{ width: `${passedPct}%`, background: "#10B981" }}
                          />
                        </div>
                        <span className="mono">{passedPct}%</span>
                      </div>
                      <div className="bar-row">
                        <span>Flagged</span>
                        <div className="bar-track">
                          <div
                            className="bar-fill"
                            style={{ width: `${flaggedPct}%`, background: "#F97316" }}
                          />
                        </div>
                        <span className="mono">{flaggedPct}%</span>
                      </div>
                      <p style={{ fontSize: 12, color: "#7E91B0", marginTop: 12 }}>
                        Positive controls verified: {runData.positive_controls.length}
                      </p>
                    </div>
                  );
                })()}
              </div>
            </div>

            {/* Positive Controls */}
            <div className="panel-card" style={{ marginBottom: 20 }}>
              <h3 className="panel-title">
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <CheckCircle2 size={16} color="#10B981" /> Positive Controls (Checks That Passed)
                </span>
                <span style={{ fontSize: 12, color: "#6EE7B7" }}>
                  {runData.positive_controls.length} verified
                </span>
              </h3>
              {runData.positive_controls.length === 0 ? (
                <p style={{ fontSize: 13, color: "#7E91B0", margin: 0 }}>
                  No cross-document positive controls matched in this run.
                </p>
              ) : (
                <div className="pc-grid">
                  {runData.positive_controls.map((pc) => (
                    <div className="pc-item" key={pc.control_id}>
                      <div style={{ fontWeight: 700, color: "#6EE7B7" }}>
                        {pc.control_id} · {pc.rule_id} — {pc.check_name}
                      </div>
                      <div style={{ marginTop: 4, color: "#E2E8F0" }}>{pc.summary}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Revision Diff (R1 vs R2) */}
            {recentRuns.filter((r) => r.run_id !== runData.run_id).length > 0 && (
              <div className="panel-card" style={{ marginBottom: 20 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 8, fontWeight: 700, fontSize: 13.5 }}>
                    <GitCompare size={16} color="#FFD166" /> Revision Diff (Compare Against Baseline Run)
                  </span>
                  <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <select
                      className="file-select"
                      aria-label="Select baseline run to compare"
                      value={compareTargetId}
                      onChange={(e) => setCompareTargetId(e.target.value)}
                    >
                      <option value="">Select baseline run...</option>
                      {recentRuns
                        .filter((r) => r.run_id !== runData.run_id)
                        .map((r) => (
                          <option key={r.run_id} value={r.run_id}>
                            {r.run_id} ({r.total_observations} obs)
                          </option>
                        ))}
                    </select>
                    <button
                      type="button"
                      className="btn-ghost"
                      disabled={!compareTargetId}
                      onClick={async () => {
                        if (!compareTargetId) return;
                        const res = await fetch(
                          `${API_BASE}/api/runs/${compareTargetId}/compare/${runData.run_id}`
                        );
                        if (res.ok) setCompareResult(await res.json());
                      }}
                    >
                      Compare
                    </button>
                  </div>
                </div>
                {compareResult && (
                  <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginTop: 12, fontSize: 13 }}>
                    <span style={{ color: "#6EE7B7", fontWeight: 700 }}>
                      Resolved: {compareResult.summary.resolved_count}
                    </span>
                    <span style={{ color: "#FFD166", fontWeight: 700 }}>
                      Persistent: {compareResult.summary.persistent_count}
                    </span>
                    <span style={{ color: "#FCA5A5", fontWeight: 700 }}>
                      New Regressions: {compareResult.summary.new_issues_count}
                    </span>
                  </div>
                )}
              </div>
            )}

            {/* Officer Review Progress */}
            <div className="panel-card" style={{ marginBottom: 20 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 8 }}>
                <strong style={{ fontSize: 13.5 }}>
                  Officer Review Progress: {reviewStats.reviewed} / {reviewStats.total} reviewed
                </strong>
                <div style={{ display: "flex", gap: 12, fontSize: 12, color: "#B6C3D9", flexWrap: "wrap" }}>
                  <span style={{ color: "#6EE7B7" }}>Accept: {reviewStats.accept}</span>
                  <span style={{ color: "#FCA5A5" }}>Reject: {reviewStats.reject}</span>
                  <span style={{ color: "#FFD166" }}>Clarify: {reviewStats.clarify}</span>
                  <span>Pending: {reviewStats.pending}</span>
                </div>
              </div>
              <div className="bar-track" style={{ height: 10 }}>
                <div
                  className="bar-fill"
                  style={{
                    width: `${reviewStats.total ? (reviewStats.reviewed / reviewStats.total) * 100 : 0}%`,
                    background: "linear-gradient(90deg, #0A7A5C, #10B981)",
                  }}
                />
              </div>
            </div>

            {/* Filters & Exports */}
            <div className="filter-bar">
              <div className="chips" role="group" aria-label="Filter observations by severity">
                {(["All", "Critical", "Major", "Minor", "Advisory"] as const).map((sev) => {
                  const cnt =
                    sev === "All"
                      ? runData.stats.total_observations
                      : runData.stats.severity_counts[sev] || 0;
                  return (
                    <button
                      key={sev}
                      type="button"
                      className={`chip ${sevFilter === sev ? "active" : ""}`}
                      aria-pressed={sevFilter === sev}
                      onClick={() => setSevFilter(sev)}
                    >
                      <Filter size={12} style={{ marginRight: 4, verticalAlign: "-1px" }} />
                      {sev} ({cnt})
                    </button>
                  );
                })}
                <button
                  type="button"
                  className={`chip ${pendingOnly ? "active" : ""}`}
                  aria-pressed={pendingOnly}
                  onClick={() => setPendingOnly((p) => !p)}
                >
                  Pending only ({reviewStats.pending})
                </button>
              </div>

              <div className="search-wrap">
                <div style={{ position: "relative" }}>
                  <Search
                    size={14}
                    color="#7E91B0"
                    style={{ position: "absolute", left: 10, top: 11 }}
                  />
                  <input
                    ref={searchInputRef}
                    type="search"
                    className="search-input"
                    style={{ paddingLeft: 30 }}
                    placeholder="Search (press /) entity, chainage, doc..."
                    aria-label="Search observations"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                </div>

                {(["csv", "xlsx", "json", "pdf"] as const).map((fmt) => (
                  <a
                    key={fmt}
                    href={`${API_BASE}/api/runs/${runData.run_id}/export?format=${fmt}`}
                    download
                    className="btn-ghost"
                    style={{ textDecoration: "none" }}
                    aria-label={`Export observations as ${fmt.toUpperCase()}`}
                  >
                    <Download size={14} /> {fmt.toUpperCase()}
                  </a>
                ))}
              </div>
            </div>

            {/* Observation Cards */}
            {filteredObservations.length === 0 ? (
              <div className="panel-card" style={{ textAlign: "center", padding: 36 }}>
                <p style={{ margin: 0, color: "#B6C3D9" }}>
                  No observations match your current filter.
                </p>
              </div>
            ) : (
              <div className="obs-list">
                {filteredObservations.map((obs) => (
                  <article className="obs-card" key={obs.observation_id}>
                    <div className="obs-header">
                      <div className="obs-meta">
                        <span className={`sev-badge sev-${obs.severity}`}>{obs.severity}</span>
                        <span className="obs-id mono">{obs.observation_id}</span>
                        <span className="obs-rule mono">
                          {obs.rule_id} · {obs.rule_name}
                        </span>
                        <span style={{ fontSize: 11.5, color: "#7E91B0" }}>
                          For officer review
                        </span>
                      </div>
                      <div style={{ display: "flex", gap: 8 }}>
                        <button
                          type="button"
                          className="btn-ghost"
                          aria-label={`Copy summary for ${obs.observation_id}`}
                          onClick={() => copyObservationSummary(obs)}
                        >
                          {copiedId === obs.observation_id ? (
                            <>
                              <Check size={14} color="#6EE7B7" /> Copied
                            </>
                          ) : (
                            <>
                              <Copy size={14} /> Copy
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          className="btn-ghost"
                          onClick={() => {
                            setDetailObs(obs);
                            setModalRemarks(obs.officer_remarks || "");
                          }}
                        >
                          Inspect &amp; Remarks
                        </button>
                      </div>
                    </div>

                    <div className="obs-entity">{obs.entity}</div>
                    <p className="obs-finding">{obs.finding}</p>

                    <div className="evidence-grid">
                      <div className="ev-box">
                        <div className="ev-label">Value A &amp; Evidence</div>
                        <div className="ev-val">{obs.value_a}</div>
                        <div className="ev-quote mono">{obs.evidence_a}</div>
                      </div>
                      <div className="ev-box">
                        <div className="ev-label">Value B &amp; Evidence</div>
                        <div className="ev-val">{obs.value_b}</div>
                        <div className="ev-quote mono">{obs.evidence_b}</div>
                      </div>
                    </div>

                    <div className="obs-footer">
                      <div style={{ fontSize: 12.5, color: "#B6C3D9", maxWidth: 680 }}>
                        <strong>Suggested Action:</strong> {obs.suggested_action}
                      </div>

                      <div className="decision-group" role="group" aria-label={`Decision for ${obs.observation_id}`}>
                        {(["Accept", "Reject", "Needs clarification"] as const).map((dec) => (
                          <button
                            key={dec}
                            type="button"
                            className={`dec-btn ${
                              obs.officer_decision === dec ? decisionClass(dec) : ""
                            }`}
                            aria-pressed={obs.officer_decision === dec}
                            onClick={() =>
                              handleDecision(
                                obs.observation_id,
                                obs.officer_decision === dec ? "" : dec,
                                obs.officer_remarks
                              )
                            }
                          >
                            {dec}
                          </button>
                        ))}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        )}

        {/* SCREEN 4: ABOUT / METHOD */}
        {screen === "about" && (
          <section aria-label="Method and Rule Catalogue">
            <div className="panel-card" style={{ marginBottom: 20 }}>
              <h2 style={{ marginTop: 0 }}>Architecture &amp; Anti-Hallucination Design</h2>
              <p style={{ color: "#B6C3D9", fontSize: 14 }}>
                DPR-Sakshya is a deterministic cross-verification engine, not a generative chatbot.
                Every observation is triggered solely by deterministic Python rules comparing
                normalised values extracted with page-level provenance. Clause references are never
                fabricated: every observation carries the explicit placeholder{" "}
                <code className="mono">
                  Applicable IRC/MoRTH provision to be mapped by domain expert (not asserted by this
                  prototype)
                </code>
                .
              </p>
              <div className="how-strip">
                <div className="how-card">
                  <div className="how-num">Ingestion</div>
                  <div className="how-title">PyMuPDF + pdfplumber</div>
                  <p className="how-desc">Preserves 1-indexed page numbers and flags scanned PDFs.</p>
                </div>
                <div className="how-card">
                  <div className="how-num">Normalisation</div>
                  <div className="how-title">Chainage &amp; Context</div>
                  <p className="how-desc">
                    Normalises km+m to metres and resolves BC by structure vs pavement context.
                  </p>
                </div>
                <div className="how-card">
                  <div className="how-num">Limitations</div>
                  <div className="how-title">Text-Layer PDFs</div>
                  <p className="how-desc">
                    Scanned image PDFs require OCR preprocessing; CAD/GAD drawings are out of scope.
                  </p>
                </div>
                <div className="how-card">
                  <div className="how-num">Roadmap</div>
                  <div className="how-title">Next Phases</div>
                  <p className="how-desc">
                    BOQ/cost audit, GAD drawing intelligence, full IRC/MoRTH rule pack, GIS checks.
                  </p>
                </div>
              </div>
            </div>

            <div className="panel-card">
              <h2 style={{ marginTop: 0 }}>Complete Rule Catalogue (24 Rules)</h2>
              <div className="rule-table-wrap">
                <table className="rule-table">
                  <thead>
                    <tr>
                      <th>Rule ID</th>
                      <th>Pack</th>
                      <th>Rule Name</th>
                      <th>Default Severity</th>
                      <th>Deterministic Check</th>
                    </tr>
                  </thead>
                  <tbody>
                    {RULE_CATALOGUE.map((r) => (
                      <tr key={r.id}>
                        <td className="mono" style={{ fontWeight: 700, color: "#FFD166" }}>
                          {r.id}
                        </td>
                        <td>{r.pack}</td>
                        <td style={{ fontWeight: 600 }}>{r.name}</td>
                        <td>
                          <span className={`sev-badge sev-${r.severity}`}>{r.severity}</span>
                        </td>
                        <td style={{ color: "#B6C3D9" }}>{r.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        )}
      </main>

      {/* SCREEN 3: OBSERVATION DETAIL MODAL */}
      {detailObs && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="modal-title"
          onClick={() => setDetailObs(null)}
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="obs-header" style={{ marginBottom: 12 }}>
              <div className="obs-meta">
                <span className={`sev-badge sev-${detailObs.severity}`}>{detailObs.severity}</span>
                <span id="modal-title" className="obs-id mono">
                  {detailObs.observation_id} · {detailObs.rule_id} ({detailObs.rule_name})
                </span>
              </div>
              <button
                type="button"
                className="btn-ghost"
                aria-label="Close observation detail"
                onClick={() => setDetailObs(null)}
              >
                <X size={16} /> Close
              </button>
            </div>

            <h2 style={{ margin: "6px 0 8px", fontSize: 20 }}>{detailObs.entity}</h2>
            <p style={{ color: "#B6C3D9", fontSize: 14 }}>{detailObs.finding}</p>

            <div className="evidence-grid">
              <div className="ev-box">
                <div className="ev-label">Side A</div>
                <div className="ev-val">{detailObs.value_a}</div>
                <div className="ev-quote mono">{detailObs.evidence_a}</div>
              </div>
              <div className="ev-box">
                <div className="ev-label">Side B</div>
                <div className="ev-val">{detailObs.value_b}</div>
                <div className="ev-quote mono">{detailObs.evidence_b}</div>
              </div>
            </div>

            <div className="ev-box" style={{ marginBottom: 14 }}>
              <div className="ev-label">Suggested Compliance Action</div>
              <div style={{ fontSize: 13 }}>{detailObs.suggested_action}</div>
              <div className="ev-label" style={{ marginTop: 10 }}>
                IRC / MoRTH Clause Mapping
              </div>
              <div style={{ fontSize: 12.5, color: "#FFD166" }}>{detailObs.clause_reference}</div>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 6 }}>
              <label htmlFor="officer-remarks" style={{ fontSize: 13, fontWeight: 700 }}>
                Officer Remarks
              </label>
              <label style={{ fontSize: 12, color: "#B6C3D9", display: "inline-flex", alignItems: "center", gap: 6 }}>
                Role:
                <select
                  className="file-select"
                  value={officerRole}
                  onChange={(e) => setOfficerRole(e.target.value)}
                >
                  <option value="Project Director (PD)">Project Director (PD)</option>
                  <option value="Regional Officer (RO)">Regional Officer (RO)</option>
                  <option value="Independent Engineer (IE)">Independent Engineer (IE)</option>
                  <option value="NHAI Reviewing Officer">NHAI Reviewing Officer</option>
                </select>
              </label>
            </div>
            <div>
              <textarea
                id="officer-remarks"
                className="remarks-area"
                placeholder="Enter review notes, clarification request, or RO verification reference..."
                value={modalRemarks}
                onChange={(e) => setModalRemarks(e.target.value)}
              />
            </div>

            {detailObs.decision_history && detailObs.decision_history.length > 0 && (
              <div className="ev-box" style={{ marginTop: 12 }}>
                <div className="ev-label">Decision Audit Trail</div>
                <ul style={{ margin: "6px 0 0 16px", padding: 0, fontSize: 12, color: "#B6C3D9" }}>
                  {detailObs.decision_history.map((h, i) => (
                    <li key={i} style={{ marginBottom: 4 }}>
                      <strong>{h.decision}</strong> by {h.officer_role} ·{" "}
                      <span className="mono">{h.updated_at.slice(0, 19).replace("T", " ")}Z</span>
                      {h.remarks ? ` — "${h.remarks}"` : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="obs-footer" style={{ marginTop: 14 }}>
              <div className="decision-group">
                {(["Accept", "Reject", "Needs clarification"] as const).map((dec) => (
                  <button
                    key={dec}
                    type="button"
                    className={`dec-btn ${
                      detailObs.officer_decision === dec ? decisionClass(dec) : ""
                    }`}
                    onClick={() => handleDecision(detailObs.observation_id, dec, modalRemarks)}
                  >
                    {dec}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="btn-primary"
                onClick={async () => {
                  await handleDecision(
                    detailObs.observation_id,
                    detailObs.officer_decision,
                    modalRemarks
                  );
                  setDetailObs(null);
                }}
              >
                Save Remarks &amp; Close
              </button>
            </div>
          </div>
        </div>
      )}

      <footer className="footer">
        DPR-Sakshya · NHAI Innovation Hackathon 8.0 · Team Leader: Anuj Sharma (Birla Institute of
        Technology, Mesra) · Deterministic &amp; Evidence-Linked Review
      </footer>
    </div>
  );
}
