# pyright: strict
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from queue import Empty, Queue
from threading import Event
from typing import Any, Hashable, Iterator

import pandas as pd

type RowCallback = Callable[[dict[Hashable, Any]], None]


class AbstractDataSource(ABC, Iterable[dict[Hashable, Any]]):
    """Interfaz para fuentes de datos que pueden ser convertidas a DataFrame."""

    def __init__(self):
        super().__init__()
        self._listeners: list[Callable[[], None]] = []
        self._row_listeners: list[Callable[[dict[Hashable, Any]], None]] = []

    @property
    @abstractmethod
    def data(self) -> pd.DataFrame:
        """Convierte la fuente de datos a un DataFrame."""
        raise NotImplementedError

    def column(self, name: Hashable) -> pd.Series:
        """Devuelve una columna específica del DataFrame."""
        return self.data[name].copy()

    def row(self, index: int) -> pd.Series:
        """Devuelve una fila específica del DataFrame."""
        return self.data.iloc[index].copy()

    def __iter__(self) -> Iterator[dict[Hashable, Any]]:
        queue = Queue[dict[Hashable, Any]]()
        if self.is_live and not self.is_streaming:
            self.start_streaming()
        for _, row in self.data.iterrows():
            yield row.to_dict()

        if not self.is_live:
            return

        unsub = self.on_new_row(queue.put)

        while self.is_streaming:
            try:
                row = queue.get(timeout=0.5)
                yield row
            except Empty:
                continue
            except (KeyboardInterrupt, GeneratorExit):
                break

        if self.is_streaming:
            self.stop_streaming()
        unsub()

    def __len__(self):
        return len(self.data)

    def on_change(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Registra un callback que será llamado cuando se añada una nueva fila. Devuelve función de unsubscribe."""
        self._listeners.append(callback)

        def _unsubscribe() -> None:
            try:
                self._listeners.remove(callback)
            except ValueError:
                pass

        return _unsubscribe

    def clear_listeners(self) -> None:
        """Elimina todos los listeners registrados."""
        self._listeners.clear()

    def notify_changed(self) -> None:
        """Notifica a todos los listeners que la fuente de datos ha cambiado."""
        for cb in list(self._listeners):
            cb()

    @property
    def is_live(self) -> bool:
        """Indica si la fuente de datos es dinámica (se actualiza con el tiempo) o estática."""
        return False

    @property
    def is_streaming(self) -> bool:
        """Indica si la fuente de datos está en modo streaming (actualizándose activamente)."""
        return False

    def start_streaming(self) -> None:
        """Inicia el proceso de streaming de datos si la fuente es dinámica."""
        pass

    def stop_streaming(self) -> None:
        """Detiene el proceso de streaming de datos si la fuente es dinámica."""
        pass

    def window(self, size: int, offset: int | None = None) -> DataSourceWindow:
        """Crea una nueva fuente de datos que mantiene una ventana deslizante de las últimas N filas."""
        return DataSourceWindow(self, size, offset)

    def on_new_row(
        self, callback: Callable[[dict[Hashable, Any]], None]
    ) -> Callable[[], None]:
        """Registra un callback que será llamado con la nueva fila cada vez que se añada una nueva fila. Devuelve función de unsubscribe."""
        self._row_listeners.append(callback)

        def _unsubscribe() -> None:
            try:
                self._row_listeners.remove(callback)
            except ValueError:
                pass

        return _unsubscribe

    def notify_new_row(self) -> None:
        """Notifica a todos los listeners que se ha añadido una nueva fila."""
        if len(self.data) > 0:
            row = self.data.iloc[-1].to_dict()

            for cb in list(self._row_listeners):
                cb(row)

    def clear_row_listeners(self) -> None:
        """Elimina todos los listeners de nuevas filas registrados."""
        self._row_listeners.clear()

    def map(
        self, mapping_func: Callable[[pd.DataFrame], pd.DataFrame]
    ) -> MappingDataSource:
        """Crea una nueva fuente de datos que mapea esta fuente de datos usando una función de mapeo."""
        return MappingDataSource(self, mapping_func)


class PandasDataSource(AbstractDataSource):
    """Fuente de datos basada en un DataFrame de pandas."""

    def __init__(self, data: pd.DataFrame):
        super().__init__()
        self._data = data

    @property
    def data(self) -> pd.DataFrame:
        return self._data.copy()

    @data.setter
    def data(self, new_data: pd.DataFrame) -> None:
        self._data = new_data.copy()
        self.notify_changed()

    @property
    def is_live(self) -> bool:
        return False


class LiveDataSource(AbstractDataSource):
    """Fuente de datos que se actualiza dinámicamente."""

    def __init__(self, base_data: pd.DataFrame | None = None):
        super().__init__()
        if base_data is not None:
            # Validamos que el dataframe tenga columnas y tipos correctos, pero no queremos sus datos
            if base_data.columns.empty:
                raise ValueError("El DataFrame base debe tener columnas definidas.")

            # Solo queremos un dataframe a modo de plantilla, solo sus columnas y tipos, no sus datos
            self._data = base_data.head(0).copy()
        else:
            self._data = pd.DataFrame()

        self._update_queue: Queue[dict[str, Any]] = Queue()
        self._yield_queue = Queue[dict[str, Any]]()
        self._get_data_thread = None
        self._stop_event = None

    @property
    def data(self) -> pd.DataFrame:
        return self._data.copy()

    @abstractmethod
    def get_data(self) -> Iterator[dict[str, Any]]:
        """Obtiene nuevos datos usando el getter y los añade al DataFrame."""
        raise NotImplementedError

    def _update(self) -> None:
        """Actualiza el DataFrame con nuevos datos obtenidos del getter."""
        for new_row in self.get_data():
            if self._stop_event is not None and self._stop_event.is_set():
                break

            # Agrega la nueva fila al DataFrame y notifica a los listeners
            self._data = pd.concat(
                [self._data, pd.DataFrame([new_row])], ignore_index=True
            )

            self.notify_changed()
            self.notify_new_row()

    def start_streaming(self) -> None:
        """Inicia el proceso de streaming de datos."""
        if self._get_data_thread is not None and self._get_data_thread.is_alive():
            return  # Ya está corriendo

        import threading

        self._get_data_thread = threading.Thread(target=self._update, daemon=True)
        self._get_data_thread.start()
        self._stop_event = Event()

    def stop_streaming(self) -> None:
        """Detiene el proceso de streaming de datos."""
        if self._get_data_thread is not None and self._get_data_thread.is_alive():
            assert self._stop_event is not None
            # No hay una forma directa de detener un hilo en Python, así que simplemente dejamos que termine
            self._get_data_thread = None
            self._stop_event.set()
            self._stop_event = None

    @property
    def is_streaming(self) -> bool:
        """Indica si el proceso de streaming de datos está activo."""
        return self._get_data_thread is not None and self._get_data_thread.is_alive()

    @property
    def is_live(self) -> bool:
        return True


class MappingDataSource(AbstractDataSource):
    """Fuente de datos que mapea otra fuente de datos usando una función de mapeo."""

    def __init__(
        self,
        source: AbstractDataSource,
        mapping_func: Callable[[pd.DataFrame], pd.DataFrame],
        mapping_buffer: int = 1000,
    ):
        super().__init__()
        self._source = source
        self._data = None
        self._mapping_func = mapping_func
        self._mapping_buffer = mapping_buffer
        self._source_unsubscribe = self._source.on_change(self.notify_changed)
        self._new_row_unsubscribe = self._source.on_new_row(self._new_row)

    @property
    def data(self) -> pd.DataFrame:
        if self._data is None:
            self._data = self._mapping_func(self._source.data)
        return self._data.copy()

    def __del__(self):
        self._source_unsubscribe()
        self._new_row_unsubscribe()

    def notify_changed(self):
        self._data = None
        super().notify_changed()

    @property
    def is_live(self) -> bool:
        return self._source.is_live

    @property
    def is_streaming(self) -> bool:
        return self._source.is_streaming

    def start_streaming(self) -> None:
        self._source.start_streaming()

    def stop_streaming(self) -> None:
        self._source.stop_streaming()

    def _new_row(self, row: dict[Hashable, Any]) -> None:
        """Maneja la adición de una nueva fila en la fuente original y notifica a los listeners de nuevas filas."""
        # Simplemente avisamos que ha habido un cambio, lo que hará que se vuelva a calcular el DataFrame mapeado cuando se solicite
        self.notify_new_row()


class DataSourceWindow(AbstractDataSource):
    """Fuente de datos que mantiene una ventana deslizante de las últimas N filas de otra fuente de datos."""

    def __init__(
        self, source: AbstractDataSource, window_size: int, offset: int | None = None
    ):
        super().__init__()
        self._source = source
        self._window_size = window_size
        self._offset = offset

        self._data = None
        self._source_unsubscribe = self._source.on_change(self.notify_changed)
        self._new_row_unsubscribe = self._source.on_new_row(self._new_row)

    @property
    def data(self) -> pd.DataFrame:
        if self._data is None:
            if self._offset is not None:
                start = max(0, len(self._source) - self._window_size - self._offset)
                end = max(0, len(self._source) - self._offset)
            else:
                start = max(0, len(self._source) - self._window_size)
                end = len(self._source)

            self._data = self._source.data.iloc[start:end].copy()

        return self._data.copy()

    def __del__(self):
        self._source_unsubscribe()
        self._new_row_unsubscribe()

    def notify_changed(self):
        self._data = None

    @property
    def is_live(self) -> bool:
        return self._source.is_live

    def _new_row(self, row: dict[Hashable, Any]) -> None:
        """Maneja la adición de una nueva fila en la fuente original y notifica a los listeners de nuevas filas."""
        # Simplemente avisamos que ha habido un cambio, lo que hará que se vuelva a calcular el DataFrame de la ventana cuando se solicite
        self.notify_new_row()

    @property
    def is_streaming(self) -> bool:
        return self._source.is_streaming

    def start_streaming(self) -> None:
        self._source.start_streaming()

    def stop_streaming(self) -> None:
        self._source.stop_streaming()
