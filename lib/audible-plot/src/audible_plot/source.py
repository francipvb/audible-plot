# pyright: strict
from __future__ import annotations

import abc
import asyncio
import contextlib
import inspect
import logging
from collections.abc import (
    AsyncIterable,
    AsyncIterator,
    Awaitable,
    Callable,
    Hashable,
    Iterable,
    Sequence,
)
from copy import deepcopy
from dataclasses import dataclass
from types import TracebackType
from typing import TYPE_CHECKING, cast, final, no_type_check

import aioreactive
from asgiref.sync import sync_to_async
from expression.system import AsyncAnonymousDisposable, AsyncDisposable

from .typing import DataRow

log = logging.getLogger(__name__)

type RowCallback[T] = Callable[[T], None]
type AsyncRowCallback[T] = Callable[[T], Awaitable[None]]
type _RowCallback[T] = RowCallback[T] | AsyncRowCallback[T]

type DataCallback[T] = Callable[[Sequence[T]], None]
type AsyncDataCallback[T] = Callable[[Sequence[T]], Awaitable[None]]
type _DataCallback[T] = DataCallback[T] | AsyncDataCallback[T]

type RowMapper[T, R] = Callable[[T], R]
type AsyncRowMapper[T, R] = Callable[[T], Awaitable[R]]
type _RowMapper[T, R] = AsyncRowMapper[T, R] | RowMapper[T, R]

type DataMapper[T, R] = Callable[[Sequence[T]], Sequence[R]]
type AsyncDataMapper[T, R] = Callable[[Sequence[T]], Awaitable[Sequence[R]]]
type _DataMapper[T, R] = AsyncDataMapper[T, R] | DataMapper[T, R]

type _InitialData[T] = (
    Sequence[T] | Callable[[], Sequence[T]] | Callable[[], Awaitable[Sequence[T]]]
)


class DataListener[T](abc.ABC):
    """Interfaz para representar un listener de datos que puede ser notificado de nuevas filas."""

    @abc.abstractmethod
    async def on_new_row(self, row: T) -> None:  # pragma: no cover
        """Notifica al listener de una nueva fila de datos."""
        raise NotImplementedError

    async def on_new_data(self, data: Sequence[T]) -> None:
        """Notifica al listener de un nuevo DataFrame completo."""

    async def on_stop(self) -> None:
        """Notifica al listener que la fuente de datos se ha detenido."""

    async def on_start(self) -> None:
        """Notifica al listener que la fuente de datos se ha iniciado."""


class DataListenerContainer[T](DataListener[T]):
    """Contenedor para manejar múltiples listeners de datos."""

    def __init__(
        self,
        *,
        concurrent: bool = False,
        locked: bool = False,
    ) -> None:
        super().__init__()
        self._concurrent = concurrent
        self._locked = locked
        self._listeners: dict[Hashable, DataListener[T]] = {}
        self._lock = asyncio.Lock()

    async def _subscribe(
        self, listener: DataListener[T], sub_id: Hashable
    ) -> AsyncDisposable:
        """Agrega un nuevo listener al contenedor."""
        async with self._lock:
            if sub_id not in self._listeners:
                self._listeners[sub_id] = listener

        async def dispose():
            async with self._lock:
                if sub_id in self._listeners:
                    self._listeners.pop(sub_id, None)

        return AsyncAnonymousDisposable(dispose)

    async def subscribe(self, listener: DataListener[T]) -> AsyncDisposable:
        """Agrega un nuevo listener al contenedor."""
        sub_id = id(listener)
        return await self._subscribe(listener, sub_id)

    async def on_new_row(self, row: T) -> None:
        if self._locked:
            cm = self._lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                async with asyncio.TaskGroup() as tg:
                    for listener in self._listeners.values():
                        tg.create_task(listener.on_new_row(row))
            else:
                for listener in self._listeners.values():
                    await listener.on_new_row(row)

    async def on_new_data(self, data: Sequence[T]) -> None:
        if self._locked:
            cm = self._lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                async with asyncio.TaskGroup() as tg:
                    for listener in self._listeners.values():
                        tg.create_task(listener.on_new_data(data))
            else:
                for listener in self._listeners.values():
                    await listener.on_new_data(data)

    async def on_stop(self) -> None:
        if self._locked:
            cm = self._lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                async with asyncio.TaskGroup() as tg:
                    for listener in self._listeners.values():
                        tg.create_task(listener.on_stop())
            else:
                for listener in self._listeners.values():
                    await listener.on_stop()

    async def on_start(self) -> None:
        if self._locked:
            cm = self._lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                async with asyncio.TaskGroup() as tg:
                    for listener in self._listeners.values():
                        tg.create_task(listener.on_start())
            else:
                for listener in self._listeners.values():
                    await listener.on_start()


