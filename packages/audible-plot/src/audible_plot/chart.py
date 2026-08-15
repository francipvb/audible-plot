# pyright: strict
from __future__ import annotations

from functools import cached_property
from typing import Any

from .player import Track
from .source import DataSource


class AudibleChart[T]:
    """Contenedor de fuentes de datos para una gráfica audible."""

    def __init__(
        self,
        title: str,
        source: DataSource[T],
        **renderers: Track[T, Any],
    ) -> None:
        self._title = title
        self._source = source
        self._renderers = renderers

    @property
    def title(self) -> str:
        return self._title

    @property
    def source(self):
        return self._source

    @property
    def renderers(self):
        return self._renderers.copy()

    def window(self, window_size: int) -> ChartViewport[T]:
        """Devuelve una nueva ventana de la gráfica con una fuente de datos que mantiene una ventana deslizante."""
        return ChartViewport(self, window_size)


class ChartViewport[T]:
    """Contenedor de una gráfica audible y su ventana de reproducción."""

    def __init__(
        self,
        chart: AudibleChart[T],
        offset: int,
        size: int | None = None,
    ) -> None:
        self._chart = chart
        self._offset = offset
        self._size = size

    @cached_property
    def source(self):
        return self._chart.source.viewport(self._offset, self._size)
