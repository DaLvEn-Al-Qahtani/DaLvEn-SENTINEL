import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { AR } from "./i18n-ar";

export type Lang = "en" | "ar";

interface I18nValue {
  lang: Lang;
  dir: "ltr" | "rtl";
  isRtl: boolean;
  setLang: (l: Lang) => void;
  toggleLang: () => void;
  /** Translate an English source string to the active language (falls back to the source). */
  t: (text: string) => string;
  /** Pick between two backend-provided strings (e.g. English/Arabic content). */
  pick: (en: string | undefined | null, ar: string | undefined | null) => string;
}

const I18nContext = createContext<I18nValue | null>(null);
const LANG_KEY = "sentinel.lang";

function readLang(): Lang {
  try {
    return localStorage.getItem(LANG_KEY) === "ar" ? "ar" : "en";
  } catch {
    return "en";
  }
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(readLang);

  useEffect(() => {
    const root = document.documentElement;
    root.lang = lang;
    root.dir = lang === "ar" ? "rtl" : "ltr";
    document.body.dir = root.dir;
    try {
      localStorage.setItem(LANG_KEY, lang);
    } catch {
      /* storage unavailable */
    }
  }, [lang]);

  const setLang = useCallback((l: Lang) => setLangState(l), []);
  const toggleLang = useCallback(() => setLangState((l) => (l === "ar" ? "en" : "ar")), []);

  const value = useMemo<I18nValue>(() => {
    const t = (text: string): string => {
      if (lang !== "ar") return text;
      if (Object.prototype.hasOwnProperty.call(AR, text)) return AR[text] || text;
      return text;
    };
    return {
      lang,
      dir: lang === "ar" ? "rtl" : "ltr",
      isRtl: lang === "ar",
      setLang,
      toggleLang,
      t,
      pick: (en, ar) => (lang === "ar" ? ar || en || "" : en || ar || ""),
    };
  }, [lang, setLang, toggleLang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside I18nProvider");
  return ctx;
}
