"""GEOINT endpoints: features, GeoJSON import/export and proximity/shared-reference analysis."""
from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import JSONResponse

from ..schemas import GeoAnalyzeRequest, GeoFeatureCreate, GeoFeatureUpdate, GeoImport
from ..services import geoint as service
from ..services.cases import get_case
from ._deps import get_ws

router = APIRouter(prefix="/cases/{case_id}/geoint", tags=["geoint"])


@router.get("")
def list_features(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return {"features": case.get("geo_features", []), "total": len(case.get("geo_features", []))}


@router.post("/features", status_code=status.HTTP_201_CREATED)
def add_feature(case_id: str, payload: GeoFeatureCreate, request: Request) -> dict:
    ws = get_ws(request)
    feature = service.add_feature(ws, case_id, payload)
    return {"feature": feature, "case": ws.load_case(case_id)}


@router.patch("/features/{feature_id}")
def update_feature(case_id: str, feature_id: str, payload: GeoFeatureUpdate, request: Request) -> dict:
    return service.update_feature(get_ws(request), case_id, feature_id, payload)


@router.delete("/features/{feature_id}")
def delete_feature(case_id: str, feature_id: str, request: Request) -> dict:
    return service.delete_feature(get_ws(request), case_id, feature_id)


@router.post("/import", status_code=status.HTTP_201_CREATED)
def import_geojson(case_id: str, payload: GeoImport, request: Request) -> dict:
    return service.import_geojson(get_ws(request), case_id, payload.geojson)


@router.get("/export")
def export_geojson(case_id: str, request: Request, download: bool = Query(default=False)) -> Response:
    ws = get_ws(request)
    case = get_case(ws, case_id)
    payload = service.export_geojson(case)
    from ..audit import log_operation

    log_operation(ws, "geoint", "geo.exported", case_id=case_id, target_type="geojson", details=f"GeoJSON export: {len(payload['features'])} feature(s)")
    headers = {"Content-Disposition": f'attachment; filename="{case_id}_geoint.geojson"'} if download else {}
    return JSONResponse(content=payload, headers=headers)


@router.post("/analyze")
def analyze(case_id: str, payload: GeoAnalyzeRequest, request: Request) -> dict:
    ws = get_ws(request)
    get_case(ws, case_id)
    return service.analyze_geoint(ws, case_id, proximity_km=payload.proximity_km)
