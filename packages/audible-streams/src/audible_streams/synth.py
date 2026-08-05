from enum import StrEnum
from threading import Lock
from typing import cast

import numpy

from . import constants
from .streams import (
    AudioStream,
    MonoAudioBuffer,
    MonoAudioChunk,
    SingleChannelAudioStream,
)


class WaveformType(StrEnum):
    """Tipos de formas de onda disponibles para renderizar."""

    SINE = "sine"
    SQUARE = "square"
    SAWTOOTH = "sawtooth"
    TRIANGLE = "triangle"
    SILENCE = "silence"


class WaveformGenerator:
    """Generador de formas de onda que produce un array de numpy con la forma de onda correspondiente a un valor numérico."""

    def __init__(self):
        self._time = 0
        self._phase = 0.0
        self._lock = Lock()

    def _generate(
        self,
        waveform_type: WaveformType,
        num_samples: int,
        f_start: float,
        f_end: float | None = None,
    ) -> MonoAudioBuffer:
        with self._lock:
            if num_samples <= 0:
                return cast(MonoAudioBuffer, numpy.zeros(0))
            if waveform_type == WaveformType.SILENCE:
                return cast(
                    numpy.ndarray[tuple[int], numpy.dtypes.Float64DType],
                    numpy.zeros(num_samples),
                )
            if f_end is not None:
                frequencies = numpy.linspace(f_start, f_end, num_samples)
            else:
                frequencies = numpy.full(num_samples, f_start)

            path = (2 * numpy.pi * frequencies) / constants.SAMPLE_RATE
            phases: numpy.typing.NDArray[numpy.float64] = (
                numpy.cumsum(path) + self._phase
            )

            if waveform_type == WaveformType.SINE:
                waveform = numpy.sin(phases)
            elif waveform_type == WaveformType.SQUARE:
                waveform = numpy.sign(numpy.sin(phases))
            elif waveform_type == WaveformType.SAWTOOTH:
                waveform = 2 * (
                    phases / (2 * numpy.pi) - numpy.floor(0.5 + phases / (2 * numpy.pi))
                )
            elif waveform_type == WaveformType.TRIANGLE:
                normalyzed_phases = phases / (2 * numpy.pi)
                sawtooth_wave = 2 * (
                    normalyzed_phases - numpy.floor(0.5 + normalyzed_phases)
                )
                waveform = 2 * numpy.abs(sawtooth_wave) - 1
            else:
                raise ValueError(
                    f"Tipo de forma de onda no soportado: {self._waveform_type}"
                )
            self._phase = phases[-1] % (2 * numpy.pi)
            return cast(numpy.ndarray[tuple[int], numpy.dtypes.Float64DType], waveform)

    def chunk(
        self,
        waveform: WaveformType,
        samples: int,
        f_start: float,
        f_end: float | None = None,
    ) -> AudioStream:
        return _WaveformChunk(self, waveform, samples, f_start, f_end)


class _WaveformChunk(SingleChannelAudioStream):
    def __init__(
        self,
        generator: WaveformGenerator,
        waveform: WaveformType,
        num_samples: int,
        f_start: float,
        f_end: float | None = None,
    ):
        super().__init__()
        self._chunk = None
        self._generator = generator
        self._waveform = waveform
        self._nun_samples = num_samples
        self._f_start = f_start
        self._f_end = f_end

    def read_single_channel(self, frames):
        if self._chunk is None:
            self._chunk = MonoAudioChunk(
                chunk=self._generator._generate(
                    waveform_type=self._waveform,
                    num_samples=self._nun_samples,
                    f_start=self._f_start,
                    f_end=self._f_end,
                )
            )
        return self._chunk.read_single_channel(frames)

    def reset(self):
        self._chunk = None
