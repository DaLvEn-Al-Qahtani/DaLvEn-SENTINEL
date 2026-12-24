import { useEffect, useState } from "react";
import { GitBranchPlus, Layers, Pencil, Plus, Trash2, UserPlus, X } from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { asList } from "../lib/format";
import { Banner, Field, Modal } from "../components/ui";
import { ENTITY_TYPES, ENTITY_TYPE_LABELS, RELATION_TYPE_LABELS, RELATION_TYPES } from "../lib/labels";
import type { CaseRecord } from "../lib/types";

/* ====================================================================== entity */

export function EntityModal({ open, cid, entity, caseData, defaultLayer, onClose, onDone }: {
  open: boolean; cid: string; entity: any | null; caseData: CaseRecord; defaultLayer?: string;
  onClose: () => void; onDone: (c: CaseRecord, entity: any, created: boolean) => void;
}) {
  const { t } = useI18n();
  const layers: string[] = caseData.layers || ["General"];
  const evidence: any[] = caseData.evidence || [];
  const intel: any[] = caseData.intelligence || [];
  const [type, setType] = useState("person");
  const [name, setName] = useState("");
  const [aliases, setAliases] = useState("");
  const [description, setDescription] = useState("");
  const [identifiers, setIdentifiers] = useState<{ label: string; value: string }[]>([]);
  const [entLayers, setEntLayers] = useState<string[]>(["General"]);
  const [evidenceIds, setEvidenceIds] = useState<string[]>([]);
  const [sourceIntel, setSourceIntel] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (entity) {
      setType(entity.type || "person"); setName(entity.name || ""); setAliases((entity.aliases || []).join(", "));
      setDescription(entity.description || ""); setIdentifiers([...(entity.identifiers || [])]);
      setEntLayers((entity.layers || []).length ? [...entity.layers] : ["General"]); setEvidenceIds([...(entity.evidence_ids || [])]);
      setSourceIntel(entity.source_intel_id || ""); setNotes(entity.notes || "");
    } else {
      setType("person"); setName(""); setAliases(""); setDescription(""); setIdentifiers([]);
      setEntLayers([defaultLayer && layers.includes(defaultLayer) ? defaultLayer : "General"]); setEvidenceIds([]); setSourceIntel(""); setNotes("");
    }
  }, [open, entity, defaultLayer, layers]);

  const toggle = (arr: string[], set: (v: string[]) => void, id: string) => set(arr.includes(id) ? arr.filter((x) => x !== id) : [...arr, id]);

  const submit = async () => {
    if (name.trim().length < 1) { setError(t("Name is required.")); return; }
    const idents = identifiers.filter((i) => i.label.trim() && i.value.trim()).map((i) => ({ label: i.label.trim(), value: i.value.trim() }));
    setBusy(true); setError(null);
    try {
      if (entity) {
        const c = await api.patch<CaseRecord>(`/cases/${cid}/entities/${entity.id}`, {
          type, name: name.trim(), aliases: asList(aliases), description, identifiers: idents, layers: entLayers, evidence_ids: evidenceIds, notes,
        });
        onDone(c, c.entities.find((e) => e.id === entity.id) || entity, false);
      } else {
        const res = await api.post<{ case: CaseRecord; entity: any }>(`/cases/${cid}/entities`, {
          type, name: name.trim(), aliases: asList(aliases), description, identifiers: idents, layers: entLayers, evidence_ids: evidenceIds,
          source_intel_id: sourceIntel || null, notes,
        });
        onDone(res.case, res.entity, true);
      }
    } catch (e: any) { setError(e?.message || "Failed to save entity"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={entity ? `${t("Edit entity")} · ${entity.id}` : t("New entity")} icon={entity ? <Pencil size={15} /> : <UserPlus size={15} />}
      onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Saving…") : entity ? t("Save changes") : t("Create entity")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      {!entity ? <Banner tone="info">{t("Entities are created explicitly by an analyst. SENTINEL never merges entities automatically, even when names or identifiers look similar — possible matches are raised separately for your review.")}</Banner> : null}
      <div className="form-grid">
        <Field label={t("Type")}>
          <select className="select" value={type} onChange={(e) => setType(e.target.value)}>
            {ENTITY_TYPES.map((et) => <option key={et} value={et}>{t(ENTITY_TYPE_LABELS[et] || et)}</option>)}
          </select>
        </Field>
        <Field label={t("Name")} required>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} placeholder={t("Full name, handle, address, domain…")} autoFocus />
        </Field>
        <Field label={t("Aliases")} hint={t("Comma-separated alternative names or spellings")} span>
          <input className="input" value={aliases} onChange={(e) => setAliases(e.target.value)} placeholder={t("e.g. J. Doe, Johnny, @jdoe")} />
        </Field>
        <Field label={t("Description")} span>
          <textarea className="textarea" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={8000} />
        </Field>
        <Field label={t("Identifiers")} span hint={t("Structured identifiers (phone, email, national ID, account number…). Shared identifiers are flagged as potential matches for review — they are never merged automatically.")}>
          <div className="col gap-4">
            {identifiers.map((ident, idx) => (
              <div key={idx} className="row" style={{ gap: 6 }}>
                <input className="input sm" style={{ width: 150 }} placeholder={t("Label (e.g. phone)")} value={ident.label} onChange={(e) => setIdentifiers(identifiers.map((x, i) => i === idx ? { ...x, label: e.target.value } : x))} maxLength={60} />
                <input className="input sm grow" placeholder={t("Value")} value={ident.value} onChange={(e) => setIdentifiers(identifiers.map((x, i) => i === idx ? { ...x, value: e.target.value } : x))} maxLength={500} />
                <button type="button" className="btn ghost sm icon" onClick={() => setIdentifiers(identifiers.filter((_, i) => i !== idx))} title={t("Remove")}><X size={12} /></button>
              </div>
            ))}
            <div><button type="button" className="btn sm" onClick={() => setIdentifiers([...identifiers, { label: "", value: "" }])}><Plus size={12} />{t("Add identifier")}</button></div>
          </div>
        </Field>
        <Field label={t("Layers")} span hint={t("Used to focus the link chart. Entities with no layer assignment are shown in every layer.")}>
          <div className="row wrap" style={{ gap: 6 }}>
            {layers.map((l) => (
              <label key={l} className="chip" style={{ cursor: "pointer", borderColor: entLayers.includes(l) ? "var(--red-line)" : undefined, background: entLayers.includes(l) ? "var(--red-dim)" : undefined }}>
                <input type="checkbox" checked={entLayers.includes(l)} onChange={() => toggle(entLayers, setEntLayers, l)} style={{ margin: 0 }} />{l}
              </label>
            ))}
          </div>
        </Field>
        {evidence.length > 0 ? (
          <Field label={t("Linked evidence")} span>
            <div className="row wrap" style={{ gap: 6, maxHeight: 110, overflowY: "auto" }}>
              {evidence.map((ev) => (
                <label key={ev.id} className="chip" style={{ cursor: "pointer", borderColor: evidenceIds.includes(ev.id) ? "var(--red-line)" : undefined, background: evidenceIds.includes(ev.id) ? "var(--red-dim)" : undefined }} title={ev.original_filename}>
                  <input type="checkbox" checked={evidenceIds.includes(ev.id)} onChange={() => toggle(evidenceIds, setEvidenceIds, ev.id)} style={{ margin: 0 }} />
                  <span className="mono tiny">{ev.id}</span> {ev.original_filename}
                </label>
              ))}
            </div>
          </Field>
        ) : null}
        {!entity && intel.length > 0 ? (
          <Field label={t("Source intelligence record")} hint={t("Optional. Links this entity to the OSINT record it was derived from.")} span>
            <select className="select" value={sourceIntel} onChange={(e) => setSourceIntel(e.target.value)}>
              <option value="">{t("None")}</option>
              {intel.map((r) => <option key={r.id} value={r.id}>{r.id} · {r.module} · {r.target}</option>)}
            </select>
          </Field>
        ) : null}
        <Field label={t("Notes")} span><textarea className="textarea" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} /></Field>
      </div>
    </Modal>
  );
}

