# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - REALTIME WEBSOCKET BROKER
# FUNGSI          : Kontrak RealtimeBroker (InMemoryBroker lokal vs Redis Pub/Sub
#                   multi-pod) dan RealtimeManager untuk koneksi WebSocket aktif,
#                   broadcast event sinkron/asinkron, serta shutdown bersih.
# CARI            : [CARI: websocket, realtime broker, broadcast_event, RealtimeManager, RedisPubSubBroker]
# TITIK UBAH UTAMA: RealtimeBroker, InMemoryBroker, RedisPubSubBroker, create_realtime_broker, RealtimeManager, broadcast_event
# ============================================================================

"""
Real-Time Event Engine & WebSocket Dispatcher (Unified Serverless-Safe + Pluggable RealtimeBroker).
- Mode default (Free/Lokal): `InMemoryBroker` — mengirim event langsung ke WebSocket lokal.
- Mode Enterprise (`REDIS_URL` diset): `RedisPubSubBroker` — mempublikasikan dan berlangganan
  kanal Redis Pub/Sub (`tdc:realtime:events`) agar seluruh pod/worker menerima broadcast real-time.
- Impor `redis` bersifat lazy agar lingkungan dev SQLite tanpa paket `redis` tidak gagal impor.
"""

from __future__ import annotations

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Dict, Optional, Set
from fastapi import WebSocket

logger = logging.getLogger("tdc.realtime")
logger.setLevel(logging.INFO)

REALTIME_REDIS_CHANNEL = "tdc:realtime:events"
LocalDeliverFn = Callable[[str, Dict[str, Any]], Awaitable[None]]


class RealtimeBroker(ABC):
    """Adapter seam broker Pub/Sub lintas-pod untuk WebSocket RealtimeManager."""

    name: str = "abstract"

    @abstractmethod
    async def publish(self, event_type: str, data: Dict[str, Any], local_deliver: LocalDeliverFn) -> None:
        ...

    def start_listener(self, loop: asyncio.AbstractEventLoop, local_deliver: LocalDeliverFn) -> None:
        return None

    async def stop(self) -> None:
        return None


class InMemoryBroker(RealtimeBroker):
    """Broker tunggal dalam satu proses (mode default lokal/single-instance)."""

    name = "in_memory"

    async def publish(self, event_type: str, data: Dict[str, Any], local_deliver: LocalDeliverFn) -> None:
        await local_deliver(event_type, data)


class RedisPubSubBroker(RealtimeBroker):
    """Broker terdistribusi berbasis Redis Pub/Sub untuk deployment multi-pod Enterprise."""

    name = "redis_pubsub"

    def __init__(self, redis_url: str, channel: str = REALTIME_REDIS_CHANNEL) -> None:
        import redis.asyncio as aioredis  # type: ignore  # Lazy import (Hard Invariant Wave 2)

        self._aioredis = aioredis
        self._redis_url = redis_url
        self._channel = channel
        self._pub_client: Optional[Any] = None
        self._listener_task: Optional[asyncio.Task] = None

    def _get_pub_client(self) -> Any:
        if self._pub_client is None:
            self._pub_client = self._aioredis.from_url(
                self._redis_url, decode_responses=True, socket_timeout=2.5
            )
        return self._pub_client

    async def publish(self, event_type: str, data: Dict[str, Any], local_deliver: LocalDeliverFn) -> None:
        envelope = json.dumps({"event": event_type, "data": data or {}}, ensure_ascii=False)
        try:
            client = self._get_pub_client()
            await client.publish(self._channel, envelope)
            # Jika listener belum aktif (mis. unit test / worker tanpa subscriber), kirim lokal
            if self._listener_task is None or self._listener_task.done():
                await local_deliver(event_type, data)
        except Exception as exc:
            logger.warning("[RealTime] Redis publish gagal (%r); fallback delivery lokal.", exc)
            await local_deliver(event_type, data)

    def start_listener(self, loop: asyncio.AbstractEventLoop, local_deliver: LocalDeliverFn) -> None:
        if self._listener_task is not None and not self._listener_task.done():
            return

        async def _listen_loop() -> None:
            sub_client = self._aioredis.from_url(self._redis_url, decode_responses=True)
            pubsub = sub_client.pubsub()
            try:
                await pubsub.subscribe(self._channel)
                async for msg in pubsub.listen():
                    if not isinstance(msg, dict) or msg.get("type") != "message":
                        continue
                    raw = msg.get("data")
                    if not raw:
                        continue
                    try:
                        parsed = json.loads(raw)
                        ev = str(parsed.get("event") or "")
                        dt = parsed.get("data") if isinstance(parsed.get("data"), dict) else {}
                        if ev:
                            await local_deliver(ev, dt)
                    except Exception as exc:
                        logger.debug("[RealTime] Gagal parse pesan pubsub: %r", exc)
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.warning("[RealTime] Redis PubSub listener terhenti: %r", exc)
            finally:
                try:
                    await pubsub.unsubscribe(self._channel)
                    await pubsub.close()
                    await sub_client.close()
                except Exception:
                    pass

        self._listener_task = loop.create_task(_listen_loop())

    async def stop(self) -> None:
        if self._listener_task is not None:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except Exception:
                pass
            self._listener_task = None
        if self._pub_client is not None:
            try:
                await self._pub_client.close()
            except Exception:
                pass
            self._pub_client = None


