# pyright: strict
from __future__ import annotations

import abc
import asyncio
import contextlib
import inspect
import typing
from collections.abc import (
    AsyncGenerator,
    AsyncIterable,
    AsyncIterator,
    Awaitable,
    Callable,
    Coroutine,
    Generator,
    Hashable,
    Iterable,
    Mapping,
    Sequence,
    Set,
)
from copy import deepcopy
from dataclasses import dataclass
from types import TracebackType

from asgiref.sync import sync_to_async
from expression.system import AsyncDisposable

from .typing import DataRow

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

class DataListener[T](abc.ABC):
    """Interface for a data listener that can be notified of new rows."""

    @abc.abstractmethod
    async def on_new_row(self, row: T) -> None:  # pragma: no cover
        """Notify the listener of a new data row."""
        raise NotImplementedError

    async def on_new_data(self, data: Sequence[T]) -> None:
        """Notify the listener of a new complete data snapshot."""

    async def on_stop(self) -> None:
        """Notify the listener that the data source has stopped."""

    async def on_start(self) -> None:
        """Notify the listener that the data source has started."""


class DataListenerContainer[T](DataListener[T]):
    """Container for managing multiple data listeners."""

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
        self._dispatch_lock = asyncio.Lock()

    async def _subscribe(
        self, listener: DataListener[T], sub_id: Hashable
    ) -> AsyncDisposable:
        """Add a listener to the container."""
        async with self._lock:
            if sub_id not in self._listeners:
                self._listeners[sub_id] = listener

        async def dispose():
            async with self._lock:
                if sub_id in self._listeners:
                    self._listeners.pop(sub_id, None)

        return AsyncDisposable.create(dispose)

    async def subscribe(self, listener: DataListener[T]) -> AsyncDisposable:
        """Add a listener to the container."""
        sub_id = id(listener)
        return await self._subscribe(listener, sub_id)

    async def on_new_row(self, row: T) -> None:
        async def new_row(listener: DataListener[T]):
            await listener.on_new_row(row)

        if self._locked:
            cm = self._dispatch_lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                await self._run_concurrently(new_row)
            else:
                await self._run_sequentially(new_row)

    async def on_new_data(self, data: Sequence[T]) -> None:
        async def new_data(listener: DataListener[T]):
            await listener.on_new_data(data)

        if self._locked:
            cm = self._dispatch_lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                await self._run_concurrently(new_data)
            else:
                await self._run_sequentially(new_data)

    async def on_stop(self) -> None:
        async def on_stop(listener: DataListener[T]):
            await listener.on_stop()

        if self._locked:
            cm = self._dispatch_lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                await self._run_sequentially(on_stop)
            else:
                await self._run_sequentially(on_stop)

    async def on_start(self) -> None:
        async def on_start(listener: DataListener[T]):
            await listener.on_start()

        if self._locked:
            cm = self._dispatch_lock
        else:
            cm = contextlib.nullcontext()
        async with cm:
            if self._concurrent:
                await self._run_concurrently(on_start)
            else:
                await self._run_sequentially(on_start)

    async def _run_concurrently(
        self, func: Callable[[DataListener[T]], Coroutine[typing.Any, typing.Any, None]]
    ) -> None:
        async with self._lock:
            listeners = tuple(self._listeners.values())
        async with asyncio.TaskGroup() as tg:
            for listener in listeners:
                tg.create_task(func(listener))

    async def _run_sequentially(
        self, func: Callable[[DataListener[T]], Coroutine[typing.Any, typing.Any, None]]
    ) -> None:
        async with self._lock:
            listeners = tuple(self._listeners.values())
        for listener in listeners:
            await func(listener)


@dataclass(kw_only=True, frozen=True, slots=True)
class AnonymousDataListener[T](DataListener[T]):
    """Represent a subscription to a data source."""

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
    """Base exception for data source errors."""


class DataNotReadyError(DataSourceError):
    """Raised when data is not ready."""


class DataSourceAlreadyStartedError(DataSourceError):
    """Raised when the data source is already started."""


class DataSourceAlreadyStoppedError(DataSourceError):
    """Raised when the data source is already stopped."""


class InvalidPushCall(DataSourceError):
    """Raised when push is called incorrectly."""


