"""翻译（plan §6）。

英文 → 中文，句级编号对齐，分批发送，glossary 全篇一致，--verbatim 开关。
句级对齐的产物同时是导出 bilingual 和核对的基础（plan §8）。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from transcribe import Segment

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class Sentence:
    index: int
    en: str
    time_anchor: float | None = None    # 仅每个 chunk 的第一句带锚点（章节标记）
    zh: str = ""


def build_sentences(segments: list[Segment]) -> list[Sentence]:
    """把转写 segment 拆成句级对齐单元。每个 chunk 的第一句继承该 chunk 的起始
    时间作锚点，其余为 None。"""
    sentences: list[Sentence] = []
    idx = 0
    for seg in segments:
        if not seg.text.strip():
            continue
        parts = [p.strip() for p in _SENT_SPLIT.split(seg.text.strip()) if p.strip()]
        for j, part in enumerate(parts):
            anchor = seg.start_time if (seg.is_chunk_start and j == 0) else None
            sentences.append(Sentence(index=idx, en=part, time_anchor=anchor))
            idx += 1
    return sentences


def _system_prompt(glossary: str, verbatim: bool) -> str:
    rules = [
        "你是专业的英译中字幕翻译。把每条英文句子翻译成自然、准确的简体中文。",
        "严格保持输入与输出的编号一一对应：每个 index 必须有且只有一条对应译文，不要合并或拆分。",
    ]
    if verbatim:
        rules.append("保留口语的犹豫、重复、半截话，不要润色或省略（um/uh 等语气可保留）。")
    else:
        rules.append("自动抹平 um/uh、口头重复与半截话，输出干净通顺的中文。")
    if glossary:
        rules.append("以下术语 / 人名必须按指定译法保持全篇一致：\n" + glossary)
    rules.append('只返回 JSON，格式：{"translations": [{"index": <int>, "zh": "<译文>"}, ...]}')
    return "\n".join(rules)


def translate_sentences(sentences: list[Sentence], *, glossary: str = "",
                        model: str = "gpt-4o", verbatim: bool = False,
                        batch_size: int = 30, context_tail: int = 3) -> list[Sentence]:
    from openai import OpenAI

    client = OpenAI()
    system = _system_prompt(glossary, verbatim)
    by_index = {s.index: s for s in sentences}

    for start in range(0, len(sentences), batch_size):
        batch = sentences[start:start + batch_size]
        tail = sentences[max(0, start - context_tail):start]   # 上文，仅供理解
        ctx = ""
        if tail:
            ctx = "上文（仅供理解语境，不要翻译、不要返回）：\n" \
                  + "\n".join(s.en for s in tail) + "\n\n"
        payload = [{"index": s.index, "en": s.en} for s in batch]
        user = ctx + "翻译以下句子：\n" + json.dumps(payload, ensure_ascii=False)

        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        data = json.loads(resp.choices[0].message.content)
        for item in data.get("translations", []):
            tgt = by_index.get(item.get("index"))
            if tgt is not None:
                tgt.zh = (item.get("zh") or "").strip()

        done = min(start + batch_size, len(sentences))
        print(f"   翻译进度 {done}/{len(sentences)}")
    return sentences
