import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Archive, CheckCircle2, Circle, FolderKanban, HelpCircle, ListChecks, MessageSquare, Pencil, Plus, Save, Scale, Trash2, XCircle,
} from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtDate, fmtDateTime, fmtRelative, pct, truncate } from "../lib/format";
import { Badge, Banner, ConfirmDialog, Empty, Field, Modal, PageHead, Panel, Progress, SearchInput, Segmented, SpinnerButton, StatusBadge, Tabs } from "../components/ui";
import { CASE_PRIORITIES, CASE_STATUSES } from "../lib/labels";
import type { CaseRecord, CaseSummary } from "../lib/types";

const EMPTY_FORM = {
  title: "", description: "", status: "open", priority: "medium", analyst: "Local Analyst", objectives: "",
};

export function CasesPage() {
  const { t, lang } = useI18n();
  const { cases, casesLoading, activeCase, activeCaseId, selectCase, applyCase, refreshCases, navigate, route, toast, handleError } = useStore();
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [showNew, setShowNew] = useState(false);
  const [editing, setEditing] = useState(false);
  const [tab, setTab] = useState("overview");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [form, setForm] = useState({ ...EMPTY_FORM });

  // open create modal when navigated with ?new=1
  useEffect(() => {
    if (/[?&]new=1/.test(route)) {
      setForm({ ...EMPTY_FORM });
      setFormError(null);
      setShowNew(true);
      navigate("/cases", { replace: true });
    }
  }, [route, navigate]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return cases.filter((c) => {
      if (statusFilter !== "all" && c.status !== statusFilter) return false;
      if (!q) return true;
      return `${c.id} ${c.title} ${c.description} ${c.analyst}`.toLowerCase().includes(q);
    });
  }, [cases, query, statusFilter]);

  const createCase = async () => {
    if (form.title.trim().length < 2) {
      setFormError(t("Title must be at least 2 characters."));
      return;
    }
    setBusy(true);
    setFormError(null);
    try {
      const payload = {
        title: form.title.trim(),
        description: form.description,
        status: form.status,
        priority: form.priority,
        analyst: form.analyst.trim() || "Local Analyst",
        objectives: form.objectives.split("\n").map((s) => s.trim()).filter(Boolean),
      };
      const created = await api.post<CaseRecord>("/cases", payload);
      await refreshCases();
      selectCase(created.id);
      applyCase(created);
      setShowNew(false);
      setTab("overview");
      toast("ok", `${created.id} — ${created.title}`);
    } catch (e: any) {
      setFormError(e?.message || "Failed to create case");
    } finally {
      setBusy(false);
    }
  };

  const handleListRefresh = async () => {
    setBusy(true);
    try {
      await refreshCases();
      toast("ok", t("Workspace refreshed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <PageHead
        title="Case Management"
        sub={t("Open a case to scope every module. Case files are individual JSON documents stored in the local workspace.")}
        actions={
          <>
            <button className="btn" onClick={() => void handleListRefresh()} disabled={busy}>{t("Refresh")}</button>
            <button className="btn primary" onClick={() => { setForm({ ...EMPTY_FORM }); setFormError(null); setShowNew(true); }}>
              <Plus size={14} />{t("New case")}
            </button>
          </>
        }
      />

      <div className="grid side-l">
        <Panel
          title={<>{t("Cases")} <span className="muted mono" style={{ fontWeight: 400 }}>{cases.length}</span></>}
          icon={<FolderKanban size={14} />}
          flush
        >
          <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 8, borderBottom: "1px solid var(--line)" }}>
            <SearchInput value={query} onChange={setQuery} placeholder={t("Search cases…")} />
            <select className="select sm" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label={t("Status")}>
              <option value="all">{t("All")} {t("Status").toLowerCase()}</option>
              {CASE_STATUSES.map((s) => <option key={s} value={s}>{t(s.charAt(0).toUpperCase() + s.slice(1))}</option>)}
            </select>
          </div>
          {casesLoading ? (
            <Empty icon={<FolderKanban size={24} />} title={t("Loading…")} />
          ) : filtered.length === 0 ? (
            <Empty icon={<FolderKanban size={24} />} title={cases.length === 0 ? t("No cases yet") : t("No results")}>
              {cases.length === 0 ? t("Create a case to begin an investigation.") : t("Adjust the search or status filter.")}
            </Empty>
          ) : (
            <div>
              {filtered.map((c) => <CaseListItem key={c.id} c={c} active={c.id === activeCaseId} onSelect={() => { selectCase(c.id); setTab("overview"); }} />)}
            </div>
          )}
        </Panel>

        <div className="col gap-12" style={{ gap: 12 }}>
          {!activeCase || activeCase.id !== activeCaseId ? (
            <Panel>
              <Empty icon={<Scale size={30} />} title={t("Select a case to open its workspace")}>
                {t("The case workspace holds objectives, investigation questions, analyst notes and links to every evidence item, entity and report.")}
              </Empty>
            </Panel>
          ) : (
            <CaseDetail
              key={activeCase.id}
              case={activeCase}
              tab={tab}
              setTab={setTab}
              onEdit={() => setEditing(true)}
            />
          )}
        </div>
      </div>

      {/* create modal */}
      <Modal
        open={showNew}
        title={t("New case")}
        icon={<FolderKanban size={16} />}
        onClose={() => setShowNew(false)}
        dismissable={!busy}
        footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)} disabled={busy}>{t("Cancel")}</button>
            <button className="btn primary" onClick={() => void createCase()} disabled={busy}>
              {busy ? t("Creating…") : t("Create")}
            </button>
          </>
        }
      >
        {formError ? <Banner tone="bad">{formError}</Banner> : null}
        <div className="form-grid">
          <Field label={t("Title")} required span>
            <input className="input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder={t("e.g. Unauthorized access — finance workstation")} autoFocus maxLength={200} />
          </Field>
          <Field label={t("Description")} span>
            <textarea className="textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder={t("Scope, background and what prompted the investigation")} rows={3} />
          </Field>
          <Field label={t("Status")}>
            <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
              {CASE_STATUSES.map((s) => <option key={s} value={s}>{t(s.charAt(0).toUpperCase() + s.slice(1))}</option>)}
            </select>
          </Field>
          <Field label={t("Priority")}>
            <select className="select" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
              {CASE_PRIORITIES.map((p) => <option key={p} value={p}>{t(p.charAt(0).toUpperCase() + p.slice(1))}</option>)}
            </select>
          </Field>
          <Field label={t("Analyst")} span>
            <input className="input" value={form.analyst} onChange={(e) => setForm({ ...form, analyst: e.target.value })} maxLength={120} />
          </Field>
          <Field label={t("Objectives")} hint={t("One objective per line. Objectives can be refined later.")} span>
            <textarea className="textarea" value={form.objectives} onChange={(e) => setForm({ ...form, objectives: e.target.value })} rows={3} placeholder={t("Identify the account used\nEstablish the timeline of access")} />
          </Field>
        </div>
      </Modal>

      {/* edit modal */}
      {activeCase ? (
        <EditCaseModal open={editing} caseData={activeCase} onClose={() => setEditing(false)} onSaved={(c) => { applyCase(c); setEditing(false); toast("ok", t("Case updated")); }} />
      ) : null}
    </div>
  );
}

