import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, ArrowUpRight, CheckCircle2, Cpu, FilePlus2, GitMerge, Layers, Lightbulb, Link2, Play,
  RefreshCw, Search, ShieldAlert, Sparkles, Trash2, XCircle,
} from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtDateTime, humanize } from "../lib/format";
import { Badge, Banner, ConfirmDialog, Empty, Field, JsonBlock, Modal, PageHead, Panel, Progress, SearchInput, Tabs } from "../components/ui";
import { FINDING_TYPES, FUSION_CATEGORIES } from "../lib/labels";
import type { CaseRecord } from "../lib/types";

const CAT_LABELS: Record<string, string> = { confirmed: "Confirmed", potential: "Potential", conflicting: "Conflicting", missing: "Missing / gaps" };
const CAT_TONE: Record<string, "ok" | "info" | "bad" | "warn"> = { confirmed: "ok", potential: "info", conflicting: "bad", missing: "warn" };
const CAT_DESC: Record<string, string> = {
  confirmed: "Links or observations supported by registered records with matching identifiers.",
  potential: "Candidate links worth examining; they are not yet in the graph.",
  conflicting: "Contradictions between records, disputed intelligence or incompatible claims.",
  missing: "Gaps, unlinked evidence, unresolved questions and entities without review.",
};
const FINDING_TYPE_LABELS: Record<string, string> = { fact: "Fact", observation: "Observation", conclusion: "Conclusion" };

