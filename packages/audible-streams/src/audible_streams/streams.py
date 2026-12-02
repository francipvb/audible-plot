# pyright: strict
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from threading import Lock
from typing import Any, Literal, cast, final

import numpy as np
import pyaudio

type AudioBuffer = np.ndarray[tuple[int, Literal[2]], np.dtypes.Float64DType]
type MonoAudioBuffer = np.ndarray[tuple[int], np.dtypes.Float64DType]
type _FloatOrArray = np.typing.NDArray[np.float64] | float


class AudioStream(ABC):
    """An interface to retrieve audio buffers."""

    @abstractmethod
    def read(self, frames: int) -> AudioBuffer:
        """Retorna un chunk de audio."""
        raise NotImplementedError

    def close(self) -> None:
        """Cierra el stream y libera recursos."""
        self.reset()

    def reset(self) -> None:
        """Resetea el stream a su estado inicial."""

    @final
    def pan(self, pan: _FloatOrArray) -> AudioStream:
        return _PanAudioStream(self, pan)

    def volume(self, vol: _FloatOrArray) -> AudioStream:
        return _VolumeAudioStream(self, vol)

    @final
    def play(self) -> None:
        pa = pyaudio.PyAudio()

        def _callback(
            in_data: bytes | None,
            frame_count: int,
            time_info: Mapping[str, float],
            status: int,
        ) -> tuple[bytes | None, int]:
            data = self.read(frame_count).astype(np.float32)
            if len(data) < frame_count:
                return (data.tobytes(), pyaudio.paComplete)
            return (data.tobytes(), pyaudio.paContinue)

        stream = pa.open(
            format=pyaudio.paFloat32,
            channels=2,
            rate=44100,
            output=True,
            stream_callback=_callback,
        )
        stream.start_stream()
        while stream.is_active():
            try:
                time.sleep(0.1)
            except KeyboardInterrupt:
                break
        stream.stop_stream()
        stream.close()
        pa.terminate()

    def __add__(self, other: AudioStream) -> AudioStream:
        return MixAudioStream(self, other)

    def __or__(self, value: AudioStream) -> AudioStream:
        return ConcatAudioStream(self, value)


class SeekableAudioStream(AudioStream):
    @abstractmethod
    def seek(self, frames: int) -> None:
        """Mueve la posición del stream a un frame específico."""
        raise NotImplementedError


class SingleChannelAudioStream(AudioStream):
    @abstractmethod
    def read_single_channel(self, frames: int) -> MonoAudioBuffer:
        """Lee un chunk de audio en mono (1 canal)."""
        raise NotImplementedError

    @final
    def read(self, frames: int) -> AudioBuffer:
        mono_buffer = self.read_single_channel(frames)
        stereo_buffer = np.stack([mono_buffer, mono_buffer], axis=-1)
        return cast(AudioBuffer, stereo_buffer)


class AudioChunk(SeekableAudioStream):
    def __init__(self, chunk: AudioBuffer):
        super().__init__()
        self._chunk = chunk
        self._pos = 0

    def read(self, frames: int) -> AudioBuffer:
        if self._pos >= len(self._chunk):
            return cast(AudioBuffer, np.zeros((0, 2), np.float64))

        out = self._chunk[self._pos : self._pos + frames]
        self._pos += frames
        return cast(AudioBuffer, out)

    def seek(self, frames: int) -> None:
        if frames < 0 or frames >= len(self._chunk):
            raise ValueError(
                f"Frames must be between 0 and {len(self._chunk)}, got {frames}."
            )
        self._pos = frames

    def __len__(self):
        return len(self._chunk)


