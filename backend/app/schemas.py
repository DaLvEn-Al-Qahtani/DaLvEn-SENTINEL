"""Pydantic request models with strict validation for the SENTINEL API."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ENTITY_TYPES = [
    "person", "organization", "phone", "email", "username", "social_account",
    "ip_address", "domain", "url", "device", "file", "location", "event", "digital_evidence",
]
RELATION_TYPES = ["confirmed", "potential", "suspected"]
CASE_STATUSES = ["open", "active", "on_hold", "closed"]
PRIORITIES = ["low", "medium", "high", "critical"]
CERTAINTIES = ["exact", "approximate", "uncertain"]
SOURCE_TYPES = ["manual", "evidence", "file", "system_log", "network", "osint", "public", "hypothesis", "other"]
EVIDENCE_CLASSES = ["image", "video", "audio", "document", "archive", "network_capture", "system_log", "executable", "other"]
GEO_CATEGORIES = ["evidence", "event", "infrastructure", "ip_geolocation", "other"]
OSINT_MODULES = ["domain", "ip", "email", "username", "url", "certificates"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CaseCreate(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=8000)
    status: Literal["open", "active", "on_hold", "closed"] = "open"
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    objectives: list[str] = Field(default_factory=list, max_length=50)
    analyst: str = Field(default="Local Analyst", max_length=120)


class CaseUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=8000)
    status: Literal["open", "active", "on_hold", "closed"] | None = None
    priority: Literal["low", "medium", "high", "critical"] | None = None
    analyst: str | None = Field(default=None, max_length=120)
    closure_summary: str | None = Field(default=None, max_length=8000)


class NoteCreate(StrictModel):
    text: str = Field(min_length=1, max_length=12000)
    author: str = Field(default="Local Analyst", max_length=120)


class ObjectiveCreate(StrictModel):
    text: str = Field(min_length=2, max_length=500)


class ObjectiveUpdate(StrictModel):
    text: str | None = Field(default=None, min_length=2, max_length=500)
    status: Literal["open", "in_progress", "achieved"] | None = None


class QuestionCreate(StrictModel):
    text: str = Field(min_length=2, max_length=1000)
    hypothesis_id: str | None = None


class QuestionUpdate(StrictModel):
    text: str | None = Field(default=None, min_length=2, max_length=1000)
    status: Literal["open", "resolved"] | None = None
    resolution: str | None = Field(default=None, max_length=4000)


class Identifier(StrictModel):
    label: str = Field(min_length=1, max_length=60)
    value: str = Field(min_length=1, max_length=500)


class EntityCreate(StrictModel):
    type: Literal["person", "organization", "phone", "email", "username", "social_account", "ip_address", "domain", "url", "device", "file", "location", "event", "digital_evidence"]
    name: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list, max_length=50)
    description: str = Field(default="", max_length=8000)
    identifiers: list[Identifier] = Field(default_factory=list, max_length=100)
    attributes: dict[str, Any] = Field(default_factory=dict)
    layers: list[str] = Field(default_factory=list, max_length=20)
    evidence_ids: list[str] = Field(default_factory=list, max_length=200)
    source_intel_id: str | None = None
    notes: str = Field(default="", max_length=4000)


class EntityUpdate(StrictModel):
    type: Literal["person", "organization", "phone", "email", "username", "social_account", "ip_address", "domain", "url", "device", "file", "location", "event", "digital_evidence"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    aliases: list[str] | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=8000)
    identifiers: list[Identifier] | None = Field(default=None, max_length=100)
    attributes: dict[str, Any] | None = None
    layers: list[str] | None = Field(default=None, max_length=20)
    evidence_ids: list[str] | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)


class RelationshipCreate(StrictModel):
    source_id: str = Field(min_length=2, max_length=80)
    target_id: str = Field(min_length=2, max_length=80)
    label: str = Field(min_length=1, max_length=160)
    relation_type: Literal["confirmed", "potential", "suspected"] = "potential"
    strength: int = Field(default=3, ge=1, le=5)
    layer: str = Field(default="General", min_length=1, max_length=60)
    source_description: str = Field(min_length=3, max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    notes: str = Field(default="", max_length=4000)
    source_intel_id: str | None = None


class RelationshipUpdate(StrictModel):
    label: str | None = Field(default=None, min_length=1, max_length=160)
    relation_type: Literal["confirmed", "potential", "suspected"] | None = None
    strength: int | None = Field(default=None, ge=1, le=5)
    layer: str | None = Field(default=None, min_length=1, max_length=60)
    source_description: str | None = Field(default=None, min_length=3, max_length=2000)
    evidence_ids: list[str] | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=4000)


class LayerCreate(StrictModel):
    name: str = Field(min_length=1, max_length=60)


class MatchDecision(StrictModel):
    entity_a: str = Field(min_length=2, max_length=80)
    entity_b: str = Field(min_length=2, max_length=80)
    decision: Literal["verified", "rejected"]
    justification: str = Field(min_length=2, max_length=1000)


class TimelineEventCreate(StrictModel):
    title: str = Field(min_length=1, max_length=240)
    description: str = Field(default="", max_length=8000)
    event_time: datetime
    event_time_end: datetime | None = None
    certainty: Literal["exact", "approximate", "uncertain"] = "exact"
    source_type: Literal["manual", "evidence", "file", "system_log", "network", "osint", "public", "hypothesis", "other"] = "manual"
    source_label: str = Field(default="Analyst entry", max_length=200)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    entity_ids: list[str] = Field(default_factory=list, max_length=100)
    correlation_keys: list[str] = Field(default_factory=list, max_length=50)
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def _check_range(self) -> "TimelineEventCreate":
        if self.event_time.tzinfo is None:
            raise ValueError("event_time must include a timezone offset")
        if self.event_time_end is not None:
            if self.event_time_end.tzinfo is None:
                raise ValueError("event_time_end must include a timezone offset")
            if self.event_time_end < self.event_time:
                raise ValueError("event_time_end cannot be earlier than event_time")
        return self


class TimelineEventUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=8000)
    event_time: datetime | None = None
    event_time_end: datetime | None = None
    certainty: Literal["exact", "approximate", "uncertain"] | None = None
    source_type: Literal["manual", "evidence", "file", "system_log", "network", "osint", "public", "hypothesis", "other"] | None = None
    source_label: str | None = Field(default=None, max_length=200)
    evidence_ids: list[str] | None = Field(default=None, max_length=100)
    entity_ids: list[str] | None = Field(default=None, max_length=100)
    correlation_keys: list[str] | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=4000)


class CorrelateRequest(StrictModel):
    window_minutes: int = Field(default=15, ge=1, le=10080)
    require_different_sources: bool = True


class ImageCompareRequest(StrictModel):
    a: str = Field(min_length=2, max_length=80)
    b: str = Field(min_length=2, max_length=80)


class VideoRequest(StrictModel):
    extract_frames: bool = True
    max_keyframes: int = Field(default=6, ge=0, le=12)


class LiveSystemRequest(StrictModel):
    mode: Literal["events", "processes"] = "events"
    log_name: Literal["System", "Application", "Security"] = "System"
    max_events: int = Field(default=40, ge=1, le=200)


class OSINTLookup(StrictModel):
    module: Literal["domain", "ip", "email", "username", "url", "certificates"]
    target: str = Field(min_length=1, max_length=500)


class OSINTReview(StrictModel):
    verification_status: Literal["analyst_verified", "disputed", "unverified"]
    note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def _note_required(self) -> "OSINTReview":
        if self.verification_status != "unverified" and len(self.note.strip()) < 3:
            raise ValueError("A review note is required when verifying or disputing an intelligence record")
        return self


class HypothesisCreate(StrictModel):
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=8000)
    confidence: int = Field(default=0, ge=0, le=100)
    confidence_justification: str = Field(default="", max_length=4000)
    alternative_explanation: str = Field(default="", max_length=8000)
    status: Literal["open", "supported", "contested", "refuted"] = "open"
    gaps: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _justify(self) -> "HypothesisCreate":
        if self.confidence > 0 and len(self.confidence_justification.strip()) < 3:
            raise ValueError("A confidence justification is required when confidence is above zero")
        return self


class HypothesisUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    description: str | None = Field(default=None, max_length=8000)
    confidence: int | None = Field(default=None, ge=0, le=100)
    confidence_justification: str | None = Field(default=None, max_length=4000)
    alternative_explanation: str | None = Field(default=None, max_length=8000)
    status: Literal["open", "supported", "contested", "refuted"] | None = None
    gaps: list[str] | None = Field(default=None, max_length=50)


class HypothesisEvidenceCreate(StrictModel):
    ref_type: Literal["evidence", "timeline_event", "intel_record", "manual_finding"]
    ref_id: str = Field(min_length=2, max_length=80)
    stance: Literal["supporting", "contradicting"]
    note: str = Field(min_length=2, max_length=2000)
    weight: Literal["low", "medium", "high"] = "medium"


class GeoFeatureCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    category: Literal["evidence", "event", "infrastructure", "ip_geolocation", "other"] = "evidence"
    description: str = Field(default="", max_length=4000)
    source: str = Field(default="Analyst entry", max_length=300)
    accuracy_m: float | None = Field(default=None, gt=0, le=50_000_000)
    observed_at: datetime | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    entity_ids: list[str] = Field(default_factory=list, max_length=100)
    timeline_event_ids: list[str] = Field(default_factory=list, max_length=100)
    notes: str = Field(default="", max_length=4000)


class GeoFeatureUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    category: Literal["evidence", "event", "infrastructure", "ip_geolocation", "other"] | None = None
    description: str | None = Field(default=None, max_length=4000)
    source: str | None = Field(default=None, max_length=300)
    accuracy_m: float | None = Field(default=None, gt=0, le=50_000_000)
    observed_at: datetime | None = None
    evidence_ids: list[str] | None = Field(default=None, max_length=100)
    entity_ids: list[str] | None = Field(default=None, max_length=100)
    timeline_event_ids: list[str] | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=4000)


class GeoImport(StrictModel):
    geojson: dict[str, Any]


class GeoAnalyzeRequest(StrictModel):
    proximity_km: float = Field(default=5.0, ge=0.1, le=20000)


class ManualFindingCreate(StrictModel):
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(min_length=2, max_length=8000)
    finding_type: Literal["fact", "observation", "conclusion"] = "observation"
    confidence: int = Field(default=60, ge=0, le=100)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)


class ReportDraft(StrictModel):
    executive_summary: str = Field(default="", max_length=12000)
    scope: str = Field(default="", max_length=8000)
    methodology: str = Field(default="", max_length=8000)
    limitations: str = Field(default="", max_length=8000)
    conclusions: str = Field(default="", max_length=12000)
    prepared_by: str = Field(default="Local Analyst", max_length=160)


class EvidencePatch(StrictModel):
    description: str | None = Field(default=None, max_length=4000)
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[str] | None = Field(default=None, max_length=50)
    linked_entity_ids: list[str] | None = Field(default=None, max_length=200)
    classification: Literal["image", "video", "audio", "document", "archive", "network_capture", "system_log", "executable", "other"] | None = None
