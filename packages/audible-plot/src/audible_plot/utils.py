from collections.abc import Callable

from .range import BoundsStrategy, FloatBounds, MinMaxStrategy
from .rendering import FloatMapper, RenderContext
from .source import RowMapper

type _FloatExtract[T] = Callable[[T], float]


def scaler[T](
    key: str | _FloatExtract[T],
    strategy: BoundsStrategy[T, FloatBounds] | None = None,
) -> FloatMapper[T]:
    if isinstance(key, str):
        extract = _build_extractor(key)
    else:
        extract = key

    if strategy is None:
        strategy = MinMaxStrategy[T](extract)

    def map_float(context: RenderContext, value: T) -> float:
        value = extract(value)
        bounds = context.get_bounds(strategy)
        return bounds.map(value)

    return map_float


def _build_extractor[T](key: str) -> RowMapper[T, float]:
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
