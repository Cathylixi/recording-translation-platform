"""统一转写接口（plan §3）。

主后端 = OpenAI gpt-4o-transcribe；备 = 本地 faster-whisper。
两者都返回 list[Segment]，下游 merge/translate/export 不关心来源。

防 prompt 幻觉：gpt-4o-transcribe 在接近静音 / 超短片段上可能把 prompt
（glossary + 上段结尾）当成转写吐回来。对每段做 sanity check：输出与 prompt
高度重合、且该段能量极低 → 判幻觉、置空。
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

from preprocess import Chunk

SILENT_DB = -40.0            # 低于此平均音量视为接近静音
HALLUCINATION_RATIO = 0.7    # 输出与 prompt 相似度高于此值视为幻觉
PREV_TAIL_WORDS = 40         # 取上段末尾多少词作下段 prompt 上下文


@dataclass
class Segment:
    start_time: float        # 绝对时间（秒），相对原音频起点
    text: str
    is_chunk_start: bool = False    # 是否为某 chunk 的开头（导出时作章节锚点）


def _looks_like_hallucination(text: str, prompt: str, mean_volume_db: float) -> bool:
    if not text.strip() or not prompt.strip():
        return False
    if mean_volume_db > SILENT_DB:          # 有正常音量，不判幻觉
        return False
    ratio = SequenceMatcher(None, text.strip().lower(), prompt.strip().lower()).ratio()
    return ratio >= HALLUCINATION_RATIO


def _build_prompt(glossary: str, prev_tail: str) -> str:
    return "\n".join(p for p in (glossary, prev_tail) if p).strip()


def transcribe_openai(chunks: list[Chunk], glossary: str,
                      model: str = "gpt-4o-transcribe") -> list[Segment]:
    from openai import OpenAI

    client = OpenAI()
    segments: list[Segment] = []
    prev_tail = ""
    for i, ch in enumerate(chunks):
        prompt = _build_prompt(glossary, prev_tail)
        with open(ch.path, "rb") as f:
            resp = client.audio.transcriptions.create(
                model=model,
                file=f,
                language="en",
                prompt=prompt or None,
                response_format="text",
            )
        text = (resp if isinstance(resp, str) else getattr(resp, "text", str(resp))).strip()

        if _looks_like_hallucination(text, prompt, ch.mean_volume_db):
            print(f"   [chunk {i}] 检测到 prompt 幻觉（静音段），已置空")
            text = ""

        segments.append(Segment(start_time=ch.offset_sec, text=text, is_chunk_start=True))
        if text:
            prev_tail = " ".join(text.split()[-PREV_TAIL_WORDS:])
    return segments


def transcribe_local(chunks: list[Chunk],
                     model_name: str = "large-v3-turbo") -> list[Segment]:
    from faster_whisper import WhisperModel

    # device/compute_type="auto"：有 GPU 用 GPU，否则回落 CPU
    model = WhisperModel(model_name, device="auto", compute_type="auto")
    segments: list[Segment] = []
    for ch in chunks:
        segs, _info = model.transcribe(ch.path, language="en")
        first = True
        for s in segs:                       # 本地后端原生有 segment 级时间戳
            txt = s.text.strip()
            if not txt:
                continue
            segments.append(Segment(
                start_time=ch.offset_sec + s.start,
                text=txt,
                is_chunk_start=first,
            ))
            first = False
    return segments


def transcribe(chunks: list[Chunk], *, backend: str = "auto", glossary: str = "",
               openai_model: str = "gpt-4o-transcribe",
               local_model: str = "large-v3-turbo") -> list[Segment]:
    if backend == "local":
        return transcribe_local(chunks, local_model)
    if backend == "openai":
        return transcribe_openai(chunks, glossary, openai_model)
    # auto：先走 OpenAI，失败（报错 / 限流 / 离线）回退本地 Whisper
    try:
        return transcribe_openai(chunks, glossary, openai_model)
    except Exception as e:                    # noqa: BLE001 —— 回退是有意的兜底
        print(f"   OpenAI 转写失败（{e}），回退本地 Whisper…")
        return transcribe_local(chunks, local_model)