# Membuat instance broker WebSocket aktif (RedisPubSubBroker jika REDIS_URL ada, atau InMemoryBroker)
def create_realtime_broker() -> RealtimeBroker:
    from config.settings import settings

    if settings.redis_url:
        try:
            broker = RedisPubSubBroker(settings.redis_url)
            logger.info("[RealTime] RedisPubSubBroker aktif (Enterprise Multi-Pod Mode).")
            return broker
        except Exception as exc:
            logger.warning(
                "[RealTime] REDIS_URL diset tetapi RedisPubSubBroker gagal diinisialisasi (%r); fallback InMemoryBroker.",
                exc,
            )
    return InMemoryBroker()


class RealtimeManager:
    """Mengelola koneksi WebSocket aktif dan broadcast event ke client melalui RealtimeBroker."""

    MAX_CONNECTIONS_PER_IP = 15
    PRIVILEGED_EVENTS = {
        "backup_updated",
        "settings_updated",
        "users_updated",
        "audit_updated",
        "email_sent",
        "employee_updated",
        "presensi_updated",
    }

    def __init__(self, broker: Optional[RealtimeBroker] = None) -> None:
        self.active_connections: Set[WebSocket] = set()
        self.connection_meta: Dict[WebSocket, Dict[str, str]] = {}
        self._lock: Optional[asyncio.Lock] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._broker: Optional[RealtimeBroker] = broker

    @property
    def broker(self) -> RealtimeBroker:
        if self._broker is None:
            self._broker = create_realtime_broker()
        return self._broker

    def set_broker(self, broker: RealtimeBroker) -> None:
        self._broker = broker

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._lock = asyncio.Lock()
        try:
            self.broker.start_listener(loop, self._deliver_local)
        except Exception as exc:
            logger.debug("[RealTime] Listener broker tidak dijalankan: %r", exc)

    async def shutdown(self) -> None:
        for conn in list(self.active_connections):
            try:
                await conn.close(code=1001)
            except Exception:
                pass
        if self._lock:
            async with self._lock:
                self.active_connections.clear()
                self.connection_meta.clear()
        else:
            self.active_connections.clear()
            self.connection_meta.clear()
        if self._broker is not None:
            await self._broker.stop()

    async def connect(self, websocket: WebSocket, tier: str = "public", client_ip: str = "127.0.0.1") -> bool:
        same_ip = sum(1 for m in self.connection_meta.values() if m.get("ip") == client_ip)
        if same_ip >= self.MAX_CONNECTIONS_PER_IP:
            try:
                await websocket.close(code=1008)
            except Exception:
                pass
            return False
        await websocket.accept()
        if self._lock:
            async with self._lock:
                self.active_connections.add(websocket)
                self.connection_meta[websocket] = {"tier": tier or "public", "ip": client_ip or "127.0.0.1"}
        else:
            self.active_connections.add(websocket)
            self.connection_meta[websocket] = {"tier": tier or "public", "ip": client_ip or "127.0.0.1"}
        try:
            await websocket.send_text(json.dumps({
                "event": "connected",
                "data": {
                    "status": True,
                    "tier": tier or "public",
                    "message": "Sistem Real-Time PLN TDC Aktif & Terhubung",
                    "total_clients": len(self.active_connections),
                },
            }))
        except Exception:
            pass
        return True

    async def disconnect(self, websocket: WebSocket) -> None:
        if self._lock:
            async with self._lock:
                self.active_connections.discard(websocket)
                self.connection_meta.pop(websocket, None)
        else:
            self.active_connections.discard(websocket)
            self.connection_meta.pop(websocket, None)

    async def _deliver_local(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
        if not self.active_connections:
            return
        now_ts = asyncio.get_running_loop().time()
        full_payload = json.dumps({
            "event": event_type,
            "data": data or {},
            "timestamp": now_ts,
        })
        sanitized_payload = json.dumps({
            "event": event_type,
            "data": {"refresh": True},
            "timestamp": now_ts,
        })
        dead: Set[WebSocket] = set()
        for conn in list(self.active_connections):
            tier = (self.connection_meta.get(conn) or {}).get("tier", "public")
            if event_type in self.PRIVILEGED_EVENTS and tier != "privileged":
                continue
            payload = full_payload if tier == "privileged" else sanitized_payload
            try:
                await conn.send_text(payload)
            except Exception:
                dead.add(conn)
        if dead:
            if self._lock:
                async with self._lock:
                    self.active_connections.difference_update(dead)
                    for d in dead:
                        self.connection_meta.pop(d, None)
            else:
                self.active_connections.difference_update(dead)
                for d in dead:
                    self.connection_meta.pop(d, None)

    async def broadcast(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
        await self.broker.publish(event_type, data or {}, self._deliver_local)

    def broadcast_sync(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
        if not self.active_connections and self.broker.name == "in_memory":
            return
        target_loop = self._loop
        if target_loop is None:
            try:
                target_loop = asyncio.get_running_loop()
            except RuntimeError:
                pass
        if target_loop and target_loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(event_type, data), target_loop)
        else:
            try:
                asyncio.run(self.broadcast(event_type, data))
            except Exception as exc:
                logger.warning(f"[RealTime] Gagal broadcast sinkron: {exc}")

    def get_client_count(self) -> int:
        return len(self.active_connections)


realtime_manager = RealtimeManager()


# Mempublikasikan event realtime ke seluruh klien WebSocket dari konteks fungsi sinkron
def broadcast_event(event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
    if not realtime_manager.active_connections and realtime_manager.broker.name == "in_memory":
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(realtime_manager.broadcast(event_type, data))
    except RuntimeError:
        realtime_manager.broadcast_sync(event_type, data)