class DataSource[T](AsyncIterable[T], abc.ABC):
    """Interface for a data source in an audible chart."""

    def __init__(self):
        super().__init__()
        self._listeners = self.get_listener_container()

    def get_listener_container(self) -> DataListenerContainer[T]:
        """Return the listener container associated with this data source."""
        return DataListenerContainer(concurrent=True, locked=True)

    @property
    @abc.abstractmethod
    def data(self) -> Sequence[T]:  # pragma: no cover
        """Return the current source data.

        Raise DataNotReadyError if the data is not ready to be accessed.
        """
        raise NotImplementedError

    async def subscribe(
        self,
        new_row: DataListener[T] | _RowCallback[T],
        new_data: _DataCallback[T] | None = None,
        stop_callback: Callable[[], Awaitable[None] | None] | None = None,
        start_callback: Callable[[], Awaitable[None] | None] | None = None,
    ) -> AsyncDisposable:
        """Register a callback to be called when a new data row is added."""
        if isinstance(new_row, DataListener):
            listener = typing.cast(DataListener[T], new_row)
        else:
            listener = AnonymousDataListener(
                new_row=new_row,
                new_data=new_data,
                stop_callback=stop_callback,
                start_callback=start_callback,
            )

        subscription = await self._listeners.subscribe(listener)
        try:
            if self.is_running:
                await listener.on_start()
                await listener.on_new_data(self.data)
        except BaseException:
            await subscription.dispose_async()
            raise
        return subscription

    @abc.abstractmethod
    async def start(self) -> None:  # pragma: no cover
        """Start the data source.

        Raise DataSourceAlreadyStartedError if the source is already started.
        """
        raise NotImplementedError

    @abc.abstractmethod
    async def stop(self) -> None:  # pragma: no cover
        """Stop the data source.

        Raise DataSourceAlreadyStoppedError if the source is already stopped.
        """
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def is_running(self) -> bool:  # pragma: no cover
        """Indicate whether the data source is currently running."""
        raise NotImplementedError

    if typing.TYPE_CHECKING:  # pragma: no cover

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
        """Return a new data source that maps each row."""
        return RowMappedDataSource(self, mapper)

    def map_data[R](self, mapper: _DataMapper[T, R]) -> DataSource[R]:
        """Return a new data source that maps the complete data snapshot."""
        return DataMappedDataSource(self, mapper)

    def viewport(
        self,
        offset: int,
        size: int | None = None,
        follow: bool | None = None,
    ) -> DataViewport[T]:
        return DataViewport(self, offset, size, follow)

    def __getitem__(
        self, key: slice[int, int | None, typing.Any] | int
    ) -> T | DataViewport[T]:
        match key:
            case int(x):
                return deepcopy(self.data[x])
            case slice(start=int(offset), stop=None):
                return self.viewport(offset)
            case slice(start=int(offset), stop=int(end)):
                return self.viewport(offset, end - offset)
            case _:
                raise KeyError("Invalid key. Expected slice or integer.")


class IterableDataSource[T](DataSource[T]):
    """Deliver rows from ordered iterables in argument order."""

    def __init__(
        self,
        iterable: Iterable[T] | AsyncIterable[T],
        *iterables: Iterable[T] | AsyncIterable[T],
    ):
        super().__init__()

        sources = (iterable, *iterables)
        if any(
            isinstance(source, Mapping | Set) or not isinstance(source, Sequence)
            for source in sources[:-1]
        ):
            raise TypeError("All iterables except the last must be sequences.")
        if isinstance(sources[-1], Mapping | Set) or not isinstance(
            sources[-1], Iterable | AsyncIterable
        ):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError("The last iterable must be ordered and iterable.")
        self._initial_sequences = tuple(
            source for source in sources if isinstance(source, Sequence)
        )
        self._iterable = self._wrap_iterables(
            () if isinstance(sources[-1], Sequence) else (sources[-1],)
        )

        # Operational attributes:
        self._data: list[T] | None = None
        self._data_task = None
        self._should_stop = asyncio.Event()
        self._closing = False
        self._lock = asyncio.Lock()

    @staticmethod
    async def _wrap_iterables(
        iterables: Sequence[AsyncIterable[T] | Iterable[T]],
    ) -> AsyncGenerator[T, None]:
        for iterable in iterables:
            if isinstance(iterable, AsyncIterable):
                iterator = aiter(iterable)
                try:
                    async for item in iterator:
                        yield item
                finally:
                    if isinstance(iterator, AsyncGenerator):
                        await iterator.aclose()
            else:
                iterator = iter(iterable)
                try:
                    for item in iterator:
                        yield item
                finally:
                    if isinstance(iterator, Generator):
                        iterator.close()

    @property
    def data(self) -> Sequence[T]:
        if self._data is None:
            raise DataNotReadyError("Data is not yet ready.")
        return deepcopy(self._data)

    async def _data_loop(self) -> None:
        try:
            await self._listeners.on_start()
            async with self._lock:
                self._data = [
                    row for sequence in self._initial_sequences for row in sequence
                ]

            if self._initial_sequences:
                await self._listeners.on_new_data(self.data)

            async for item in self._iterable:
                await self._push_row(item)
                if self._should_stop.is_set():
                    break
                await asyncio.sleep(0)
        finally:
            self._closing = True
            try:
                try:
                    await self._iterable.aclose()
                finally:
                    await self._listeners.on_stop()
            finally:
                async with self._lock:
                    if self._data_task is asyncio.current_task():
                        self._data_task = None

    async def start(self):
        async with self._lock:
            if self.is_running:
                raise DataSourceAlreadyStartedError("Data source is already running.")
            self._should_stop.clear()
            self._closing = False
            self._data_task = asyncio.create_task(self._data_loop())

    async def _push_row(self, row: T) -> None:
        async with self._lock:
            assert self._data is not None
            self._data.append(row)

        await self._listeners.on_new_row(row)

    async def stop(self):
        async with self._lock:
            data_task = self._data_task
            if data_task is None:
                raise DataSourceAlreadyStoppedError("Data source is not running.")
            self._should_stop.set()
            if (
                data_task is not asyncio.current_task()
                and not self._closing
            ):
                data_task.cancel()

        if data_task is asyncio.current_task():
            return

        try:
            await data_task
        except asyncio.CancelledError:
            if not data_task.cancelled():
                raise

    @property
    def is_running(self):
        return self._data_task is not None