function CaseListItem({ c, active, onSelect }: { c: CaseSummary; active: boolean; onSelect: () => void }) {
  const { t, lang } = useI18n();
  const cnt = c.counts || {};
  return (
    <div className={`list-item clickable${active ? " selected" : ""}`} onClick={onSelect} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") onSelect(); }}>
      <div className="grow">
        <div className="row wrap" style={{ gap: 5 }}>
          <span className="mono muted small">{c.id}</span>
          <StatusBadge status={c.status} />
          <StatusBadge status={c.priority} />
        </div>
        <div className="strong mt-4" style={{ fontSize: 13 }}>{c.title}</div>
        {c.description ? <div className="muted small mt-4">{truncate(c.description, 110)}</div> : null}
        <div className="muted tiny mt-4">
          {fmtDate(c.created_at)} · {t("Analyst")}: {c.analyst} · {t("updated")} {fmtRelative(c.updated_at)}
        </div>
        <div className="row wrap gap-4 mt-8">
          <Badge tone="neutral"><Archive size={10} />{cnt.evidence ?? 0} {t("evidence")}</Badge>
          <Badge tone="neutral">{cnt.entities ?? 0} {t("entities")}</Badge>
          <Badge tone="neutral">{cnt.relationships ?? 0} {t("links")}</Badge>
          <Badge tone="neutral">{cnt.intelligence ?? 0} OSINT</Badge>
          <Badge tone="neutral">{cnt.timeline_events ?? 0} {t("events")}</Badge>
          {cnt.evidence_verified !== cnt.evidence ? <Badge tone="warn">{t("integrity")} {cnt.evidence_verified ?? 0}/{cnt.evidence ?? 0}</Badge> : null}
        </div>
      </div>
    </div>
  );
}

