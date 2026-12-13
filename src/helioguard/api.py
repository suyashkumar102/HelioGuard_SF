"""HTTP entry point for HelioGuard's metadata, ledger and dashboard."""

from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import partial
from hashlib import sha256
import json
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException

from helioguard.config import Settings
from helioguard.service.briefing import QUESTIONS, briefing
from helioguard.service.cases import RUN, case_at, research_ledger
from helioguard.service.policy_timeline import simulate
from helioguard.service.research_risk import advisory_history, classify, probability, read_advisories, risk_series
from helioguard.service.read import clock_key, envelope, iso_utc, parse_utc, pending_verification, replay_at
from helioguard.service.storage import Ledger


settings = Settings()
API_VERSION = "v1"
STAGE = "foundation"
DESCRIPTION = "Research prototype for probabilistic solar flare forecasting."
UPLOAD_MAX_FILE_COUNT = 8
UPLOAD_MAX_FILE_BYTES = 48 * 1024 * 1024
router = APIRouter()


def _research() -> Ledger:
    try:
        return research_ledger()
    except OSError as exc:
        raise HTTPException(status_code=503, detail="research checkpoint unavailable") from exc


def _ledger(request: Request) -> Iterator[Ledger]:
    run_id = request.path_params.get("run_id")
    if request.url.path == "/api/v1/forecasts":
        run_id = request.query_params.get("run_id")
    if run_id == RUN:
        with closing(_research()) as study:
            yield study
        return
    try:
        ledger = Ledger(request.app.state.settings.ledger_path)
    except OSError as exc:
        raise HTTPException(status_code=503, detail="ledger unavailable") from exc
    with closing(ledger):
        yield ledger


Repository = Annotated[Ledger, Depends(_ledger)]


def _parse_clock(value: str) -> datetime:
    try:
        return parse_utc(value)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail="expected an ISO timestamp with UTC offset") from exc


def _encode_cursor(*values) -> str:
    return urlsafe_b64encode(json.dumps(values, separators=(",", ":")).encode()).decode()


def _decode_cursor(cursor: str, *scope: str | None, length: int) -> tuple[str, ...]:
    try:
        values = json.loads(b64decode(cursor, altchars=b"-_", validate=True))
        if (not isinstance(values, list) or values[:len(scope)] != list(scope)
                or len(values) != len(scope) + length or any(not isinstance(v, str) for v in values[len(scope):])):
            raise ValueError("cursor scope")
        return tuple(values[len(scope):])
    except (Base64Error, ValueError, RecursionError) as exc:
        raise HTTPException(status_code=422, detail="invalid cursor for this query") from exc


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get(f"/api/{API_VERSION}/info")
def project_info(request: Request) -> dict[str, str | int]:
    config: Settings = request.app.state.settings
    return {
        "application": config.application_name, "description": DESCRIPTION, "api_version": API_VERSION,
        "environment": config.environment, "stage": STAGE,
        "forecast_horizon_hours": config.forecast_horizon_hours,
    }


@router.get(f"/api/{API_VERSION}/status")
def system_status(request: Request) -> dict[str, str]:
    """Keep the original scientific promotion status contract."""
    return {
        "application": request.app.state.settings.application_name,
        "stage": STAGE,
        "forecasting": "not_initialized",
        "data_pipeline": "not_initialized",
        "feature_engineering": "not_initialized",
        "calibration": "not_initialized",
        "explainability": "not_initialized",
        "evaluation": "not_initialized",
    }


@router.get(f"/api/{API_VERSION}/observations")
def observations(
    start: str, end: str, ledger: Repository, cursor: str | None = Query(None, max_length=2048),
    limit: int = Query(1500, ge=1, le=2000),
) -> dict:
    start_at, end_at = _parse_clock(start), _parse_clock(end)
    if not timedelta() < end_at - start_at <= timedelta(days=8):
        raise HTTPException(status_code=422, detail="observation range must be positive and at most eight days")

    scope = ("observations", iso_utc(start_at), iso_utc(end_at))
    cutoff = datetime.now(UTC)
    after = ("", "", "", "")
    if cursor is not None:
        position, product, satellite, band, frozen = _decode_cursor(cursor, *scope, length=5)
        cutoff = min(cutoff, _parse_clock(frozen))
        after = (clock_key(_parse_clock(position)), product, satellite, band)
    items = ledger.observations_between(start_at, end_at, cutoff=cutoff, after=after, limit=limit + 1)
    next_cursor = None
    if len(items) > limit:
        last = items[limit - 1]
        next_cursor = _encode_cursor(
            *scope, last["sample_at_utc"], last["product_id"], last["satellite_id"], last["band"], iso_utc(cutoff),
        )
    return envelope(items=items[:limit], next_cursor=next_cursor)


