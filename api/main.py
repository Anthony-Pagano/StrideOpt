"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sqlalchemy.orm import Session

from api.schemas import GENDER_FROM_ENGINE, EventOut, HealthOut, StrataOut
from api.settings import Settings
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import (
    DistributionNotFound,
    EventNotFound,
    NotAnEventsDatabase,
    get_event_distributions,
    list_events,
    open_db,
)
from optimiser.events.types import AGE_GROUPS, GENDERS, Stratum, event_type


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.events_engine) as session:
        yield session


def format_errors(errors: Sequence[Mapping]) -> str:
    parts = []
    for err in errors:
        loc = [str(p) for p in err["loc"]]
        if loc and loc[0] == "body":
            loc = loc[1:]
        parts.append(f"{'.'.join(loc)}: {err['msg']}")
    return "; ".join(parts)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            engine = open_db(settings.events_db, create=False)
        except NotAnEventsDatabase as exc:
            raise RuntimeError(
                f"{exc}. Build one with: uv run optimiser events build-fixture --db {settings.events_db}"
            ) from exc
        app.state.events_engine = engine
        app.state.config = load_config()
        app.state.catalogue = load_catalogue()
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="StrideOpt API", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": format_errors(exc.errors())})

    @app.get("/api/health", response_model=HealthOut)
    def health() -> HealthOut:
        return HealthOut(status="ok")

    @app.get("/api/events", response_model=list[EventOut])
    def events(session: Session = Depends(get_session)) -> list[EventOut]:
        return [
            EventOut(
                id=e.id,
                name=e.name,
                event_type=e.event_type,
                location=e.location,
                sports=list(event_type(e.event_type).sports),
            )
            for e in list_events(session)
        ]

    @app.get("/api/events/{event_id}/strata", response_model=StrataOut)
    def strata(
        event_id: str, request: Request, session: Session = Depends(get_session)
    ) -> StrataOut:
        config = request.app.state.config
        min_n = config.value("events_min_n")
        min_n_pooled = config.value("events_min_n_pooled")
        genders: set[str] = set()
        age_groups: set[str] = set()
        for gender in GENDERS:
            for age_group in AGE_GROUPS:
                try:
                    get_event_distributions(
                        session, event_id, Stratum(gender, age_group),
                        min_n=min_n, min_n_pooled=min_n_pooled,
                    )
                except EventNotFound:
                    raise HTTPException(status_code=404, detail=f"unknown event {event_id!r}")
                except DistributionNotFound:
                    continue
                genders.add(gender)
                age_groups.add(age_group)
        return StrataOut(
            genders=[GENDER_FROM_ENGINE[g] for g in GENDERS if g in genders],
            age_groups=[a for a in AGE_GROUPS if a in age_groups],
        )

    return app


app = create_app()