class WritableAudioChunk(SeekableAudioStream):
    def __init__(self) -> None:
        super().__init__()
        self._chunk = np.zeros((0, 2), dtype=np.float64)
        self._pos = 0

    def read(self, frames: int) -> AudioBuffer:
        if self._pos >= len(self._chunk):
            return cast(AudioBuffer, np.zeros((0, 2), np.float64))

        out = self._chunk[self._pos : self._pos + frames]
        self._pos += frames
        return cast(AudioBuffer, out)

    def write(self, buffer: AudioBuffer) -> None:
        self._chunk = np.concatenate([self._chunk, buffer], axis=0)

    def __len__(self):
        return len(self._chunk)

    def seek(self, frames: int) -> None:
        if frames < 0 or frames >= len(self._chunk):
            raise ValueError(
                f"Frames must be between 0 and {len(self._chunk)}, got {frames}."
            )
        self._pos = frames


class MonoAudioChunk(SeekableAudioStream, SingleChannelAudioStream):
    def __init__(self, chunk: np.ndarray[tuple[int], np.dtypes.Float64DType]):
        super().__init__()
        self._chunk = chunk
        self._pos = 0

    def read_single_channel(self, frames: int) -> MonoAudioBuffer:
        if self._pos >= len(self._chunk):
            return cast(MonoAudioBuffer, np.zeros(0, dtype=np.float64))

        out = self._chunk[self._pos : self._pos + frames]
        self._pos += frames
        return out

    def seek(self, frames: int) -> None:
        if frames < 0 or frames >= len(self._chunk):
            raise ValueError(
                f"Frames must be between 0 and {len(self._chunk)}, got {frames}."
            )
        self._pos = frames


class _WrappedStream(AudioStream):
    def __init__(self, stream: AudioStream):
        super().__init__()
        self._stream = stream

    @property
    def stream(self):
        return self._stream

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


class GeneratedAudioStream(AudioStream):
    def __init__(self, generator: Callable[[], AudioStream | None] | None = None):
        super().__init__()
        self._generator = generator
        self._stream = None

    def generate(self) -> AudioStream | None:
        if self._generator is None:
            raise NotImplementedError
        return self._generator()

    @final
    def read(self, frames: int) -> AudioBuffer:
        buffer = np.zeros(shape=(0, 2), dtype=np.float64)
        remaining = frames

        while len(buffer) < frames:
            if self._stream is None:
                stream = self.generate()
                if stream is None:
                    break
                self._stream = stream
            else:
                stream = self._stream

            temp_buffer = stream.read(remaining)
            requested_frames = remaining
            remaining -= len(temp_buffer)
            if remaining < 0:
                raise RuntimeError(
                    f"Stream {stream!r} returned {len(temp_buffer)}, more than requested frames ({requested_frames})."
                )
            elif remaining > 0:
                self._stream = None

            buffer = np.concatenate([buffer, temp_buffer], axis=0)

        return cast(AudioBuffer, buffer)

    def reset(self):
        self._stream = None


class ConcatAudioStream(AudioStream):
    def __init__(self, *streams: AudioStream) -> None:
        super().__init__()
        self._streams = streams
        self._generator = GeneratedAudioStream(self._generate)
        self._iterator = None

    def _generate(self) -> AudioStream | None:
        if self._iterator is None:
            self._iterator = iter(self._streams)

        try:
            return next(self._iterator)
        except StopIteration:
            return None

    def read(self, frames: int) -> AudioBuffer:
        return self._generator.read(frames)

    def reset(self):
        self._generator.reset()
        self._iterator = None
        for s in self._streams:
            s.reset()


class MixAudioStream(AudioStream):
    def __init__(self, *streams: AudioStream, loop_finished: bool = False) -> None:
        super().__init__()
        if loop_finished:
            self._streams = (LoopAudioStream(stream) for stream in streams)
        else:
            self._streams = streams
        self._finished_streams: list[AudioStream] = []

    def read(self, frames: int) -> AudioBuffer:
        buffers: list[np.ndarray] = []

        for stream in self._streams:
            if stream in self._finished_streams:
                continue

            buffer = stream.read(frames)
            if len(buffer) < frames:
                self._finished_streams.append(stream)

            buffers.append(buffer)

        if len(buffers) == 0:
            out = np.zeros((0, 2), np.float64)
        else:
            # Vemos que todos los buffers tengan la misma cantidad de frames, y si no, rellenamos con ceros.
            max_frames = max(len(buffer) for buffer in buffers)
            out = np.zeros((max_frames, 2), np.float64)
            for buffer in buffers:
                out[: len(buffer)] += buffer

            # Normalizamos el buffer para evitar clipping.
            out /= len(buffers)

        return cast(AudioBuffer, out)

    def reset(self):
        for stream in self._streams:
            stream.reset()
        self._finished_streams.clear()