@dataclass(kw_only=True, frozen=True, slots=True)
class AnonymousDataListener[T](DataListener[T]):
    """Representa una suscripción a una fuente de datos."""

    new_row: _RowCallback[T]
    new_data: _DataCallback[T] | None = None
    stop_callback: Callable[[], Awaitable[None] | None] | None = None
    start_callback: Callable[[], Awaitable[None] | None] | None = None

    async def on_new_row(self, row: T) -> None:
        if inspect.iscoroutinefunction(self.new_row):
            await self.new_row(row)  # type: ignore
        else:
            await sync_to_async(self.new_row)(row)  # type: ignore

    async def on_new_data(self, data: Sequence[T]) -> None:
        if self.new_data is not None:
            if inspect.iscoroutinefunction(self.new_data):
                await self.new_data(data)  # type: ignore
            else:
                await sync_to_async(self.new_data)(data)  # type: ignore

    async def on_stop(self) -> None:
        if self.stop_callback is not None:
            if inspect.iscoroutinefunction(self.stop_callback):
                await self.stop_callback()  # type: ignore
            else:
                await sync_to_async(self.stop_callback)()  # type: ignore

    async def on_start(self) -> None:
        if self.start_callback is not None:
            if inspect.iscoroutinefunction(self.start_callback):
                await self.start_callback()  # type: ignore
            else:
                await sync_to_async(self.start_callback)()  # type: ignore


class DataSourceError(Exception):
    """Excepción personalizada para errores relacionados con la fuente de datos."""


class DataNotReadyError(DataSourceError):
    """Excepción personalizada para indicar que los datos no están listos."""


class DataSourceAlreadyStartedError(DataSourceError):
    """Excepción personalizada para indicar que la fuente de datos ya está iniciada."""


class DataSourceAlreadyStoppedError(DataSourceError):
    """Excepción personalizada para indicar que la fuente de datos ya está detenida."""


class InvalidPushCall(DataSourceError):
    """Arrojada cuando se llama a push de manera incorrecta."""


class DataSource[T](AsyncIterable[T], abc.ABC):
    """Interfaz para representar una fuente de datos en una gráfica audible."""

    def __init__(self):
        super().__init__()
        self._listeners = self.get_listener_container()

    def get_listener_container(self) -> DataListenerContainer[T]:
        """Devuelve el contenedor de listeners asociado a esta fuente de datos."""
        return DataListenerContainer(concurrent=False)

    @property
    @abc.abstractmethod
    def data(self) -> Sequence[T]:  # pragma: no cover
        """Devuelve los datos actuales de la fuente.

        Arroja DataNotReadyError si los datos no están listos para ser accedidos.
        """
        raise NotImplementedError

    async def subscribe(
        self,
        new_row: DataListener[T] | _RowCallback[T],
        new_data: _DataCallback[T] | None = None,
        stop_callback: Callable[[], Awaitable[None] | None] | None = None,
        start_callback: Callable[[], Awaitable[None] | None] | None = None,
    ) -> AsyncDisposable:
        """Registra un callback para ser llamado cuando se agregue una nueva fila de datos."""
        if callable(new_row):
            listener = AnonymousDataListener(
                new_row=new_row,
                new_data=new_data,
                stop_callback=stop_callback,
                start_callback=start_callback,
            )
            return await self._listeners.subscribe(listener)
        return await self._listeners.subscribe(new_row)

    @abc.abstractmethod
    async def start(self) -> None:  # pragma: no cover
        """Inicia la fuente de datos.

        Arroja DataSourceAlreadyStartedError si la fuente de datos ya está iniciada.
        """
        raise NotImplementedError

    @abc.abstractmethod
    async def stop(self) -> None:  # pragma: no cover
        """Detiene la fuente de datos.

        Arroja DataSourceAlreadyStoppedError si la fuente de datos ya está detenida.
        """
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def is_running(self) -> bool:  # pragma: no cover
        """Indica si la fuente de datos está actualmente en ejecución."""
        raise NotImplementedError

    if TYPE_CHECKING:  # pragma: no cover

        def __aiter__(self) -> AsyncIterator[T]: ...
    else:

        async def __aiter__(self):
            queue: asyncio.Queue[DataRow] = asyncio.Queue()

            async with await self.subscribe(queue.put):
                try:
                    for row in self.data:
                        await queue.put(row)
                except DataNotReadyError:
                    pass

                while True:
                    row = await queue.get()
                    try:
                        yield row
                    except GeneratorExit:
                        break
                    finally:
                        queue.task_done()

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.stop()

    def map_rows[R](self, mapper: _RowMapper[T, R]) -> DataSource[R]:
        """Devuelve una nueva fuente de datos que aplica un mapeo a cada fila."""
        return RowMappedDataSource(self, mapper)

    def map_data[R](self, mapper: _DataMapper[T, R]) -> DataSource[R]:
        """Devuelve una nueva fuente de datos que aplica un mapeo al DataFrame completo."""
        return DataMappedDataSource(self, mapper)

    def window(self, window_size: int) -> DataSource[T]:
        """Devuelve una nueva fuente de datos que mantiene una ventana deslizante de las últimas filas."""
        return DataSourceWindow(self, window_size)

    @property
    def log(self):
        return log.getChild(type(self).__qualname__)


