# pyright: strict

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from concurrent.futures import Future
from typing import Any

from expression.system import AsyncDisposable, Disposable

from .source import DataListener, DataSource


class RunnerError(Exception):
    pass


class EngineNotStartedError(RunnerError):
    pass


class EngineAlreadyStartedError(RunnerError):
    pass


class DataSourceRunner[T]:
    """Hilo que ejecuta un bucle de eventos asyncio para manejar tareas asíncronas."""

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
        self._thread: threading.Thread | None = None
        self._source = source
        self._subscription: AsyncDisposable | None = None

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

    def stop(self) -> None:
        loop = self._get_loop()
        try:
            self._run_in_loop(self._stop_data_source()).result()
        finally:
            loop.call_soon_threadsafe(loop.stop)
            if self._thread is not None:
                self._thread.join()
            loop.close()
            self._loop = None

    def start(self, listener: DataListener[T] | None = None) -> None:
        if self._thread is not None:
            raise EngineAlreadyStartedError("Engine has already been started.")
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._started.wait()
        try:
            self._run_in_loop(self._start_data_source(listener)).result()
        except BaseException:
            loop = self._get_loop()
            loop.call_soon_threadsafe(loop.stop)
            self._thread.join()
            loop.close()
            self._loop = None
            raise

    def _get_loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            raise EngineNotStartedError("Engine has not been started.")
        return self._loop

    def _run_in_loop[R](self, coro: Coroutine[Any, Any, R]) -> Future[R]:
        loop = self._get_loop()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future

    async def _start_data_source(self, listener: DataListener[T] | None) -> None:
        try:
            if listener is not None:
                self._subscription = await self._source.subscribe(listener)
            if not self._source.is_running:
                await self._source.start()
        except BaseException:
            if self._subscription is not None:
                await self._subscription.dispose_async()
                self._subscription = None
            raise

    async def _stop_data_source(self) -> None:
        try:
            if self._source.is_running:
                await self._source.stop()
        finally:
            if self._subscription is not None:
                await self._subscription.dispose_async()
                self._subscription = None

    def subscribe(self, listener: DataListener[T]) -> Disposable:
        self._get_loop()
        sub = self._run_in_loop(self._source.subscribe(listener)).result()

        def dispose() -> None:
            self._get_loop()
            self._run_in_loop(sub.dispose_async()).result()

        return Disposable.create(dispose)
