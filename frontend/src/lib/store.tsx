import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "./api";
import type { CaseRecord, CaseSummary } from "./types";

export type ToastKind = "ok" | "bad" | "warn" | "info";
export interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
}
export type Health = "unknown" | "online" | "offline";

const ACTIVE_KEY = "sentinel.activeCase";

export function summariseCase(c: CaseRecord): CaseSummary {
  const evidence = c.evidence || [];
  const objectives = c.objectives || [];
  return {
    id: c.id,
    title: c.title,
    description: c.description || "",
    status: c.status,
    priority: c.priority,
    created_at: c.created_at,
    updated_at: c.updated_at,
    closed_at: c.closed_at,
    analyst: c.analyst,
    counts: {
      evidence: evidence.length,
      evidence_verified: evidence.filter((e) => e.integrity_status === "verified").length,
      entities: (c.entities || []).length,
      relationships: (c.relationships || []).length,
      intelligence: (c.intelligence || []).length,
      timeline_events: (c.timeline || []).length,
      hypotheses: (c.hypotheses || []).length,
      questions_open: (c.questions || []).filter((q) => q.status === "open").length,
      objectives_total: objectives.length,
      objectives_achieved: objectives.filter((o) => o.status === "achieved").length,
      notes: (c.notes || []).length,
    },
  };
}