/* ====================================================================== relationship */

export function RelationshipModal({ open, cid, relationship, prefill, caseData, defaultLayer, onClose, onDone }: {
  open: boolean; cid: string; relationship: any | null; prefill?: { source_id?: string; target_id?: string } | null;
  caseData: CaseRecord; defaultLayer?: string; onClose: () => void; onDone: (c: CaseRecord, rel: any, created: boolean) => void;
}) {
  const { t } = useI18n();
  const entities = caseData.entities || [];
  const evidence = caseData.evidence || [];
  const layers: string[] = caseData.layers || ["General"];
  const [sourceId, setSourceId] = useState("");
  const [targetId, setTargetId] = useState("");
  const [label, setLabel] = useState("");
  const [relType, setRelType] = useState("potential");
  const [strength, setStrength] = useState(3);
  const [layer, setLayer] = useState("General");
  const [sourceDesc, setSourceDesc] = useState("");
  const [evIds, setEvIds] = useState<string[]>([]);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (relationship) {
      setSourceId(relationship.source_id); setTargetId(relationship.target_id); setLabel(relationship.label || "");
      setRelType(relationship.relation_type || "potential"); setStrength(relationship.strength || 3); setLayer(relationship.layer || "General");
      setSourceDesc(relationship.source_description || ""); setEvIds([...(relationship.evidence_ids || [])]); setNotes(relationship.notes || "");
    } else {
      setSourceId(prefill?.source_id && entities.some((e) => e.id === prefill.source_id) ? prefill.source_id : (entities[0]?.id || ""));
      setTargetId(prefill?.target_id && entities.some((e) => e.id === prefill.target_id) ? prefill.target_id : (entities[1]?.id || ""));
      setLabel(""); setRelType("potential"); setStrength(3); setLayer(defaultLayer && layers.includes(defaultLayer) ? defaultLayer : "General");
      setSourceDesc(""); setEvIds([]); setNotes("");
    }
  }, [open, relationship, prefill, defaultLayer, layers, entities]);

  const submit = async () => {
    if (!sourceId || !targetId) { setError(t("Choose both a source and a target entity.")); return; }
    if (sourceId === targetId) { setError(t("Source and target must be different entities.")); return; }
    if (label.trim().length < 1) { setError(t("Relationship label is required.")); return; }
    if (sourceDesc.trim().length < 3) { setError(t("The evidence or reasoning for the link is required (at least 3 characters).")); return; }
    setBusy(true); setError(null);
    try {
      if (relationship) {
        const c = await api.patch<CaseRecord>(`/cases/${cid}/relationships/${relationship.id}`, {
          label: label.trim(), relation_type: relType, strength, layer, source_description: sourceDesc.trim(), evidence_ids: evIds, notes,
        });
        onDone(c, c.relationships.find((r) => r.id === relationship.id) || relationship, false);
      } else {
        const res = await api.post<{ case: CaseRecord; relationship: any }>(`/cases/${cid}/relationships`, {
          source_id: sourceId, target_id: targetId, label: label.trim(), relation_type: relType, strength, layer,
          source_description: sourceDesc.trim(), evidence_ids: evIds, notes,
        });
        onDone(res.case, res.relationship, true);
      }
    } catch (e: any) { setError(e?.message || "Failed to save relationship"); } finally { setBusy(false); }
  };

  const nameOf = (id: string) => entities.find((e) => e.id === id)?.name || id;

  return (
    <Modal
      open={open} title={relationship ? `${t("Edit relationship")} · ${relationship.id}` : t("New relationship")} icon={<GitBranchPlus size={15} />}
      onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Saving…") : relationship ? t("Save changes") : t("Create relationship")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      {entities.length < 2 ? <Banner tone="warn">{t("At least two entities are needed before a relationship can be created.")}</Banner> : null}
      <div className="form-grid">
        <Field label={t("Source entity")} required>
          {relationship ? <div className="input break">{nameOf(sourceId)}</div> : (
            <select className="select" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
              <option value="">{t("Select…")}</option>
              {entities.map((e) => <option key={e.id} value={e.id}>{e.name} ({t(ENTITY_TYPE_LABELS[e.type] || e.type)})</option>)}
            </select>
          )}
        </Field>
        <Field label={t("Target entity")} required>
          {relationship ? <div className="input break">{nameOf(targetId)}</div> : (
            <select className="select" value={targetId} onChange={(e) => setTargetId(e.target.value)}>
              <option value="">{t("Select…")}</option>
              {entities.map((e) => <option key={e.id} value={e.id}>{e.name} ({t(ENTITY_TYPE_LABELS[e.type] || e.type)})</option>)}
            </select>
          )}
        </Field>
        <Field label={t("Label")} required hint={t("What the link is, e.g. 'Owns account', 'Called', 'Employed by'")} span>
          <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={160} placeholder={t("e.g. Registered the domain")} />
        </Field>
        <Field label={t("Relationship type")} hint={t("Confirmed = documented/verified · Potential = possible link needing corroboration · Suspected = analyst hunch, not verified")}>
          <select className="select" value={relType} onChange={(e) => setRelType(e.target.value)}>
            {RELATION_TYPES.map((rt) => <option key={rt} value={rt}>{t(RELATION_TYPE_LABELS[rt] || rt)}</option>)}
          </select>
        </Field>
        <Field label={<>{t("Strength")} <span className="mono muted">{strength}/5</span></>} hint={t("How strong the evidence for this link is (analyst judgement)")}>
          <input type="range" min={1} max={5} step={1} value={strength} onChange={(e) => setStrength(Number(e.target.value))} style={{ width: "100%" }} />
        </Field>
        <Field label={t("Layer")}>
          <select className="select" value={layer} onChange={(e) => setLayer(e.target.value)}>
            {layers.map((l) => <option key={l} value={l}>{l}</option>)}
          </select>
        </Field>
        <Field label={t("Evidence or reasoning for this link")} required span hint={t("Required. State the source that supports the link; for unverified links say what the suspicion is based on.")}>
          <textarea className="textarea" rows={3} value={sourceDesc} onChange={(e) => setSourceDesc(e.target.value)} maxLength={2000} placeholder={t("e.g. Registered-agent filing #A-2291 lists both entities at the same address; phone record for 12 March confirms the call.")} />
        </Field>
        {evidence.length > 0 ? (
          <Field label={t("Supporting evidence")} span>
            <div className="row wrap" style={{ gap: 6, maxHeight: 100, overflowY: "auto" }}>
              {evidence.map((ev) => {
                const on = evIds.includes(ev.id);
                return (
                  <label key={ev.id} className="chip" style={{ cursor: "pointer", borderColor: on ? "var(--red-line)" : undefined, background: on ? "var(--red-dim)" : undefined }} title={ev.original_filename}>
                    <input type="checkbox" checked={on} onChange={() => setEvIds(on ? evIds.filter((x) => x !== ev.id) : [...evIds, ev.id])} style={{ margin: 0 }} />
                    <span className="mono tiny">{ev.id}</span> {ev.original_filename}
                  </label>
                );
              })}
            </div>
          </Field>
        ) : null}
        <Field label={t("Notes")} span><textarea className="textarea" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} /></Field>
      </div>
      <Banner tone="neutral">{t("A relationship is an analytical claim, not a fact by itself. Its type, supporting description and evidence are recorded so a reviewer can test it.")}</Banner>
    </Modal>
  );
}

