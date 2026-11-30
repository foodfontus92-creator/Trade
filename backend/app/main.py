from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from app.config import get_settings
from app.database import Database
from app.hub.hud_hub import HudHub
from app.models import Broker, BrokerFilter, BrokerMetrics, HudClientCommand, SignalRecord
from app.providers.binance_provider import BinanceStreamProvider
from app.providers.iqoption_provider import IQOptionStreamProvider

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("market-engine")

db = Database(dsn=settings.database_url.get_secret_value())
binance_provider = BinanceStreamProvider(settings=settings)
iqoption_provider = IQOptionStreamProvider(settings=settings)
hub = HudHub(
    settings=settings,
    db=db,
    providers={
        Broker.BINANCE: binance_provider,
        Broker.IQOPTION: iqoption_provider,
    },
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await db.connect()
    await hub.start()
    try:
        yield
    finally:
        await hub.stop()
        await db.disconnect()


app = FastAPI(
    title="Intraday Trading Signal Engine",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Content-Type"],
)


@app.get("/api/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "database": "connected" if db.is_connected else "disconnected",
        "brokers": {
            Broker.BINANCE.value: binance_provider.state.value,
            Broker.IQOPTION.value: iqoption_provider.state.value,
        },
    }


@app.get("/api/symbols")
async def get_symbols() -> dict[str, list[str]]:
    return hub.available_symbols()


@app.get("/api/metrics", response_model=dict[str, BrokerMetrics])
async def get_metrics() -> dict[str, BrokerMetrics]:
    return await db.get_all_broker_metrics()


@app.get("/api/signals/recent", response_model=list[SignalRecord])
async def get_recent_signals(
    broker: BrokerFilter = Query(default=BrokerFilter.ALL),
    limit: int = Query(default=12, ge=1, le=50),
) -> list[SignalRecord]:
    return await db.get_recent_signals(broker=broker, limit=limit)


@app.websocket("/ws/hud")
async def hud_websocket(websocket: WebSocket) -> None:
    session = await hub.register_client(websocket)
    try:
        while True:
            raw_payload = await websocket.receive_json()
            try:
                cmd = HudClientCommand.model_validate(raw_payload)
            except ValidationError:
                await websocket.send_json({"type": "error", "message": "Solicitud inválida"})
                continue
            await hub.handle_client_command(session, cmd)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("HUD WebSocket session closed: %s", exc)
    finally:
        hub.unregister_client(session)
