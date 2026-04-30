# pyright: strict
from __future__ import annotations

from typing import Any, Mapping, Sequence

from .player import Player, Renderer
from .source import AbstractDataSource, DataSourceWindow


class AudibleChart:
    """Contenedor de fuentes de datos para una gráfica audible."""

    def __init__(
        self,
        title: str,
        source: AbstractDataSource,
        **renderers: Renderer[Any],
    ) -> None:
        self._title = title
        self._source = source
        self._renderers = renderers

    @property
    def title(self) -> str:
        return self._title

    @property
    def source(self) -> AbstractDataSource:
        return self._source

    @property
    def renderers(self) -> Mapping[str, Renderer[Any]]:
        return self._renderers.copy()

    def window(self, window_size: int, offset: int | None = None) -> AudibleChartWindow:
        """Crea una nueva ventana de gráfica audible con un rango específico de filas."""
        return AudibleChartWindow(self, window_size, offset)


class AudibleChartWindow:
    """Contenedor de gráficas audibles para una ventana de visualización."""

    def __init__(
        self,
        chart: AudibleChart,
        window_size: int,
        offset: int | None = None,
    ):
        self._chart = chart
        self._source = chart.source.window(window_size, offset)

    @property
    def chart(self) -> AudibleChart:
        return self._chart

    @property
    def source(self) -> DataSourceWindow:
        return self._source

    def play(
        self,
        duration: float = 1.0,
        sample_rate: int = 44100,
        renderers: Sequence[str] | None = None,
    ) -> None:
        """Reproduce la gráfica audible utilizando los renderizadores configurados."""
        # Aquí se implementaría la lógica para reproducir el audio generado por los renderizadores
        player = Player(
            self.source, self.chart.renderers, duration, sample_rate, renderers
        )
        return player.play()
