"""Concurrency-safe task and WebSocket session registry."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket


@dataclass(slots=True)
class TaskState:
    task_id: str
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    subscribers: set[WebSocket] = field(default_factory=set)
    worker: asyncio.Task[Any] | None = None


class TaskRegistry:
    def __init__(self) -> None:
        self._tasks: dict[str, TaskState] = {}
        self._lock = asyncio.Lock()

    async def create(self, task_id: str | None = None) -> TaskState:
        state = TaskState(task_id=task_id or f"task-{uuid.uuid4().hex}")
        async with self._lock:
            if state.task_id in self._tasks:
                raise ValueError(f"Task already exists: {state.task_id}")
            self._tasks[state.task_id] = state
        return state

    async def get(self, task_id: str) -> TaskState | None:
        async with self._lock:
            return self._tasks.get(task_id)

    async def set_worker(self, task_id: str, worker: asyncio.Task[Any]) -> None:
        async with self._lock:
            if state := self._tasks.get(task_id):
                state.worker = worker

    async def subscribe(self, task_id: str, websocket: WebSocket) -> bool:
        async with self._lock:
            state = self._tasks.get(task_id)
            if not state:
                return False
            state.subscribers.add(websocket)
            return True

    async def unsubscribe(self, task_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            if state := self._tasks.get(task_id):
                state.subscribers.discard(websocket)

    async def cancel(self, task_id: str) -> bool:
        async with self._lock:
            state = self._tasks.get(task_id)
            if not state:
                return False
            state.cancel_event.set()
            return True

    async def broadcast(self, task_id: str, message: dict[str, Any]) -> None:
        async with self._lock:
            state = self._tasks.get(task_id)
            subscribers = list(state.subscribers) if state else []
        dead: list[WebSocket] = []
        payload = {"task_id": task_id, **message}
        for websocket in subscribers:
            try:
                await websocket.send_json(payload)
            except Exception:
                dead.append(websocket)
        if dead:
            async with self._lock:
                if state := self._tasks.get(task_id):
                    for websocket in dead:
                        state.subscribers.discard(websocket)

    async def finish(self, task_id: str) -> None:
        async with self._lock:
            self._tasks.pop(task_id, None)

    async def active_ids(self) -> list[str]:
        async with self._lock:
            return sorted(self._tasks)


registry = TaskRegistry()