class DataSourceBase[T](DataSource[T]):
    def __init__(self):
        super().__init__()
        self._raw_data: list[T] = []
        self._started = asyncio.Event()
        self._stopped = asyncio.Event()
        self._lock = asyncio.Lock()

    async def on_start(self) -> None:
        pass

    async def on_stop(self) -> None:
        pass

    @property
    def is_running(self):
        return self._started.is_set() and not self._stopped.is_set()

    @final
    async def start(self):
        async with self._lock:
            if self.is_running:
                raise DataSourceAlreadyStartedError("Data source is already running.")
            await self.on_start()
            self._started.set()
            self._stopped.clear()

        await self._listeners.on_start()

    async def stop(self):
        async with self._lock:
            if self._stopped.is_set():
                raise DataSourceAlreadyStoppedError("Data source was already stopped.")
            await self.on_stop()
            self._stopped.set()

        await self._listeners.on_stop()

    @property
    def data(self):
        return deepcopy(self._raw_data)

    async def _push_row(self, row: T) -> None:
        async with self._lock:
            self._raw_data.append(row)

        await self._listeners.on_new_data(self.data)
        await self._listeners.on_new_row(row)


class IterableDataSource[T](DataSource[T]):
    def __init__(
        self,
        iterable: Iterable[T] | AsyncIterable[T] | aioreactive.AsyncObservable[T],
        initial_data: _InitialData[T] | None = None,
    ):
        match iterable:
            case Iterable():
                observable = aioreactive.from_iterable(iterable)
            case AsyncIterable():
                observable = aioreactive.from_async_iterable(iterable)
            case aioreactive.AsyncObservable():
                observable = iterable
            case _:
                raise TypeError("Invalid observable type.")

        super().__init__()

        self._observable = observable
        self._initial_data = initial_data

        # Operational attributes:
        self._data: list[T] | None = None
        self._subscription: AsyncDisposable | None = None
        self._lock = asyncio.Lock()

    @property
    def data(self) -> Sequence[T]:
        if self._data is None:
            raise DataNotReadyError("Data is not yet ready.")
        return deepcopy(self._data)

    async def start(self):
        async def send(row: T):
            await self._push_row(row)

        async def throw(ex: Exception):
            raise DataSourceError("Error on source observable.") from ex

        async def close():
            await self.stop()

        async with self._lock:
            data = await self._load_initial_data()
            if data is not None:
                self.log.debug("Loaded %d rows from initial data", len(data))
                self._data = data
            else:
                self._data = []

            self._subscription = await self._observable.subscribe_async(
                send=send,
                throw=throw,
                close=close,
            )

        await self._listeners.on_start()
        if self.data:
            await self._listeners.on_new_data(self.data)

    @no_type_check
    async def _load_initial_data(self) -> list[T] | None:
        self.log.debug("Loading initial data.")
        data = None
        match self._initial_data:
            case None:
                return None
            case Callable() as f if inspect.iscoroutinefunction(f):
                data = await f()
            case Callable() as f if not inspect.iscoroutinefunction(f):
                data = await sync_to_async(f)()

        match data:
            case list() | tuple() | set():
                return list(data)
            case _:
                raise TypeError("Initial data is not of a valid type.")

    async def _push_row(self, row: T) -> None:
        async with self._lock:
            assert self._data is not None
            self.log.debug("New row from iterable, pushing to the data container.")
            self._data.append(row)

        await self._listeners.on_new_data(self.data)
        await self._listeners.on_new_row(row)
        self.log.debug("Data saved to the container.")

    async def stop(self):
        assert self._subscription is not None
        async with self._lock:
            self.log.debug("Stopping iterable data source.")
            await self._subscription.dispose_async()
            self._subscription = None
        await self._listeners.on_stop()
        self.log.debug("Iterable data source stopped.")

    @property
    def is_running(self):
        return self._subscription is not None


