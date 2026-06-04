"""音频预处理（plan §4）。

转码为 16 kHz 单声道 mp3，并在静音处切成 8–12 分钟的 chunk。
v1 不加 overlap —— 在真正的停顿处切，边界本就没词可丢。

对外接口：preprocess(input_path, work_dir, ...) -> list[Chunk]
每个 Chunk 带 offset_sec（在原音频中的起始时间）和 mean_volume_db
（平均音量，供 transcribe 做 prompt 幻觉判定，见 plan §3）。
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass


@dataclass
class Chunk:
    path: str
    offset_sec: float       # 该 chunk 在原音频中的起始时间
    duration_sec: float
    mean_volume_db: float    # 平均音量，越小越接近静音


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def _ffprobe_duration(path: str) -> float:
    cp = _run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ])
    try:
        return float(cp.stdout.strip())
    except ValueError:
        raise RuntimeError(f"ffprobe 读取时长失败：\n{cp.stderr}")


def _transcode(src: str, dst: str) -> None:
    """整段转码为 16 kHz 单声道 mp3。"""
    _run(["ffmpeg", "-y", "-i", src, "-ac", "1", "-ar", "16000", "-b:a", "64k", dst])
    if not os.path.exists(dst):
        raise RuntimeError(f"ffmpeg 转码失败，请确认已安装 ffmpeg 且输入可读：{src}")


def _detect_silence_midpoints(path: str, noise_db: float, min_dur: float) -> list[float]:
    """用 silencedetect 找静音区间，返回每段静音的中点作为候选切点。"""
    cp = _run([
        "ffmpeg", "-i", path,
        "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}",
        "-f", "null", "-",
    ])
    starts = [float(m) for m in re.findall(r"silence_start: ([0-9.]+)", cp.stderr)]
    ends = [float(m) for m in re.findall(r"silence_end: ([0-9.]+)", cp.stderr)]
    return sorted((s + e) / 2.0 for s, e in zip(starts, ends))


def _plan_cuts(duration: float, mids: list[float],
               target: float, max_sec: float, min_sec: float) -> list[float]:
    """从 0 开始，贪心地在静音点切片：每段尽量接近 target，落在 [min, max] 内；
    若该窗口内没有静音点，则在 max 处硬切（应对连续无停顿的长段）。"""
    cuts = [0.0]
    while duration - cuts[-1] > max_sec:
        last = cuts[-1]
        lo, hi = last + min_sec, last + max_sec
        ideal = last + target
        cands = [m for m in mids if lo <= m <= hi]
        nxt = min(cands, key=lambda m: abs(m - ideal)) if cands else hi
        cuts.append(nxt)
    cuts.append(duration)
    return cuts


def _measure_volume(path: str) -> float:
    cp = _run(["ffmpeg", "-i", path, "-af", "volumedetect", "-f", "null", "-"])
    m = re.search(r"mean_volume: (-?[0-9.]+) dB", cp.stderr)
    return float(m.group(1)) if m else 0.0


def _extract(src: str, start: float, end: float, dst: str) -> None:
    _run([
        "ffmpeg", "-y", "-i", src, "-ss", str(start), "-to", str(end),
        "-ac", "1", "-ar", "16000", "-b:a", "64k", dst,
    ])


def preprocess(input_path: str, work_dir: str, *,
               target_chunk_sec: float = 600.0,
               max_chunk_sec: float = 720.0,
               min_chunk_sec: float = 120.0,
               silence_noise_db: float = -35.0,
               silence_min_dur: float = 0.5) -> list[Chunk]:
    os.makedirs(work_dir, exist_ok=True)
    norm = os.path.join(work_dir, "normalized.mp3")
    _transcode(input_path, norm)
    duration = _ffprobe_duration(norm)

    if duration <= max_chunk_sec:
        cuts = [0.0, duration]            # 短音频：单 chunk，免切
    else:
        mids = _detect_silence_midpoints(norm, silence_noise_db, silence_min_dur)
        cuts = _plan_cuts(duration, mids, target_chunk_sec, max_chunk_sec, min_chunk_sec)

    chunks: list[Chunk] = []
    for i in range(len(cuts) - 1):
        start, end = cuts[i], cuts[i + 1]
        path = os.path.join(work_dir, f"chunk_{i:03d}.mp3")
        _extract(norm, start, end, path)
        chunks.append(Chunk(
            path=path,
            offset_sec=start,
            duration_sec=end - start,
            mean_volume_db=_measure_volume(path),
        ))
    return chunks