class RowMappedDataSource[T, R](DataListener[T], DataSource[R]):
    def __init__(self, source: DataSource[T], mapper: _RowMapper[T, R]) -> None:
        super().__init__()
        self._source = source
        self._mapper = mapper

        # Subscription, data and lock
        self._subscription: AsyncDisposable | None = None
        self._data = None
        self._lock = asyncio.Lock()
        self._lifecycle_lock = asyncio.Lock()

    @property
    def data(self) -> Sequence[R]:
        if self._data is None:
            raise DataNotReadyError("Data is not ready.")
        return deepcopy(self._data)

    async def on_start(self):
        await self._listeners.on_start()

    async def on_stop(self):
        await self._listeners.on_stop()
        async with self._lock:
            subscription = self._subscription
            self._subscription = None
        if subscription is not None:
            await subscription.dispose_async()

    async def on_new_row(self, row: T) -> None:
        mapped_row = await self._map_row(row)
        await self._push_row(mapped_row)
        await self._listeners.on_new_row(mapped_row)

    async def _push_row(self, row: R):
        assert self._data is not None
        async with self._lock:
            self._data.append(row)

    async def _map_row(self, row: T) -> R:
        if not inspect.iscoroutinefunction(self._mapper):
            return await sync_to_async(self._mapper)(row)  # type: ignore
        return await self._mapper(row)

    async def on_new_data(self, data: Sequence[T]) -> None:
        await super().on_new_data(data)
        mapped = [await self._map_row(row) for row in data]
        await self._push_data(mapped)
        await self._listeners.on_new_data(mapped)

    async def _push_data(self, data: Sequence[R]) -> None:
        async with self._lock:
            self._data = list(data)

    @property
    def is_running(self):
        return self._subscription is not None

    async def start(self):
        async with self._lifecycle_lock:
            if self.is_running:
                raise DataSourceAlreadyStartedError("Data source is already running.")
            async with self._lock:
                self._data = []

            subscription = await self._source.subscribe(self)
            self._subscription = subscription
            try:
                if not self._source.is_running:
                    await self._source.start()
            except BaseException:
                self._subscription = None
                await subscription.dispose_async()
                raise

    async def stop(self):
        async with self._lifecycle_lock:
            if not self.is_running:
                raise DataSourceAlreadyStoppedError("Data source is not running.")

            async with self._lock:
                assert self._subscription is not None
                subscription = self._subscription
                self._subscription = None
            try:
                if self._source.is_running:
                    await self._source.stop()
            finally:
                await subscription.dispose_async()