export function FusionPage() {
  const { t } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, navigate, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const caseData = activeCase as CaseRecord;
  const fusion: any = caseData?.fusion || null;
  const findings: any[] = fusion?.findings || [];
  const manual: any[] = caseData?.manual_findings || [];
  const evidence: any[] = caseData?.evidence || [];
  const entities: any[] = caseData?.entities || [];
  const intel: any[] = caseData?.intelligence || [];
  const timeline: any[] = caseData?.timeline || [];
  const hypotheses: any[] = caseData?.hypotheses || [];

  const [tab, setTab] = useState("fusion");
  const [cat, setCat] = useState("all");
  const [query, setQuery] = useState("");
  const [runOpen, setRunOpen] = useState(false);
  const [windowMin, setWindowMin] = useState(30);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<any | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [promoting, setPromoting] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  useEffect(() => { if (fusion?.window_minutes) setWindowMin(fusion.window_minutes); }, [fusion?.run_id]);

  const counts = useMemo(() => {
    const c: Record<string, number> = { confirmed: 0, potential: 0, conflicting: 0, missing: 0 };
    for (const f of findings) c[f.category] = (c[f.category] || 0) + 1;
    return c;
  }, [findings]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return findings.filter((f) => {
      if (cat !== "all" && f.category !== cat) return false;
      if (!q) return true;
      return `${f.id} ${f.title} ${f.detail} ${f.caveat || ""} ${(f.entity_ids || []).join(" ")} ${(f.evidence_ids || []).join(" ")}`.toLowerCase().includes(q);
    });
  }, [findings, cat, query]);

  const runFusion = async () => {
    setRunning(true); setRunError(null);
    try {
      const res = await api.post<any>(`/cases/${cid}/fusion/run`, { window_minutes: windowMin });
      await refreshCase();
      setRunOpen(false);
      toast(res.stats?.total ? "ok" : "warn", `${t("Fusion complete")}: ${res.stats?.total || 0} ${t("finding(s)")} — ${res.stats?.confirmed || 0} ${t("confirmed")}, ${res.stats?.potential || 0} ${t("potential")}, ${res.stats?.conflicting || 0} ${t("conflicting")}, ${res.stats?.missing || 0} ${t("missing")}`);
    } catch (e: any) { setRunError(e?.message || "Fusion run failed"); } finally { setRunning(false); }
  };

  const promote = async (f: any) => {
    setPromoting(f.id);
    try {
      const res = await api.post<{ case: CaseRecord; finding: any; relationship_id: string; created: boolean }>(`/cases/${cid}/fusion/findings/${encodeURIComponent(f.id)}/promote`);
      applyCase(res.case);
      toast("ok", res.created ? `${t("Relationship created from finding")} · ${res.relationship_id}` : `${t("Linked to existing relationship")} · ${res.relationship_id}`);
    } catch (e) { handleError(e); } finally { setPromoting(null); }
  };

  const deleteFinding = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const c = await api.del<CaseRecord>(`/cases/${cid}/findings/${deleteTarget.id}`);
      applyCase(c);
      setDeleteTarget(null);
      toast("ok", t("Analyst finding deleted"));
    } catch (e) { handleError(e); } finally { setDeleting(false); }
  };

  const toggleExpanded = (id: string) => setExpanded((prev) => { const n = new Set(prev); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  const countLinks = (f: any) => (f.evidence_ids || []).length + (f.entity_ids || []).length + (f.intel_ids || []).length + (f.timeline_event_ids || []).length + (f.hypothesis_ids || []).length;

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <PageHead
        title="Intelligence Fusion"
        sub={t("Fusion correlates only the records already in this case: OSINT observations, registered entities, evidence, timeline events, hypotheses and open questions. It reports what the case supports, what conflicts, and what is missing — it never invents facts or adds links to the graph on its own.")}
        actions={
          <>
            <button className="btn" onClick={() => void refreshCase()}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn primary" onClick={() => { setRunError(null); setRunOpen(true); }}><Sparkles size={13} />{fusion ? t("Re-run fusion") : t("Run fusion")}</button>
          </>
        }
      />

      {!fusion ? (
        <Panel>
          <Empty icon={<Cpu size={32} />} title={t("Fusion has not been run on this case yet")} action={<button className="btn primary" onClick={() => setRunOpen(true)}><Play size={13} />{t("Run fusion analysis")}</button>}>
            {t("Fusion reads the case file and produces categorised findings: traceable links between entities supported by OSINT records, unlinked intelligence targets, conflicting identifiers, duplicate or unverified evidence, timeline correlations, hypothesis support balance, and gaps. Findings are advisory until you promote a suggested link.")}
          </Empty>
        </Panel>
      ) : (
        <>
          <div className="grid c6">
            <div className="metric info"><div className="metric-label"><Layers size={12} />{t("Findings")}</div><div className="metric-value">{findings.length}</div><div className="metric-sub">{fusion.run_id}</div></div>
            <div className="metric ok"><div className="metric-label"><CheckCircle2 size={12} />{t("Confirmed")}</div><div className="metric-value">{counts.confirmed || 0}</div><div className="metric-sub">{t("supported by records")}</div></div>
            <div className="metric"><div className="metric-label"><Lightbulb size={12} />{t("Potential")}</div><div className="metric-value">{counts.potential || 0}</div><div className="metric-sub">{t("leads to examine")}</div></div>
            <div className="metric bad"><div className="metric-label"><ShieldAlert size={12} />{t("Conflicting")}</div><div className="metric-value">{counts.conflicting || 0}</div><div className="metric-sub">{t("contradictions / disputes")}</div></div>
            <div className="metric warn"><div className="metric-label"><AlertTriangle size={12} />{t("Missing")}</div><div className="metric-value">{counts.missing || 0}</div><div className="metric-sub">{t("gaps to close")}</div></div>
            <div className="metric"><div className="metric-label"><GitMerge size={12} />{t("Promoted")}</div><div className="metric-value">{fusion.stats?.promoted ?? findings.filter((f) => f.promoted).length}<small>/ {fusion.stats?.promotable ?? findings.filter((f) => f.suggestion).length}</small></div><div className="metric-sub">{t("links added to graph")}</div></div>
          </div>

          <div className="muted small row wrap" style={{ gap: 8 }}>
            <span>{t("Last run")} {fmtDateTime(fusion.generated_at)}</span>
            <span>·</span><span>{t("Temporal window")}: {fusion.window_minutes} {t("min")}</span>
            <span>·</span><span>{t("Run ID")}: <span className="mono">{fusion.run_id}</span></span>
          </div>
        </>
      )}

      <div className="grid side-wide">
        <Panel
          flush
          title={<span className="row" style={{ gap: 8 }}><Lightbulb size={14} />{t("Fusion findings")} <span className="muted mono" style={{ fontWeight: 400 }}>{filtered.length}/{findings.length}</span></span>}
          icon={undefined}
          actions={
            <>
              <SearchInput value={query} onChange={setQuery} placeholder={t("Search findings…")} style={{ width: 200 }} />
              <button className="btn sm" onClick={() => { setRunOpen(true); setRunError(null); }}><Sparkles size={12} />{t("Run")}</button>
            </>
          }
        >
          {fusion ? (
            <>
              <div style={{ padding: "8px 12px", borderBottom: "1px solid var(--line)", display: "flex", flexWrap: "wrap", gap: 6 }}>
                <button className={`chip${cat === "all" ? " selected" : ""}`} style={{ cursor: "pointer", borderColor: cat === "all" ? "var(--red-line)" : undefined, background: cat === "all" ? "var(--red-dim)" : undefined }} onClick={() => setCat("all")}>{t("All")} <span className="mono muted">{findings.length}</span></button>
                {FUSION_CATEGORIES.map((c) => (
                  <button key={c} title={t(CAT_DESC[c])} className={`chip${cat === c ? " selected" : ""}`} style={{ cursor: "pointer", borderColor: cat === c ? "var(--red-line)" : undefined, background: cat === c ? "var(--red-dim)" : undefined }} onClick={() => setCat(c)}>
                    {t(CAT_LABELS[c])} <span className="mono muted">{counts[c] || 0}</span>
                  </button>
                ))}
                <span className="muted tiny" style={{ marginInlineStart: "auto", alignSelf: "center" }}>{cat !== "all" ? t(CAT_DESC[cat]) : t(CAT_DESC.confirmed)}</span>
              </div>
              {filtered.length === 0 ? (
                <Empty icon={<CheckCircle2 size={26} />} title={t("No findings in this view")}>
                  {findings.length === 0 ? t("Fusion ran but produced no findings from the records currently in the case.") : t("No findings match the selected category or search.")}
                </Empty>
              ) : (
                <div className="col gap-8" style={{ padding: 12, gap: 10 }}>
                  {filtered.map((f) => {
                    const open = expanded.has(f.id);
                    const links = countLinks(f);
                    const tone = CAT_TONE[f.category] || "info";
                    return (
                      <div key={f.id} className="card" style={{ padding: 12, background: "var(--bg-2)", borderInlineStart: `3px solid ${tone === "ok" ? "var(--ok)" : tone === "bad" ? "var(--red-2)" : tone === "warn" ? "var(--warn)" : "var(--info)"}` }}>
                        <div className="row wrap" style={{ gap: 6, alignItems: "center" }}>
                          <Badge tone={tone}>{t(CAT_LABELS[f.category] || f.category)}</Badge>
                          {f.promoted ? <Badge tone="ok"><CheckCircle2 size={10} />{t("Promoted")} · {f.promoted_relationship_id}</Badge> : null}
                          {f.suggestion && !f.promoted ? <Badge tone="accent">{t("Promotable link")}</Badge> : null}
                          <span className="mono muted tiny" style={{ marginInlineStart: "auto" }}>{f.id}</span>
                        </div>
                        <div className="strong break mt-8" style={{ fontSize: 13.5 }}>{f.title}</div>
                        <div className="small dim pre-wrap mt-4">{f.detail}</div>

                        <div className="row wrap mt-8" style={{ gap: 10, alignItems: "center" }}>
                          <div style={{ flex: "1 1 180px", maxWidth: 320 }}>
                            <div className="row between" style={{ marginBottom: 3 }}><span className="muted tiny">{t("Finding confidence (computed by rule)")}</span><span className="mono tiny">{f.confidence}%</span></div>
                            <Progress value={f.confidence} tone={f.confidence >= 80 ? "ok" : f.confidence >= 55 ? "info" : "warn"} height={5} />
                          </div>
                          {links > 0 ? (
                            <div className="row wrap" style={{ gap: 4 }}>
                              {(f.evidence_ids || []).length ? <Badge tone="neutral"><Link2 size={10} />{t("Evidence")}: {(f.evidence_ids || []).length}</Badge> : null}
                              {(f.entity_ids || []).length ? <Badge tone="neutral">{t("Entities")}: {(f.entity_ids || []).length}</Badge> : null}
                              {(f.intel_ids || []).length ? <Badge tone="neutral">OSINT: {(f.intel_ids || []).length}</Badge> : null}
                              {(f.timeline_event_ids || []).length ? <Badge tone="neutral">{t("Timeline")}: {(f.timeline_event_ids || []).length}</Badge> : null}
                              {(f.hypothesis_ids || []).length ? <Badge tone="neutral">{t("Hypotheses")}: {(f.hypothesis_ids || []).length}</Badge> : null}
                            </div>
                          ) : null}
                        </div>

                        {f.caveat ? <div className="row mt-8" style={{ gap: 6, alignItems: "flex-start" }}><AlertTriangle size={13} color="var(--warn)" style={{ flex: "none", marginTop: 2 }} /><span className="muted small">{f.caveat}</span></div> : null}

                        {f.suggestion ? (
                          <div className="card" style={{ padding: 9, marginTop: 10, background: "var(--bg-1)" }}>
                            <div className="row wrap" style={{ gap: 6 }}>
                              <Badge tone="accent">{t("Suggested relationship")}</Badge>
                              <Badge tone={f.suggestion.relation_type === "confirmed" ? "ok" : f.suggestion.relation_type === "suspected" ? "warn" : "info"}>{t(humanize(f.suggestion.relation_type || "potential"))}</Badge>
                              <Badge tone="neutral">{t("strength")} {f.suggestion.strength ?? 3}/5</Badge>
                              <Badge tone="neutral">{t("layer")}: {f.suggestion.layer || "General"}</Badge>
                            </div>
                            <div className="small mt-4">
                              <span className="strong">{f.suggestion.source_label || entities.find((e) => e.id === f.suggestion.source_id)?.name || f.suggestion.source_id}</span> <span className="muted">→</span> <span className="strong">{f.suggestion.target_label || entities.find((e) => e.id === f.suggestion.target_id)?.name || f.suggestion.target_id}</span>
                              <div className="dim mt-4 break">“{f.suggestion.label}” — {f.suggestion.source_description}</div>
                            </div>
                            <div className="row wrap mt-8" style={{ gap: 6, alignItems: "center" }}>
                              {f.promoted ? (
                                <>
                                  <span className="muted tiny">{t("Promoted")} {fmtDateTime(f.promoted_at)}</span>
                                  <button className="btn xs" onClick={() => navigate(`/graph?rel=${encodeURIComponent(f.promoted_relationship_id)}`)}><ArrowUpRight size={11} />{t("Open in graph")}</button>
                                </>
                              ) : (
                                <>
                                  <button className="btn sm primary" disabled={promoting !== null} onClick={() => void promote(f)}><GitMerge size={12} />{promoting === f.id ? t("Promoting…") : t("Promote to graph")}</button>
                                  <span className="muted tiny">{t("Adds this link to the link chart as a labelled relationship. Nothing is added unless you promote it.")}</span>
                                </>
                              )}
                            </div>
                          </div>
                        ) : null}

                        <div className="row wrap mt-8" style={{ gap: 6 }}>
                          <button className="btn ghost xs" onClick={() => toggleExpanded(f.id)}>{open ? t("Hide basis & references") : t("Show basis & references")}</button>
                          {(f.entity_ids || []).slice(0, 3).map((id: string) => (
                            <button key={id} className="btn ghost xs" onClick={() => navigate(`/graph?entity=${encodeURIComponent(id)}`)}>{entities.find((e) => e.id === id)?.name || id}</button>
                          ))}
                          {(f.intel_ids || []).slice(0, 2).map((id: string) => (
                            <button key={id} className="btn ghost xs" onClick={() => navigate(`/osint?intel=${encodeURIComponent(id)}`)}><span className="mono">{id}</span></button>
                          ))}
                          {(f.timeline_event_ids || []).slice(0, 2).map((id: string) => (
                            <button key={id} className="btn ghost xs" onClick={() => navigate(`/timeline?event=${encodeURIComponent(id)}`)}><span className="mono">{id}</span></button>
                          ))}
                        </div>

                        {open ? (
                          <div className="mt-8 col gap-8" style={{ gap: 8 }}>
                            {(f.basis || []).length ? (
                              <div>
                                <div className="label">{t("Basis (computed)")}</div>
                                <div className="col gap-4 mt-4" style={{ gap: 4 }}>
                                  {(f.basis as any[]).slice(0, 30).map((b, i) => (
                                    <div key={i} className="small mono dim break" style={{ padding: "4px 6px", background: "var(--bg-0)", borderRadius: 4 }}>{typeof b === "string" ? b : JSON.stringify(b)}</div>
                                  ))}
                                </div>
                              </div>
                            ) : null}
                            {(f.supporting || []).length || (f.contradicting || []).length ? (
                              <div className="grid c2">
                                <div>
                                  <div className="label">{t("Supporting")} ({(f.supporting || []).length})</div>
                                  {(f.supporting || []).map((s: any, i: number) => <div key={i} className="small dim mt-4">{typeof s === "string" ? s : s.detail || s.title || JSON.stringify(s)}</div>)}
                                </div>
                                <div>
                                  <div className="label">{t("Contradicting")} ({(f.contradicting || []).length})</div>
                                  {(f.contradicting || []).map((s: any, i: number) => <div key={i} className="small dim mt-4">{typeof s === "string" ? s : s.detail || s.title || JSON.stringify(s)}</div>)}
                                </div>
                              </div>
                            ) : null}
                            <JsonBlock data={f} label={t("Full finding record")} maxHeight={240} />
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}
              {(fusion.limitations || []).length ? (
                <div style={{ padding: 12, borderTop: "1px solid var(--line)" }}>
                  <div className="label">{t("Limitations of this fusion run")}</div>
                  <ul style={{ margin: "6px 0 0", paddingInlineStart: 18 }}>
                    {(fusion.limitations as string[]).map((l, i) => <li key={i} className="muted small">{l}</li>)}
                  </ul>
                </div>
              ) : null}
            </>
          ) : (
            <Empty icon={<Cpu size={28} />} title={t("No fusion results yet")}>{t("Run fusion to populate this panel.")}</Empty>
          )}
        </Panel>

        <aside className="col gap-12" style={{ gap: 12 }}>
          <Panel
            title={<span className="row" style={{ gap: 6 }}><FilePlus2 size={14} />{t("Analyst findings")} <span className="muted mono" style={{ fontWeight: 400 }}>{manual.length}</span></span>}
            icon={undefined}
            actions={<button className="btn sm primary" onClick={() => setAddOpen(true)}><FilePlus2 size={12} />{t("Add finding")}</button>}
            flush
          >
            <div className="card-body" style={{ paddingBottom: 8 }}>
              <Banner tone="neutral">{t("Analyst findings are your own labelled statements. Choose the type honestly: facts are directly evidenced, observations are what you notice, conclusions are your reasoned judgements. Every statement carries its confidence.")}</Banner>
            </div>
            {manual.length === 0 ? (
              <Empty icon={<FilePlus2 size={24} />} title={t("No analyst findings recorded")}>{t("Record facts, observations and conclusions here. They appear in reports and can support or contradict hypotheses.")}</Empty>
            ) : (
              <div>
                {[...manual].reverse().map((f) => (
                  <div key={f.id} className="list-item">
                    <div className="grow">
                      <div className="row wrap" style={{ gap: 6 }}>
                        <Badge tone={f.finding_type === "fact" ? "ok" : f.finding_type === "conclusion" ? "info" : "warn"}>{t(FINDING_TYPE_LABELS[f.finding_type] || f.finding_type)}</Badge>
                        <Badge tone="neutral">{t("confidence")} {f.confidence}%</Badge>
                        <span className="mono muted tiny" style={{ marginInlineStart: "auto" }}>{f.id}</span>
                      </div>
                      <div className="strong break mt-4" style={{ fontSize: 12.5 }}>{f.title}</div>
                      <div className="small dim pre-wrap mt-4">{f.description}</div>
                      <div className="row wrap mt-4" style={{ gap: 5 }}>
                        {(f.evidence_ids || []).map((id: string) => <Badge key={id} tone="neutral">{evidence.find((e) => e.id === id)?.original_filename || id}</Badge>)}
                        <span className="muted tiny">{fmtDateTime(f.created_at)} · {f.created_by}</span>
                      </div>
                    </div>
                    <button className="btn ghost sm icon" title={t("Delete finding")} onClick={() => setDeleteTarget(f)}><Trash2 size={13} /></button>
                  </div>
                ))}
              </div>
            )}
          </Panel>
          <Panel title={t("How fusion works")} icon={<Cpu size={14} />}>
            <ul className="small dim" style={{ margin: 0, paddingInlineStart: 18, display: "flex", flexDirection: "column", gap: 5 }}>
              <li>{t("It only reads records already stored in this case: no external lookup happens during fusion.")}</li>
              <li>{t("Findings are recomputed on every run; the latest run replaces the previous findings list. Promotions you already made stay linked.")}</li>
              <li>{t("Similar names are never treated as identity. Candidate matches stay as potential findings until you decide.")}</li>
              <li>{t("Suggested links enter the graph only after you promote them, and remain labelled as potential / suspected unless you upgrade them.")}</li>
            </ul>
          </Panel>
        </aside>
      </div>

      {/* run modal */}
      <Modal
        open={runOpen} title={t("Run intelligence fusion")} icon={<Sparkles size={15} />} onClose={() => setRunOpen(false)} dismissable={!running}
        footer={<><button className="btn" onClick={() => setRunOpen(false)} disabled={running}>{t("Cancel")}</button><button className="btn primary" onClick={() => void runFusion()} disabled={running}><Sparkles size={13} />{running ? t("Fusing records…") : t("Run fusion")}</button></>}
      >
        {runError ? <Banner tone="bad">{runError}</Banner> : null}
        <Banner tone="info">{t("Fusion is a deterministic rule engine. It reads evidence, entities, relationships, OSINT records, timeline events, hypotheses, questions and findings, then reports confirmed links, potential links, conflicts and gaps. It does not modify the graph.")}</Banner>
        <Field label={t("Timeline correlation window (minutes)")} hint={t("Used when checking whether events cluster in time around shared indicators. 1–1440 minutes.")}>
          <input className="input" type="number" min={1} max={1440} value={windowMin} onChange={(e) => setWindowMin(Math.max(1, Math.min(1440, Math.round(Number(e.target.value) || 1))))} />
        </Field>
        {fusion ? <div className="muted tiny">{t("The previous run")} ({fusion.run_id}) {t("will be replaced by the new results. Promoted links remain in the graph.")}</div> : null}
      </Modal>

      <ManualFindingModal
        open={addOpen} cid={cid} evidence={evidence}
        onClose={() => setAddOpen(false)}
        onDone={(c) => { applyCase(c); setAddOpen(false); toast("ok", t("Analyst finding recorded")); }}
      />

      <ConfirmDialog
        open={!!deleteTarget} title={t("Delete analyst finding")}
        message={<>{t("Delete")} <b>{deleteTarget?.title}</b>? {t("References to this finding on hypotheses will also be removed. This cannot be undone.")}</>}
        confirmLabel={t("Delete")} danger busy={deleting} onConfirm={() => void deleteFinding()} onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}

/* ====================================================================== add manual finding */

function ManualFindingModal({ open, cid, evidence, onClose, onDone }: {
  open: boolean; cid: string; evidence: any[]; onClose: () => void; onDone: (c: CaseRecord) => void;
}) {
  const { t } = useI18n();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [findingType, setFindingType] = useState("observation");
  const [confidence, setConfidence] = useState(60);
  const [evIds, setEvIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setTitle(""); setDescription(""); setFindingType("observation"); setConfidence(60); setEvIds([]); setError(null);
  }, [open]);

  const submit = async () => {
    if (title.trim().length < 2) { setError(t("Title must be at least 2 characters.")); return; }
    if (description.trim().length < 2) { setError(t("Description must be at least 2 characters.")); return; }
    setBusy(true); setError(null);
    try {
      const res = await api.post<{ finding: any; case: CaseRecord }>(`/cases/${cid}/findings`, {
        title: title.trim(), description: description.trim(), finding_type: findingType, confidence, evidence_ids: evIds,
      });
      onDone(res.case);
    } catch (e: any) { setError(e?.message || "Failed to add finding"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={t("Record analyst finding")} icon={<FilePlus2 size={15} />} onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Saving…") : t("Save finding")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div className="form-grid">
        <Field label={t("Type of statement")} hint={t("Fact = directly supported by evidence · Observation = what you notice in the records · Conclusion = your reasoned judgement")}>
          <select className="select" value={findingType} onChange={(e) => setFindingType(e.target.value)}>
            {FINDING_TYPES.map((ft) => <option key={ft} value={ft}>{t(FINDING_TYPE_LABELS[ft] || ft)}</option>)}
          </select>
        </Field>
        <Field label={<>{t("Confidence")} <span className="mono muted">{confidence}%</span></>} hint={t("How confident you are that this statement is correct, all things considered.")}>
          <input type="range" min={0} max={100} step={5} value={confidence} onChange={(e) => setConfidence(Number(e.target.value))} style={{ width: "100%" }} />
        </Field>
        <Field label={t("Title")} required span><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={240} placeholder={t("One-line statement of the finding")} autoFocus /></Field>
        <Field label={t("Description")} required span hint={t("State what supports it and any caveats. Avoid overstating what the records show.")}>
          <textarea className="textarea" rows={4} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={8000} />
        </Field>
        {evidence.length > 0 ? (
          <Field label={t("Supporting evidence")} span>
            <div className="row wrap" style={{ gap: 5, maxHeight: 100, overflowY: "auto" }}>
              {evidence.map((ev) => { const on = evIds.includes(ev.id); return (
                <label key={ev.id} className="chip" style={{ cursor: "pointer", borderColor: on ? "var(--red-line)" : undefined, background: on ? "var(--red-dim)" : undefined }} title={ev.original_filename}>
                  <input type="checkbox" checked={on} onChange={() => setEvIds(on ? evIds.filter((x) => x !== ev.id) : [...evIds, ev.id])} style={{ margin: 0 }} /><span className="mono tiny">{ev.id}</span> {ev.original_filename}
                </label>
              ); })}
            </div>
          </Field>
        ) : null}
      </div>
      {findingType === "conclusion" ? <Banner tone="warn" icon={<AlertTriangle size={14} />}>{t("Conclusions are your interpretation of the evidence, not raw evidence. Consider recording the underlying facts or observations separately so a reviewer can test your reasoning.")}</Banner> : null}
      {findingType === "fact" ? <Banner tone="info">{t("Only record a fact when it is directly supported by a preserved evidence item or documented source. Link the supporting evidence.")}</Banner> : null}
    </Modal>
  );
}
