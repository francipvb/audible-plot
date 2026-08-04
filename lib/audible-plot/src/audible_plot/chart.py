# pyright: strict
from __future__ import annotations

from functools import cached_property
from typing import Any

from asgiref.sync import sync_to_async

from .player import AudibleDataStream, Renderer
from .source import DataSource


class AudibleChart[T]:
    """Contenedor de fuentes de datos para una gráfica audible."""

    def __init__(
        self,
        title: str,
        source: DataSource[T],
        **renderers: Renderer[T, Any],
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

    def window(self, window_size: int) -> ChartWindow[T]:
        """Devuelve una nueva ventana de la gráfica con una fuente de datos que mantiene una ventana deslizante."""
        return ChartWindow(self, window_size)


class ChartWindow[T]:
    """Contenedor de una gráfica audible y su ventana de reproducción."""

    def __init__(self, chart: AudibleChart[T], window_size: int) -> None:
        self._chart = chart
        self._window_size = window_size

    @cached_property
    def source(self):
        return self._chart.source.window(self._window_size)

    def play(
        self, duration: float = 1.0, idle_duration: float = 0.2, *renderers: str
    ) -> None:
        stream = AudibleDataStream(
            source=self.source,
            renderers={
                renderer_key: self._chart.renderers[renderer_key]
                for renderer_key in renderers
            }
            if renderers
            else self._chart.renderers,
            duration=duration,
            sample_rate=44100,
        )
        return stream.play()

    play_async = sync_to_async(play)