class DataMappedDataSource[T, R](DataListener[T], DataSource[R]):
    def __init__(self, source: DataSource[T], mapper: _DataMapper[T, R]):
        super().__init__()
        self._source = source
        self._mapper = mapper
        self._subscription: AsyncDisposable | None = None
        self._lock = asyncio.Lock()
        self._lifecycle_lock = asyncio.Lock()
        self._data: list[R] | None = None
        self._unmapped_data: list[T] | None = None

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

        return typing.cast(Sequence[R], await mapper(data))

    async def start(self):
        async with self._lifecycle_lock:
            if self.is_running:
                raise DataSourceAlreadyStartedError("Data source is already running.")
            async with self._lock:
                self._data = []
                self._unmapped_data = []

            subscription = await self._source.subscribe(self)
            self._subscription = subscription
            try:
                if not self._source.is_running:
                    await self._source.start()
            except BaseException:
                self._subscription = None
                await subscription.dispose_async()
                raise

    async def stop(self):
        async with self._lifecycle_lock:
            if not self.is_running:
                raise DataSourceAlreadyStoppedError("Data source is not running.")

            async with self._lock:
                assert self._subscription is not None
                subscription = self._subscription
                self._subscription = None

            try:
                if self._source.is_running:
                    await self._source.stop()
            finally:
                await subscription.dispose_async()

    async def on_start(self):
        await self._listeners.on_start()

    async def on_stop(self):
        await self._listeners.on_stop()
        async with self._lock:
            subscription = self._subscription
            self._subscription = None
        if subscription is not None:
            await subscription.dispose_async()

    async def on_new_data(self, data: Sequence[T]) -> None:
        await self._set_data(data)

        await self._listeners.on_new_data(self.data)

    async def _set_data(self, data: Sequence[T]) -> None:
        async with self._lock:
            mapped = await self.build_data(data)
            self._data = list(mapped)
            self._unmapped_data = list(data)

    async def on_new_row(self, row: T) -> None:
        async with self._lock:
            assert self._unmapped_data is not None
            self._unmapped_data.append(row)

        assert self._data is not None
        await self._set_data(self._unmapped_data)
        if len(self.data):
            await self._listeners.on_new_row(deepcopy(self._data[-1]))


class DataViewport[T](DataListener[T], DataSource[T]):
    def __init__(
        self,
        source: DataSource[T],
        offset: int,
        size: int | None = None,
        follow: bool | None = None,
    ) -> None:
        if not isinstance(offset, int):  # type: ignore
            raise TypeError("Offset must be an integer.")
        if size is not None and not isinstance(size, int):  # type: ignore
            raise TypeError("Viewport size must be an integer.")
        if size is not None and size < 0:
            raise ValueError("Viewport size must be non-negative.")

        super().__init__()
        self._source = source

        self._viewport_start = offset
        self._viewport_size = size
        self._follow = (
            follow
            if follow is not None
            else size is None or offset < 0 and size == abs(offset)
        )

        # Operational data
        self._subscription = None
        self._data = None
        self._lock = asyncio.Lock()
        self._lifecycle_lock = asyncio.Lock()

    async def start(self):
        async with self._lifecycle_lock:
            if self.is_running:
                raise DataSourceAlreadyStartedError("Data source is already running.")
            self._data = None
            subscription = await self._source.subscribe(self)
            self._subscription = subscription
            try:
                if not self._source.is_running:
                    await self._source.start()
            except BaseException:
                self._subscription = None
                await subscription.dispose_async()
                raise

    async def stop(self):
        async with self._lifecycle_lock:
            if not self.is_running:
                raise DataSourceAlreadyStoppedError("Data source is not running.")

            async with self._lock:
                assert self._subscription is not None
                subscription = self._subscription

                self._subscription = None

            try:
                if self._source.is_running:
                    await self._source.stop()
            finally:
                await subscription.dispose_async()

    @property
    def is_running(self):
        return self._subscription is not None

    async def on_new_row(self, row: T) -> None:
        if self.viewport_following:
            self._data = self._build_data(self._source.data)
            await self._listeners.on_new_row(row)

    async def on_new_data(self, data: Sequence[T]):
        async with self._lock:
            self._data = self._build_data(data)

        await self._listeners.on_new_data(self.data)

    def _build_data(self, data: Sequence[T]) -> Sequence[T]:
        return deepcopy(data[self.viewport_start : self.viewport_end])

    @property
    def data(self) -> Sequence[T]:
        if self._data is None:
            raise DataNotReadyError("Data is not ready yet.")
        return deepcopy(self._data)

    async def on_stop(self):
        await self._listeners.on_stop()
        async with self._lock:
            subscription = self._subscription
            self._subscription = None
        if subscription is not None:
            await subscription.dispose_async()

    async def on_start(self):
        await self._listeners.on_start()

    @property
    def viewport_start(self):
        data_length = len(self._source.data)
        if self._viewport_start < 0:
            return max(data_length + self._viewport_start, 0)
        return min(data_length, self._viewport_start)

    @property
    def viewport_end(self):
        # If size is None, just use the rest of the data:
        if self._viewport_size is None:
            return len(self._source.data)
        return min(len(self._source.data), self.viewport_start + self._viewport_size)

    @property
    def viewport_following(self):
        return self._follow

    def viewport_size(self):
        return self._viewport_size
