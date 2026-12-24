export type AnyRec = Record<string, any>;

export interface Identifier {
  label: string;
  value: string;
}

export interface Entity extends AnyRec {
  id: string;
  type: string;
  name: string;
  aliases?: string[];
  description?: string;
  identifiers?: Identifier[];
  layers?: string[];
  evidence_ids?: string[];
  created_at?: string;
  updated_at?: string;
  degree?: number;
}

export interface Relationship extends AnyRec {
  id: string;
  source_id: string;
  target_id: string;
  label: string;
  relation_type: "confirmed" | "potential" | "suspected" | string;
  strength: number;
  layer: string;
  source_description: string;
  evidence_ids?: string[];
  notes?: string;
  source_intel_id?: string | null;
}

export interface CaseSummary {
  id: string;
  title: string;
  description: string;
  status: string;
  priority: string;
  created_at: string;
  updated_at: string;
  closed_at?: string | null;
  analyst: string;
  counts: Record<string, number>;
}

export interface CaseRecord extends AnyRec {
  id: string;
  title: string;
  description: string;
  status: string;
  priority: string;
  analyst: string;
  created_at: string;
  updated_at: string;
  objectives: AnyRec[];
  notes: AnyRec[];
  questions: AnyRec[];
  evidence: AnyRec[];
  entities: Entity[];
  relationships: Relationship[];
  layers: string[];
  intelligence: AnyRec[];
  timeline: AnyRec[];
  hypotheses: AnyRec[];
  geo_features: AnyRec[];
  manual_findings: AnyRec[];
  fusion: AnyRec | null;
  reports: AnyRec[];
  report_draft: AnyRec;
  forensics_runs: AnyRec[];
  match_decisions: AnyRec[];
}

export type Tone = "neutral" | "ok" | "warn" | "bad" | "info" | "accent" | "violet" | "muted";