/** Current hash-based route, e.g. "/operations" or "/evidence?tab=manifest". */
export function readRoute(): string {
  const raw = window.location.hash.replace(/^#/, "") || "/operations";
  return raw.startsWith("/") ? raw : `/${raw}`;
}

interface StoreValue {
  cases: CaseSummary[];
  casesLoading: boolean;
  activeCaseId: string | null;
  activeCase: CaseRecord | null;
  caseLoading: boolean;
  health: Health;
  route: string;
  navigate: (to: string, opts?: { replace?: boolean }) => void;
  refreshCases: () => Promise<CaseSummary[]>;
  selectCase: (id: string | null) => void;
  refreshCase: () => Promise<CaseRecord | null>;
  applyCase: (c: CaseRecord | null) => void;
  toast: (kind: ToastKind, message: string) => void;
  handleError: (e: unknown) => void;
  isOnline: boolean;
}

const StoreContext = createContext<StoreValue | null>(null);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [casesLoading, setCasesLoading] = useState(true);
  const [activeCaseId, setActiveCaseId] = useState<string | null>(() => {
    try {
      return localStorage.getItem(ACTIVE_KEY);
    } catch {
      return null;
    }
  });
  const [activeCase, setActiveCase] = useState<CaseRecord | null>(null);
  const [caseLoading, setCaseLoading] = useState(false);
  const [health, setHealth] = useState<Health>("unknown");
  const [route, setRoute] = useState<string>(readRoute);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const toastSeq = useRef(0);
  const activeRef = useRef<string | null>(activeCaseId);
  activeRef.current = activeCaseId;

  const toast = useCallback((kind: ToastKind, message: string) => {
    const id = ++toastSeq.current;
    setToasts((t) => [...t.slice(-3), { id, kind, message }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "bad" ? 8000 : 4200);
  }, []);

  const handleError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError) {
        if (e.status === 0) setHealth("offline");
        toast("bad", e.message);
      } else {
        toast("bad", (e as Error)?.message || "Unexpected error");
      }
    },
    [toast],
  );

  useEffect(() => {
    const onHash = () => setRoute(readRoute());
    window.addEventListener("hashchange", onHash);
    if (!window.location.hash) window.location.replace("#/operations");
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const navigate = useCallback((to: string, opts?: { replace?: boolean }) => {
    const target = `#${to.startsWith("/") ? to : `/${to}`}`;
    if (opts?.replace) {
      window.history.replaceState(null, "", target);
      setRoute(readRoute());
    } else {
      window.location.hash = target;
    }
  }, []);

  const refreshCases = useCallback(async (): Promise<CaseSummary[]> => {
    try {
      const res = await api.get<{ cases: CaseSummary[]; total: number }>("/cases");
      setCases(res.cases || []);
      setHealth("online");
      return res.cases || [];
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) setHealth("offline");
      return [];
    } finally {
      setCasesLoading(false);
    }
  }, []);

  const loadCase = useCallback(async (id: string): Promise<CaseRecord | null> => {
    setCaseLoading(true);
    try {
      const c = await api.get<CaseRecord>(`/cases/${id}`);
      if (activeRef.current === id) {
        setActiveCase(c);
        setHealth("online");
      }
      return c;
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {
        // stale active case (deleted or different workspace)
        if (activeRef.current === id) {
          activeRef.current = null;
          setActiveCaseId(null);
          setActiveCase(null);
          try {
            localStorage.removeItem(ACTIVE_KEY);
          } catch {
            /* ignore */
          }
        }
      } else if (e instanceof ApiError && e.status === 0) {
        setHealth("offline");
      }
      return null;
    } finally {
      setCaseLoading(false);
    }
  }, []);

  const selectCase = useCallback(
    (id: string | null) => {
      activeRef.current = id;
      setActiveCaseId(id);
      try {
        if (id) localStorage.setItem(ACTIVE_KEY, id);
        else localStorage.removeItem(ACTIVE_KEY);
      } catch {
        /* ignore */
      }
      if (id) {
        setCaseLoading(true);
        setActiveCase((prev) => (prev && prev.id === id ? prev : null));
        void loadCase(id);
      } else {
        setActiveCase(null);
      }
    },
    [loadCase],
  );

  const refreshCase = useCallback(async () => {
    const id = activeRef.current;
    if (!id) return null;
    return loadCase(id);
  }, [loadCase]);

  const applyCase = useCallback((c: CaseRecord | null) => {
    if (!c) return;
    if (activeRef.current && activeRef.current !== c.id) return;
    setActiveCase(c);
    const s = summariseCase(c);
    setCases((prev) => {
      const exists = prev.some((x) => x.id === s.id);
      const next = exists ? prev.map((x) => (x.id === s.id ? s : x)) : [s, ...prev];
      return [...next].sort((a, b) => ((b.updated_at || "") > (a.updated_at || "") ? 1 : -1));
    });
  }, []);

  // Initial load
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const [healthRes, list] = await Promise.allSettled([api.get("/health"), refreshCases()]);
      if (cancelled) return;
      if (healthRes.status === "fulfilled") setHealth("online");
      else if (healthRes.reason instanceof ApiError && healthRes.reason.status === 0) setHealth("offline");
      const stored = activeRef.current;
      const items: CaseSummary[] = list.status === "fulfilled" ? list.value : [];
      if (stored && items.some((c) => c.id === stored)) {
        void loadCase(stored);
      } else if (stored) {
        activeRef.current = null;
        setActiveCaseId(null);
        try {
          localStorage.removeItem(ACTIVE_KEY);
        } catch {
          /* ignore */
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshCases, loadCase]);

  const isOnline = health === "online";

  const value = useMemo<StoreValue>(
    () => ({
      cases, casesLoading, activeCaseId, activeCase, caseLoading, health, route,
      navigate, refreshCases, selectCase, refreshCase, applyCase, toast, handleError, isOnline,
    }),
    [cases, casesLoading, activeCaseId, activeCase, caseLoading, health, route, navigate, refreshCases, selectCase, refreshCase, applyCase, toast, handleError, isOnline],
  );

  return (
    <StoreContext.Provider value={value}>
      {children}
      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>
            <span className="msg">{t.message}</span>
            <button className="btn ghost xs icon" onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))} aria-label="Dismiss">
              ×
            </button>
          </div>
        ))}
      </div>
    </StoreContext.Provider>
  );
}

export function useStore(): StoreValue {
  const ctx = useContext(StoreContext);
  if (!ctx) throw new Error("useStore must be used inside StoreProvider");
  return ctx;
}
