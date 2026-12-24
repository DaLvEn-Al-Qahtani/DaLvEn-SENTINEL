import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, ArrowDown, ArrowUp, CheckCircle2, Edit3, FlaskRound, Lightbulb, Plus, RefreshCw, Scale,
  Search, ShieldQuestion, Trash2, XCircle,
} from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtDateTime } from "../lib/format";
import { Badge, Banner, Empty, Field, Modal, PageHead, Panel, Progress, SearchInput, Tabs } from "../components/ui";
import { HYPOTHESIS_STATUSES } from "../lib/labels";
import type { CaseRecord } from "../lib/types";

const STATUS_LABELS: Record<string, string> = { open: "Open", supported: "Supported", contested: "Contested", refuted: "Refuted" };
const STATUS_TONE: Record<string, "neutral" | "ok" | "warn" | "bad"> = { open: "neutral", supported: "ok", contested: "warn", refuted: "bad" };
const STATUS_DESC: Record<string, string> = {
  open: "Still being examined; no side clearly dominates yet.",
  supported: "The available evidence weighs in favour, with contradictions considered.",
  contested: "Credible evidence exists on both sides and the question is unresolved.",
  refuted: "Evidence contradicts the hypothesis enough that it is no longer maintained.",
};
const REF_TYPES: { id: string; label: string }[] = [
  { id: "evidence", label: "Evidence item" }, { id: "timeline_event", label: "Timeline event" },
  { id: "intel_record", label: "OSINT / intelligence record" }, { id: "manual_finding", label: "Analyst finding" },
];
const WEIGHT_LABELS: Record<string, string> = { low: "Low", medium: "Medium", high: "High" };
const WEIGHT_VALUE: Record<string, number> = { low: 1, medium: 2, high: 3 };