function CaseDetail({ case: c, tab, setTab, onEdit }: { case: CaseRecord; tab: string; setTab: (t: string) => void; onEdit: () => void }) {
  const { t, lang } = useI18n();
  const { applyCase, navigate, handleError, toast } = useStore();
  const [busy, setBusy] = useState(false);
  const [newObjective, setNewObjective] = useState("");
  const [newNote, setNewNote] = useState("");
  const [newQuestion, setNewQuestion] = useState("");

  const objectives = c.objectives || [];
  const achieved = objectives.filter((o: any) => o.status === "achieved").length;
  const openQ = (c.questions || []).filter((q: any) => q.status === "open").length;

  const run = async (fn: () => Promise<CaseRecord>, okMsg?: string) => {
    setBusy(true);
    try {
      const updated = await fn();
      applyCase(updated);
      if (okMsg) toast("ok", okMsg);
      return updated;
    } catch (e) {
      handleError(e);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const addObjective = async () => {
    if (newObjective.trim().length < 2) return;
    const ok = await run(() => api.post<CaseRecord>(`/cases/${c.id}/objectives`, { text: newObjective.trim() }));
    if (ok) setNewObjective("");
  };
  const addNote = async () => {
    if (!newNote.trim()) return;
    const ok = await run(() => api.post<CaseRecord>(`/cases/${c.id}/notes`, { text: newNote.trim(), author: c.analyst || "Local Analyst" }));
    if (ok) setNewNote("");
  };
  const addQuestion = async () => {
    if (newQuestion.trim().length < 2) return;
    const ok = await run(() => api.post<CaseRecord>(`/cases/${c.id}/questions`, { text: newQuestion.trim() }));
    if (ok) setNewQuestion("");
  };
  const quickStatus = async (status: string) => {
    await run(() => api.patch<CaseRecord>(`/cases/${c.id}`, { status }), `${t("Status")}: ${t(status.charAt(0).toUpperCase() + status.slice(1))}`);
  };

  const mods: [string, string, string][] = [
    ["/evidence", "Evidence Vault", "Archive"], ["/forensics", "Forensics Lab", "FlaskConical"], ["/osint", "OSINT Center", "Radar"],
    ["/graph", "Link Analysis", "Network"], ["/timeline", "Timeline", "Waypoints"], ["/fusion", "Intel Fusion", "GitBranch"],
    ["/hypotheses", "Hypotheses", "Lightbulb"], ["/geoint", "GEOINT", "Map"], ["/reports", "Reporting", "FileText"],
  ];

  return (
    <>
      <Panel
        title={<><span className="mono muted" style={{ fontWeight: 400 }}>{c.id}</span> {c.title}</>}
        icon={<FolderKanban size={14} />}
        actions={
          <>
            <StatusBadge status={c.status} /><StatusBadge status={c.priority} />
            <button className="btn sm" onClick={onEdit}><Pencil size={12} />{t("Edit case")}</button>
          </>
        }
      >
        <div className="row wrap between" style={{ gap: 10 }}>
          <div className="muted small">
            {t("Analyst")}: <span className="dim">{c.analyst}</span> · {t("Created")} {fmtDateTime(c.created_at)} · {t("Updated")} {fmtDateTime(c.updated_at)}
            {c.closed_at ? ` · ${t("Closed")} ${fmtDateTime(c.closed_at)}` : ""}
          </div>
          <div className="row" style={{ gap: 6 }}>
            {c.status !== "active" && c.status !== "closed" ? <button className="btn sm" disabled={busy} onClick={() => void quickStatus("active")}>{t("Set active")}</button> : null}
            {c.status !== "closed" ? <button className="btn sm" disabled={busy} onClick={() => void quickStatus("closed")}><CheckCircle2 size={12} />{t("Close case")}</button> : <button className="btn sm" disabled={busy} onClick={() => void quickStatus("active")}>{t("Reopen")}</button>}
          </div>
        </div>
      </Panel>

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "overview", label: "Overview", icon: <Scale size={13} /> },
          { id: "objectives", label: "Objectives", icon: <ListChecks size={13} />, count: objectives.length },
          { id: "questions", label: "Questions", icon: <HelpCircle size={13} />, count: openQ },
          { id: "notes", label: "Notes", icon: <MessageSquare size={13} />, count: (c.notes || []).length },
        ]}
      />

      {tab === "overview" ? (
        <div className="col gap-12" style={{ gap: 12 }}>
          <Panel title={t("Case brief")} icon={<Scale size={14} />}>
            <div className="pre-wrap dim" style={{ marginBottom: 12 }}>{c.description || t("No description recorded.")}</div>
            {c.closure_summary ? (
              <div className="col gap-4" style={{ marginBottom: 12 }}>
                <span className="label">{t("Closure summary")}</span>
                <div className="pre-wrap">{c.closure_summary}</div>
              </div>
            ) : null}
            <dl className="kv">
              <dt>{t("Status")}</dt><dd><StatusBadge status={c.status} /></dd>
              <dt>{t("Priority")}</dt><dd><StatusBadge status={c.priority} /></dd>
              <dt>{t("Analyst")}</dt><dd>{c.analyst}</dd>
              <dt>{t("Created")}</dt><dd>{fmtDateTime(c.created_at)}</dd>
              <dt>{t("Last updated")}</dt><dd>{fmtDateTime(c.updated_at)}</dd>
              <dt>{t("Objectives")}</dt><dd>{achieved}/{objectives.length} {t("achieved")}</dd>
            </dl>
          </Panel>

          <Panel title={t("Case modules")} icon={<FolderKanban size={14} />}>
            <div className="row wrap" style={{ gap: 8 }}>
              {mods.map(([to, label, icon]) => (
                <button key={to} className="btn outline" onClick={() => navigate(to)}>
                  {t(label)} →
                </button>
              ))}
            </div>
          </Panel>

          <Panel title={t("Case health")} icon={<CheckCircle2 size={14} />}>
            <div className="col gap-12" style={{ gap: 10 }}>
              <div>
                <div className="row between small"><span className="dim">{t("Objectives achieved")}</span><span className="mono">{achieved}/{objectives.length}</span></div>
                <Progress value={objectives.length ? (achieved / objectives.length) * 100 : 0} tone="ok" />
              </div>
              <div>
                <div className="row between small"><span className="dim">{t("Evidence integrity verified")}</span><span className="mono">{(c.evidence || []).filter((e: any) => e.integrity_status === "verified").length}/{(c.evidence || []).length}</span></div>
                <Progress value={(c.evidence || []).length ? ((c.evidence || []).filter((e: any) => e.integrity_status === "verified").length / (c.evidence || []).length) * 100 : 0} tone={(c.evidence || []).some((e: any) => e.integrity_status !== "verified") ? "bad" : "ok"} />
              </div>
              <div>
                <div className="row between small"><span className="dim">{t("OSINT records reviewed")}</span><span className="mono">{(c.intelligence || []).filter((r: any) => ["analyst_verified", "disputed"].includes(r.analyst_review?.verification_status)).length}/{(c.intelligence || []).length}</span></div>
                <Progress value={(c.intelligence || []).length ? ((c.intelligence || []).filter((r: any) => ["analyst_verified", "disputed"].includes(r.analyst_review?.verification_status)).length / (c.intelligence || []).length) * 100 : 0} tone="warn" />
              </div>
            </div>
          </Panel>
        </div>
      ) : null}

      {tab === "objectives" ? (
        <Panel title={t("Objectives")} icon={<ListChecks size={14} />} flush>
          <div style={{ padding: 12, borderBottom: "1px solid var(--line)" }} className="row">
            <input className="input" value={newObjective} onChange={(e) => setNewObjective(e.target.value)} placeholder={t("Add an objective…")} onKeyDown={(e) => { if (e.key === "Enter") void addObjective(); }} maxLength={500} />
            <SpinnerButton busy={busy} onClick={() => void addObjective()} disabled={newObjective.trim().length < 2}><Plus size={13} />{t("Add")}</SpinnerButton>
          </div>
          {objectives.length === 0 ? (
            <Empty icon={<ListChecks size={24} />} title={t("No objectives defined")}>{t("Objectives focus the investigation and feed the progress indicator on the Operations Center.")}</Empty>
          ) : (
            <div>
              {objectives.map((o: any) => (
                <div key={o.id} className="list-item">
                  <ObjectiveRow cid={c.id} obj={o} onUpdated={applyCase} onError={handleError} />
                </div>
              ))}
            </div>
          )}
        </Panel>
      ) : null}

      {tab === "questions" ? (
        <Panel title={t("Investigation questions")} icon={<HelpCircle size={14} />} flush>
          <div style={{ padding: 12, borderBottom: "1px solid var(--line)" }} className="row">
            <input className="input" value={newQuestion} onChange={(e) => setNewQuestion(e.target.value)} placeholder={t("Add a question the case must answer…")} onKeyDown={(e) => { if (e.key === "Enter") void addQuestion(); }} maxLength={1000} />
            <SpinnerButton busy={busy} onClick={() => void addQuestion()} disabled={newQuestion.trim().length < 2}><Plus size={13} />{t("Add")}</SpinnerButton>
          </div>
          {(c.questions || []).length === 0 ? (
            <Empty icon={<HelpCircle size={24} />} title={t("No questions recorded")}>{t("Open questions are reported as intelligence gaps by Intel Fusion.")}</Empty>
          ) : (
            <div>
              {(c.questions || []).map((q: any) => <QuestionRow key={q.id} cid={c.id} q={q} onUpdated={applyCase} onError={handleError} />)}
            </div>
          )}
        </Panel>
      ) : null}

      {tab === "notes" ? (
        <Panel title={t("Analyst notes")} icon={<MessageSquare size={14} />} flush>
          <div style={{ padding: 12, borderBottom: "1px solid var(--line)" }} className="col gap-4">
            <textarea className="textarea" value={newNote} onChange={(e) => setNewNote(e.target.value)} placeholder={t("Record an observation, decision or lead. Notes are analyst-authored narrative, not evidence.")} rows={3} />
            <div className="row between">
              <span className="muted tiny">{t("Notes are stored in the case file and listed in reports as analyst narrative.")}</span>
              <SpinnerButton busy={busy} onClick={() => void addNote()} disabled={!newNote.trim()}><Plus size={13} />{t("Add note")}</SpinnerButton>
            </div>
          </div>
          {(c.notes || []).length === 0 ? (
            <Empty icon={<MessageSquare size={24} />} title={t("No notes yet")} />
          ) : (
            <div>
              {[...(c.notes || [])].reverse().map((n: any) => (
                <div key={n.id} className="list-item">
                  <div className="grow">
                    <div className="pre-wrap">{n.text}</div>
                    <div className="muted tiny mt-4">{n.author} · {fmtDateTime(n.created_at)}</div>
                  </div>
                  <button className="btn ghost icon sm" title={t("Delete")} onClick={async () => { try { const updated = await api.del<CaseRecord>(`/cases/${c.id}/notes/${n.id}`); applyCase(updated); } catch (e) { handleError(e); } }}>
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </Panel>
      ) : null}
    </>
  );
}

function ObjectiveRow({ cid, obj, onUpdated, onError }: { cid: string; obj: any; onUpdated: (c: CaseRecord) => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(obj.text);
  const cycle = async (status: string) => {
    try { onUpdated(await api.patch<CaseRecord>(`/cases/${cid}/objectives/${obj.id}`, { status })); } catch (e) { onError(e); }
  };
  const saveText = async () => {
    if (text.trim().length < 2) return;
    try { onUpdated(await api.patch<CaseRecord>(`/cases/${cid}/objectives/${obj.id}`, { text: text.trim() })); setEditing(false); } catch (e) { onError(e); }
  };
  const icon = obj.status === "achieved" ? <CheckCircle2 size={16} color="var(--ok)" /> : obj.status === "in_progress" ? <Circle size={16} color="var(--warn)" /> : <Circle size={16} color="var(--txt-4)" />;
  const next = obj.status === "open" ? "in_progress" : obj.status === "in_progress" ? "achieved" : "open";
  return (
    <>
      <button className="btn ghost icon sm" title={`${t("Status")}: ${t(obj.status)}`} onClick={() => void cycle(next)}>{icon}</button>
      <div className="grow">
        {editing ? (
          <div className="row">
            <input className="input sm" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void saveText(); }} />
            <button className="btn xs primary" onClick={() => void saveText()}><Save size={11} />{t("Save")}</button>
            <button className="btn xs ghost" onClick={() => { setEditing(false); setText(obj.text); }}>{t("Cancel")}</button>
          </div>
        ) : (
          <div className={obj.status === "achieved" ? "muted" : ""} style={obj.status === "achieved" ? { textDecoration: "line-through" } : undefined}>{obj.text}</div>
        )}
        <div className="muted tiny mt-4">{t("Created")} {fmtDate(obj.created_at)} · {t("click the status icon to advance")}</div>
      </div>
      <StatusBadge status={obj.status} />
      {!editing ? <button className="btn ghost icon sm" title={t("Edit")} onClick={() => setEditing(true)}><Pencil size={12} /></button> : null}
    </>
  );
}

function QuestionRow({ cid, q, onUpdated, onError }: { cid: string; q: any; onUpdated: (c: CaseRecord) => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const [resolving, setResolving] = useState(false);
  const [resolution, setResolution] = useState(q.resolution || "");
  const resolve = async () => {
    try {
      onUpdated(await api.patch<CaseRecord>(`/cases/${cid}/questions/${q.id}`, { status: "resolved", resolution: resolution.trim() }));
      setResolving(false);
    } catch (e) { onError(e); }
  };
  const reopen = async () => {
    try { onUpdated(await api.patch<CaseRecord>(`/cases/${cid}/questions/${q.id}`, { status: "open", resolution: "" })); } catch (e) { onError(e); }
  };
  return (
    <div className="list-item">
      <div className="grow">
        <div className="row wrap" style={{ gap: 6 }}>
          <StatusBadge status={q.status} />
          <span className="strong" style={{ fontSize: 12.5 }}>{q.text}</span>
        </div>
        {q.resolution ? <div className="muted small mt-4 pre-wrap">{t("Resolution")}: {q.resolution}</div> : null}
        {resolving ? (
          <div className="col gap-4 mt-8">
            <textarea className="textarea" rows={2} value={resolution} onChange={(e) => setResolution(e.target.value)} placeholder={t("How was this question answered? Cite evidence where possible.")} />
            <div className="row">
              <button className="btn xs primary" onClick={() => void resolve()}><CheckCircle2 size={11} />{t("Mark resolved")}</button>
              <button className="btn xs ghost" onClick={() => setResolving(false)}>{t("Cancel")}</button>
            </div>
          </div>
        ) : null}
        <div className="muted tiny mt-4">{t("Created")} {fmtDate(q.created_at)}</div>
      </div>
      {q.status === "open" ? (
        !resolving ? <button className="btn xs" onClick={() => setResolving(true)}><CheckCircle2 size={11} />{t("Resolve")}</button> : null
      ) : (
        <button className="btn xs ghost" onClick={() => void reopen()}><XCircle size={11} />{t("Reopen")}</button>
      )}
    </div>
  );
}

function EditCaseModal({ open, caseData, onClose, onSaved }: { open: boolean; caseData: CaseRecord; onClose: () => void; onSaved: (c: CaseRecord) => void }) {
  const { t } = useI18n();
  const [form, setForm] = useState({ title: caseData.title, description: caseData.description || "", status: caseData.status, priority: caseData.priority, analyst: caseData.analyst || "Local Analyst", closure_summary: caseData.closure_summary || "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setForm({ title: caseData.title, description: caseData.description || "", status: caseData.status, priority: caseData.priority, analyst: caseData.analyst || "Local Analyst", closure_summary: caseData.closure_summary || "" });
      setError(null);
    }
  }, [open, caseData]);

  const save = async () => {
    if (form.title.trim().length < 2) { setError(t("Title must be at least 2 characters.")); return; }
    setBusy(true); setError(null);
    try {
      const updated = await api.patch<CaseRecord>(`/cases/${caseData.id}`, form);
      onSaved(updated);
    } catch (e: any) { setError(e?.message || "Failed to update case"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={t("Edit case")} icon={<Pencil size={15} />} onClose={onClose} dismissable={!busy}
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void save()} disabled={busy}>{busy ? t("Saving…") : t("Save")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div className="form-grid">
        <Field label={t("Title")} required span><input className="input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} maxLength={200} /></Field>
        <Field label={t("Description")} span><textarea className="textarea" rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <Field label={t("Status")}>
          <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
            {CASE_STATUSES.map((s) => <option key={s} value={s}>{t(s.charAt(0).toUpperCase() + s.slice(1))}</option>)}
          </select>
        </Field>
        <Field label={t("Priority")}>
          <select className="select" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
            {CASE_PRIORITIES.map((p) => <option key={p} value={p}>{t(p.charAt(0).toUpperCase() + p.slice(1))}</option>)}
          </select>
        </Field>
        <Field label={t("Analyst")} span><input className="input" value={form.analyst} onChange={(e) => setForm({ ...form, analyst: e.target.value })} maxLength={120} /></Field>
        <Field label={t("Closure summary")} hint={t("Recommended when closing a case. Included in generated reports.")} span><textarea className="textarea" rows={3} value={form.closure_summary} onChange={(e) => setForm({ ...form, closure_summary: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}
