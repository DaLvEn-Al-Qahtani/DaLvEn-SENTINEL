import { useEffect, useMemo, useRef, useState } from "react";
import {
  forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY,
  type Simulation, type SimulationLinkDatum, type SimulationNodeDatum,
} from "d3-force";
import { select } from "d3-selection";
import { zoom, zoomIdentity, type ZoomBehavior } from "d3-zoom";
import { Crosshair } from "lucide-react";
import { ENTITY_COLORS, RELATION_COLORS } from "../lib/labels";
import { useI18n } from "../lib/i18n";

export interface GraphNodeView {
  id: string; name: string; type: string; degree: number; layers: string[]; aliases?: string[];
}
export interface GraphEdgeView {
  id: string; source_id: string; target_id: string; label: string; relation_type: string; strength: number; layer: string;
}

interface SimNode extends GraphNodeView, SimulationNodeDatum { x: number; y: number; }
interface SimLink extends SimulationLinkDatum<SimNode> {
  id: string; label: string; relation_type: string; strength: number; source: string | SimNode; target: string | SimNode;
}

const TYPE_COLORS: Record<string, string> = {
  ...Object.fromEntries(Object.entries(ENTITY_COLORS).map(([k, v]) => [k, v])),
};
const REL_COLORS: Record<string, string> = { ...RELATION_COLORS };

function clip(text: string, n: number): string {
  return text.length > n ? `${text.slice(0, n - 1)}…` : text;
}

