# pyright: strict
from collections.abc import Hashable
from typing import Any, Protocol

import pandas as pd

type DataRow = dict[Hashable, Any]


class SupportsData(Protocol):
    """Protocolo para objetos que pueden proporcionar un DataFrame a través de una propiedad 'data'."""

    @property
    def data(self) -> pd.DataFrame:
        """Protocolo para objetos que tienen una propiedad 'data' que devuelve un DataFrame."""
        ...
