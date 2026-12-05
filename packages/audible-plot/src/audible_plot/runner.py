# pyright: strict

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine, Sequence
from concurrent.futures import Future
from typing import Any

from expression.system import AsyncDisposable, Disposable

from .source import DataListener, DataListenerContainer, DataSource


class RunnerError(Exception):
    pass


class EngineNotStartedError(RunnerError):
    pass


class EngineAlreadyStartedError(RunnerError):
    pass


class DataSourceRunner[T](DataListener[T]):
    """Run an asyncio event loop in a thread to handle asynchronous tasks."""

    def __init__(
        self,
        source: DataSource[T],
        *,
        debug: bool = False,
    ) -> None:
        super().__init__()
        self._debug = debug
        self._loop: asyncio.AbstractEventLoop | None = None
        self._started = threading.Event()
        self._lifecycle_lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._session_started = False
        self._generation: object | None = None
        self._source = source
        self._subscription: AsyncDisposable | None = None
        self._data_lock: asyncio.Lock
        self._listeners: DataListenerContainer[T]
        self._subscriptions: dict[int, tuple[DataListener[T], AsyncDisposable]]
        self._data: list[T]
        self._has_data: bool
        self._source_started: bool
        self._finished: bool

    def _handle_exception(
        self, loop: asyncio.AbstractEventLoop, context: dict[str, Any]
    ) -> None:
        loop.default_exception_handler(context)

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.set_debug(self._debug)
        self._loop.set_exception_handler(self._handle_exception)
        self._started.set()
        self._loop.run_forever()

    def _ensure_loop(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._started.wait()
        try:
            self._run_in_loop(self._initialize()).result()
        except BaseException:
            self._shutdown_loop()
            raise
        self._generation = object()

    def _shutdown_loop(self) -> None:
        loop = self._get_loop()
        loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join()
        loop.close()
        self._loop = None
        self._thread = None
        self._generation = None
        self._session_started = False
        self._started.clear()

    @property
    def is_open(self) -> bool:
        with self._lifecycle_lock:
            return self._loop is not None

    def stop(self) -> None:
        with self._lifecycle_lock:
            self._get_loop()
            try:
                self._run_in_loop(self._stop_data_source()).result()
            finally:
                self._shutdown_loop()

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._session_started:
                raise EngineAlreadyStartedError("Engine has already been started.")
            self._ensure_loop()
            try:
                self._run_in_loop(self._start_data_source()).result()
            except BaseException:
                self.stop()
                raise
            self._session_started = True

    def _get_loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            raise EngineNotStartedError("Engine has not been started.")
        return self._loop

    def _run_in_loop[R](self, coro: Coroutine[Any, Any, R]) -> Future[R]:
        loop = self._get_loop()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future

    async def _initialize(self) -> None:
        self._data_lock = asyncio.Lock()
        self._listeners = DataListenerContainer[T]()
        self._subscriptions = {}
        self._data = []
        self._has_data = False
        self._source_started = False
        self._finished = False

    async def _start_data_source(self) -> None:
        self._subscription = await self._source.subscribe(self)
        if not self._source.is_running:
            await self._source.start()

    async def _stop_data_source(self) -> None:
        try:
            await self._close_listeners()
        finally:
            try:
                if self._subscription is not None and self._source.is_running:
                    await self._source.stop()
            finally:
                if self._subscription is not None:
                    await self._subscription.dispose_async()
                    self._subscription = None

    async def on_new_data(self, data: Sequence[T]) -> None:
        async with self._data_lock:
            if not self._finished:
                self._data = list(data)
                self._has_data = True
                await self._listeners.on_new_data(self._data.copy())

    async def on_new_row(self, row: T) -> None:
        async with self._data_lock:
            if not self._finished:
                self._data.append(row)
                self._has_data = True
                await self._listeners.on_new_row(row)

    async def on_start(self) -> None:
        async with self._data_lock:
            if not self._source_started and not self._finished:
                self._source_started = True
                await self._listeners.on_start()

    async def on_stop(self) -> None:
        await self._finish()

    async def _finish(self) -> None:
        async with self._data_lock:
            if not self._finished:
                self._finished = True
                await self._listeners.on_stop()

    async def _close_listeners(self) -> None:
        try:
            await self._finish()
        finally:
            async with self._data_lock:
                subscriptions = tuple(self._subscriptions.values())
                self._subscriptions.clear()
                for _, subscription in subscriptions:
                    await subscription.dispose_async()

    async def _connect(self, listener: DataListener[T]) -> AsyncDisposable:
        async with self._data_lock:
            if id(listener) in self._subscriptions:
                raise ValueError("Listener is already subscribed.")
            if self._source_started:
                await listener.on_start()
            if self._has_data:
                await listener.on_new_data(self._data.copy())
            if self._finished:
                await listener.on_stop()
            subscription = await self._listeners.subscribe(listener)
            self._subscriptions[id(listener)] = (listener, subscription)
            return subscription

    async def _disconnect(self, key: int, subscription: AsyncDisposable) -> None:
        async with self._data_lock:
            registered = self._subscriptions.get(key)
            if registered is not None and registered[1] is subscription:
                listener, _ = self._subscriptions.pop(key)
                await subscription.dispose_async()
                if not self._finished:
                    await listener.on_stop()

    async def _listener_count(self) -> int:
        async with self._data_lock:
            return len(self._subscriptions)

    @property
    def listener_count(self) -> int:
        with self._lifecycle_lock:
            if self._loop is None:
                return 0
            return self._run_in_loop(self._listener_count()).result()

    def _disposable(
        self, key: int, subscription: AsyncDisposable, generation: object
    ) -> Disposable:
        def dispose() -> None:
            with self._lifecycle_lock:
                if self._generation is not generation:
                    return
                try:
                    self._run_in_loop(self._disconnect(key, subscription)).result()
                finally:
                    if not self._session_started and self.listener_count == 0:
                        self.stop()

        return Disposable.create(dispose)

    def subscribe(self, listener: DataListener[T]) -> Disposable:
        with self._lifecycle_lock:
            opened_here = self._loop is None
            self._ensure_loop()
            try:
                subscription = self._run_in_loop(self._connect(listener)).result()
            except BaseException:
                if opened_here:
                    self.stop()
                raise
            assert self._generation is not None
            return self._disposable(id(listener), subscription, self._generation)