export function GraphCanvas({
  nodes, edges, selectedNodeId, selectedEdgeId, onSelectNode, onSelectEdge, positionsRef, emptyHint,
}: {
  nodes: GraphNodeView[]; edges: GraphEdgeView[];
  selectedNodeId: string | null; selectedEdgeId: string | null;
  onSelectNode: (id: string | null) => void; onSelectEdge: (id: string | null) => void;
  positionsRef: React.MutableRefObject<Map<string, { x: number; y: number }>>;
  emptyHint?: React.ReactNode;
}) {
  const { t } = useI18n();
  const wrapRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const gRef = useRef<SVGGElement>(null);
  const [size, setSize] = useState({ w: 900, h: 600 });
  const simRef = useRef<Simulation<SimNode, SimLink> | null>(null);
  const zoomRef = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const transformRef = useRef<{ x: number; y: number; k: number }>({ x: 0, y: 0, k: 1 });
  const nodeEls = useRef(new Map<string, SVGGElement>());
  const edgeEls = useRef(new Map<string, SVGLineElement>());
  const edgeLabelEls = useRef(new Map<string, SVGTextElement>());
  const dragRef = useRef<{ id: string; startX: number; startY: number; origFx: number | null | undefined; origFy: number | null | undefined; moved: boolean } | null>(null);

  // container size
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const measure = () => {
      const r = el.getBoundingClientRect();
      if (r.width > 10 && r.height > 10) setSize({ w: Math.round(r.width), h: Math.round(r.height) });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const visibleNodes = nodes;
  const visibleEdges = useMemo(() => {
    const ids = new Set(visibleNodes.map((n) => n.id));
    return edges.filter((e) => ids.has(e.source_id) && ids.has(e.target_id));
  }, [visibleNodes, edges]);

  const structureKey = useMemo(
    () => `${visibleNodes.map((n) => n.id).sort().join(",")}|${visibleEdges.map((e) => e.id).sort().join(",")}`,
    [visibleNodes, visibleEdges],
  );

  // zoom behaviour (attached once per svg)
  useEffect(() => {
    const svgEl = svgRef.current;
    if (!svgEl) return;
    const sel = select(svgEl);
    const zb = zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.2, 3.5])
      .filter((event) => {
        if (event.type === "dblclick") return false;
        if (event.type === "mousedown" && (event.target as Element)?.closest?.(".gnode")) return false;
        return !event.ctrlKey || event.type === "wheel";
      })
      .on("zoom", (event) => {
        transformRef.current = { x: event.transform.x, y: event.transform.y, k: event.transform.k };
        gRef.current?.setAttribute("transform", `translate(${event.transform.x},${event.transform.y}) scale(${event.transform.k})`);
      });
    sel.call(zb);
    sel.on("dblclick.zoom", null);
    zoomRef.current = zb;
    return () => { sel.on(".zoom", null); };
  }, []);

  const applyTransform = (t: { x: number; y: number; k: number }) => {
    const svgEl = svgRef.current;
    if (!svgEl || !zoomRef.current) return;
    select(svgEl).call(zoomRef.current.transform, zoomIdentity.translate(t.x, t.y).scale(t.k));
  };

  const fit = () => {
    const pts = visibleNodes.map((n) => positionsRef.current.get(n.id)).filter(Boolean) as { x: number; y: number }[];
    if (!pts.length) { applyTransform({ x: size.w / 2, y: size.h / 2, k: 1 }); return; }
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const p of pts) { minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x); minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y); }
    const pad = 110;
    const w = Math.max(60, maxX - minX + pad * 2);
    const h = Math.max(60, maxY - minY + pad * 2);
    const k = Math.max(0.2, Math.min(1.6, Math.min(size.w / w, size.h / h)));
    const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
    applyTransform({ x: size.w / 2 - cx * k, y: size.h / 2 - cy * k, k });
  };

  const zoomBy = (factor: number) => {
    const t = transformRef.current;
    const k = Math.max(0.2, Math.min(3.5, t.k * factor));
    const cx = size.w / 2, cy = size.h / 2;
    const x = cx - ((cx - t.x) / t.k) * k;
    const y = cy - ((cy - t.y) / t.k) * k;
    applyTransform({ x, y, k });
  };

  // simulation
  useEffect(() => {
    const g = gRef.current;
    if (!g) return;
    const pos = positionsRef.current;
    const simNodes: SimNode[] = visibleNodes.map((n, i) => {
      const known = pos.get(n.id);
      const angle = (i / Math.max(1, visibleNodes.length)) * Math.PI * 2;
      const radius = 90 + (i % 5) * 34;
      return { ...n, x: known?.x ?? Math.cos(angle) * radius, y: known?.y ?? Math.sin(angle) * radius };
    });
    const byId = new Map(simNodes.map((n) => [n.id, n]));
    const simLinks: SimLink[] = visibleEdges.filter((e) => byId.has(e.source_id) && byId.has(e.target_id)).map((e) => ({
      id: e.id, label: e.label, relation_type: e.relation_type, strength: e.strength, source: e.source_id, target: e.target_id,
    }));
    const sim = forceSimulation<SimNode, SimLink>(simNodes)
      .force("link", forceLink<SimNode, SimLink>(simLinks).id((d) => d.id).distance((l) => 105 + (6 - Math.max(1, Math.min(5, l.strength || 3))) * 12).strength(0.18))
      .force("charge", forceManyBody<SimNode>().strength(-460).distanceMax(900))
      .force("center", forceCenter(size.w / 2, size.h / 2).strength(0.06))
      .force("x", forceX<SimNode>(size.w / 2).strength(0.03))
      .force("y", forceY<SimNode>(size.h / 2).strength(0.03))
      .force("collide", forceCollide<SimNode>((d) => 30 + Math.min(8, d.degree || 0) * 2.4).strength(0.85))
      .alphaDecay(0.035)
      .on("tick", () => {
        for (const n of simNodes) {
          if (typeof n.x === "number" && typeof n.y === "number") pos.set(n.id, { x: n.x, y: n.y });
          const el = nodeEls.current.get(n.id);
          if (el) el.setAttribute("transform", `translate(${n.x ?? 0},${n.y ?? 0})`);
        }
        for (const l of simLinks) {
          const s = typeof l.source === "object" ? l.source : byId.get(String(l.source));
          const t = typeof l.target === "object" ? l.target : byId.get(String(l.target));
          if (!s || !t) continue;
          const sx = s.x ?? 0, sy = s.y ?? 0, tx = t.x ?? 0, ty = t.y ?? 0;
          const line = edgeEls.current.get(l.id);
          if (line) {
            const dx = tx - sx, dy = ty - sy;
            const len = Math.hypot(dx, dy) || 1;
            const r = 17;
            // stop edge at the node circle boundary so arrow heads stay visible
            const x1 = sx + (dx / len) * (r + 1), y1 = sy + (dy / len) * (r + 1);
            const x2 = tx - (dx / len) * (r + 5), y2 = ty - (dy / len) * (r + 5);
            line.setAttribute("x1", String(x1)); line.setAttribute("y1", String(y1));
            line.setAttribute("x2", String(x2)); line.setAttribute("y2", String(y2));
          }
          const label = edgeLabelEls.current.get(l.id);
          if (label) {
            // offset the label perpendicular to the line so it does not sit on top of the stroke
            const dx = tx - sx, dy = ty - sy, len = Math.hypot(dx, dy) || 1;
            const off = 10;
            label.setAttribute("x", String((sx + tx) / 2 + (-dy / len) * off));
            label.setAttribute("y", String((sy + ty) / 2 + (dx / len) * off));
          }
        }
      });
    simRef.current = sim;
    return () => { sim.stop(); simRef.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structureKey, size.w, size.h]);

  // center once on first mount with data
  const centeredRef = useRef(false);
  useEffect(() => {
    if (centeredRef.current || !visibleNodes.length) return;
    centeredRef.current = true;
    applyTransform({ x: size.w / 2, y: size.h / 2, k: 0.95 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [size.w, size.h, visibleNodes.length]);

  // drag handlers (native pointer events; d3-zoom ignores events originating from .gnode)
  const liveNode = (id: string): SimNode | undefined => (simRef.current?.nodes() || []).find((x) => x.id === id);

  const onNodePointerDown = (e: React.PointerEvent, id: string) => {
    e.stopPropagation();
    if (e.button !== 0) return;
    const n = liveNode(id);
    if (!n) return;
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    dragRef.current = { id, startX: e.clientX, startY: e.clientY, origFx: n.fx, origFy: n.fy, moved: false };
    n.fx = n.x; n.fy = n.y;
  };
  const onNodePointerMove = (e: React.PointerEvent, id: string) => {
    const d = dragRef.current;
    if (!d || d.id !== id) return;
    const n = liveNode(id);
    if (!n) return;
    const k = transformRef.current.k || 1;
    const dx = (e.clientX - d.startX) / k, dy = (e.clientY - d.startY) / k;
    if (Math.abs(dx) + Math.abs(dy) > 0.5) d.moved = true;
    n.fx = (n.x ?? 0) + dx; n.fy = (n.y ?? 0) + dy;
    d.startX = e.clientX; d.startY = e.clientY;
    simRef.current?.alphaTarget(0.25).restart();
  };
  const onNodePointerUp = (e: React.PointerEvent, id: string) => {
    const d = dragRef.current;
    if (d && d.id === id) {
      const n = liveNode(id);
      if (n) { n.fx = null; n.fy = null; }
      simRef.current?.alphaTarget(0);
      if (!d.moved) {
        onSelectEdge(null);
        onSelectNode(id);
      }
      dragRef.current = null;
    }
    (e.currentTarget as Element).releasePointerCapture?.(e.pointerId);
  };

  const selectedNeighbors = useMemo(() => {
    if (!selectedNodeId) return null;
    const set = new Set<string>([selectedNodeId]);
    for (const e of visibleEdges) {
      if (e.source_id === selectedNodeId) set.add(e.target_id);
      if (e.target_id === selectedNodeId) set.add(e.source_id);
    }
    return set;
  }, [selectedNodeId, visibleEdges]);

  const empty = visibleNodes.length === 0;

  return (
    <div ref={wrapRef} className="graph-wrap" style={{ position: "relative", width: "100%", height: "100%", overflow: "hidden" }}>
      <svg
        ref={svgRef} width={size.w} height={size.h} className="graph-svg" style={{ display: "block", background: "radial-gradient(circle at 50% 45%, #12151a 0%, #0b0d10 70%)" }}
        onPointerDown={(e) => { if (e.target === e.currentTarget || (e.target as Element).classList.contains("graph-bg")) { onSelectNode(null); onSelectEdge(null); } }}
      >
        <defs>
          {Object.entries(REL_COLORS).map(([k, color]) => (
            <marker key={k} id={`arrow-${k}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill={color} />
            </marker>
          ))}
          <marker id="arrow-neutral" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#8b929c" />
          </marker>
          <radialGradient id="node-glow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.10" />
            <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect className="graph-bg" x="0" y="0" width={size.w} height={size.h} fill="transparent" />
        <g ref={gRef}>
          {visibleEdges.map((e) => {
            const color = REL_COLORS[e.relation_type] || "#8b929c";
            const sel = e.id === selectedEdgeId;
            const dim = selectedNeighbors && selectedNodeId && !(e.source_id === selectedNodeId || e.target_id === selectedNodeId);
            const shown = selectedNeighbors && selectedNodeId ? !dim : true;
            return (
              <g key={e.id} style={{ opacity: shown ? 1 : 0.18 }}>
                <line
                  ref={(el) => { if (el) edgeEls.current.set(e.id, el); else edgeEls.current.delete(e.id); }}
                  stroke={color} strokeWidth={sel ? 4 : 1.4 + Math.min(4, Math.max(0, e.strength || 1)) * 0.35} strokeOpacity={sel ? 1 : 0.72}
                  strokeDasharray={e.relation_type === "suspected" ? "6 4" : e.relation_type === "potential" ? "2 3" : undefined}
                  markerEnd={`url(#arrow-${REL_COLORS[e.relation_type] ? e.relation_type : "neutral"})`}
                  style={{ cursor: "pointer", transition: "opacity .15s" }}
                  onClick={(ev) => { ev.stopPropagation(); onSelectNode(null); onSelectEdge(e.id); }}
                />
                <text
                  ref={(el) => { if (el) edgeLabelEls.current.set(e.id, el); else edgeLabelEls.current.delete(e.id); }}
                  textAnchor="middle" dominantBaseline="middle" fontSize={9.5} fill={sel ? "#f2f4f7" : "#aab1bb"}
                  stroke="#0b0d10" strokeWidth={3} paintOrder="stroke" style={{ pointerEvents: "none", userSelect: "none", fontFamily: "var(--mono)" }}
                >
                  {clip(e.label, 22)}
                </text>
              </g>
            );
          })}
          {nodes.map((n) => {
            const color = TYPE_COLORS[n.type] || "#8b929c";
            const r = 13 + Math.min(8, n.degree || 0) * 1.8;
            const sel = n.id === selectedNodeId;
            const dim = selectedNeighbors && selectedNodeId ? !selectedNeighbors.has(n.id) : false;
            return (
              <g
                key={n.id}
                ref={(el) => { if (el) { nodeEls.current.set(n.id, el); const p = positionsRef.current.get(n.id); if (p) el.setAttribute("transform", `translate(${p.x},${p.y})`); } else nodeEls.current.delete(n.id); }}
                className="gnode"
                style={{ cursor: "pointer", opacity: dim ? 0.22 : 1, transition: "opacity .15s" }}
                onPointerDown={(ev) => onNodePointerDown(ev, n.id)}
                onPointerMove={(ev) => onNodePointerMove(ev, n.id)}
                onPointerUp={(ev) => onNodePointerUp(ev, n.id)}
              >
                {sel ? <circle r={r + 9} fill="none" stroke="#e6e9ee" strokeOpacity={0.55} strokeWidth={1} strokeDasharray="3 3" /> : null}
                <circle r={r + 6} fill="url(#node-glow)" />
                <circle r={r} fill="#12161c" stroke={color} strokeWidth={sel ? 2.8 : 1.8} />
                <text textAnchor="middle" dominantBaseline="central" fontSize={r * 0.86} fontWeight={650} fill={color} style={{ pointerEvents: "none", userSelect: "none", fontFamily: "var(--sans)" }}>
                  {(n.name || "?").trim().charAt(0).toUpperCase()}
                </text>
                <text y={r + 14} textAnchor="middle" fontSize={11} fontWeight={sel ? 650 : 500} fill={sel ? "#f3f5f8" : "#c3c9d1"} stroke="#0b0d10" strokeWidth={3.5} paintOrder="stroke" style={{ pointerEvents: "none", userSelect: "none" }}>
                  {clip(n.name, 26)}
                </text>
              </g>
            );
          })}
        </g>
      </svg>

      {/* zoom controls */}
      {!empty ? (
        <div className="graph-controls">
          <button className="btn sm icon" title={t("Zoom in")} onClick={() => zoomBy(1.25)}><PlusIcon /></button>
          <button className="btn sm icon" title={t("Zoom out")} onClick={() => zoomBy(0.8)}><MinusIcon /></button>
          <button className="btn sm icon" title={t("Fit to view")} onClick={fit}><Crosshair size={13} /></button>
        </div>
      ) : null}
      <div className="graph-legend">
        {Object.entries({ confirmed: "Confirmed", potential: "Potential", suspected: "Suspected" }).map(([k, label]) => (
          <span key={k} className="lg-item"><i style={{ background: REL_COLORS[k] }} />{t(label)}</span>
        ))}
        <span className="lg-item muted">{t("Drag nodes · scroll to zoom · drag canvas to pan")}</span>
      </div>
      {empty ? (
        <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", pointerEvents: "none" }}>
          <div style={{ pointerEvents: "auto", maxWidth: 380 }}>{emptyHint}</div>
        </div>
      ) : null}
    </div>
  );
}

function PlusIcon() {
  return <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>;
}
function MinusIcon() {
  return <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M5 12h14" /></svg>;
}

