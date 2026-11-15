"""
Real-Time Event Engine & WebSocket Dispatcher (Unified Serverless-Safe)
Mendukung WebSocket native untuk deployment persistent (uvicorn/VPS/lokal)
dan fail-safe no-op untuk stateless serverless (Vercel, di mana frontend menggunakan adaptive polling).
"""

import asyncio
import json
import logging
from typing import Set, Dict, Any, Optional
from fastapi import WebSocket

logger = logging.getLogger("tdc.realtime")
logger.setLevel(logging.INFO)


class RealtimeManager:
    """Mengelola koneksi WebSocket aktif dan broadcast event ke client."""

    MAX_CONNECTIONS_PER_IP = 15
    PRIVILEGED_EVENTS = {
        "backup_updated",
        "settings_updated",
        "users_updated",
        "audit_updated",
        "email_sent",
        "employee_updated",
    }

    def __init__(self) -> None:
        self.active_connections: Set[WebSocket] = set()
        self.connection_meta: Dict[WebSocket, Dict[str, str]] = {}
        self._lock: Optional[asyncio.Lock] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._lock = asyncio.Lock()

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

    async def broadcast(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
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

    def broadcast_sync(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
        if not self.active_connections:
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


def broadcast_event(event_type: str, data: Optional[Dict[str, Any]] = None) -> None:
    if not realtime_manager.active_connections:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(realtime_manager.broadcast(event_type, data))
    except RuntimeError:
        realtime_manager.broadcast_sync(event_type, data)
