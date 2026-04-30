# pyright: strict

from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import Protocol

import pandas as pd

from .typing import SupportsData


def _clamp[T: int | float](value: T, min_value: T, max_value: T) -> T:
    """Limita un valor a un rango específico."""
    return max(min_value, min(max_value, value))


class Bounds[T](ABC):
    """Interfaz para representar un rango de datos en una gráfica audible."""

    def map(self, value: T) -> float:
        """Mapea un valor dentro del rango a un número entre 0 y 1."""
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class ValueBounds(Bounds[float]):
    """Representa un rango de valores de tipo T."""

    min: float
    max: float

    def map(self, value: float) -> float:
        """Mapea un valor dentro del rango a un número entre 0 y 1."""
        if self.max == self.min:
            return 0.0
        value = _clamp(value, self.min, self.max)
        return (value - self.min) / (self.max - self.min)

    @property
    def range(self) -> float:
        """Devuelve la diferencia entre el valor máximo y mínimo."""
        return self.max - self.min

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


class BoundsStrategy[T](Protocol):
    """Interfaz para representar un rango de datos en una gráfica audible."""

    def compute(self, source: SupportsData) -> Bounds[T]:
        """Devuelve el rango actual de datos como un objeto Range."""
        ...


class ColumnMinMaxStrategy(BoundsStrategy[float]):
    """Implementación de AbstractDataRange que calcula el rango basado en los valores de una columna específica."""

    def __init__(self, *column_names: str):
        self._column_names = column_names

    def compute(self, source: SupportsData) -> ValueBounds:
        data = source.data
        df_columns = set(data.columns)
        required_columns = set(self._column_names)
        if not required_columns.issubset(df_columns):
            not_found_columns = required_columns - df_columns
            raise ValueError(
                f"Las siguientes columnas no se encontraron en el DataFrame: {', '.join(not_found_columns)}"
            )
        column_data = pd.DataFrame(
            {c: data[c] for c in self._column_names},
        )
        return ValueBounds(
            min=column_data.min().max(),
            max=column_data.max().max(),
        )


class FixedBoundsStrategy(BoundsStrategy[float]):
    """Implementación de AbstractDataRange que devuelve un rango fijo definido por el usuario."""

    def __init__(self, lower: float, upper: float):
        if lower > upper:
            raise ValueError(
                "El valor inferior no puede ser mayor que el valor superior."
            )
        self._range = ValueBounds(min=lower, max=upper)

    def compute(self, source: SupportsData) -> ValueBounds:
        return self._range
