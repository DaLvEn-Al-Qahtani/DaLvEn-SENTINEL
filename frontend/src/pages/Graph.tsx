import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, ArrowRight, BadgeCheck, CheckCircle2, CircleDot, GitBranchPlus, Layers, ListTree, Network,
  Pencil, Plus, RefreshCw, Search, ShieldAlert, ShieldQuestion, Trash2, UserPlus, Users, XCircle,
} from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtDateTime } from "../lib/format";
import { Badge, Banner, ConfirmDialog, Empty, IconButton, PageHead, Panel, SearchInput, Tabs } from "../components/ui";
import { ENTITY_COLORS, ENTITY_TYPE_LABELS, RELATION_COLORS, RELATION_TYPE_LABELS, RELATION_TYPES } from "../lib/labels";
import type { CaseRecord } from "../lib/types";
import { GraphCanvas, type GraphEdgeView, type GraphNodeView } from "./GraphCanvas";
import { DecisionModal, EntityModal, LayerModal, RelationshipModal } from "./GraphForms";

export function GraphPage() {
  const { t } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, route, navigate, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const caseData = activeCase as CaseRecord;
  const entities: any[] = caseData?.entities || [];
  const relationships: any[] = caseData?.relationships || [];
  const layers: string[] = caseData?.layers?.length ? caseData.layers : ["General"];
  const decisions: any[] = caseData?.match_decisions || [];

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [layerFilter, setLayerFilter] = useState<string>("all");
  const [rightTab, setRightTab] = useState<string>("inspector");
  const [query, setQuery] = useState("");
  const [candidates, setCandidates] = useState<any[]>([]);
  const [matchesLoading, setMatchesLoading] = useState(false);
  const [matchesError, setMatchesError] = useState<string | null>(null);
  const [entityModal, setEntityModal] = useState<{ entity: any | null } | null>(null);
  const [relModal, setRelModal] = useState<{ relationship: any | null; prefill?: any } | null>(null);
  const [showLayer, setShowLayer] = useState(false);
  const [decisionModal, setDecisionModal] = useState<{ candidate: any; decision: "verified" | "rejected" } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<{ kind: "entity" | "relationship"; item: any } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const positionsRef = useRef<Map<string, { x: number; y: number }>>(new Map());

  // deep link: #/graph?entity=ENT-... or ?rel=REL-...
  useEffect(() => {
    const em = /[?&]entity=([^&]+)/.exec(route);
    const rm = /[?&]rel=([^&]+)/.exec(route);
    if (em) {
      const id = decodeURIComponent(em[1]);
      if (entities.some((e) => e.id === id)) { setSelectedNodeId(id); setSelectedEdgeId(null); setRightTab("inspector"); }
      navigate("/graph", { replace: true });
    } else if (rm) {
      const id = decodeURIComponent(rm[1]);
      if (relationships.some((r) => r.id === id)) { setSelectedEdgeId(id); setSelectedNodeId(null); setRightTab("inspector"); }
      navigate("/graph", { replace: true });
    }
  }, [route, entities, relationships, navigate]);

  const refreshMatches = useCallback(async () => {
    setMatchesLoading(true); setMatchesError(null);
    try {
      const res = await api.get<{ candidates: any[]; decisions: any[] }>(`/cases/${cid}/matches`);
      setCandidates(res.candidates || []);
    } catch (e: any) {
      setMatchesError(e?.message || "Failed to check potential matches");
    } finally { setMatchesLoading(false); }
  }, [cid]);

  useEffect(() => { setCandidates([]); void refreshMatches(); }, [refreshMatches, activeCase?.entities?.length]);

  useEffect(() => {
    if (layerFilter !== "all" && !layers.includes(layerFilter)) setLayerFilter("all");
  }, [layers, layerFilter]);

  // selection validity
  useEffect(() => {
    if (selectedNodeId && !entities.some((e) => e.id === selectedNodeId)) setSelectedNodeId(null);
    if (selectedEdgeId && !relationships.some((r) => r.id === selectedEdgeId)) setSelectedEdgeId(null);
  }, [entities, relationships, selectedNodeId, selectedEdgeId]);

  const degree = useMemo(() => {
    const d = new Map<string, number>();
    for (const r of relationships) {
      d.set(r.source_id, (d.get(r.source_id) || 0) + 1);
      d.set(r.target_id, (d.get(r.target_id) || 0) + 1);
    }
    return d;
  }, [relationships]);

  const entityById = useMemo(() => new Map(entities.map((e) => [e.id, e])), [entities]);

  const visibleNodes: GraphNodeView[] = useMemo(() => {
    return entities
      .filter((e) => {
        if (layerFilter === "all") return true;
        const el = e.layers || [];
        return el.length === 0 || el.includes(layerFilter);
      })
      .map((e) => ({ id: e.id, name: e.name, type: e.type, degree: degree.get(e.id) || 0, layers: e.layers || [] }));
  }, [entities, layerFilter, degree]);

  const visibleEdges: GraphEdgeView[] = useMemo(() => {
    const nodeIds = new Set(visibleNodes.map((n) => n.id));
    return relationships
      .filter((r) => nodeIds.has(r.source_id) && nodeIds.has(r.target_id))
      .filter((r) => layerFilter === "all" || (r.layer || "General") === layerFilter)
      .map((r) => ({ id: r.id, source_id: r.source_id, target_id: r.target_id, label: r.label, relation_type: r.relation_type, strength: r.strength, layer: r.layer || "General" }));
  }, [relationships, visibleNodes, layerFilter]);

  const selectedNode = selectedNodeId ? entityById.get(selectedNodeId) || null : null;
  const selectedEdge = selectedEdgeId ? relationships.find((r) => r.id === selectedEdgeId) || null : null;

  const nodeRelationships = useMemo(() => {
    if (!selectedNodeId) return [];
    return relationships.filter((r) => r.source_id === selectedNodeId || r.target_id === selectedNodeId);
  }, [relationships, selectedNodeId]);

  const selectNode = (id: string | null) => { setSelectedEdgeId(null); setSelectedNodeId(id); if (id) setRightTab("inspector"); };
  const selectEdge = (id: string | null) => { setSelectedNodeId(null); setSelectedEdgeId(id); if (id) setRightTab("inspector"); };

  const layerCounts = useMemo(() => {
    const m: Record<string, number> = {};
    for (const l of layers) {
      m[l] = entities.filter((e) => (e.layers || []).length === 0 || (e.layers || []).includes(l)).length;
    }
    return m;
  }, [layers, entities]);

  const doDelete = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      const { kind, item } = confirmDelete;
      const c = kind === "entity"
        ? await api.del<CaseRecord>(`/cases/${cid}/entities/${item.id}`)
        : await api.del<CaseRecord>(`/cases/${cid}/relationships/${item.id}`);
      applyCase(c);
      if (kind === "entity") setSelectedNodeId(null); else setSelectedEdgeId(null);
      setConfirmDelete(null);
      toast("ok", kind === "entity" ? t("Entity deleted (linked relationships removed)") : t("Relationship deleted"));
      void refreshMatches();
    } catch (e) { handleError(e); } finally { setDeleting(false); }
  };

  const filteredEntitiesList = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entities.filter((e) => !q || `${e.name} ${e.type} ${(e.aliases || []).join(" ")} ${(e.identifiers || []).map((i: any) => i.value).join(" ")}`.toLowerCase().includes(q));
  }, [entities, query]);
  const filteredRelsList = useMemo(() => {
    const q = query.trim().toLowerCase();
    return relationships.filter((r) => !q || `${r.label} ${r.relation_type} ${r.layer} ${entityById.get(r.source_id)?.name || ""} ${entityById.get(r.target_id)?.name || ""}`.toLowerCase().includes(q));
  }, [relationships, query, entityById]);

  const pending = candidates.filter((c) => !c.decision || c.decision.decision !== "rejected");

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <PageHead
        title="Link Analysis"
        sub={t("Build the network of entities and relationships for this case. Links are analytical claims with a type, strength and stated basis. Candidate matches are surfaced for analyst review and are never merged automatically.")}
        actions={
          <>
            <button className="btn" onClick={() => void refreshCase()}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn" onClick={() => setShowLayer(true)}><Layers size={13} />{t("New layer")}</button>
            <button className="btn" onClick={() => setRelModal({ relationship: null })} disabled={entities.length < 2}><GitBranchPlus size={13} />{t("New relationship")}</button>
            <button className="btn primary" onClick={() => setEntityModal({ entity: null })}><UserPlus size={13} />{t("New entity")}</button>
          </>
        }
      />

      {/* layers bar */}
      <div className="card" style={{ padding: "8px 10px", display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 }}>
        <span className="row muted small" style={{ gap: 5, marginInlineEnd: 4 }}><Layers size={13} />{t("Layer")}</span>
        <button className={`chip${layerFilter === "all" ? " selected" : ""}`} style={{ cursor: "pointer", borderColor: layerFilter === "all" ? "var(--red-line)" : undefined, background: layerFilter === "all" ? "var(--red-dim)" : undefined }} onClick={() => setLayerFilter("all")}>
          {t("All layers")} <span className="mono muted">{entities.length}</span>
        </button>
        {layers.map((l) => (
          <button key={l} className={`chip${layerFilter === l ? " selected" : ""}`} style={{ cursor: "pointer", borderColor: layerFilter === l ? "var(--red-line)" : undefined, background: layerFilter === l ? "var(--red-dim)" : undefined }} onClick={() => setLayerFilter(l)}>
            {l} <span className="mono muted">{layerCounts[l] ?? 0}</span>
          </button>
        ))}
        <span className="muted tiny" style={{ marginInlineStart: "auto" }}>
          {visibleNodes.length} {t("nodes")} · {visibleEdges.length} {t("links")}{pending.length ? ` · ${pending.length} ${t("candidate match(es) to review")}` : ""}
        </span>
      </div>

      <div className="graph-layout">
        <div className="card graph-stage" style={{ overflow: "hidden", padding: 0, minHeight: 520 }}>
          <GraphCanvas
            nodes={visibleNodes} edges={visibleEdges}
            selectedNodeId={selectedNodeId} selectedEdgeId={selectedEdgeId}
            onSelectNode={selectNode} onSelectEdge={selectEdge}
            positionsRef={positionsRef}
            emptyHint={
              <Empty icon={<Network size={30} />} title={entities.length === 0 ? t("No entities yet") : t("No entities in this layer")}>
                {entities.length === 0
                  ? t("Create people, organisations, accounts, devices, locations or other entities, then link them with evidence-backed relationships. You can also promote indicators from an OSINT record.")
                  : t("Assign entities to this layer when creating or editing them, or switch back to All layers.")}
                {entities.length === 0 ? <div className="mt-8"><button className="btn primary" onClick={() => setEntityModal({ entity: null })}><UserPlus size={13} />{t("Create the first entity")}</button></div> : null}
              </Empty>
            }
          />
        </div>

        <aside className="card graph-side">
          <div style={{ padding: "6px 8px 0", borderBottom: "1px solid var(--line)" }}>
            <Tabs
              value={rightTab} onChange={setRightTab}
              tabs={[
                { id: "inspector", label: "Inspector" },
                { id: "matches", label: "Matches", count: candidates.length },
                { id: "list", label: "Entities", count: entities.length },
              ]}
            />
          </div>

          {rightTab === "inspector" ? (
            <div className="graph-side-body">
              {selectedEdge ? (
                <EdgeInspector
                  rel={selectedEdge} source={entityById.get(selectedEdge.source_id)} target={entityById.get(selectedEdge.target_id)}
                  evidence={caseData.evidence || []}
                  onEdit={() => setRelModal({ relationship: selectedEdge })}
                  onDelete={() => setConfirmDelete({ kind: "relationship", item: selectedEdge })}
                  onSelectNode={(id) => selectNode(id)}
                />
              ) : selectedNode ? (
                <NodeInspector
                  entity={selectedNode} evidence={caseData.evidence || []} intel={caseData.intelligence || []}
                  relationships={nodeRelationships} entityById={entityById}
                  onSelectEdge={(id) => selectEdge(id)}
                  onEdit={() => setEntityModal({ entity: selectedNode })}
                  onDelete={() => setConfirmDelete({ kind: "entity", item: selectedNode })}
                  onAddRel={() => setRelModal({ relationship: null, prefill: { source_id: selectedNode.id, target_id: entities.find((e) => e.id !== selectedNode.id)?.id } })}
                />
              ) : (
                <div className="col gap-10" style={{ gap: 10 }}>
                  <div className="grid c2">
                    <div className="metric"><div className="metric-label"><Users size={12} />{t("Entities")}</div><div className="metric-value">{entities.length}</div></div>
                    <div className="metric"><div className="metric-label"><GitBranchPlus size={12} />{t("Relationships")}</div><div className="metric-value">{relationships.length}</div></div>
                    <div className="metric"><div className="metric-label"><CircleDot size={12} />{t("Isolated")}</div><div className="metric-value">{entities.filter((e) => !degree.get(e.id)).length}</div></div>
                    <div className={`metric ${pending.length ? "warn" : ""}`}><div className="metric-label"><ShieldQuestion size={12} />{t("Match candidates")}</div><div className="metric-value">{pending.length}</div></div>
                  </div>
                  <Banner tone="neutral" icon={<ShieldAlert size={14} />}>
                    {t("Node size reflects the number of connections; proximity in the layout has no meaning. Click a node or link to inspect it. Candidate matches do not imply identity and are never merged automatically.")}
                  </Banner>
                  <dl className="kv tight">
                    <dt>{t("Confirmed links")}</dt><dd>{relationships.filter((r) => r.relation_type === "confirmed").length}</dd>
                    <dt>{t("Potential links")}</dt><dd>{relationships.filter((r) => r.relation_type === "potential").length}</dd>
                    <dt>{t("Suspected links")}</dt><dd>{relationships.filter((r) => r.relation_type === "suspected").length}</dd>
                    <dt>{t("Decisions recorded")}</dt><dd>{decisions.length}</dd>
                  </dl>
                  {pending.length ? (
                    <button className="btn" onClick={() => setRightTab("matches")}><ShieldQuestion size={13} />{t("Review potential matches")} ({pending.length})</button>
                  ) : null}
                </div>
              )}
            </div>
          ) : null}

          {rightTab === "matches" ? (
            <div className="graph-side-body">
              <div className="row between">
                <span className="label">{t("Pending candidates")} ({candidates.length})</span>
                <button className="btn ghost xs" onClick={() => void refreshMatches()} disabled={matchesLoading}><RefreshCw size={11} />{matchesLoading ? t("Checking…") : t("Re-check")}</button>
              </div>
              {matchesError ? <Banner tone="bad">{matchesError}</Banner> : null}
              <Banner tone="neutral">{t("Candidates are generated from shared identifiers and similar names or spellings. Similarity is not identity. For each pair decide explicitly: verify the match basis or reject it, with a justification.")}</Banner>
              {candidates.length === 0 ? (
                <Empty icon={<CheckCircle2 size={26} />} title={t("No pending match candidates")}>{t("Every pair of entities with a shared identifier or similar name has been reviewed, or no such pairs exist.")}</Empty>
              ) : candidates.map((c) => {
                const status = c.status || "unverified";
                return (
                  <div key={c.id} className="card" style={{ padding: 10, background: "var(--bg-2)" }}>
                    <div className="row wrap" style={{ gap: 6 }}>
                      <Badge tone={status === "verified" ? "ok" : status === "rejected" ? "bad" : "warn"}>{t(status === "verified" ? "Verified" : status === "rejected" ? "Rejected" : "Unverified")}</Badge>
                      <Badge tone="neutral">{t("Score")}: {c.score}</Badge>
                      <span className="mono muted tiny" style={{ marginInlineStart: "auto" }}>{c.id}</span>
                    </div>
                    <div className="col gap-4 mt-8" style={{ gap: 4 }}>
                      <button className="btn ghost sm" style={{ justifyContent: "flex-start", height: "auto", padding: "4px 6px" }} onClick={() => selectNode(c.entity_a.id)}>
                        <span style={{ width: 8, height: 8, borderRadius: 8, background: ENTITY_COLORS[c.entity_a.type] || "#8b929c", flex: "none" }} />
                        <span className="strong break">{c.entity_a.name}</span><span className="muted tiny">{t(ENTITY_TYPE_LABELS[c.entity_a.type] || c.entity_a.type)}</span>
                      </button>
                      <button className="btn ghost sm" style={{ justifyContent: "flex-start", height: "auto", padding: "4px 6px" }} onClick={() => selectNode(c.entity_b.id)}>
                        <span style={{ width: 8, height: 8, borderRadius: 8, background: ENTITY_COLORS[c.entity_b.type] || "#8b929c", flex: "none" }} />
                        <span className="strong break">{c.entity_b.name}</span><span className="muted tiny">{t(ENTITY_TYPE_LABELS[c.entity_b.type] || c.entity_b.type)}</span>
                      </button>
                    </div>
                    <ul style={{ margin: "6px 0 0", paddingInlineStart: 16 }}>
                      {(c.basis || []).map((b: any, i: number) => <li key={i} className="small dim">{b.detail}</li>)}
                    </ul>
                    <div className="muted tiny mt-4">{c.caveat}</div>
                    {c.decision ? (
                      <div className="tiny mt-4" style={{ color: c.decision.decision === "verified" ? "var(--ok)" : "var(--txt-3)" }}>{t("Decision")}: {t(c.decision.decision === "verified" ? "Verified" : "Rejected")} · {fmtDateTime(c.decision.decided_at)} — {c.decision.justification}</div>
                    ) : (
                      <div className="row mt-8">
                        <button className="btn sm primary" onClick={() => setDecisionModal({ candidate: c, decision: "verified" })}><BadgeCheck size={12} />{t("Verify")}</button>
                        <button className="btn sm" onClick={() => setDecisionModal({ candidate: c, decision: "rejected" })}><XCircle size={12} />{t("Reject")}</button>
                      </div>
                    )}
                  </div>
                );
              })}

              {decisions.length > 0 ? (
                <>
                  <div className="divider" />
                  <div className="label">{t("Decision history")} ({decisions.length})</div>
                  {[...decisions].reverse().map((d) => (
                    <div key={d.id} className="small" style={{ padding: "6px 0", borderBottom: "1px solid var(--line)" }}>
                      <div className="row wrap" style={{ gap: 6 }}>
                        <Badge tone={d.decision === "verified" ? "ok" : "bad"}>{t(d.decision === "verified" ? "Verified" : "Rejected")}</Badge>
                        <span className="break">{entityById.get(d.entity_a)?.name || d.entity_a} ↔ {entityById.get(d.entity_b)?.name || d.entity_b}</span>
                      </div>
                      <div className="muted tiny mt-4">{fmtDateTime(d.decided_at)} · {d.decided_by} — {d.justification}</div>
                    </div>
                  ))}
                </>
              ) : null}
            </div>
          ) : null}

          {rightTab === "list" ? (
            <div className="graph-side-body">
              <SearchInput value={query} onChange={setQuery} placeholder={t("Search entities and links…")} />
              <div className="label mt-4">{t("Entities")} ({filteredEntitiesList.length})</div>
              {filteredEntitiesList.length === 0 ? <div className="muted small">{t("No entities match.")}</div> : filteredEntitiesList.map((e) => (
                <button key={e.id} type="button" className={`list-item clickable${e.id === selectedNodeId ? " selected" : ""}`} style={{ width: "100%", textAlign: "start", background: e.id === selectedNodeId ? undefined : "transparent", border: "none", borderBottom: "1px solid var(--line)" }} onClick={() => selectNode(e.id)}>
                  <span style={{ width: 8, height: 8, borderRadius: 8, background: ENTITY_COLORS[e.type] || "#8b929c", marginTop: 5, flex: "none" }} />
                  <div className="grow">
                    <div className="strong break" style={{ fontSize: 12.5 }}>{e.name}</div>
                    <div className="muted tiny mt-4">{t(ENTITY_TYPE_LABELS[e.type] || e.type)} · {degree.get(e.id) || 0} {t("link(s)")}{(e.aliases || []).length ? ` · ${t("aliases")}: ${(e.aliases || []).slice(0, 3).join(", ")}` : ""}</div>
                  </div>
                </button>
              ))}
              <div className="label" style={{ marginTop: 14 }}>{t("Relationships")} ({filteredRelsList.length})</div>
              {filteredRelsList.length === 0 ? <div className="muted small">{t("No relationships match.")}</div> : filteredRelsList.map((r) => (
                <button key={r.id} type="button" className={`list-item clickable${r.id === selectedEdgeId ? " selected" : ""}`} style={{ width: "100%", textAlign: "start", background: r.id === selectedEdgeId ? undefined : "transparent", border: "none", borderBottom: "1px solid var(--line)" }} onClick={() => selectEdge(r.id)}>
                  <span style={{ width: 8, height: 8, borderRadius: 8, background: RELATION_COLORS[r.relation_type] || "#8b929c", marginTop: 5, flex: "none" }} />
                  <div className="grow">
                    <div className="small break"><span className="strong">{entityById.get(r.source_id)?.name || r.source_id}</span> <ArrowRight size={11} style={{ display: "inline", verticalAlign: "middle" }} /> <span className="strong">{entityById.get(r.target_id)?.name || r.target_id}</span></div>
                    <div className="muted tiny mt-4">{r.label} · {t(RELATION_TYPE_LABELS[r.relation_type] || r.relation_type)} · {r.layer}</div>
                  </div>
                </button>
              ))}
            </div>
          ) : null}
        </aside>
      </div>

      <EntityModal
        open={!!entityModal} cid={cid} entity={entityModal?.entity || null} caseData={caseData}
        defaultLayer={layerFilter !== "all" ? layerFilter : undefined}
        onClose={() => setEntityModal(null)}
        onDone={(c, entity, created) => {
          applyCase(c);
          setEntityModal(null);
          setSelectedEdgeId(null); setSelectedNodeId(entity.id); setRightTab("inspector");
          toast("ok", `${entity.name} · ${created ? t("entity created") : t("entity updated")}`);
          void refreshMatches();
        }}
      />
      <RelationshipModal
        open={!!relModal} cid={cid} relationship={relModal?.relationship || null} prefill={relModal?.prefill}
        caseData={caseData} defaultLayer={layerFilter !== "all" ? layerFilter : undefined}
        onClose={() => setRelModal(null)}
        onDone={(c, rel, created) => {
          applyCase(c);
          setRelModal(null);
          setSelectedNodeId(null); setSelectedEdgeId(rel.id); setRightTab("inspector");
          toast("ok", `${rel.label} · ${created ? t("relationship created") : t("relationship updated")}`);
          void refreshMatches();
        }}
      />
      <LayerModal
        open={showLayer} cid={cid} caseData={caseData}
        onClose={() => setShowLayer(false)}
        onDone={(c) => { applyCase(c); setShowLayer(false); toast("ok", t("Layer created")); }}
      />
      <DecisionModal
        open={!!decisionModal} cid={cid} candidate={decisionModal?.candidate || null} decision={decisionModal?.decision || null}
        onClose={() => setDecisionModal(null)}
        onDone={(c, decision) => {
          applyCase(c);
          setDecisionModal(null);
          setCandidates((prev) => prev.map((x) => x.entity_a?.id === decision?.entity_a || x.entity_b?.id === decision?.entity_b
            ? { ...x, status: decision.decision, decision } : x));
          toast("ok", `${t("Match decision recorded")}: ${t(decision?.decision === "verified" ? "Verified" : "Rejected")}`);
          void refreshMatches();
        }}
      />
      <ConfirmDialog
        open={!!confirmDelete}
        title={confirmDelete?.kind === "entity" ? t("Delete entity") : t("Delete relationship")}
        message={confirmDelete?.kind === "entity"
          ? <>{t("Delete")} <b>{confirmDelete?.item?.name}</b>? {t("All relationships attached to this entity will also be removed, along with references from timeline events and geo features. This cannot be undone.")}</>
          : <>{t("Delete the relationship")} <b>{confirmDelete?.item?.label}</b>? {t("This cannot be undone.")}</>}
        confirmLabel={t("Delete")} danger busy={deleting} onConfirm={() => void doDelete()} onCancel={() => setConfirmDelete(null)}
      />
    </div>
  );
}

