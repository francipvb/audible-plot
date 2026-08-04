# pyright: strict

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from .source import RowMapper


def _clamp[T: int | float](value: T, min_value: T, max_value: T) -> T:
    """Limita un valor a un rango específico."""
    return max(min_value, min(max_value, value))


@dataclass(slots=True, frozen=True)
class Bounds[T]:
    """Interfaz para representar un rango de datos en una gráfica audible."""

    min: T
    max: T


class FloatBounds(Bounds[float]):
    """Representa un rango de valores de tipo T."""

    def map(self, value: float) -> float:
        """Mapea un valor dentro del rango a un número entre 0 y 1."""
        if self.max == self.min:
            return 0.0
        value = self.clamp(value)
        return (value - self.min) / (self.max - self.min)

    @property
    def range(self) -> float:
        """Devuelve la diferencia entre el valor máximo y mínimo."""
        return float(self.max - self.min)

    def equivalence(self, value: float) -> float:
        """Devuelve un valor equivalente dentro del rango."""
        return self.clamp(self.min + value * self.range)

    def clamp(self, value: float) -> float:
        return _clamp(value, self.min, self.max)

    def __post_init__(self):
        if type(self.min) is not type(self.max):
            raise TypeError("Los valores mínimo y máximo deben ser del mismo tipo.")
        if self.min > self.max:
            raise ValueError("El valor mínimo no puede ser mayor que el valor máximo.")

    def __eq__(self, value: object):
        if not isinstance(value, type(self)):
            return NotImplemented

        return math.isclose(
            self.min, value.min, rel_tol=1e-04, abs_tol=1e-04
        ) and math.isclose(self.max, value.max, rel_tol=1e-04, abs_tol=1e-04)


class BoundsStrategy[T, B: Bounds[Any]](Protocol):
    """Interfaz para representar un rango de datos en una gráfica audible."""

    def compute(self, data: Sequence[T]) -> B:
        """Devuelve el rango actual de datos como un objeto Range."""
        ...


class MinMaxStrategy[T](BoundsStrategy[T, FloatBounds]):
    """Implementación de AbstractDataRange que calcula el rango basado en los valores de una columna específica."""

    def __init__(self, *extractors: str | RowMapper[T, float]):
        self._extractors = extractors
        self._funcs: list[RowMapper[T, float]] = []
        for extractor in self._extractors:
            if isinstance(extractor, str):
                self._funcs.append(self._build_extractor(extractor))
            else:
                self._funcs.append(extractor)

    @staticmethod
    def _build_extractor(key: str) -> RowMapper[T, float]:
        def extractor(data: T) -> float:
            if isinstance(data, dict):
                return float(data.get(key, 0.0))  # type: ignore
            if hasattr(data, key):
                return float(getattr(data, key, 0.0))

            try:
                return float(data[key])  # type: ignore
            except (TypeError, KeyError, IndexError):
                return 0.0

        return extractor

    def _map_value(self, data: T) -> Sequence[float]:
        return [extract(data) for extract in self._funcs]

    def compute(self, data: Sequence[T]) -> FloatBounds:
        mapped_data = np.array([self._map_value(item) for item in data])

        bounds = FloatBounds(
            min=float(mapped_data.min().min()),
            max=float(mapped_data.max().max()),
        )

        return bounds


class FixedBoundsStrategy[B: Bounds[Any]](BoundsStrategy[Any, B]):
    """Implementación de AbstractDataRange que devuelve un rango fijo definido por el usuario."""

    def __init__(self, bounds: B):
        self._range = bounds

    def compute(self, data: Sequence[Any]) -> B:
        return self._range
