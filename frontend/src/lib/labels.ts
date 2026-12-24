/** Shared enum labels and visual mappings. Keys are English; t() translates them for Arabic. */

export const STATUS_LABELS: Record<string, string> = {
  verified: "Verified", mismatch: "Mismatch", completed: "Completed", partial: "Partial", failed: "Failed",
  success: "Success", error: "Error", not_found: "Not found", skipped: "Skipped", warning: "Warning",
  unverified: "Unverified", analyst_verified: "Analyst verified", disputed: "Disputed",
  open: "Open", active: "Active", on_hold: "On hold", closed: "Closed",
  low: "Low", medium: "Medium", high: "High", critical: "Critical",
  exact: "Exact", approximate: "Approximate", uncertain: "Uncertain",
  confirmed: "Confirmed", potential: "Potential", suspected: "Suspected",
  supported: "Supported", contested: "Contested", refuted: "Refuted",
  achieved: "Achieved", in_progress: "In progress", resolved: "Resolved",
  verified_match: "Verified", rejected: "Rejected", pending: "Pending",
  new: "New", running: "Running", ok: "OK",
};

export const ENTITY_TYPES = [
  "person", "organization", "phone", "email", "username", "social_account", "ip_address", "domain", "url",
  "device", "file", "location", "event", "digital_evidence",
] as const;

export const ENTITY_TYPE_LABELS: Record<string, string> = {
  person: "Person", organization: "Organization", phone: "Phone", email: "Email", username: "Username",
  social_account: "Social account", ip_address: "IP address", domain: "Domain", url: "URL", device: "Device",
  file: "File", location: "Location", event: "Event", digital_evidence: "Digital evidence",
};

export const ENTITY_TYPE_AR: Record<string, string> = {
  person: "شخص", organization: "منظمة", phone: "هاتف", email: "بريد إلكتروني", username: "اسم مستخدم",
  social_account: "حساب اجتماعي", ip_address: "عنوان IP", domain: "نطاق", url: "رابط", device: "جهاز",
  file: "ملف", location: "موقع", event: "حدث", digital_evidence: "دليل رقمي",
};

export const ENTITY_COLORS: Record<string, string> = {
  person: "#c24a4a", organization: "#c9a15a", phone: "#6c9fc4", email: "#5aae82", username: "#9b8ec4",
  social_account: "#b07ab0", ip_address: "#4fa3a3", domain: "#4f8fc4", url: "#6c9fc4", device: "#9aa3ad",
  file: "#8b929c", location: "#5aae82", event: "#c9a15a", digital_evidence: "#9b8ec4",
};

export const RELATION_TYPES = ["confirmed", "potential", "suspected"] as const;
export const RELATION_TYPE_AR: Record<string, string> = { confirmed: "مؤكدة", potential: "محتملة", suspected: "مشتبه بها" };
export const RELATION_TYPE_LABELS: Record<string, string> = { confirmed: "Confirmed", potential: "Potential", suspected: "Suspected" };
export const RELATION_COLORS: Record<string, string> = { confirmed: "#5aae82", potential: "#5fa8d3", suspected: "#c9a15a" };

export const EVIDENCE_CLASSES = ["image", "video", "audio", "document", "archive", "network_capture", "system_log", "executable", "other"] as const;
export const EVIDENCE_CLASS_LABELS: Record<string, string> = {
  image: "Image", video: "Video", audio: "Audio", document: "Document", archive: "Archive",
  network_capture: "Network capture", system_log: "System log", executable: "Executable", other: "Other",
};

export const OSINT_MODULES = ["domain", "ip", "email", "username", "url", "certificates"] as const;
export const OSINT_MODULE_LABELS: Record<string, string> = {
  domain: "Domain / DNS", ip: "IP address", email: "Email", username: "Username", url: "URL", certificates: "Certificates (crt.sh)",
};
export const OSINT_MODULE_DESC: Record<string, string> = {
  domain: "DNS records (A, AAAA, MX, NS, TXT, CNAME, SOA), WHOIS registry data, RDAP registration and certificate transparency logs.",
  ip: "Reverse DNS, RDAP network registration, ASN / organisation and a coarse geolocation estimate (never a person's location).",
  email: "MX records for the domain and a Gravatar profile lookup for the address.",
  username: "Public profile presence on GitHub, GitLab and Keybase.",
  url: "SSRF-guarded direct fetch of the public URL (HTTP status, headers, title) and DNS records.",
  certificates: "Certificate transparency search via crt.sh for a domain or organisation name.",
};

export const SOURCE_TYPES = ["manual", "evidence", "file", "system_log", "network", "osint", "public", "hypothesis", "other"] as const;
export const SOURCE_TYPE_LABELS: Record<string, string> = {
  manual: "Manual", evidence: "Evidence", file: "File", system_log: "System log", network: "Network", osint: "OSINT", public: "Public", hypothesis: "Hypothesis", other: "Other",
};

export const GEO_CATEGORIES = ["evidence", "event", "infrastructure", "ip_geolocation", "other"] as const;
export const GEO_CATEGORY_LABELS: Record<string, string> = {
  evidence: "Evidence", event: "Event", infrastructure: "Infrastructure", ip_geolocation: "IP geolocation", other: "Other",
};
export const GEO_COLORS: Record<string, string> = {
  evidence: "#5aae82", event: "#c9a15a", infrastructure: "#6c9fc4", ip_geolocation: "#c24a4a", other: "#9b8ec4",
};

export const CONFIDENCE_LEVELS = ["high", "medium", "low"] as const;
export const CASE_PRIORITIES = ["low", "medium", "high", "critical"] as const;
export const CASE_STATUSES = ["open", "active", "on_hold", "closed"] as const;
export const CERTAINTIES = ["exact", "approximate", "uncertain"] as const;
export const FINDING_TYPES = ["fact", "observation", "conclusion"] as const;
export const HYPOTHESIS_STATUSES = ["open", "supported", "contested", "refuted"] as const;
export const FUSION_CATEGORIES = ["confirmed", "potential", "conflicting", "missing"] as const;