@router.get(f"/api/{API_VERSION}/forecasts/latest")
def latest_forecast(request: Request, ledger: Repository) -> dict:
    if request.app.state.settings.offline_demo:
        return envelope(forecast=None, empty_reason="no_forecast", offline_demo=True)
    items = ledger.forecast_history(mode="live", cutoff=datetime.now(UTC), limit=1)
    if not items:
        return envelope(forecast=None, empty_reason="no_forecast")
    record = items[0]
    previous = ledger.forecast_history(run_id=record["run_id"], mode="live",
                                       before=(clock_key(record["issued_at_utc"]), record["forecast_id"]), limit=1)
    risk = classify(record, previous[0] if previous else None, request.app.state.settings.research_risk_cuts)
    return envelope(forecast=record, risk=risk, empty_reason=None)


@router.get(f"/api/{API_VERSION}/forecast-lab")
def forecast_lab(request: Request, ledger: Repository, forecast_id: str | None = Query(None, max_length=96)) -> dict:
    """Explain persisted live inputs without scoring a new issue or writing outcomes."""
    config = request.app.state.settings
    now = datetime.now(UTC)
    records = [] if config.offline_demo else ledger.forecast_history(mode="live", cutoff=now, limit=24)
    choices = [{key: row[key] for key in ("forecast_id", "issued_at_utc", "probability")} for row in records]
    record = next((row for row in records if forecast_id is None or row["forecast_id"] == forecast_id), None)
    if record is None:
        return envelope(forecast=None, choices=choices, risk=None, detail=None, advisories=[],
                        unavailable_reason="No saved live issue is available for this selection.")
    earlier = ledger.forecast_history(run_id=record["run_id"], mode="live",
                                      before=(clock_key(record["issued_at_utc"]), record["forecast_id"]), limit=1)
    previous = earlier[0] if earlier else None
    risk = classify(record, previous, config.research_risk_cuts)
    if record["probability"] is None:
        detail, reason = None, "The collector withheld the probability for this issue."
    else:
        try:
            from helioguard.service.forecast_lab import forecast_details
        except ImportError:
            detail, reason = None, "The local model inspection dependencies are unavailable."
        else:
            detail, reason = forecast_details(record, previous, snapshot_root=config.forecast_lab_snapshot_dir,
                                              scenario_source=config.forecast_lab_scenario_source, cuts=config.research_risk_cuts,
                                              manifest_path=config.forecast_lab_manifest_path,
                                              manifest_sha256=config.forecast_lab_manifest_sha256,
                                              compatibility_path=config.forecast_lab_compatibility_path)
    advisories = [event for event in read_advisories(ledger, record["run_id"], now, config.research_risk_cuts)
                  if event["forecast_id"] == record["forecast_id"]
                  or (record["forecast_id"] == records[0]["forecast_id"] and event["status"] == "active")]
    return envelope(forecast=record, choices=choices, risk=risk, detail=detail, advisories=advisories,
                    unavailable_reason=reason)


@router.get(f"/api/{API_VERSION}/live-history/{{run_id}}")
def live_history(request: Request, run_id: str, ledger: Repository) -> dict:
    if run_id == RUN or ledger.run(run_id) is None:
        raise HTTPException(status_code=404, detail="unknown forecast run")
    as_of = datetime.now(UTC)
    forecasts = list(reversed(ledger.forecast_history(run_id=run_id, mode="live", cutoff=as_of, limit=72)))
    cuts = request.app.state.settings.research_risk_cuts
    return envelope(run_id=run_id, forecasts=forecasts,
                    outcomes=ledger.outcomes_at(forecasts, as_of), risk_by_forecast=risk_series(forecasts, cuts),
                    research_advisories=(advisory_history(ledger, run_id, as_of, cuts)
                                         if run_id == "live-goes18-experimental-v1" else []))


@router.get(f"/api/{API_VERSION}/forecasts")
def forecasts(
    ledger: Repository, cursor: str | None = Query(None, max_length=2048),
    limit: int = Query(50, ge=1, le=200), run_id: str | None = None,
) -> dict:
    scope = ("forecasts", run_id)
    before = None
    if run_id is not None and ledger.run(run_id) is None:
        raise HTTPException(status_code=404, detail="unknown forecast run")
    if cursor is not None:
        timestamp, forecast_id = _decode_cursor(cursor, *scope, length=2)
        before = clock_key(_parse_clock(timestamp)), forecast_id
    items = ledger.forecast_history(run_id=run_id, before=before, limit=limit + 1)
    next_cursor = None
    if len(items) > limit:
        last = items[limit - 1]
        next_cursor = _encode_cursor(*scope, last["issued_at_utc"], last["forecast_id"])
    return envelope(items=items[:limit], next_cursor=next_cursor)


