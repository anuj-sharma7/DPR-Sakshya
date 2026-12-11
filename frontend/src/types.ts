export type Severity = "Critical" | "Major" | "Minor" | "Advisory";
export type OfficerDecision = "" | "Accept" | "Reject" | "Needs clarification";
export type DocType = "Main Report" | "Schedule A-D" | "TCS" | "Other";

export interface DecisionHistoryEntry {
  decision: string;
  remarks: string;
  officer_role: string;
  updated_at: string;
}

export interface Observation {
  observation_id: string;
  rule_id: string;
  rule_name: string;
  severity: Severity;
  entity: string;
  finding: string;
  value_a: string;
  value_b: string;
  evidence_a: string;
  evidence_b: string;
  suggested_action: string;
  clause_reference: string;
  officer_decision: OfficerDecision;
  officer_remarks: string;
  decision_history?: DecisionHistoryEntry[];
}

export interface ToleranceConfig {
  chainage_tol_m: number;
  dimension_tol_m: number;
  segment_length_tol_m: number;
  max_plausible_width_m: number;
}

export interface PositiveControl {
  control_id: string;
  rule_id: string;
  check_name: string;
  summary: string;
  evidence: string;
}

export interface DocumentSummary {
  filename: string;
  doc_type: string;
  num_pages: number;
  total_chars: number;
  is_scanned_no_text: boolean;
}

export interface RunStats {
  pages_processed: number;
  documents_count: number;
  rows_checked: number;
  rows_passed: number;
  total_observations: number;
  positive_controls_count: number;
  severity_counts: Record<Severity, number>;
  rule_counts: Record<string, number>;
  runtime_ms: number;
}

export interface ValidationRun {
  run_id: string;
  created_at: string;
  is_synthetic: boolean;
  documents: DocumentSummary[];
  stats: RunStats;
  positive_controls: PositiveControl[];
  warnings: string[];
  observations: Observation[];
}

export interface RuleCatalogEntry {
  id: string;
  pack: "Pack A (Structure-ID)" | "Pack B (Segment Tables)";
  name: string;
  severity: Severity;
  description: string;
}

export const RULE_CATALOGUE: RuleCatalogEntry[] = [
  { id: "R01", pack: "Pack A (Structure-ID)", name: "Structure count mismatch", severity: "Critical", description: "Count of culverts/bridges/underpasses in schedule vs report." },
  { id: "R02", pack: "Pack A (Structure-ID)", name: "Chainage mismatch", severity: "Major", description: "Same structure ID located at different chainages across documents." },
  { id: "R03", pack: "Pack A (Structure-ID)", name: "Dimension mismatch", severity: "Major", description: "Span, width, or length of the same structure differs across documents." },
  { id: "R04", pack: "Pack A (Structure-ID)", name: "Carriageway/shoulder width", severity: "Major", description: "Carriageway or paved shoulder width inconsistency across documents." },
  { id: "R05", pack: "Pack A (Structure-ID)", name: "Design-speed inconsistency", severity: "Major", description: "Ruling design speed differs across chapters or schedules." },
  { id: "R06", pack: "Pack A (Structure-ID)", name: "Missing mandatory field", severity: "Major", description: "Schedule row with blank chainage, structure type, or dimension." },
  { id: "R07", pack: "Pack A (Structure-ID)", name: "Orphan structure", severity: "Major", description: "Structure ID present in one document but absent from the other." },
  { id: "R08", pack: "Pack A (Structure-ID)", name: "Duplicate entry", severity: "Major", description: "Same structure ID or same chainage + type repeated in one document." },
  { id: "R09", pack: "Pack A (Structure-ID)", name: "Chainage sequence error", severity: "Minor", description: "Out-of-order chainages within a single structure table." },
  { id: "R10", pack: "Pack A (Structure-ID)", name: "Out-of-range value", severity: "Major", description: "Chainage outside project length or implausible/non-positive dimensions." },
  { id: "R11", pack: "Pack A (Structure-ID)", name: "Arithmetic error", severity: "Minor", description: "Stated table totals that do not equal the sum of rows." },
  { id: "R12", pack: "Pack A (Structure-ID)", name: "Unit/format anomaly", severity: "Advisory", description: "Mixed units in a column or malformed chainage notation (e.g. metres >= 1000)." },
  { id: "N01", pack: "Pack B (Segment Tables)", name: "Segment length arithmetic", severity: "Major", description: "Stated segment Length does not equal To - From chainage span." },
  { id: "N02", pack: "Pack B (Segment Tables)", name: "Row total arithmetic", severity: "Major", description: "Stated Total width != LHS + RHS, or implausible width (> 100 m)." },
  { id: "N03", pack: "Pack B (Segment Tables)", name: "Chainage ordering", severity: "Minor", description: "Segment rows out of ascending chainage order within one table." },
  { id: "N04", pack: "Pack B (Segment Tables)", name: "Stated total vs sum of rows", severity: "Minor", description: "Recomputed sum of segment lengths/counts differs from stated total row." },
  { id: "N05", pack: "Pack B (Segment Tables)", name: "Count reconciliation", severity: "Critical", description: "Summary vs detail list vs cross-document count (culverts, bridges, bus shelters)." },
  { id: "N06", pack: "Pack B (Segment Tables)", name: "Design-parameter consistency", severity: "Critical", description: "Pavement layer thickness (BC/DBM/WMM/GSB) differs across documents." },
  { id: "N07", pack: "Pack B (Segment Tables)", name: "Project-length consistency", severity: "Major", description: "Total project length or end chainage differs across documents." },
  { id: "N08", pack: "Pack B (Segment Tables)", name: "Missing mandatory information", severity: "Major", description: "Blank annexure, missing toll-plaza chainage, or empty schedule table." },
  { id: "N09", pack: "Pack B (Segment Tables)", name: "Wrong-manual / template leftover", severity: "Advisory", description: "Document cites Two-Laning manual for a Four-Laning project (or vice versa)." },
  { id: "N10", pack: "Pack B (Segment Tables)", name: "Summary-statistic recomputation", severity: "Major", description: "Narrative claim (e.g. ROW < 20 m length) disagrees with segment table sum." },
  { id: "N11", pack: "Pack B (Segment Tables)", name: "Serial-number sequence", severity: "Advisory", description: "Skipped Sr. No. in a summary or segment schedule table." },
  { id: "N12", pack: "Pack B (Segment Tables)", name: "Companion-segment omission", severity: "Major", description: "TCS type implies a service/slip road segment missing from the service road schedule." },
];
