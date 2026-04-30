# pyright: strict
from typing import Literal, Protocol

import pandas as pd
import numpy as np


type AudioBuffer = np.ndarray[tuple[int, Literal[2]], np.dtypes.Float32DType]


class SupportsData(Protocol):
    """Protocolo para objetos que pueden proporcionar un DataFrame a través de una propiedad 'data'."""

    @property
    def data(self) -> pd.DataFrame:
        """Protocolo para objetos que tienen una propiedad 'data' que devuelve un DataFrame."""
        ...