@router.get(f"/api/{API_VERSION}/cases/{{slug}}")
def guided_case(request: Request, slug: str, view: str = "as_issued", as_of: str | None = None) -> dict:
    if view not in {"as_issued", "scored"} or (view == "scored" and as_of is None):
        raise HTTPException(status_code=422, detail="choose as_issued or supply a scored UTC cursor")
    cursor = _parse_clock(as_of) if as_of is not None else None
    with closing(_research()) as study:
        try:
            case = case_at(study, slug, cursor, scored=view == "scored")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if case is None:
            raise HTTPException(status_code=404, detail="unknown research case")
        record = case["forecast"]
        earlier = study.forecast_history(run_id=RUN, before=(clock_key(record["issued_at_utc"]), record["forecast_id"]), limit=1)
    risk = classify(record, earlier[0] if earlier else None, request.app.state.settings.research_risk_cuts)
    return {**case, "risk": risk}


@router.get(f"/api/{API_VERSION}/cases/{{slug}}/research-policy")
def case_research_policy(slug: str, cut: float = Query(.35, ge=.20, le=.70),
                         confirmation: int = Query(2, ge=1, le=3),
                         cooldown: int = Query(6, ge=0, le=24)) -> dict:
    with closing(_research()) as study:
        case = case_at(study, slug, None, scored=False)
        if case is None:
            raise HTTPException(status_code=404, detail="unknown research case")
        forecast = case["forecast"]
        issue = parse_utc(forecast["issued_at_utc"])
        start = issue - timedelta(hours=168)
        records = list(reversed(study.forecast_history(run_id=RUN, mode="hindcast", start=start, cutoff=issue, limit=169)))
    keys = [row["nominal_issue_at_utc"] for row in records]
    scores = {key: probability(row) if row["bundle_id"] == forecast["bundle_id"] else None
              for key, row in zip(keys, records, strict=True)}
    lanes = {}
    for name, renew in (("fixed", False), ("renew", True)):
        timeline = list(simulate(keys, scores, cut=cut, confirmation=confirmation, cooldown=cooldown,
                                 renew=renew, parse=parse_utc))
        episodes = []
        active = None
        for row in timeline:
            stamp = parse_utc(row["issue_id"])
            if active is not None and active["episode_id"] != row["episode_id"]:
                active["end_utc"] = iso_utc(min(stamp, parse_utc(active["end_utc"])))
                active = None
            if row["trigger"] == "start":
                active = {"episode_id": row["episode_id"], "start_utc": row["issue_id"],
                          "end_utc": iso_utc(stamp + timedelta(hours=24))}
                episodes.append(active)
        active_id = timeline[-1]["episode_id"] if timeline else None
        lanes[name] = {
            "episodes": episodes, "active_at_issue": next((row for row in episodes if row["episode_id"] == active_id), None),
            "covered_hours": sum(row["active"] for row in timeline),
            "cooldown_suppressed_hours": sum(row["suppressed"] for row in timeline),
        }
    return envelope(forecast_id=forecast["forecast_id"], issue_at_utc=forecast["issued_at_utc"],
                    lookback_start_utc=iso_utc(start), issued_hours=len(keys),
                    scored_hours=sum(value is not None for value in scores.values()), lanes=lanes)


@router.get(f"/api/{API_VERSION}/cases/{{slug}}/briefing")
def case_briefing(request: Request, slug: str, intent: str, view: str = "as_issued", as_of: str | None = None) -> dict:
    if intent not in QUESTIONS:
        raise HTTPException(status_code=422, detail="unknown briefing question")
    return briefing(guided_case(request, slug, view, as_of), intent)


@router.get(f"/api/{API_VERSION}/warning-preview")
def warning_preview(request: Request) -> dict:
    config = request.app.state.settings
    if config.warning_preview_path is None:
        return envelope(report=None)
    try:
        raw = config.warning_preview_path.read_bytes()
        if sha256(raw).hexdigest() != config.warning_preview_sha256:
            raise ValueError("preview digest mismatch")
        report = json.loads(raw)
        if report["scope"] != "research_preview":
            raise ValueError("unsupported preview scope")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=503, detail="warning preview evidence unavailable") from exc
    return envelope(report=report)