/* ====================================================================== inspectors */

function NodeInspector({ entity, evidence, intel, relationships, entityById, onSelectEdge, onEdit, onDelete, onAddRel }: {
  entity: any; evidence: any[]; intel: any[]; relationships: any[]; entityById: Map<string, any>;
  onSelectEdge: (id: string) => void; onEdit: () => void; onDelete: () => void; onAddRel: () => void;
}) {
  const { t, lang } = useI18n();
  const { navigate } = useStore();
  const color = ENTITY_COLORS[entity.type] || "#8b929c";
  const evIds: string[] = entity.evidence_ids || [];
  const showNames = lang === "ar" && ENTITY_TYPE_LABELS[entity.type];

  return (
    <div className="col gap-10" style={{ gap: 10 }}>
      <div className="card" style={{ padding: 10, background: "var(--bg-2)", borderColor: "var(--line-2)" }}>
        <div className="row" style={{ gap: 8, alignItems: "flex-start" }}>
          <span style={{ width: 12, height: 12, borderRadius: 12, background: color, marginTop: 4, flex: "none" }} />
          <div className="grow">
            <div className="strong break" style={{ fontSize: 14 }}>{entity.name}</div>
            <div className="muted tiny mt-4">{lang === "ar" ? (entity.type === "person" ? "شخص" : t(ENTITY_TYPE_LABELS[entity.type] || entity.type)) : (ENTITY_TYPE_LABELS[entity.type] || entity.type)} · <span className="mono">{entity.id}</span></div>
          </div>
        </div>
        <div className="row wrap mt-8" style={{ gap: 5 }}>
          {(entity.layers || []).map((l: string) => <Badge key={l} tone="neutral"><Layers size={10} />{l}</Badge>)}
          {(entity.aliases || []).map((a: string) => <Badge key={a} tone="neutral">{t("alias")}: {a}</Badge>)}
        </div>
      </div>

      {entity.description ? <div className="small dim pre-wrap">{entity.description}</div> : null}

      <div className="row wrap">
        <button className="btn sm" onClick={onEdit}><Pencil size={12} />{t("Edit")}</button>
        <button className="btn sm" onClick={onAddRel} disabled={entityById.size < 2}><GitBranchPlus size={12} />{t("Add link")}</button>
        <button className="btn sm danger" onClick={onDelete}><Trash2 size={12} />{t("Delete")}</button>
      </div>

      <div>
        <div className="label">{t("Identifiers")} ({(entity.identifiers || []).length})</div>
        {(entity.identifiers || []).length === 0 ? <div className="muted tiny mt-4">{t("No structured identifiers recorded.")}</div> : (
          <table className="tbl compact" style={{ marginTop: 4 }}>
            <tbody>
              {(entity.identifiers as any[]).map((i, idx) => (
                <tr key={idx}><td className="muted small nowrap">{i.label}</td><td className="mono small break">{i.value}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div>
        <div className="label">{t("Relationships")} ({relationships.length})</div>
        {relationships.length === 0 ? <div className="muted tiny mt-4">{t("This entity is isolated. Add a relationship or record it as an unconnected lead.")}</div> : (
          <div className="col gap-4 mt-4" style={{ gap: 4 }}>
            {relationships.map((r) => {
              const outgoing = r.source_id === entity.id;
              const other = entityById.get(outgoing ? r.target_id : r.source_id);
              return (
                <button key={r.id} type="button" className="card" style={{ padding: "7px 8px", textAlign: "start", cursor: "pointer", background: "var(--bg-2)" }} onClick={() => onSelectEdge(r.id)}>
                  <div className="row wrap" style={{ gap: 5 }}>
                    <Badge tone={r.relation_type === "confirmed" ? "ok" : r.relation_type === "suspected" ? "warn" : "info"}>{t(RELATION_TYPE_LABELS[r.relation_type] || r.relation_type)}</Badge>
                    <span className="tiny muted">{outgoing ? "→" : "←"} {r.label}</span>
                  </div>
                  <div className="small break mt-4"><span className="strong">{other?.name || (outgoing ? r.target_id : r.source_id)}</span></div>
                  <div className="muted tiny mt-4">{t("strength")} {r.strength}/5 · {r.layer}</div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div>
        <div className="label">{t("Linked evidence")} ({evIds.length})</div>
        {evIds.length === 0 ? <div className="muted tiny mt-4">{t("None.")}</div> : (
          <div className="row wrap mt-4" style={{ gap: 5 }}>
            {evIds.map((id) => {
              const ev = evidence.find((e) => e.id === id);
              return <button key={id} type="button" className="btn ghost xs" onClick={() => navigate("/evidence")} title={ev?.original_filename || id}><span className="mono">{id}</span>{ev ? ` ${ev.original_filename}` : ""}</button>;
            })}
          </div>
        )}
      </div>

      {entity.source_intel_id ? (
        <div>
          <div className="label">{t("Source intelligence record")}</div>
          <button type="button" className="btn ghost xs mt-4" onClick={() => navigate(`/osint?intel=${encodeURIComponent(entity.source_intel_id)}`)}>
            <ListTree size={11} /><span className="mono">{entity.source_intel_id}</span>
            {intel.find((r) => r.id === entity.source_intel_id) ? ` · ${intel.find((r) => r.id === entity.source_intel_id).module} · ${intel.find((r) => r.id === entity.source_intel_id).target}` : ""}
          </button>
        </div>
      ) : null}

      {entity.notes ? <div><div className="label">{t("Notes")}</div><div className="small dim pre-wrap mt-4">{entity.notes}</div></div> : null}
      {entity.created_at ? <div className="muted tiny">{t("Created")} {fmtDateTime(entity.created_at)}{entity.updated_at ? ` · ${t("updated")} ${fmtDateTime(entity.updated_at)}` : ""}</div> : null}
    </div>
  );
}

function EdgeInspector({ rel, source, target, evidence, onEdit, onDelete, onSelectNode }: {
  rel: any; source: any; target: any; evidence: any[]; onEdit: () => void; onDelete: () => void; onSelectNode: (id: string) => void;
}) {
  const { t } = useI18n();
  const color = RELATION_COLORS[rel.relation_type] || "#8b929c";
  const evIds: string[] = rel.evidence_ids || [];
  const linked = evIds.map((id) => evidence.find((e) => e.id === id)).filter(Boolean);
  return (
    <div className="col gap-10" style={{ gap: 10 }}>
      <div className="card" style={{ padding: 10, background: "var(--bg-2)", borderColor: "var(--line-2)" }}>
        <div className="row wrap" style={{ gap: 6 }}>
          <Badge tone={rel.relation_type === "confirmed" ? "ok" : rel.relation_type === "suspected" ? "warn" : "info"} large><span style={{ width: 7, height: 7, borderRadius: 7, background: color }} />{t(RELATION_TYPE_LABELS[rel.relation_type] || rel.relation_type)}</Badge>
          <span className="mono muted tiny" style={{ marginInlineStart: "auto" }}>{rel.id}</span>
        </div>
        <div className="strong mt-8 break" style={{ fontSize: 13.5 }}>{rel.label}</div>
        <div className="col gap-4 mt-8" style={{ gap: 4 }}>
          <button type="button" className="btn ghost sm" style={{ justifyContent: "flex-start", height: "auto", padding: "3px 5px" }} onClick={() => onSelectNode(rel.source_id)}>
            <span style={{ width: 7, height: 7, borderRadius: 7, background: ENTITY_COLORS[source?.type] || "#8b929c", flex: "none" }} /><span className="break strong">{source?.name || rel.source_id}</span>
          </button>
          <div className="muted tiny" style={{ paddingInlineStart: 8 }}>↓ {t("links to")}</div>
          <button type="button" className="btn ghost sm" style={{ justifyContent: "flex-start", height: "auto", padding: "3px 5px" }} onClick={() => onSelectNode(rel.target_id)}>
            <span style={{ width: 7, height: 7, borderRadius: 7, background: ENTITY_COLORS[target?.type] || "#8b929c", flex: "none" }} /><span className="break strong">{target?.name || rel.target_id}</span>
          </button>
        </div>
      </div>

      <div className="row wrap">
        <button className="btn sm" onClick={onEdit}><Pencil size={12} />{t("Edit")}</button>
        <button className="btn sm danger" onClick={onDelete}><Trash2 size={12} />{t("Delete")}</button>
      </div>

      <dl className="kv tight">
        <dt>{t("Type")}</dt><dd>{t(RELATION_TYPE_LABELS[rel.relation_type] || rel.relation_type)}</dd>
        <dt>{t("Strength")}</dt><dd><span className="row" style={{ gap: 3, display: "inline-flex" }}>{[1, 2, 3, 4, 5].map((n) => <i key={n} style={{ width: 8, height: 8, borderRadius: 8, background: n <= (rel.strength || 0) ? color : "var(--bg-4)" }} />)}</span> <span className="muted small">{rel.strength}/5</span></dd>
        <dt>{t("Layer")}</dt><dd>{rel.layer}</dd>
        {rel.source_intel_id ? <><dt>{t("Source intel")}</dt><dd className="mono small">{rel.source_intel_id}</dd></> : null}
      </dl>

      <div>
        <div className="label">{t("Evidence or reasoning")}</div>
        <div className="small dim pre-wrap mt-4">{rel.source_description || "—"}</div>
      </div>

      <div>
        <div className="label">{t("Supporting evidence")} ({evIds.length})</div>
        {linked.length === 0 ? <div className="muted tiny mt-4">{evIds.length ? evIds.join(", ") : t("No evidence item linked.")}</div> : (
          <div className="col gap-4 mt-4" style={{ gap: 4 }}>
            {linked.map((ev: any) => (
              <div key={ev.id} className="small" style={{ padding: "4px 0", borderBottom: "1px solid var(--line)" }}>
                <span className="mono tiny muted">{ev.id}</span> <span className="break">{ev.original_filename}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {rel.notes ? <div><div className="label">{t("Notes")}</div><div className="small dim pre-wrap mt-4">{rel.notes}</div></div> : null}
      <Banner tone="warn" icon={<AlertTriangle size={13} />}>{t("This link is an analyst assessment. Its type and strength can change as evidence is corroborated or contradicted.")}</Banner>
    </div>
  );
}