class LoopAudioStream(AudioStream):
    def __init__(self, stream: AudioStream) -> None:
        super().__init__()
        self._stream = stream
        self._chunk = WritableAudioChunk()
        self._finished = False

    def read(self, frames: int) -> AudioBuffer:
        if self._finished:
            if frames > len(self._chunk):
                raise RuntimeError(
                    f"LoopAudioStream has finished and the chunk is smaller than requested frames ({len(self._chunk)} < {frames})."
                )

            buffer = self._chunk.read(frames)
            remaining = frames - len(buffer)
            if remaining > 0:
                self._chunk.reset()
                buffer = np.concatenate([buffer, self._chunk.read(remaining)], axis=0)

        else:
            buffer = self._stream.read(frames)
            self._chunk.write(buffer)
            if len(buffer) < frames:
                self._finished = True

        return cast(AudioBuffer, buffer)


class _PanAudioStream(_WrappedStream, AudioStream):
    def __init__(
        self,
        stream: AudioStream,
        pan: _FloatOrArray,
    ):
        super().__init__(stream)
        self._pan = pan
        self._pos = 0
        self._lock = Lock()

    def read(self, frames: int) -> AudioBuffer:
        with self._lock:
            sample = self.stream.read(frames)
            if len(sample) == 0:
                return sample
            pan = self._get_pan(len(sample))
            left = sample[..., 0]
            right = sample[..., 1]
            buffer = np.column_stack(
                [
                    left * np.cos((1 + pan) * np.pi / 4),
                    right * np.sin((1 + pan) * np.pi / 4),
                ]
            )

            return cast(AudioBuffer, buffer)

    def _get_pan(self, frames: int) -> np.typing.NDArray[np.float64]:
        match self._pan:
            case np.ndarray() as arr:
                pos_start = self._pos
                pos_end = min(pos_start + frames, len(arr))
                pan = arr[pos_start:pos_end]
                if len(pan) == 0:
                    return np.full(frames, arr[-1])
                elif len(pan) == 1:
                    return np.full(frames, pan[0])
                elif len(pan) < frames:
                    self._pos = pos_end - 1
                    return np.concat([pan, np.full(frames - len(pan), pan[-1])], axis=0)
                else:
                    self._pos = pos_end
                    return pan
            case float(x):
                return np.full(frames, x)
            case _:
                raise TypeError("Invalid pan value.")


class _VolumeAudioStream(_WrappedStream):
    def __init__(
        self,
        stream: AudioStream,
        volume: _FloatOrArray,
    ):
        super().__init__(stream)
        self._volume = volume
        self._pos = 0
        self._lock = Lock()

    def read(self, frames: int) -> AudioBuffer:
        with self._lock:
            buffer = self.stream.read(frames)
            if len(buffer) == 0:
                return buffer
            volume = self._get_volume(len(buffer))
            return cast(AudioBuffer, buffer * volume)

    def _get_volume(self, frames: int) -> np.typing.NDArray[np.float64] | float:
        match self._volume:
            case float():
                return self._volume
            case np.ndarray() as arr:
                pos_start = self._pos
                pos_end = pos_start + frames
                vol = arr[pos_start:pos_end]
                if len(vol) == 0:
                    return arr[-1]
                elif len(vol) < frames:
                    following = np.full(frames - len(vol), vol[-1])
                    self._pos = pos_end
                    return cast(
                        np.ndarray[tuple[int], np.dtypes.Float64DType],
                        np.concat([vol, following], axis=0),
                    )
                else:
                    self._pos = pos_end
                    return vol
            case _:
                raise TypeError("Invalid volume value.")