@router.get(f"/api/{API_VERSION}/replays/{{run_id}}")
def replay(request: Request, run_id: str, as_of: str, ledger: Repository, view: str = "as_issued") -> dict:
    if view not in {"as_issued", "scored"}:
        raise HTTPException(status_code=422, detail="view must be as_issued or scored")
    cutoff = _parse_clock(as_of)
    span = timedelta(hours=request.app.state.settings.replay_context_hours)
    if cutoff < datetime.min.replace(tzinfo=UTC) + span:
        raise HTTPException(status_code=422, detail="replay cursor is outside the supported date range")
    with ledger.transaction():
        run = ledger.run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="unknown replay run")
        result = replay_at(ledger, run, cutoff, span, scored=view == "scored")
    return {**result, "risk_by_forecast": risk_series(result["forecasts"], request.app.state.settings.research_risk_cuts)}


@router.get(f"/api/{API_VERSION}/verification/{{run_id}}")
def verification(run_id: str, ledger: Repository) -> dict:
    run = ledger.run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="unknown forecast run")
    return envelope(verification=ledger.verification(run_id) or pending_verification(run))


def _dashboard(index):
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


@router.post(
    "/api/v1/upload-forecast",
    max_body_size=UPLOAD_MAX_FILE_BYTES + 64 * 1024,
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["files"], "properties": {
            "files": {"type": "array", "minItems": 1, "maxItems": UPLOAD_MAX_FILE_COUNT,
                      "items": {"type": "string", "format": "binary"}},
        },
    }}}}},
)
async def upload_forecast(request: Request) -> dict:
    config: Settings = request.app.state.settings
    if not config.upload_forecast_enabled:
        raise HTTPException(503, "File scoring is disabled. Start the local API with HELIOGUARD_UPLOAD_FORECAST_ENABLED=true.")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Open the HelioGuard dashboard on the same site as the API to upload files.")
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "multipart/form-data":
        raise HTTPException(415, "Submit NOAA NetCDF files as multipart form data.")
    try:
        from python_multipart.exceptions import FormParserError
        from helioguard.service.upload_forecast import UploadInputError, UploadModelError, score_upload
    except ImportError as error:
        raise HTTPException(503, "Install HelioGuard with the upload extra to score NOAA files.") from error

    try:
        async with request.form(max_files=UPLOAD_MAX_FILE_COUNT, max_fields=0) as form:
            files = form.getlist("files")
            if not files or len(files) != len(form.multi_items()) or any(
                not isinstance(file, UploadFile) or not file.filename or not file.size for file in files
            ):
                raise HTTPException(422, "Select one to eight nonempty NOAA NetCDF files.")
            if sum(file.size for file in files) > UPLOAD_MAX_FILE_BYTES:
                raise HTTPException(413, "Select NOAA files totaling 48 MiB or less.")
            return await run_in_threadpool(
                score_upload, [(file.filename, file.file) for file in files],
                manifest_path=config.upload_forecast_manifest_path,
                manifest_sha256=config.upload_forecast_manifest_sha256,
            )
    except UploadInputError as error:
        raise HTTPException(422, str(error)) from error
    except UploadModelError as error:
        raise HTTPException(503, str(error)) from error
    except ImportError as error:
        raise HTTPException(503, "Install HelioGuard with the upload extra to score NOAA files.") from error
    except (MultiPartException, FormParserError) as error:
        raise HTTPException(400, "The upload form could not be read. Select up to eight files and try again.") from error


def create_app(config: Settings | None = None) -> FastAPI:
    config = config or Settings()
    application = FastAPI(title=config.application_name, description=DESCRIPTION, version=API_VERSION)
    application.state.settings = config
    if config.allowed_origins:
        application.add_middleware(CORSMiddleware, allow_origins=list(config.allowed_origins), allow_methods=["GET", "POST"])

    @application.exception_handler(sqlite3.Error)
    async def storage_failure(_request: Request, _error: sqlite3.Error) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "ledger unavailable"})

    @application.middleware("http")
    async def read_cache_policy(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith(f"/api/{API_VERSION}/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    application.include_router(router)
    if config.web_root is not None:
        root = config.web_root
        index = root / "index.html"
        if not index.is_file():
            raise ValueError(f"Dashboard build missing at {index}")
        for route in ("/", "/live", "/replay", "/verification", "/explainability", "/support"):
            application.add_api_route(route, partial(_dashboard, index), include_in_schema=False, methods=["GET"])
        application.mount("/", StaticFiles(directory=root), name="dashboard-assets")
    return application


app = create_app(settings)
