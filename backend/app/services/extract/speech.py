"""음성 → 글. 말소리 구간 찾기(Silero VAD) + SenseVoice-Small(FunASR, 문장부호 포함). CPU만 쓴다.

2026-12-23 실측(FLEURS 한국어 100문장): 글자 오류 8.0%, 1분 녹음에 약 4초(x86 2스레드).
같은 이름의 2025-09-09 판은 광둥어용으로 다시 학습한 것이라 한국어가 깨진다. 2024-07-17 판만 쓴다.
"""
from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.services.extract import MAX_AUDIO_MIN, ExtractError
from app.services.extract.documents import tidy
from app.services.extract.spoken import closed, mend

RATE = 16_000
LINE_PAUSE = 0.8  # 초. 이만큼 쉬면 줄을 바꾼다
PARA_PAUSE = 2.0  # 이만큼 쉬면 문단을 나눈다
PAD = int(0.2 * RATE)
# 초. 이만큼 쉬면 끊어서 따로 읽는다. 여러 사람의 말이 한 구간에 섞이면 모델이 말을 통째로 빠뜨려서, 회의에서 말이 바뀌는 짧은 틈도 잡는다.
# (2027-01-02, 합성 음성 회의 2개: 0.7 → 0.25초로 빠진 글자 16→8%, 11→4%. 강의 10분은 그대로, 문장 중간 마침표와 걸리는 시간도 거의 그대로)
TURN_PAUSE = 0.25
MAX_SPAN, MIN_SPAN = 20, 8  # 초. 쉬지 않고 말한 부분은 이 사이에서 가장 조용한 곳을 골라 나눈다


def _samples(path: Path) -> np.ndarray:
    """16kHz 한 줄기 소리 (int16, 90분이면 약 170MB)."""
    import av

    too_long = ExtractError(f"녹음이 너무 길어요. {MAX_AUDIO_MIN}분까지 넣을 수 있어요. 나눠서 넣어 주세요.")
    try:
        with av.open(str(path)) as box:
            if not box.streams.audio:
                raise ExtractError("소리가 들어 있지 않은 파일이에요.")
            if (box.duration or 0) / av.time_base > MAX_AUDIO_MIN * 60:
                raise too_long
            conv = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            parts, n = [], 0
            for frame in box.decode(audio=0):
                for f in conv.resample(frame):
                    parts.append(f.to_ndarray().reshape(-1))
                    n += len(parts[-1])
                if n > MAX_AUDIO_MIN * 60 * RATE:  # 길이가 적혀 있지 않은 파일
                    raise too_long
            parts += [f.to_ndarray().reshape(-1) for f in conv.resample(None)]
            return np.concatenate(parts) if parts else np.zeros(0, np.int16)
    except av.FFmpegError as e:
        raise ExtractError("음성 파일을 열지 못했어요. m4a, mp3, wav로 넣어 주세요.") from e


def _level(pcm: np.ndarray) -> np.ndarray:
    """1초마다 소리 크기를 맞춘다. 작게 말한 부분을 통째로 놓치는 일이 줄어든다."""
    gain = 1.0
    for i in range(0, len(pcm), RATE):
        x = pcm[i : i + RATE].astype(np.float32) / 32768
        loud = float(np.sqrt((x**2).mean()))
        if loud > 0.002:  # 조용한 구간은 잡음만 키우게 되니 그대로 둔다
            gain = 0.5 * gain + 0.5 * min(0.08 / loud, 20)
        pcm[i : i + RATE] = np.clip(x * gain * 32767, -32768, 32767).astype(np.int16)
    return pcm


def _split(pcm: np.ndarray, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """긴 구간을 20초 안으로 나눈다. 말소리 찾기의 20초 한도는 쉬는 틈이 없으면 지켜지지 않아 1분 넘게도 나온다.
    길수록 느리고 빠뜨리는 말도 많다. (2026-12-30, 강의 10분: 39초 → 30초, 읽은 글자 5% 늘어남)"""
    step = RATE // 10
    out = []
    for a, b in spans:
        while b - a > MAX_SPAN * RATE:
            x = pcm[a + MIN_SPAN * RATE : a + MAX_SPAN * RATE].astype(np.float32)
            loud = np.convolve((x.reshape(-1, step) ** 2).mean(axis=1), [1, 1], "valid")  # 0.2초씩
            cut = a + MIN_SPAN * RATE + (int(loud.argmin()) + 1) * step
            out.append((a, cut))
            a = cut
        out.append((a, b))
    return out


def transcribe(path: Path, model_dir: Path, progress: Callable[[float], None] = lambda p: None) -> str:
    import sherpa_onnx as so

    pcm = _level(_samples(path).copy())

    def floats(a: int, b: int) -> np.ndarray:
        return pcm[a:b].astype(np.float32) / 32768

    cfg = so.VadModelConfig()
    cfg.silero_vad.model = str(model_dir / "silero_vad.onnx")
    cfg.silero_vad.min_silence_duration = TURN_PAUSE
    cfg.silero_vad.max_speech_duration = 20  # 길게 이어 말해도 20초쯤에서 끊어 읽는다
    cfg.sample_rate = RATE
    vad = so.VoiceActivityDetector(cfg, buffer_size_in_seconds=180)
    spans: list[tuple[int, int]] = []

    def drain():
        while not vad.empty():
            spans.append((vad.front.start, vad.front.start + len(vad.front.samples)))
            vad.pop()

    window = cfg.silero_vad.window_size
    for i in range(0, len(pcm) - window + 1, window):
        vad.accept_waveform(floats(i, i + window))
        drain()
    vad.flush()
    drain()
    spans = _split(pcm, spans)

    asr = so.OfflineRecognizer.from_sense_voice(
        model=str(model_dir / "sense-voice.onnx"), tokens=str(model_dir / "tokens.txt"),
        num_threads=2, use_itn=True, language="ko",
    )
    out, last_end = "", None
    for n, (a, b) in enumerate(spans):
        lo = spans[n - 1][1] if n else 0
        hi = spans[n + 1][0] if n + 1 < len(spans) else len(pcm)
        s = asr.create_stream()
        s.accept_waveform(RATE, floats(max(a - PAD, lo), min(b + PAD, hi)))  # 첫소리·끝소리가 잘리지 않게
        asr.decode_stream(s)
        text = mend(s.result.text)
        if text.strip(" .,?!"):
            gap = 0 if last_end is None else (a - last_end) / RATE
            pause = "\n\n" if gap >= PARA_PAUSE else "\n" if gap >= LINE_PAUSE and closed(out) else " "  # 말하다 만 자리에서는 줄을 바꾸지 않는다
            out += ("" if last_end is None else pause) + text
            last_end = b
        progress((n + 1) / len(spans))
    return tidy(out)