class RowMappedDataSource[T, R](DataListener[T], DataSourceBase[R]):
    def __init__(self, source: DataSource[T], mapper: _RowMapper[T, R]) -> None:
        super().__init__()
        self._source = source
        self._mapper = mapper
        self._subscription: AsyncDisposable | None = None

    async def on_start(self):
        await super().on_start()
        self._subscription = await self._source.subscribe(self)
        await self._source.start()

    async def on_stop(self):
        await super().on_stop()
        assert self._subscription is not None
        await self._source.stop()
        await self._subscription.dispose_async()

    async def on_new_row(self, row: T) -> None:
        mapped_row = await self._map_row(row)
        return await self._push_row(mapped_row)

    async def _map_row(self, row: T) -> R:
        if not inspect.iscoroutinefunction(self._mapper):
            return await sync_to_async(self._mapper)(row)  # type: ignore
        return await self._mapper(row)


class DataMappedDataSource[T, R](DataSource[R]):
    def __init__(self, source: DataSource[T], mapper: _DataMapper[T, R]):
        super().__init__()
        self._source = source
        self._mapper = mapper
        self._subscription: AsyncDisposable | None = None
        self._lock = asyncio.Lock()
        self._data = None

    async def start(self) -> None:
        async with self._lock:
            self.log.debug("Starting data mapped data source.")
            self._subscription = await self._source.subscribe(
                new_row=self._on_new_row,
                new_data=self._on_new_data,
                start_callback=self._on_start,
                stop_callback=self._on_stop,
            )
        await self._source.start()
        self.log.debug("Started successfully.")

    async def stop(self):
        assert self._subscription is not None
        if self._source.is_running:
            await self._source.stop()
        async with self._lock:
            self.log.debug("Stopping data source.")
            try:
                await self._subscription.dispose_async()
                self._subscription = None
            except Exception:
                self.log.exception("Error when stopping.")
            finally:
                self._subscription = None

    async def _on_new_data(self, data: Sequence[T]) -> None:
        async with self._lock:
            self.log.debug("Mapping new data...")
            self._data = await self.build_data(data)

        await self._listeners.on_new_data(self.data)
        self.log.debug("Data mapping succeeded.")

    @property
    def is_running(self):
        return self._subscription is not None

    @property
    def data(self) -> Sequence[R]:
        if self._data is None:
            raise DataNotReadyError("Data is not ready yet.")
        return deepcopy(self._data)

    async def build_data(self, data: Sequence[T]) -> Sequence[R]:
        mapper = self._mapper
        if not inspect.iscoroutinefunction(mapper):
            mapper = sync_to_async(mapper)

        return cast(Sequence[R], await mapper(data))

    async def _on_new_row(self, row: T):
        if len(self.data) > 0:
            await self._listeners.on_new_row(self.data[-1])

    async def _on_start(self):
        await self._listeners.on_start()

    async def _on_stop(self):
        if self.is_running:
            await self.stop()
        await self._listeners.on_stop()


class DataSourceWindow[T](DataListener[T], DataSource[T]):
    def __init__(
        self,
        source: DataSource[T],
        window_size: int,
    ):
        super().__init__()
        self._source = source
        self._window_size = window_size
        self._subscription = None
        self._lock = asyncio.Lock()
        self._data = None

    async def start(self):
        assert self._subscription is None
        async with self._lock:
            self.log.debug("Starting window source.")
            self._subscription = await self._source.subscribe(self)

        await self._source.start()

        self.log.debug("Window started.")

    async def stop(self):
        assert self._subscription is not None
        async with self._lock:
            self.log.debug("Stopping data source window.")
            await self._source.stop()

            await self._subscription.dispose_async()
            self._subscription = None

        self.log.debug("Data source window stopped.")

    @property
    def is_running(self):
        return self._subscription is not None

    async def on_new_row(self, row: T) -> None:
        self.log.debug("New row from data source, sending to listeners.")
        await self._listeners.on_new_row(row)
        self.log.debug("Data row sent.")

    async def on_new_data(self, data: Sequence[T]):
        async with self._lock:
            self.log.debug("New data from source, sending to listeners.")
            self._data = self._build_data(data)

        await self._listeners.on_new_data(self.data)
        self.log.debug("Data sent.")

    def _build_data(self, data: Sequence[T]) -> Sequence[T]:
        return deepcopy(data[-self._window_size :])

    @property
    def data(self) -> Sequence[T]:
        if self._data is None:
            raise DataNotReadyError("Data is not ready yet.")
        return deepcopy(self._data)

    async def on_stop(self):
        return await self._listeners.on_stop()

    async def on_start(self):
        return await self._listeners.on_start()
