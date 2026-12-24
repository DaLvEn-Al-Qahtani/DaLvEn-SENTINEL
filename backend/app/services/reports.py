"""Reporting Center: traceable JSON report structure and local PDF rendering."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from ..audit import log_operation
from ..errors import ValidationError
from ..schemas import ReportDraft
from ..storage import Workspace
from ..utils import clean_multiline, clean_text, human_size, new_id, now_iso, sha256_file, sha256_text
from . import timeline as timeline_service

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # pragma: no cover
    arabic_reshaper = None
    get_display = None

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")

TEXT: dict[str, dict[str, str]] = {
    "en": {
        "title": "Investigation Report", "confidential": "INTERNAL — AUTHORIZED INVESTIGATION USE ONLY",
        "executive_summary": "Executive Summary", "scope": "Investigation Scope", "methodology": "Methodology",
        "sources": "Sources", "evidence_inventory": "Evidence Inventory", "entities": "Entities", "relationships": "Entity Relationships",
        "timeline": "Timeline", "findings": "Analytical Findings", "hypotheses": "Hypotheses", "gaps": "Intelligence Gaps & Unresolved Questions",
        "limitations": "Limitations", "confidence": "Confidence Assessment", "conclusions": "Conclusions",
        "legend": "Distinction Between Facts, Observations, Hypotheses and Conclusions",
        "case_metadata": "Case Metadata", "osint_sources": "OSINT & Public Sources", "evidence_sources": "Evidence Acquisition Sources",
        "analyst_findings": "Analyst Findings", "fusion_findings": "Intelligence Fusion Findings", "supporting": "Supporting", "contradicting": "Contradicting",
        "no_records": "No records in this section.", "alternatives": "Alternative explanation", "justification": "Confidence justification",
        "fusion_absent": "Intelligence fusion has not been run for this case.",
        "generated": "Generated", "report_id": "Report ID", "prepared_by": "Prepared by", "case_id": "Case ID",
        "page": "Page", "event_time": "Event time", "collection_time": "Collection / registration time",
        "status": "Status", "priority": "Priority", "description": "Description", "objectives": "Investigation objectives",
        "analyst": "Analyst", "created": "Created", "evidence": "Evidence", "sha256": "SHA-256", "type": "Type", "name": "Name",
        "identifiers": "Identifiers", "source": "Source", "relation": "Relationship", "label": "Label", "strength": "Strength",
        "layer": "Layer", "source_desc": "Source / provenance", "event": "Event", "source_label": "Source attribution", "certainty": "Certainty",
        "provider": "Provider", "collected": "Collected", "reliability": "Reliability", "confidence_h": "Confidence", "module": "Module / target",
        "verification": "Verification", "acquisition": "Acquisition details", "integrity": "Integrity",
        "facts_legend": "FACTS: direct records such as file hashes, acquired evidence and captured log lines, clearly attributable to a source.",
        "obs_legend": "OBSERVATIONS: analyst or system descriptions of what data shows, without asserting a broader explanation (e.g. OSINT responses, correlations).",
        "hyp_legend": "HYPOTHESES: proposed explanations that remain provisional, with stated confidence, justification, supporting and contradicting material.",
        "concl_legend": "CONCLUSIONS: analyst-authored judgements that synthesise facts and hypotheses. Conclusions are not proof and inherit the limitations of their sources.",
        "auto_overview": "Auto-generated case overview — no analyst summary has been drafted.",
        "auto_scope": "Auto-generated scope — derived from recorded case description and objectives; no analyst scope has been drafted.",
        "auto_conclusion": "No analyst conclusion has been recorded. This report presents collected facts, observations and provisional hypotheses only; no conclusion should be inferred from their mere presence.",
        "base_limitations": [
            "This report reflects the contents of the SENTINEL workspace at generation time and is not exhaustive of all available information.",
            "Hashes, timestamps and metadata can support integrity checks but do not by themselves prove authorship, ownership or intent.",
            "OSINT observations are point-in-time and may be affected by network availability, provider errors, redaction or later changes.",
            "IP geolocation and IP-based inferences never establish a person's actual location or identity.",
            "Relationship strength and hypothesis confidence are analyst judgements unless explicitly labelled otherwise.",
        ],
        "no_hyp": "No hypotheses have been recorded. Absence of hypotheses is not evidence that no alternative explanations exist.",
        "supporting_empty": "None recorded.", "contradicting_empty": "None recorded.",
        "osint_note": "OSINT verification status is recorded per record. 'Unverified' means no analyst review has been completed and must not be read as false.",
        "confidence_note": "Confidence values express analyst judgement about the available material; they are not statistical probabilities unless explicitly stated.",
        "method_paragraphs": [
            "Evidence was acquired into a local, JSON-backed vault, hashed with SHA-256 at acquisition, and preserved read-only. Analyses were performed on separate working copies; derived artifacts are documented in the vault.",
            "Forensic processing (file signatures, metadata, images, video, parsed system logs and network captures) ran locally on this workstation. External OSINT queries were performed only on explicit analyst request; every provider result records its source, collection time, status, reliability and confidence.",
            "Link analysis relationships carry a relation type (confirmed, potential or suspected) and a source description. Candidate entity matches remain separate nodes until an analyst verifies or rejects them. Fusion findings are traceable to underlying evidence, intelligence records, timeline events or hypotheses.",
        ],
    },
    "ar": {
        "title": "تقرير التحقيق", "confidential": "داخلي — للاستخدام في التحقيقات المصرح بها فقط",
        "executive_summary": "الملخص التنفيذي", "scope": "نطاق التحقيق", "methodology": "المنهجية",
        "sources": "المصادر", "evidence_inventory": "حصر الأدلة", "entities": "الكيانات", "relationships": "علاقات الكيانات",
        "timeline": "الخط الزمني", "findings": "النتائج التحليلية", "hypotheses": "الفرضيات", "gaps": "الفجوات المعلوماتية والأسئلة غير المحسومة",
        "limitations": "القيود", "confidence": "تقييم الثقة", "conclusions": "الاستنتاجات",
        "legend": "التمييز بين الوقائع والملاحظات والفرضيات والاستنتاجات",
        "case_metadata": "بيانات القضية", "osint_sources": "مصادر الاستطلاع المفتوح والمصادر العامة", "evidence_sources": "مصادر حيازة الأدلة",
        "analyst_findings": "نتائج المحلل", "fusion_findings": "نتائج دمج المعلومات", "supporting": "مؤيد", "contradicting": "معارض",
        "no_records": "لا توجد سجلات في هذا القسم.", "alternatives": "التفسير البديل", "justification": "تبرير مستوى الثقة",
        "fusion_absent": "لم يتم تشغيل محرك دمج المعلومات لهذه القضية.",
        "generated": "تاريخ الإصدار", "report_id": "معرّف التقرير", "prepared_by": "أعدّه", "case_id": "معرّف القضية",
        "page": "صفحة", "event_time": "وقت الحدث", "collection_time": "وقت الجمع / التسجيل",
        "status": "الحالة", "priority": "الأولوية", "description": "الوصف", "objectives": "أهداف التحقيق",
        "analyst": "المحلل", "created": "تاريخ الإنشاء", "evidence": "الدليل", "sha256": "بصمة SHA-256", "type": "النوع", "name": "الاسم",
        "identifiers": "المعرّفات", "source": "المصدر", "relation": "العلاقة", "label": "التسمية", "strength": "القوة",
        "layer": "الطبقة", "source_desc": "المصدر / سند العلاقة", "event": "الحدث", "source_label": "عزو المصدر", "certainty": "درجة اليقين",
        "provider": "المزوّد", "collected": "تاريخ الجمع", "reliability": "موثوقية المصدر", "confidence_h": "الثقة", "module": "الوحدة / الهدف",
        "verification": "التحقق", "acquisition": "تفاصيل الحيازة", "integrity": "السلامة",
        "facts_legend": "الوقائع: سجلات مباشرة مثل بصمات الملفات والأدلة المحيازة وسطور السجلات الملتقطة، يمكن عزوها بوضوح إلى مصدرها.",
        "obs_legend": "الملاحظات: أوصاف من المحلل أو النظام لما تُظهره البيانات دون افتراض تفسير أوسع (مثل استجابات الاستطلاع المفتوح والارتباطات الزمنية).",
        "hyp_legend": "الفرضيات: تفسيرات مقترحة تظل مؤقتة، مع مستوى ثقة وتبرير ومادة مؤيدة ومعارضة معلنة.",
        "concl_legend": "الاستنتاجات: أحكام يصوغها المحلل بالجمع بين الوقائع والفرضيات. الاستنتاجات ليست دليلاً قاطعاً وترث قيود مصادرها.",
        "auto_overview": "نظرة عامة مولّدة تلقائياً من بيانات القضية — لم يصغِ المحلل ملخصاً تنفيذياً بعد.",
        "auto_scope": "نطاق مولّد تلقائياً من وصف القضية وأهدافها المسجلة — لم يصغِ المحلل نطاقاً بعد.",
        "auto_conclusion": "لم يُسجَّل استنتاج من المحلل. يعرض هذا التقرير الوقائع والملاحظات والفرضيات المؤقتة المجمّعة فقط، ولا ينبغي استنتاج أي نتيجة لمجرد ورودها.",
        "base_limitations": [
            "يعكس هذا التقرير محتويات مساحة عمل SENTINEL وقت إصداره، ولا يُعد حصراً شاملاً لكل المعلومات المتاحة.",
            "البصمات والطوابع الزمنية والبيانات الوصفية تدعم التحقق من السلامة لكنها لا تثبت وحدها التأليف أو الملكية أو النية.",
            "ملاحظات الاستطلاع المفتوح لحظية وقد تتأثر بتوفر الشبكة أو أخطاء المزوّدين أو الحجب أو التغييرات اللاحقة.",
            "تحديد الموقع الجغرافي عبر عناوين IP والاستنتاجات المبنية عليها لا تثبت أبداً الموقع الفعلي للشخص أو هويته.",
            "قوة العلاقات ومستوى ثقة الفرضيات أحكام يقدرها المحلل ما لم يُذكر خلاف ذلك صراحةً.",
        ],
        "no_hyp": "لم تُسجَّل أي فرضيات. عدم وجود فرضيات ليس دليلاً على عدم وجود تفسيرات بديلة.",
        "supporting_empty": "لا يوجد.", "contradicting_empty": "لا يوجد.",
        "osint_note": "حالة التحقق من سجلات الاستطلاع المفتوح مسجلة لكل سجل. تعني «غير مُتحقق» أن مراجعة المحلل لم تكتمل ولا يجوز قراءتها على أنها «خاطئ».",
        "confidence_note": "قيم الثقة تعبّر عن تقدير المحلل للمادة المتاحة وليست احتمالات إحصائية ما لم يُذكر ذلك صراحةً.",
        "method_paragraphs": [
            "تمت حيازة الأدلة في خزنة محلية قائمة على ملفات JSON، وحُسبت بصمة SHA-256 عند الحيازة، وحُفظت للقراءة فقط. أُجريت التحليلات على نسخ عمل منفصلة، وتُوثَّق المخرجات المشتقة في الخزنة.",
            "نُفِّذت المعالجة الجنائية (تواقيع الملفات والبيانات الوصفية والصور والفيديو وتحليل سجلات النظام والتقاطات الشبكة) محلياً على محطة العمل هذه. ولم تُجرَ استعلامات الاستطلاع المفتوح الخارجية إلا بطلب صريح من المحلل، مع تسجيل مصدر كل نتيجة ووقت جمعها وحالتها وموثوقيتها وثقتها.",
            "تحمل علاقات تحليل الروابط نوعاً (مؤكد أو محتمل أو مشتبه به) ووصفاً للمصدر. وتبقى الكيانات المرشحة للتطابق عقداً منفصلة إلى أن يتحقق منها المحلل أو يرفضها. ويمكن تتبع نتائج دمج المعلومات إلى الأدلة وسجلات المعلومات وأحداث الخط الزمني والفرضيات الأساسية.",
        ],
    },
}

STATUS_AR = {"open": "مفتوحة", "active": "نشطة", "on_hold": "معلّقة", "closed": "مغلقة", "low": "منخفضة", "medium": "متوسطة", "high": "عالية", "critical": "حرجة", "verified": "مُتحقق منها", "mismatch": "عدم تطابق", "unverified": "غير مُتحقق", "analyst_verified": "تحقق المحلل", "disputed": "معترض عليها", "completed": "مكتمل", "partial": "جزئي", "failed": "فشل", "success": "نجاح", "not_found": "لا يوجد سجل", "error": "خطأ", "confirmed": "مؤكد", "potential": "محتمل", "suspected": "مشتبه به", "exact": "دقيق", "approximate": "تقريبي", "uncertain": "غير مؤكد", "supporting": "مؤيد", "contradicting": "معارض", "fact": "واقعة", "observation": "ملاحظة", "conclusion": "استنتاج"}


def _status(value: Any, lang: str) -> str:
    text = str(value or "—")
    return STATUS_AR.get(text, text) if lang == "ar" else text


def _split_lines(text: str) -> list[str]:
    return [line.strip(" -•\t") for line in (text or "").splitlines() if line.strip(" -•\t")]


def build_report(case: dict[str, Any], lang: str = "en") -> dict[str, Any]:
    lang = "ar" if lang == "ar" else "en"
    T = TEXT[lang]
    generated_at = now_iso()
    draft = case.get("report_draft") or {}
    ev_by_id = {e["id"]: e for e in case.get("evidence", [])}
    ent_by_id = {e["id"]: e for e in case.get("entities", [])}
    events = sorted(case.get("timeline", []), key=lambda e: (e.get("event_time") or "", e.get("collection_at") or ""))
    evidence = case.get("evidence", [])
    entities = case.get("entities", [])
    relationships = case.get("relationships", [])
    intel = case.get("intelligence", [])
    hypotheses = case.get("hypotheses", [])
    objectives = case.get("objectives", [])
    fusions = case.get("fusion") or {}
    fusion_findings = fusions.get("findings", []) if fusions else []
    manual_findings = case.get("manual_findings", [])
    open_qs = [q for q in case.get("questions", []) if q.get("status") == "open"]
    closed_qs = [q for q in case.get("questions", []) if q.get("status") == "resolved"]
    verified_ev = sum(1 for e in evidence if e.get("integrity_status") == "verified")
    analysed_ev = sum(1 for e in evidence if e.get("analyses"))
    confirmed_rels = sum(1 for r in relationships if r.get("relation_type") == "confirmed")
    achieved = sum(1 for o in objectives if o.get("status") == "achieved")
    reviewed = {"analyst_verified": 0, "disputed": 0, "unverified": 0}
    for r in intel:
        st = (r.get("analyst_review") or {}).get("verification_status", "unverified")
        reviewed[st if st in reviewed else "unverified"] += 1

    case_meta = {
        "id": case["id"], "title": case["title"], "description": case.get("description", ""),
        "status": case.get("status"), "priority": case.get("priority"), "analyst": case.get("analyst"),
        "created_at": case.get("created_at"), "updated_at": case.get("updated_at"), "closed_at": case.get("closed_at"),
        "closure_summary": case.get("closure_summary", ""),
        "objectives": [{"text": o["text"], "status": o.get("status")} for o in objectives],
    }

    if (draft.get("executive_summary") or "").strip():
        exec_summary = {"text": clean_multiline(draft["executive_summary"], max_len=12000), "classification": "Analyst-authored narrative", "classification_ar": "صياغة المحلل"}
    else:
        if lang == "ar":
            text = (f"تتعلق القضية {case['id']} «{case['title']}» وحالتها الحالية {_status(case.get('status'), 'ar')} وبأولوية {_status(case.get('priority'), 'ar')}. "
                    f"تحتوي مساحة العمل على {len(evidence)} دليلاً (تحقق سليم لسلامة {verified_ev} منها، وحُلل {analysed_ev})، و{len(entities)} كياناً، و{len(relationships)} علاقة (منها {confirmed_rels} مؤكدة)، "
                    f"و{len(intel)} سجل استطلاع مفتوح، و{len(events)} حدثاً في الخط الزمني، و{len(hypotheses)} فرضية. "
                    f"أُنجز {achieved} من {len(objectives)} هدفاً، ولا تزال {len(open_qs)} من الأسئلة غير محسومة. "
                    "هذا الملخص مولّد تلقائياً من بيانات مساحة العمل؛ راجع الأقسام التفصيلية والقيود قبل الاعتماد عليه.")
        else:
            text = (f"Case {case['id']} — “{case['title']}” — is currently {str(case.get('status', 'open')).replace('_', ' ')} with {case.get('priority', 'medium')} priority. "
                    f"The workspace contains {len(evidence)} evidence item(s) ({verified_ev} with verified integrity; {analysed_ev} analysed), {len(entities)} entity/entities, "
                    f"{len(relationships)} relationship(s) ({confirmed_rels} confirmed), {len(intel)} OSINT record(s), {len(events)} timeline event(s) and {len(hypotheses)} hypothesis/hypotheses. "
                    f"{achieved} of {len(objectives)} objective(s) are marked achieved and {len(open_qs)} question(s) remain unresolved. "
                    "This overview is auto-generated from recorded workspace data; review the detailed sections and limitations before relying on it.")
        exec_summary = {"text": text, "classification": "Auto-generated case overview", "classification_ar": "نظرة عامة مولدة تلقائياً"}

    if (draft.get("scope") or "").strip():
        scope = {"text": clean_multiline(draft["scope"], max_len=8000), "classification": "Analyst-authored narrative", "classification_ar": "صياغة المحلل"}
    else:
        lines = []
        if case.get("description"):
            lines.append(case["description"])
        if objectives:
            lines.append(("الأهداف:" if lang == "ar" else "Objectives:") + " " + "; ".join(f"{o['text']} [{_status(o.get('status'), lang)}]" for o in objectives))
        lines.append(T["auto_scope"])
        scope = {"text": "\n".join(lines), "classification": "Auto-generated from case records", "classification_ar": "مولّد من سجلات القضية"}

    methodology_texts = list(T["method_paragraphs"])
    if (draft.get("methodology") or "").strip():
        methodology_texts.append(clean_multiline(draft["methodology"], max_len=8000))
    methodology = methodology_texts

    limitations = list(T["base_limitations"])
    if fusions.get("limitations"):
        limitations.extend(fusions["limitations"])
    if (draft.get("limitations") or "").strip():
        limitations.extend(_split_lines(draft["limitations"]))

    if (draft.get("conclusions") or "").strip():
        conclusions = {"text": clean_multiline(draft["conclusions"], max_len=12000), "classification": "Analyst-authored conclusions", "classification_ar": "استنتاجات من صياغة المحلل", "recorded": True}
    else:
        conclusions = {"text": T["auto_conclusion"], "classification": "No analyst conclusion recorded", "classification_ar": "لم يُسجَّل استنتاج", "recorded": False}

    evidence_inventory = []
    for ev in evidence:
        evidence_inventory.append({
            "id": ev["id"], "filename": ev.get("original_filename"), "classification": ev.get("classification"),
            "size": ev.get("size"), "size_human": ev.get("size_human") or human_size(ev.get("size")),
            "sha256": ev.get("sha256"), "acquired_at": ev.get("acquired_at"), "registered_at": ev.get("registered_at"),
            "acquired_by": ev.get("acquired_by"), "source": ev.get("source"), "acquired_from": ev.get("acquired_from"),
            "integrity_status": ev.get("integrity_status"), "verified_at": ev.get("verified_at"),
            "duplicate_of": ev.get("duplicate_of", []), "linked_entities": [ent_by_id[i]["name"] for i in ev.get("linked_entity_ids", []) if i in ent_by_id],
            "custody_events": len(ev.get("custody", [])), "analyses": [a.get("kind") for a in ev.get("analyses", [])],
            "description": ev.get("description", ""), "tags": ev.get("tags", []),
        })

    intel_sources = []
    for rec in intel:
        review = rec.get("analyst_review") or {}
        for res in rec.get("providers", []):
            intel_sources.append({
                "record_id": rec["id"], "module": rec.get("module"), "target": rec.get("target"), "collected_at": rec.get("collected_at"),
                "provider": res.get("provider"), "source_url": res.get("source_url"), "status": res.get("status"),
                "reliability": res.get("reliability"), "confidence": res.get("confidence"), "summary": res.get("summary"),
                "error": res.get("error"), "duration_ms": res.get("duration_ms"),
                "verification_status": review.get("verification_status", "unverified"), "review_note": review.get("note", ""),
                "analyst_reviewed_at": review.get("reviewed_at"),
            })

    entity_rows = [{
        "id": e["id"], "type": e.get("type"), "name": e.get("name"), "aliases": e.get("aliases", []),
        "identifiers": [f"{i.get('label')}: {i.get('value')}" for i in e.get("identifiers", [])],
        "layers": e.get("layers", []), "evidence_ids": e.get("evidence_ids", []), "description": e.get("description", ""),
        "degree": sum(1 for r in relationships if e["id"] in (r["source_id"], r["target_id"])),
    } for e in entities]
    relationship_rows = []
    for r in relationships:
        a, b = ent_by_id.get(r["source_id"]), ent_by_id.get(r["target_id"])
        relationship_rows.append({
            "id": r["id"], "source_id": r["source_id"], "source_name": a["name"] if a else r["source_id"],
            "target_id": r["target_id"], "target_name": b["name"] if b else r["target_id"],
            "label": r.get("label"), "relation_type": r.get("relation_type"), "strength": r.get("strength"),
            "layer": r.get("layer"), "source_description": r.get("source_description"),
            "evidence_ids": r.get("evidence_ids", []), "evidence_names": [ev_by_id[i].get("original_filename") for i in r.get("evidence_ids", []) if i in ev_by_id],
            "source_intel_id": r.get("source_intel_id"), "notes": r.get("notes", ""),
        })
    timeline_rows = [{
        "id": e["id"], "title": e.get("title"), "description": e.get("description", ""),
        "event_time": e.get("event_time"), "event_time_end": e.get("event_time_end"),
        "collection_at": e.get("collection_at"), "certainty": e.get("certainty"),
        "source_type": e.get("source_type"), "source_label": e.get("source_label"),
        "evidence_ids": e.get("evidence_ids", []), "entity_names": [ent_by_id[i]["name"] for i in e.get("entity_ids", []) if i in ent_by_id],
        "correlation_keys": e.get("correlation_keys", []), "notes": e.get("notes", ""),
    } for e in events]

    hypothesis_rows = []
    for h in hypotheses:
        hypothesis_rows.append({
            "id": h["id"], "title": h.get("title"), "description": h.get("description", ""), "status": h.get("status"),
            "confidence": h.get("confidence"), "confidence_justification": h.get("confidence_justification", ""),
            "alternative_explanation": h.get("alternative_explanation", ""), "gaps": h.get("gaps", []),
            "supporting": h.get("supporting", []), "contradicting": h.get("contradicting", []),
        })

    fusion_sorted = sorted(fusion_findings, key=lambda f: ({"confirmed": 0, "potential": 1, "conflicting": 2, "missing": 3}.get(f.get("category"), 9), -int(f.get("confidence") or 0)))
    gaps = {
        "open_questions": [{"id": q["id"], "text": q.get("text"), "created_at": q.get("created_at")} for q in open_qs],
        "resolved_questions": [{"id": q["id"], "text": q.get("text"), "resolution": q.get("resolution", ""), "resolved_at": q.get("resolved_at")} for q in closed_qs],
        "hypothesis_gaps": [{"hypothesis_id": h["id"], "hypothesis": h.get("title"), "gap": gap} for h in hypotheses for gap in h.get("gaps", [])],
        "fusion_missing": [{"id": f["id"], "title": f.get("title"), "detail": f.get("detail"), "confidence": f.get("confidence")} for f in fusion_sorted if f.get("category") == "missing"],
    }

    report = {
        "report_id": new_id("RPT", 10), "generated_at": generated_at, "language": lang, "classification": "Internal — authorized investigation use only",
        "case": case_meta,
        "executive_summary": exec_summary, "scope": scope, "methodology": methodology,
        "limitations": limitations,
        "evidence_inventory": evidence_inventory,
        "sources": {"intelligence_sources": intel_sources, "evidence_sources": [{"evidence_id": e["id"], "filename": e.get("original_filename"), "source": e.get("source"), "acquired_from": e.get("acquired_from"), "acquired_by": e.get("acquired_by"), "acquired_at": e.get("acquired_at"), "sha256": e.get("sha256")} for e in evidence], "notes_count": len(case.get("notes", [])), "manual_findings_count": len(manual_findings)},
        "entities": entity_rows, "relationships": relationship_rows, "timeline": timeline_rows,
        "findings": {
            "analyst_findings": [{"id": f["id"], "title": f.get("title"), "description": f.get("description"), "finding_type": f.get("finding_type"), "confidence": f.get("confidence"), "evidence_ids": f.get("evidence_ids", []), "created_at": f.get("created_at")} for f in manual_findings],
            "fusion_findings": [{"id": f["id"], "category": f.get("category"), "title": f.get("title"), "detail": f.get("detail"), "confidence": f.get("confidence"), "caveat": f.get("caveat"), "basis": f.get("basis", []), "evidence_ids": f.get("evidence_ids", []), "entity_ids": f.get("entity_ids", []), "intel_ids": f.get("intel_ids", []), "timeline_event_ids": f.get("timeline_event_ids", []), "hypothesis_ids": f.get("hypothesis_ids", []), "supporting": f.get("supporting", []), "contradicting": f.get("contradicting", []), "promoted": f.get("promoted", False), "promoted_relationship_id": f.get("promoted_relationship_id")} for f in fusion_sorted],
            "fusion_run": {"run_id": fusions.get("run_id"), "generated_at": fusions.get("generated_at"), "stats": fusions.get("stats")} if fusions else None,
        },
        "hypotheses": hypothesis_rows, "gaps": gaps,
        "confidence_assessment": {
            "hypotheses": [{"id": h["id"], "title": h.get("title"), "confidence": h.get("confidence"), "status": h.get("status"), "justification": h.get("confidence_justification", ""), "supporting_count": len(h.get("supporting", [])), "contradicting_count": len(h.get("contradicting", []))} for h in hypotheses],
            "osint_review": {"total_records": len(intel), "analyst_verified": reviewed["analyst_verified"], "disputed": reviewed["disputed"], "unverified": reviewed["unverified"]},
            "note": T["confidence_note"], "osint_note": T["osint_note"],
        },
        "conclusions": conclusions,
        "legend": [
            {"label": "FACTS", "label_ar": "الوقائع", "text": TEXT["en"]["facts_legend"], "text_ar": TEXT["ar"]["facts_legend"]},
            {"label": "OBSERVATIONS", "label_ar": "الملاحظات", "text": TEXT["en"]["obs_legend"], "text_ar": TEXT["ar"]["obs_legend"]},
            {"label": "HYPOTHESES", "label_ar": "الفرضيات", "text": TEXT["en"]["hyp_legend"], "text_ar": TEXT["ar"]["hyp_legend"]},
            {"label": "CONCLUSIONS", "label_ar": "الاستنتاجات", "text": TEXT["en"]["concl_legend"], "text_ar": TEXT["ar"]["concl_legend"]},
        ],
        "prepared_by": clean_text(draft.get("prepared_by") or case.get("analyst") or "Local Analyst", max_len=160) or "Local Analyst",
    }
    return report


def update_draft(ws: Workspace, case_id: str, payload: ReportDraft) -> dict[str, Any]:
    draft = {
        "executive_summary": clean_multiline(payload.executive_summary, max_len=12000),
        "scope": clean_multiline(payload.scope, max_len=8000),
        "methodology": clean_multiline(payload.methodology, max_len=8000),
        "limitations": clean_multiline(payload.limitations, max_len=8000),
        "conclusions": clean_multiline(payload.conclusions, max_len=12000),
        "prepared_by": clean_text(payload.prepared_by, max_len=160) or "Local Analyst",
        "updated_at": now_iso(),
    }

    def mod(case: dict[str, Any]) -> None:
        case["report_draft"] = draft

    ws.mutate_case(case_id, mod)
    log_operation(ws, "report", "report.draft_updated", case_id=case_id, target_type="report_draft", details="Report narrative draft updated")
    return ws.load_case(case_id)


# ---------------------------------------------------------------------------
# PDF rendering
# ---------------------------------------------------------------------------

_FONTS: dict[str, str] | None = None


def _shape(value: Any) -> str:
    """Shape Arabic runs for PDF rendering and escape XML control characters."""
    text = "" if value is None else str(value)
    if ARABIC_RE.search(text) and arabic_reshaper is not None and get_display is not None:
        try:
            text = get_display(arabic_reshaper.reshape(text))
        except Exception:
            pass
    return escape(text)


def _register_fonts() -> dict[str, str]:
    global _FONTS
    if _FONTS is not None:
        return _FONTS
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    fonts = {"regular": "Helvetica", "bold": "Helvetica-Bold", "mono": "Courier"}
    regular_candidates = [
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf"), Path("C:/Windows/Fonts/consola.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")),
        (Path("/Library/Fonts/Arial.ttf"), Path("/Library/Fonts/Arial Bold.ttf"), Path("/Library/Fonts/Courier New.ttf")),
    ]
    for reg, bold, mono in regular_candidates:
        if reg.is_file() and bold.is_file():
            try:
                pdfmetrics.registerFont(TTFont("SentinelSans", str(reg)))
                pdfmetrics.registerFont(TTFont("SentinelSans-Bold", str(bold)))
                fonts["regular"], fonts["bold"] = "SentinelSans", "SentinelSans-Bold"
                if mono.is_file():
                    pdfmetrics.registerFont(TTFont("SentinelMono", str(mono)))
                    fonts["mono"] = "SentinelMono"
                break
            except Exception:
                continue
    _FONTS = fonts
    return fonts


def build_pdf(report: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    lang = report.get("language", "en")
    T = TEXT.get(lang, TEXT["en"])
    fonts = _register_fonts()
    rtl = lang == "ar"
    align = TA_RIGHT if rtl else TA_LEFT
    page_w, page_h = A4
    margin = 16 * mm
    usable_w = page_w - 2 * margin
    ink = colors.HexColor("#14171b")
    graphite = colors.HexColor("#3d444d")
    silver = colors.HexColor("#66707c")
    accent = colors.HexColor("#8f1d1d")
    line = colors.HexColor("#c9ced5")
    panel = colors.HexColor("#f2f3f5")

    base = ParagraphStyle("base", fontName=fonts["regular"], fontSize=9.3, leading=13.4, textColor=ink, alignment=align, spaceAfter=5)
    small = ParagraphStyle("small", parent=base, fontSize=7.4, leading=10.2, textColor=graphite, spaceAfter=2)
    tiny = ParagraphStyle("tiny", parent=base, fontSize=6.6, leading=8.8, textColor=graphite, spaceAfter=0)
    mono = ParagraphStyle("mono", parent=tiny, fontName=fonts["mono"], fontSize=6.4, leading=8.6)
    h1 = ParagraphStyle("h1", parent=base, fontName=fonts["bold"], fontSize=19, leading=24, textColor=ink, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=base, fontName=fonts["bold"], fontSize=12.2, leading=16, textColor=ink, spaceBefore=10, spaceAfter=5)
    h3 = ParagraphStyle("h3", parent=base, fontName=fonts["bold"], fontSize=9.8, leading=13, textColor=accent, spaceBefore=6, spaceAfter=3)
    th = ParagraphStyle("th", parent=tiny, fontName=fonts["bold"], fontSize=7.0, leading=9, textColor=colors.white)
    label_style = ParagraphStyle("label", parent=small, fontName=fonts["bold"], textColor=silver)

    def P(text: Any, style: ParagraphStyle = base) -> Paragraph:
        return Paragraph(_shape(text).replace("\n", "<br/>"), style)

    def bullets(items: list[str], style: ParagraphStyle = base, bullet_char: str = "•") -> list[Any]:
        return [Paragraph(f"{bullet_char} {_shape(item)}", ParagraphStyle("b", parent=style, leftIndent=10, firstLineIndent=-10, spaceAfter=3)) for item in items if str(item).strip()]

    def make_table(rows: list[list[Any]], widths: list[float], header: bool = True, font_style: ParagraphStyle = small) -> Table:
        data = []
        for r_idx, row in enumerate(rows):
            data.append([Paragraph(_shape(cell).replace("\n", "<br/>"), th if (header and r_idx == 0) else (cell if isinstance(cell, Paragraph) else font_style)) if not isinstance(cell, Paragraph) else cell for cell in row])
        table = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="RIGHT" if rtl else "LEFT")
        cmds = [
            ("GRID", (0, 0), (-1, -1), 0.35, line), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.5), ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        if header:
            cmds += [("BACKGROUND", (0, 0), (-1, 0), graphite)]
            for r in range(2, len(data), 2):
                cmds.append(("BACKGROUND", (0, r), (-1, r), panel))
        table.setStyle(TableStyle(cmds))
        return table

    def safe_widths(parts: list[float]) -> list[float]:
        total = sum(parts)
        return [usable_w * p / total for p in parts]

    def section(title: str) -> list[Any]:
        return [Spacer(1, 5), Paragraph(_shape(title), h2), Table([[""]], colWidths=[usable_w], rowHeights=[1.2], style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), accent), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))]

    def kv_table(pairs: list[tuple[str, Any]]) -> Table:
        rows = [["", ""]] + [[Paragraph(_shape(k), label_style), Paragraph(_shape(v), small)] for k, v in pairs]
        table = Table(rows, colWidths=[usable_w * 0.24, usable_w * 0.76], hAlign="RIGHT" if rtl else "LEFT")
        table.setStyle(TableStyle([
            ("SPAN", (0, 0), (-1, 0)), ("LINEBELOW", (0, 0), (-1, 0), 0.35, line), ("BOX", (0, 1), (-1, -1), 0.35, line),
            ("INNERGRID", (0, 1), (-1, -1), 0.25, line), ("BACKGROUND", (0, 1), (0, -1), panel),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return table

    def page_decor(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(line)
        canvas.setLineWidth(0.5)
        canvas.line(margin, page_h - 12 * mm, page_w - margin, page_h - 12 * mm)
        canvas.line(margin, 13 * mm, page_w - margin, 13 * mm)
        canvas.setFont(fonts["regular"], 7)
        canvas.setFillColor(silver)
        header_text = _shape(f"DaLvEn SENTINEL  ·  {report['case']['id']}  ·  {T['confidential']}")
        footer_left = _shape(f"{T['report_id']}: {report['report_id']}  ·  {T['generated']}: {report['generated_at']}")
        footer_right = _shape(f"{T['page']} {doc.page}")
        if rtl:
            canvas.drawRightString(page_w - margin, page_h - 10.5 * mm, header_text)
            canvas.drawRightString(page_w - margin, 8.5 * mm, footer_left)
            canvas.drawString(margin, 8.5 * mm, footer_right)
        else:
            canvas.drawString(margin, page_h - 10.5 * mm, header_text)
            canvas.drawString(margin, 8.5 * mm, footer_left)
            canvas.drawRightString(page_w - margin, 8.5 * mm, footer_right)
        canvas.restoreState()

    story: list[Any] = []
    # Cover block
    story.append(P("DaLvEn SENTINEL", ParagraphStyle("brand", parent=small, fontName=fonts["bold"], textColor=accent, fontSize=8.5)))
    story.append(P(T["title"], h1))
    story.append(P(report["case"]["title"], ParagraphStyle("subtitle", parent=base, fontSize=13, leading=17, textColor=graphite, spaceAfter=8)))
    story.append(kv_table([
        (T["case_id"], report["case"]["id"]), (T["report_id"], report["report_id"]), (T["generated"], report["generated_at"]),
        (T["prepared_by"], report.get("prepared_by")), (T["status"], _status(report["case"].get("status"), lang)),
        (T["priority"], _status(report["case"].get("priority"), lang)), (T["classification"], T["confidential"]),
    ]))
    story.append(Spacer(1, 8))

    story += section(T["executive_summary"])
    story.append(P(report["executive_summary"]["text"]))
    story.append(P(report["executive_summary"]["classification"], label_style))

    story += section(T["scope"])
    story.append(P(report["scope"]["text"]))
    story.append(P(report["scope"]["classification"], label_style))

    story += section(T["methodology"])
    story += bullets(report.get("methodology", []))

    story += section(T["legend"])
    story += bullets([(f"{T['facts_legend']}" if i == 0 else T["obs_legend"] if i == 1 else T["hyp_legend"] if i == 2 else T["concl_legend"]) for i in range(4)], style=small)

    story += section(T["evidence_inventory"])
    ev_rows = [[T["evidence"], T["name"], T["type"], "Size", T["sha256"], T["integrity"], T["acquisition"]]]
    if report["evidence_inventory"]:
        for ev in report["evidence_inventory"]:
            sha_chunks = "<br/>".join(_shape(ev["sha256"][i:i + 16]) for i in range(0, len(ev.get("sha256") or ""), 16)) or "—"
            ev_rows.append([
                ev["id"], ev["filename"], ev["classification"], ev["size_human"],
                Paragraph(sha_chunks, mono), _status(ev["integrity_status"], lang) + (f" · {ev.get('verified_at') or ''}"[:22] if ev.get("integrity_status") == "verified" else ""),
                f"{ev.get('acquired_at') or '—'}\n{ev.get('acquired_by') or '—'} · {ev.get('source') or ev.get('acquired_from') or 'source not stated'}" + (f"\n{T['duplicate_of'] if False else 'Duplicate of'}: {', '.join(ev['duplicate_of'])}" if ev.get("duplicate_of") else ""),
            ])
        story.append(make_table(ev_rows, safe_widths([0.75, 1.2, 0.62, 0.48, 1.7, 0.85, 1.5])))
        detached = [ev for ev in report["evidence_inventory"] if ev.get("description")]
        for ev in detached:
            story.append(P(f"{ev['id']} — {ev['description']}", small))
    else:
        story.append(P(T["no_records"], small))

    story += section(T["sources"])
    story.append(P(T["osint_sources"], label_style))
    if report["sources"]["intelligence_sources"]:
        src_rows = [[T["module"], T["provider"], T["collected"], T["status"], f"{T['reliability']} / {T['confidence_h']}", T["verification"], "Source URL"]]
        for s in report["sources"]["intelligence_sources"]:
            src_rows.append([
                f"{s.get('module')} · {s.get('target')}", s.get("provider") or "—", s.get("collected_at") or "—",
                _status(s.get("status"), lang), f"{s.get('reliability') or '—'} / {s.get('confidence') if s.get('confidence') is not None else '—'}",
                _status(s.get("verification_status"), lang) + (f" — {s.get('review_note')}" if s.get("review_note") else ""),
                Paragraph(_shape(s.get("source_url") or "—"), tiny),
            ])
        story.append(make_table(src_rows, safe_widths([1.05, 1.15, 0.9, 0.55, 0.7, 0.85, 1.8])))
        errors = [s for s in report["sources"]["intelligence_sources"] if s.get("status") == "error"]
        for s in errors[:30]:
            story.append(P(f"Provider error — {s.get('record_id')} · {s.get('provider')}: {s.get('error')}", small))
    else:
        story.append(P(T["no_records"], small))
    story.append(P(T["evidence_sources"], label_style))
    if report["sources"]["evidence_sources"]:
        story += bullets([f"{e['evidence_id']} · {e.get('filename')} · {e.get('acquired_by')} · {e.get('acquired_at')} · {e.get('source') or e.get('acquired_from') or 'source not stated'}" for e in report["sources"]["evidence_sources"]], style=small)
    else:
        story.append(P(T["no_records"], small))

    story += section(T["findings"])
    story.append(P(T["analyst_findings"], label_style))
    if report["findings"]["analyst_findings"]:
        for f in report["findings"]["analyst_findings"]:
            story.append(P(f"{_status(f.get('finding_type'), lang).upper()} · {f.get('title')} · {T['confidence_h']}: {f.get('confidence')}%", h3))
            story.append(P(f.get("description") or ""))
            story.append(P(f"{f['id']} · {T['evidence']}: {', '.join(f.get('evidence_ids') or []) or '—'} · {f.get('created_at')}", small))
    else:
        story.append(P(T["no_records"], small))
    story.append(P(T["fusion_findings"], label_style))
    if report["findings"]["fusion_findings"]:
        current_cat = None
        cat_titles = {"confirmed": "Confirmed relationships" if lang == "en" else "علاقات مؤكدة", "potential": "Potential relationships" if lang == "en" else "علاقات محتملة", "conflicting": "Conflicting information" if lang == "en" else "معلومات متعارضة", "missing": "Missing information" if lang == "en" else "معلومات ناقصة"}
        for f in report["findings"]["fusion_findings"]:
            if f["category"] != current_cat:
                current_cat = f["category"]
                story.append(P(cat_titles.get(current_cat, current_cat), label_style))
            story.append(KeepTogether([
                P(f"[{str(f.get('category')).upper()}] {f.get('title')} · {T['confidence_h']}: {f.get('confidence')}% · {T['verification']}: {'promoted' if f.get('promoted') else 'not promoted'}", h3),
                P(f.get("detail") or ""),
            ]))
            refs = []
            if f.get("evidence_ids"): refs.append(f"{T['evidence']}: {', '.join(f['evidence_ids'])}")
            if f.get("intel_ids"): refs.append(f"OSINT: {', '.join(f['intel_ids'])}")
            if f.get("timeline_event_ids"): refs.append(f"Timeline: {', '.join(f['timeline_event_ids'])}")
            if f.get("hypothesis_ids"): refs.append(f"Hypotheses: {', '.join(f['hypothesis_ids'])}")
            if refs:
                story.append(P(" · ".join(refs), small))
            if f.get("supporting"):
                story.append(P(f"{T['supporting']}: " + "; ".join(f"{s.get('provider') or s.get('type', '')} {s.get('source_url') or s.get('id', '')}".strip() for s in f["supporting"]), small))
            if f.get("contradicting"):
                story.append(P(f"{T['contradicting']}: " + "; ".join(str(s.get("note") or s.get("label") or s.get("id") or "") for s in f["contradicting"]), small))
            if f.get("caveat"):
                story.append(P(f"Caveat: {f['caveat']}", small))
    else:
        story.append(P(T["fusion_absent"], small))

    story += section(T["entities"])
    if report["entities"]:
        ent_rows = [[T["name"], T["type"], T["identifiers"], "Evidence", "Links", T["description"]]]
        for e in report["entities"]:
            ent_rows.append([f"{e['name']} ({e['id']})", e["type"], "; ".join(e["identifiers"]) or "—", ", ".join(e["evidence_ids"]) or "—", str(e["degree"]), e.get("description") or "—"])
        story.append(make_table(ent_rows, safe_widths([1.4, 0.75, 1.65, 1.1, 0.4, 1.6])))
    else:
        story.append(P(T["no_records"], small))

    story += section(T["relationships"])
    if report["relationships"]:
        for rel in report["relationships"]:
            story.append(P(f"{rel['source_name']} —[{rel['label']}]→ {rel['target_name']} · {_status(rel['relation_type'], lang)} · {T['strength']} {rel['strength']}/5 · {rel['layer']}", h3))
            story.append(P(f"{T['source_desc']}: {rel.get('source_description') or '—'}"))
            story.append(P(f"{rel['id']} · {T['evidence']}: {', '.join(rel['evidence_names']) or ', '.join(rel['evidence_ids']) or '—'}" + (f" · OSINT {rel['source_intel_id']}" if rel.get("source_intel_id") else ""), small))
            if rel.get("notes"):
                story.append(P(rel["notes"], small))
    else:
        story.append(P(T["no_records"], small))

    story += section(T["timeline"])
    if report["timeline"]:
        tl_rows = [[T["event_time"], T["collection_time"], T["event"], T["source_label"], T["certainty"]]]
        for e in report["timeline"]:
            tl_rows.append([
                (e.get("event_time") or "") + ("\n→ " + e["event_time_end"] if e.get("event_time_end") else ""),
                e.get("collection_at") or "—",
                Paragraph(_shape(e.get("title") or "") + (f"<br/><font size=6.4 color='#555c66'>{_shape(e.get('description') or '')}</font>" if e.get("description") else "") + (f"<br/><font size=6.2 color='#7a1f1f'>Linked: {_shape(', '.join(e.get('evidence_ids') or []))}</font>" if e.get("evidence_ids") else ""), tiny),
                f"{e.get('source_label') or '—'}\n({e.get('source_type') or '—'})", _status(e.get("certainty"), lang),
            ])
        story.append(make_table(tl_rows, safe_widths([0.95, 1.0, 2.35, 1.35, 0.55])))
        story.append(P(("Event time = when the event is assessed to have occurred. Collection time = when the record was acquired or captured in SENTINEL. Uncertain timestamps are explicitly flagged." if lang == "en" else "وقت الحدث = الوقت الذي يُقدَّر وقوع الحدث فيه. وقت الجمع = وقت حيازة السجل أو التقاطه في SENTINEL. الطوابع الزمنية غير المؤكدة موسومة صراحةً."), small))
    else:
        story.append(P(T["no_records"], small))

    story += section(T["hypotheses"])
    if report["hypotheses"]:
        for h in report["hypotheses"]:
            story.append(P(f"{h['title']} · {T['confidence_h']}: {h['confidence']}% · {_status(h['status'], lang)}", h3))
            if h.get("description"):
                story.append(P(h["description"]))
            story.append(P(f"{T['justification']}: {h.get('confidence_justification') or '—'}", small))
            if h.get("alternative_explanation"):
                story.append(P(f"{T['alternatives']}: {h['alternative_explanation']}", small))
            for bucket, title in (("supporting", T["supporting"]), ("contradicting", T["contradicting"])):
                items = h.get(bucket) or []
                story.append(P(title + ":", label_style))
                if items:
                    story += bullets([f"{i.get('ref_label')} ({i.get('weight')} weight) — {i.get('note')}" for i in items], style=small)
                else:
                    story.append(P(T["supporting_empty"] if bucket == "supporting" else T["contradicting_empty"], small))
            if h.get("gaps"):
                story.append(P("Gaps: " + "; ".join(h["gaps"]), small))
    else:
        story.append(P(T["no_hyp"], small))

    story += section(T["gaps"])
    if report["gaps"]["open_questions"]:
        story += bullets([f"{q['id']}: {q['text']}" for q in report["gaps"]["open_questions"]], style=small)
    else:
        story.append(P("No open questions are recorded." if lang == "en" else "لا توجد أسئلة مفتوحة مسجلة.", small))
    if report["gaps"]["hypothesis_gaps"]:
        story.append(P("Hypothesis gaps:" if lang == "en" else "فجوات الفرضيات:", label_style))
        story += bullets([f"{g['hypothesis']}: {g['gap']}" for g in report["gaps"]["hypothesis_gaps"]], style=small)
    if report["gaps"]["fusion_missing"]:
        story.append(P("Missing information flagged by fusion:" if lang == "en" else "معلومات ناقصة رصدها محرك الدمج:", label_style))
        story += bullets([f"{g['title']} — {g['detail']}" for g in report["gaps"]["fusion_missing"]], style=small)

    story += section(T["confidence"])
    if report["confidence_assessment"]["hypotheses"]:
        cf_rows = [["Hypothesis" if lang == "en" else "الفرضية", T["confidence_h"], T["status"], T["supporting"], T["contradicting"], T["justification"]]]
        for h in report["confidence_assessment"]["hypotheses"]:
            cf_rows.append([h["title"], f"{h['confidence']}%", _status(h["status"], lang), str(h["supporting_count"]), str(h["contradicting_count"]), h.get("justification") or "—"])
        story.append(make_table(cf_rows, safe_widths([1.6, 0.6, 0.7, 0.6, 0.65, 2.0])))
    story.append(P(report["confidence_assessment"]["note"], small))
    osint_c = report["confidence_assessment"]["osint_review"]
    story.append(P(f"OSINT records: {osint_c['total_records']} total · {osint_c['analyst_verified']} analyst-verified · {osint_c['unverified']} unverified · {osint_c['disputed']} disputed. {report['confidence_assessment']['osint_note']}" if lang == "en" else f"سجلات الاستطلاع المفتوح: {osint_c['total_records']} إجمالاً · {osint_c['analyst_verified']} تحقق المحلل · {osint_c['unverified']} غير مُتحقق · {osint_c['disputed']} معترض عليها. {report['confidence_assessment']['osint_note']}", small))

    story += section(T["limitations"])
    story += bullets(report.get("limitations", []), style=small)

    story += section(T["conclusions"])
    story.append(P(report["conclusions"]["text"]))
    story.append(P(report["conclusions"]["classification"], label_style))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=19 * mm, bottomMargin=19 * mm, title=f"{report['case']['id']} — {report['case']['title']}", author="DaLvEn SENTINEL")
    doc.build(story, onFirstPage=page_decor, onLaterPages=page_decor)
    return buffer.getvalue()


def export_report(ws: Workspace, case_id: str, fmt: str = "pdf", lang: str = "en") -> dict[str, Any]:
    case = ws.load_case(case_id)
    fmt = "json" if str(fmt).lower() == "json" else "pdf"
    lang = "ar" if str(lang).lower() == "ar" else "en"
    report = build_report(case, lang)
    if fmt == "json":
        content = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
        media_type = "application/json; charset=utf-8"
        filename = f"{case_id}_report_{lang}_{report['report_id']}.json"
    else:
        content = build_pdf(report)
        media_type = "application/pdf"
        filename = f"{case_id}_report_{lang}_{report['report_id']}.pdf"
    digest = sha256_text(content.decode("utf-8")) if fmt == "json" else __import__("hashlib").sha256(content).hexdigest()
    record = {"id": report["report_id"], "format": fmt, "language": lang, "filename": filename, "generated_at": report["generated_at"], "size": len(content), "sha256": digest, "prepared_by": report.get("prepared_by")}

    def mod(case_obj: dict[str, Any]) -> None:
        case_obj.setdefault("reports", []).append(record)

    ws.mutate_case(case_id, mod)
    log_operation(ws, "report", "report.exported", case_id=case_id, target_type="report", target_id=record["id"], details=f"Report exported as {fmt.upper()} ({lang}) — {len(content)} bytes · SHA-256 {digest}", metadata={"format": fmt, "language": lang, "filename": filename, "sha256": digest})
    return {"content": content, "media_type": media_type, "filename": filename, "record": record}