export function HypothesesPage() {
  const { t } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const caseData = activeCase as CaseRecord;
  const hypotheses: any[] = caseData?.hypotheses || [];

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [modal, setModal] = useState<{ hypothesis: any | null } | null>(null);
  const [entryModal, setEntryModal] = useState<{ hypothesis: any; stance: "supporting" | "contradicting" } | null>(null);

  useEffect(() => {
    if (selectedId && hypotheses.some((h) => h.id === selectedId)) return;
    setSelectedId(hypotheses.length ? hypotheses[0].id : null);
  }, [hypotheses, selectedId]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return hypotheses.filter((h) => {
      if (statusFilter !== "all" && h.status !== statusFilter) return false;
      if (!q) return true;
      return `${h.id} ${h.title} ${h.description} ${h.alternative_explanation || ""} ${(h.gaps || []).join(" ")}`.toLowerCase().includes(q);
    });
  }, [hypotheses, query, statusFilter]);

  const selected = hypotheses.find((h) => h.id === selectedId) || null;
  const count = (s: string) => hypotheses.filter((h) => h.status === s).length;
  const avgConf = hypotheses.length ? Math.round(hypotheses.reduce((a, h) => a + (h.confidence || 0), 0) / hypotheses.length) : 0;
  const totalEntries = hypotheses.reduce((a, h) => a + (h.supporting || []).length + (h.contradicting || []).length, 0);

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <PageHead
        title="Hypotheses & Competing Explanations"
        sub={t("A hypothesis is a testable explanation that must survive contact with contrary evidence. Each one records its confidence and the reasoning behind that number, the evidence weighing for and against it, the gaps still open, and at least one alternative explanation.")}
        actions={
          <>
            <button className="btn" onClick={() => void refreshCase()}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn primary" onClick={() => setModal({ hypothesis: null })}><Plus size={13} />{t("New hypothesis")}</button>
          </>
        }
      />

      <div className="grid c5">
        <div className="metric info"><div className="metric-label"><Lightbulb size={12} />{t("Hypotheses")}</div><div className="metric-value">{hypotheses.length}</div><div className="metric-sub">{totalEntries} {t("evidence entries")}</div></div>
        <div className="metric"><div className="metric-label">{t("Open")}</div><div className="metric-value">{count("open")}</div><div className="metric-sub">{t("under examination")}</div></div>
        <div className="metric ok"><div className="metric-label"><CheckCircle2 size={12} />{t("Supported")}</div><div className="metric-value">{count("supported")}</div><div className="metric-sub">{t("survives current evidence")}</div></div>
        <div className="metric warn"><div className="metric-label"><Scale size={12} />{t("Contested")}</div><div className="metric-value">{count("contested")}</div><div className="metric-sub">{t("evidence on both sides")}</div></div>
        <div className="metric bad"><div className="metric-label"><XCircle size={12} />{t("Refuted")}</div><div className="metric-value">{count("refuted")}</div><div className="metric-sub">{t("not maintained · avg confidence")} {avgConf}%</div></div>
      </div>

      <Banner tone="neutral" icon={<ShieldQuestion size={15} />}>
        {t("Confidence is an analyst judgement, not a computed probability. A confidence above zero requires a written justification. Evidence entries are tagged as supporting or contradicting with a weight and a note explaining why.")}
      </Banner>

      <div className="grid side-l">
        <Panel title={<>{t("Hypotheses")} <span className="muted mono" style={{ fontWeight: 400 }}>{filtered.length}/{hypotheses.length}</span></>} icon={<FlaskRound size={14} />} flush>
          <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 8, borderBottom: "1px solid var(--line)" }}>
            <SearchInput value={query} onChange={setQuery} placeholder={t("Search hypotheses…")} />
            <select className="select sm" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label={t("Status")}>
              <option value="all">{t("All statuses")}</option>
              {HYPOTHESIS_STATUSES.map((s) => <option key={s} value={s}>{t(STATUS_LABELS[s] || s)}</option>)}
            </select>
          </div>
          {hypotheses.length === 0 ? (
            <Empty icon={<Lightbulb size={26} />} title={t("No hypotheses yet")} action={<button className="btn primary" onClick={() => setModal({ hypothesis: null })}><Plus size={13} />{t("Create a hypothesis")}</button>}>
              {t("Formulate competing explanations for the core question of the case — for example, who was behind an account, or what a payment represented. List the evidence for and against each one and state what would change your mind.")}
            </Empty>
          ) : filtered.length === 0 ? (
            <Empty icon={<Search size={24} />} title={t("No hypotheses match the filters")} />
          ) : (
            <div style={{ maxHeight: "calc(100vh - 400px)", overflowY: "auto" }}>
              {filtered.map((h) => {
                const sup = (h.supporting || []).length, con = (h.contradicting || []).length;
                return (
                  <div key={h.id} className={`list-item clickable${h.id === selectedId ? " selected" : ""}`} onClick={() => setSelectedId(h.id)}>
                    <div className="grow">
                      <div className="row wrap" style={{ gap: 6 }}>
                        <Badge tone={STATUS_TONE[h.status] || "neutral"}>{t(STATUS_LABELS[h.status] || h.status)}</Badge>
                        <Badge tone="neutral">{h.confidence}%</Badge>
                        <span className="mono muted tiny" style={{ marginInlineStart: "auto" }}>{h.id}</span>
                      </div>
                      <div className="strong break mt-4" style={{ fontSize: 12.5 }}>{h.title}</div>
                      <div className="mt-4"><Progress value={h.confidence} tone={h.confidence >= 70 ? "ok" : h.confidence >= 40 ? "info" : "warn"} height={4} /></div>
                      <div className="row wrap mt-4" style={{ gap: 8 }}>
                        <span className="tiny" style={{ color: "var(--ok)" }}><ArrowUp size={10} /> {sup} {t("supporting")}</span>
                        <span className="tiny" style={{ color: "var(--red-2)" }}><ArrowDown size={10} /> {con} {t("contradicting")}</span>
                        {(h.gaps || []).length ? <span className="muted tiny">· {(h.gaps || []).length} {t("gap(s)")}</span> : null}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>

        {!selected ? (
          <Panel>
            <Empty icon={<FlaskRound size={32} />} title={t("Select or create a hypothesis")}>
              {t("A good hypothesis is falsifiable. State what you expect to find if it is true, what contradicts it, and which alternative explanation you have considered.")}
            </Empty>
          </Panel>
        ) : (
          <HypothesisDetail
            key={selected.id} cid={cid} hypothesis={selected} caseData={caseData}
            onEdit={() => setModal({ hypothesis: selected })}
            onAdd={(stance) => setEntryModal({ hypothesis: selected, stance })}
            onCase={(c) => applyCase(c)}
            onError={handleError}
          />
        )}
      </div>

      {modal ? (
        <HypothesisModal
          open cid={cid} hypothesis={modal.hypothesis} onClose={() => setModal(null)}
          onDone={(c, hyp, created) => {
            applyCase(c); setModal(null); setSelectedId(hyp.id);
            toast("ok", created ? t("Hypothesis created") : t("Hypothesis updated"));
          }}
        />
      ) : null}
      {entryModal ? (
        <EvidenceEntryModal
          open cid={cid} hypothesis={entryModal.hypothesis} stance={entryModal.stance} caseData={caseData}
          onClose={() => setEntryModal(null)}
          onDone={(c) => { applyCase(c); setEntryModal(null); toast("ok", t("Evidence entry added to hypothesis")); }}
        />
      ) : null}
    </div>
  );
}

/* ====================================================================== detail */

function HypothesisDetail({ cid, hypothesis, caseData, onEdit, onAdd, onCase, onError }: {
  cid: string; hypothesis: any; caseData: CaseRecord;
  onEdit: () => void; onAdd: (stance: "supporting" | "contradicting") => void; onCase: (c: CaseRecord) => void; onError: (e: unknown) => void;
}) {
  const { t } = useI18n();
  const { toast } = useStore();
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const sup: any[] = hypothesis.supporting || [];
  const con: any[] = hypothesis.contradicting || [];
  const supWeight = sup.reduce((a, e) => a + (WEIGHT_VALUE[e.weight] || 2), 0);
  const conWeight = con.reduce((a, e) => a + (WEIGHT_VALUE[e.weight] || 2), 0);
  const total = supWeight + conWeight;
  const supPct = total ? Math.round((supWeight / total) * 100) : 50;

  const changeStatus = async (status: string) => {
    setBusy(true);
    try {
      const c = await api.patch<CaseRecord>(`/cases/${cid}/hypotheses/${hypothesis.id}`, { status });
      onCase(c);
      toast("ok", `${t("Status updated")}: ${t(STATUS_LABELS[status] || status)}`);
    } catch (e) { onError(e); } finally { setBusy(false); }
  };

  const removeEntry = async (entry: any) => {
    setRemoving(entry.id);
    try {
      const c = await api.del<CaseRecord>(`/cases/${cid}/hypotheses/${hypothesis.id}/evidence/${entry.id}`);
      onCase(c);
      toast("ok", t("Evidence entry removed"));
    } catch (e) { onError(e); } finally { setRemoving(null); }
  };

  const refModule = (refType: string, refId: string) => {
    if (refType === "evidence") return "/evidence";
    if (refType === "timeline_event") return `/timeline?event=${encodeURIComponent(refId)}`;
    if (refType === "intel_record") return `/osint?intel=${encodeURIComponent(refId)}`;
    return "/fusion";
  };
  void refModule;

  return (
    <div className="col gap-12" style={{ gap: 12 }}>
      <Panel
        title={<span className="row wrap" style={{ gap: 8 }}><Badge tone={STATUS_TONE[hypothesis.status] || "neutral"} large>{t(STATUS_LABELS[hypothesis.status] || hypothesis.status)}</Badge><Badge tone="neutral">{t("Confidence")}: {hypothesis.confidence}%</Badge><span className="mono muted small" style={{ fontWeight: 400 }}>{hypothesis.id}</span></span>}
        icon={<Lightbulb size={14} />}
        actions={<button className="btn sm" onClick={onEdit}><Edit3 size={12} />{t("Edit hypothesis")}</button>}
      >
        <div className="strong break" style={{ fontSize: 16 }}>{hypothesis.title}</div>
        {hypothesis.description ? <div className="dim pre-wrap mt-8">{hypothesis.description}</div> : null}
        <div className="row wrap mt-12" style={{ gap: 6, alignItems: "center" }}>
          <span className="label">{t("Set status")}:</span>
          {HYPOTHESIS_STATUSES.map((s) => (
            <button key={s} className={`btn sm${s === hypothesis.status ? " primary" : ""}`} disabled={busy || s === hypothesis.status} title={t(STATUS_DESC[s])} onClick={() => void changeStatus(s)}>
              {t(STATUS_LABELS[s])}
            </button>
          ))}
        </div>
        <div className="muted tiny mt-8">{t(STATUS_DESC[hypothesis.status] || "")} · {t("created")} {fmtDateTime(hypothesis.created_at)} · {t("updated")} {fmtDateTime(hypothesis.updated_at)}{hypothesis.created_by ? ` · ${hypothesis.created_by}` : ""}</div>
      </Panel>

      <div className="grid c2">
        <Panel title={t("Confidence & justification")} icon={<Scale size={14} />}>
          <div className="row between"><span className="muted small">{t("Stated confidence")}</span><span className="mono strong">{hypothesis.confidence}%</span></div>
          <div className="mt-4"><Progress value={hypothesis.confidence} tone={hypothesis.confidence >= 70 ? "ok" : hypothesis.confidence >= 40 ? "info" : "warn"} /></div>
          {hypothesis.confidence_justification ? (
            <div className="small dim pre-wrap mt-8">{hypothesis.confidence_justification}</div>
          ) : (
            <div className="muted small mt-8">{t("No justification recorded (confidence is 0%).")}</div>
          )}
        </Panel>
        <Panel title={t("Evidence balance (by stated weights, not confidence)")} icon={<Scale size={14} />}>
          <div className="row between small"><span style={{ color: "var(--ok)" }}><ArrowUp size={11} /> {t("Supporting")}: {sup.length} {t("item(s)")} · {t("weight")} {supWeight}</span><span style={{ color: "var(--red-2)" }}>{t("Contradicting")}: {con.length} {t("item(s)")} · {t("weight")} {conWeight} <ArrowDown size={11} /></span></div>
          <div className="balance mt-8" title={`${supPct}% supporting weight`}>
            <i className="sup" style={{ width: `${supPct}%` }} /><i className="con" style={{ width: `${100 - supPct}%` }} />
          </div>
          <div className="muted tiny mt-8">{t("Weights low/medium/high are analyst judgements. The balance is a visual summary of what you recorded, not a statistical measure. Contradicting evidence is a strength: it is what lets a hypothesis be tested.")}</div>
        </Panel>
      </div>

      <div className="grid c2">
        <Panel title={<span style={{ color: "var(--ok)" }}><ArrowUp size={14} /> {t("Supporting evidence")} ({sup.length})</span>} icon={undefined} actions={<button className="btn sm" onClick={() => onAdd("supporting")}><Plus size={12} />{t("Add supporting")}</button>} flush>
          <EntryList entries={sup} onRemove={(e) => void removeEntry(e)} removing={removing} />
        </Panel>
        <Panel title={<span style={{ color: "var(--red-2)" }}><ArrowDown size={14} /> {t("Contradicting evidence")} ({con.length})</span>} icon={undefined} actions={<button className="btn sm" onClick={() => onAdd("contradicting")}><Plus size={12} />{t("Add contradicting")}</button>} flush>
          <EntryList entries={con} onRemove={(e) => void removeEntry(e)} removing={removing} />
        </Panel>
      </div>

      <div className="grid c2">
        <Panel title={t("Gaps — what is still unknown")} icon={<AlertTriangle size={14} />}>
          {(hypothesis.gaps || []).length === 0 ? (
            <div className="muted small">{t("No gaps recorded. Consider what information is missing that would strengthen or weaken this hypothesis.")}</div>
          ) : (
            <ul style={{ margin: 0, paddingInlineStart: 18, display: "flex", flexDirection: "column", gap: 5 }}>
              {(hypothesis.gaps as string[]).map((g, i) => <li key={i} className="small dim">{g}</li>)}
            </ul>
          )}
        </Panel>
        <Panel title={t("Alternative explanation considered")} icon={<ShieldQuestion size={14} />}>
          {hypothesis.alternative_explanation ? (
            <div className="small dim pre-wrap">{hypothesis.alternative_explanation}</div>
          ) : (
            <div className="small" style={{ color: "var(--warn)" }}>{t("No alternative explanation recorded. A hypothesis without a competing explanation is more prone to confirmation bias.")}</div>
          )}
        </Panel>
      </div>
    </div>
  );
}

function EntryList({ entries, onRemove, removing }: { entries: any[]; onRemove: (e: any) => void; removing: string | null }) {
  const { t } = useI18n();
  if (entries.length === 0) return <Empty icon={<FlaskRound size={22} />} title={t("No entries on this side")}>{t("Add evidence, timeline events, OSINT records or analyst findings that support or contradict this hypothesis, with a note explaining why.")}</Empty>;
  return (
    <div>
      {entries.map((e) => (
        <div key={e.id} className="list-item">
          <div className="grow">
            <div className="row wrap" style={{ gap: 5 }}>
              <Badge tone="neutral">{t(REF_TYPES.find((r) => r.id === e.ref_type)?.label || e.ref_type)}</Badge>
              <Badge tone={e.weight === "high" ? "accent" : e.weight === "low" ? "neutral" : "info"}>{t("weight")}: {t(WEIGHT_LABELS[e.weight] || e.weight)}</Badge>
              <span className="mono muted tiny" style={{ marginInlineStart: "auto" }}>{e.ref_id}</span>
            </div>
            <div className="strong break mt-4" style={{ fontSize: 12.5 }}>{e.ref_label || e.ref_id}</div>
            <div className="small dim pre-wrap mt-4">{e.note}</div>
            <div className="muted tiny mt-4">{fmtDateTime(e.added_at)} · {e.added_by} · <span className="mono">{e.id}</span></div>
          </div>
          <button className="btn ghost sm icon" title={t("Remove entry")} disabled={removing === e.id} onClick={() => onRemove(e)}><Trash2 size={13} /></button>
        </div>
      ))}
    </div>
  );
}

/* ====================================================================== hypothesis modal */

function HypothesisModal({ open, cid, hypothesis, onClose, onDone }: {
  open: boolean; cid: string; hypothesis: any | null; onClose: () => void; onDone: (c: CaseRecord, hyp: any, created: boolean) => void;
}) {
  const { t } = useI18n();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState("open");
  const [confidence, setConfidence] = useState(0);
  const [justification, setJustification] = useState("");
  const [alternative, setAlternative] = useState("");
  const [gaps, setGaps] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (hypothesis) {
      setTitle(hypothesis.title || ""); setDescription(hypothesis.description || ""); setStatus(hypothesis.status || "open");
      setConfidence(hypothesis.confidence || 0); setJustification(hypothesis.confidence_justification || ""); setAlternative(hypothesis.alternative_explanation || "");
      setGaps((hypothesis.gaps || []).join("\n"));
    } else {
      setTitle(""); setDescription(""); setStatus("open"); setConfidence(0); setJustification(""); setAlternative(""); setGaps("");
    }
  }, [open, hypothesis]);

  const submit = async () => {
    if (title.trim().length < 2) { setError(t("Title must be at least 2 characters.")); return; }
    if (confidence > 0 && justification.trim().length < 3) { setError(t("A confidence justification is required whenever confidence is above 0%.")); return; }
    const gapList = gaps.split(/\r?\n/).map((g) => g.trim()).filter(Boolean);
    const payload: any = {
      title: title.trim(), description, status, confidence, confidence_justification: justification.trim(),
      alternative_explanation: alternative, gaps: gapList,
    };
    setBusy(true); setError(null);
    try {
      if (hypothesis) {
        const c = await api.patch<CaseRecord>(`/cases/${cid}/hypotheses/${hypothesis.id}`, payload);
        onDone(c, c.hypotheses.find((h: any) => h.id === hypothesis.id) || hypothesis, false);
      } else {
        const res = await api.post<{ hypothesis: any; case: CaseRecord }>(`/cases/${cid}/hypotheses`, payload);
        onDone(res.case, res.hypothesis, true);
      }
    } catch (e: any) { setError(e?.message || "Failed to save hypothesis"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={hypothesis ? `${t("Edit hypothesis")} · ${hypothesis.id}` : t("New hypothesis")} icon={<Lightbulb size={15} />} onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Saving…") : hypothesis ? t("Save changes") : t("Create hypothesis")}</button></>}
    >
      {error ? <Banner tone="bad"><XCircle size={13} /> {error}</Banner> : null}
      <div className="form-grid">
        <Field label={t("Hypothesis title")} required span hint={t("State it as a testable claim, e.g. 'The domain was registered by the same person who controls the email account'.")}>
          <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={240} autoFocus />
        </Field>
        <Field label={t("Description")} span hint={t("Explain the hypothesis, what would support it and what would refute it.")}>
          <textarea className="textarea" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={8000} />
        </Field>
        <Field label={t("Status")} hint={t(STATUS_DESC[status])}>
          <select className="select" value={status} onChange={(e) => setStatus(e.target.value)}>
            {HYPOTHESIS_STATUSES.map((s) => <option key={s} value={s}>{t(STATUS_LABELS[s] || s)}</option>)}
          </select>
        </Field>
        <Field label={<>{t("Confidence")} <span className="mono muted">{confidence}%</span></>} hint={t("Analyst judgement of how likely the hypothesis is given the evidence so far. 0% = not assessed.")}>
          <input type="range" min={0} max={100} step={5} value={confidence} onChange={(e) => setConfidence(Number(e.target.value))} style={{ width: "100%" }} />
        </Field>
        <Field label={t("Confidence justification")} span hint={t("Required when confidence is above 0%. Explain which evidence and reasoning drive the number, and why the alternatives were weighed as they were.")}>
          <textarea className="textarea" rows={3} value={justification} onChange={(e) => setJustification(e.target.value)} maxLength={4000} placeholder={t("e.g. WHOIS privacy plus identical phone number on two registrations; the alternative (shared hosting) is weakened by the same registrant email.")} />
        </Field>
        <Field label={t("Alternative explanation")} span hint={t("At least one competing explanation you have considered. What else could explain the same evidence?")}>
          <textarea className="textarea" rows={3} value={alternative} onChange={(e) => setAlternative(e.target.value)} maxLength={8000} placeholder={t("e.g. Both domains were registered by a shared hosting reseller who used the same contact details for different customers.")} />
        </Field>
        <Field label={t("Open gaps")} span hint={t("One per line. What is still unknown, missing evidence, or expected but not yet found?")}>
          <textarea className="textarea" rows={3} value={gaps} onChange={(e) => setGaps(e.target.value)} placeholder={t("e.g. Registrar billing records not obtained\nNo evidence linking the alias to the person")} />
        </Field>
      </div>
      {status === "refuted" ? <Banner tone="warn" icon={<AlertTriangle size={14} />}>{t("Refuted hypotheses should be kept visible: they document what was considered and discarded. Do not delete the evidence that refuted them.")}</Banner> : null}
    </Modal>
  );
}

/* ====================================================================== entry modal */

function EvidenceEntryModal({ open, cid, hypothesis, stance, caseData, onClose, onDone }: {
  open: boolean; cid: string; hypothesis: any; stance: "supporting" | "contradicting"; caseData: CaseRecord;
  onClose: () => void; onDone: (c: CaseRecord) => void;
}) {
  const { t } = useI18n();
  const [refType, setRefType] = useState("evidence");
  const [refId, setRefId] = useState("");
  const [weight, setWeight] = useState("medium");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const options = useMemo(() => {
    if (refType === "evidence") return (caseData.evidence || []).map((e) => ({ id: e.id, label: `${e.original_filename} (${e.id})` }));
    if (refType === "timeline_event") return (caseData.timeline || []).map((e) => ({ id: e.id, label: `${fmtDateTime(e.event_time)} — ${e.title} (${e.id})` }));
    if (refType === "intel_record") return (caseData.intelligence || []).map((r) => ({ id: r.id, label: `${r.module}: ${r.target} (${r.id})` }));
    return (caseData.manual_findings || []).map((f) => ({ id: f.id, label: `${f.title} (${f.id})` }));
  }, [refType, caseData]);

  useEffect(() => {
    if (!open) return;
    setRefType("evidence"); setWeight("medium"); setNote(""); setRefId(""); setError(null);
  }, [open, hypothesis.id, stance]);

  useEffect(() => { setRefId(options[0]?.id || ""); }, [refType, options.length]);

  const already = (refType === "evidence" ? caseData.evidence || [] : refType === "timeline_event" ? caseData.timeline || [] : refType === "intel_record" ? caseData.intelligence || [] : caseData.manual_findings || []).length;

  const submit = async () => {
    if (!refId) { setError(t("Select an item to attach.")); return; }
    if (note.trim().length < 2) { setError(t("A note is required explaining why this item supports or contradicts the hypothesis.")); return; }
    setBusy(true); setError(null);
    try {
      const c = await api.post<CaseRecord>(`/cases/${cid}/hypotheses/${hypothesis.id}/evidence`, { ref_type: refType, ref_id: refId, stance, weight, note: note.trim() });
      onDone(c);
    } catch (e: any) { setError(e?.message || "Failed to add entry"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={`${stance === "supporting" ? t("Add supporting evidence") : t("Add contradicting evidence")} — ${hypothesis.id}`} icon={stance === "supporting" ? <ArrowUp size={15} color="var(--ok)" /> : <ArrowDown size={15} color="var(--red-2)" />}
      onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy || options.length === 0}>{busy ? t("Saving…") : t("Add to hypothesis")}</button></>}
    >
      {error ? <Banner tone="bad"><XCircle size={13} /> {error}</Banner> : null}
      <Banner tone={stance === "supporting" ? "info" : "warn"}>
        {stance === "supporting"
          ? t("Attach an item that supports this hypothesis. Be honest about its weight: a single uncorroborated OSINT record is usually low weight.")
          : t("Attach an item that contradicts or weakens this hypothesis. Contradicting evidence is not a nuisance — it is how hypotheses are tested. Do not hide it.")}
      </Banner>
      <div className="form-grid">
        <Field label={t("Type of item")}>
          <select className="select" value={refType} onChange={(e) => setRefType(e.target.value)}>
            {REF_TYPES.map((r) => <option key={r.id} value={r.id}>{t(r.label)}</option>)}
          </select>
        </Field>
        <Field label={t("Weight")} hint={t("How strongly this item bears on the hypothesis (analyst judgement)")}>
          <select className="select" value={weight} onChange={(e) => setWeight(e.target.value)}>
            {["low", "medium", "high"].map((w) => <option key={w} value={w}>{t(WEIGHT_LABELS[w] || w)}</option>)}
          </select>
        </Field>
        <Field label={t("Item")} required span>
          {options.length === 0 ? <div className="muted small">{t("There are no items of this type in the case yet.")}</div> : (
            <select className="select" value={refId} onChange={(e) => setRefId(e.target.value)}>
              {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </select>
          )}
        </Field>
        <Field label={t("Why does this matter for the hypothesis?")} required span hint={t("Explain the link between the item and the hypothesis. Do not merely restate the item.")}>
          <textarea className="textarea" rows={3} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} placeholder={stance === "supporting" ? t("e.g. The DNS A record changed to the same hosting IP the day before the phishing emails were sent.") : t("e.g. The bank statement shows the payment was made by a different account holder.")} />
        </Field>
      </div>
      {already === 0 ? <div className="muted tiny">{t("No items of this type exist yet.")}</div> : null}
    </Modal>
  );
}