/* ====================================================================== layer + match decision */

export function LayerModal({ open, cid, caseData, onClose, onDone }: { open: boolean; cid: string; caseData: CaseRecord; onClose: () => void; onDone: (c: CaseRecord) => void }) {
  const { t } = useI18n();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (open) { setName(""); setError(null); } }, [open]);
  const submit = async () => {
    if (!name.trim()) { setError(t("Layer name is required.")); return; }
    setBusy(true); setError(null);
    try {
      const c = await api.post<CaseRecord>(`/cases/${cid}/layers`, { name: name.trim() });
      onDone(c);
    } catch (e: any) { setError(e?.message || "Failed to create layer"); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} title={t("New investigation layer")} icon={<Layers size={15} />} onClose={onClose} dismissable={!busy}
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Creating…") : t("Create layer")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <Banner tone="neutral">{t("Layers let you focus the chart on one dimension of the case (e.g. Communications, Financial, Infrastructure). Existing layers")}: {(caseData.layers || []).join(", ")}</Banner>
      <Field label={t("Layer name")} required>
        <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder={t("e.g. Communications")} autoFocus onKeyDown={(e) => { if (e.key === "Enter" && !busy) void submit(); }} />
      </Field>
    </Modal>
  );
}

export function DecisionModal({ open, cid, candidate, decision, onClose, onDone }: {
  open: boolean; cid: string; candidate: any | null; decision: "verified" | "rejected" | null;
  onClose: () => void; onDone: (c: CaseRecord, decision: any) => void;
}) {
  const { t } = useI18n();
  const [justification, setJustification] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (open) { setJustification(""); setError(null); } }, [open, candidate, decision]);
  if (!candidate || !decision) return null;
  const submit = async () => {
    if (justification.trim().length < 2) { setError(t("A justification is required for the review decision.")); return; }
    setBusy(true); setError(null);
    try {
      const res = await api.post<{ case: CaseRecord; decision: any; candidates: any[] }>(`/cases/${cid}/matches/decide`, {
        entity_a: candidate.entity_a.id, entity_b: candidate.entity_b.id, decision, justification: justification.trim(),
      });
      onDone(res.case, res.decision);
    } catch (e: any) { setError(e?.message || "Failed to record decision"); } finally { setBusy(false); }
  };
  return (
    <Modal
      open={open} title={decision === "verified" ? t("Verify potential match") : t("Reject potential match")} icon={<GitBranchPlus size={15} />} onClose={onClose} dismissable={!busy}
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className={`btn ${decision === "verified" ? "primary" : "danger"}`} onClick={() => void submit()} disabled={busy}>{busy ? t("Saving…") : decision === "verified" ? t("Record verification") : t("Record rejection")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div className="card" style={{ padding: 10 }}>
        <div className="strong">{candidate.entity_a.name} <span className="muted">({t(ENTITY_TYPE_LABELS[candidate.entity_a.type] || candidate.entity_a.type)})</span></div>
        <div className="muted small" style={{ margin: "4px 0" }}>{t("compared with")}</div>
        <div className="strong">{candidate.entity_b.name} <span className="muted">({t(ENTITY_TYPE_LABELS[candidate.entity_b.type] || candidate.entity_b.type)})</span></div>
        <ul className="mt-8" style={{ margin: 0, paddingInlineStart: 18 }}>
          {(candidate.basis || []).map((b: any, i: number) => <li key={i} className="small dim">{b.detail}</li>)}
        </ul>
      </div>
      {decision === "verified" ? (
        <Banner tone="warn">{t("Recording a verification does not merge the two entities. They stay as separate records; the decision is logged with your justification. Consider adding a relationship or updating identifiers instead of merging.")}</Banner>
      ) : (
        <Banner tone="neutral">{t("Rejecting removes this pair from the pending candidate list. The decision is kept in the case file and audit log.")}</Banner>
      )}
      <Field label={t("Justification")} required hint={t("Explain what you checked and why you reached this decision.")}>
        <textarea className="textarea" rows={3} value={justification} onChange={(e) => setJustification(e.target.value)} maxLength={1000} placeholder={t("e.g. Compared dates of birth and nationalities — different people with a common name.")} autoFocus />
      </Field>
      <div className="muted tiny">{t("Decision recorded as Local Analyst.")}</div>
    </Modal>
  );
}

void Trash2;
