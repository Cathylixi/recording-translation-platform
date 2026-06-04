"""合并（plan §5）。

v1：只按时间排序拼接，保留每个 chunk 的起始锚点。因为不加 overlap，没有重复
内容，merge 就是简单拼接。

边界去重是可选项（plan §5 标注：这是整套逻辑里最脆的一段，默认不做）。只有当
v1 实测掉词、回头加了 overlap 时才启用；下面留了 dedup 的扩展点。
"""
from __future__ import annotations

from difflib import SequenceMatcher

from transcribe import Segment


def merge(segments: list[Segment], *, dedup: bool = False,
          threshold: float = 0.85) -> list[Segment]:
    segs = sorted(segments, key=lambda s: s.start_time)
    if dedup:
        segs = _dedup_boundaries(segs, threshold)
    return segs


def full_text(segments: list[Segment]) -> str:
    return " ".join(s.text for s in segments if s.text.strip())


def _dedup_boundaries(segs: list[Segment], threshold: float) -> list[Segment]:
    """仅在相邻 chunk 边界处比对，删掉下一段开头与上一段结尾重复的句子。

    只比对边界区域（plan §5）：不要全局去重，否则会误删口语里本来就重复的话
    （"so, so" / 重复强调）。仅在启用 overlap 后才有意义。
    """
    if len(segs) < 2:
        return segs

    out = [segs[0]]
    for cur in segs[1:]:
        prev_tail = " ".join(out[-1].text.split()[-30:])
        cur_head = " ".join(cur.text.split()[:30])
        ratio = SequenceMatcher(None, prev_tail.lower(), cur_head.lower()).ratio()
        if ratio >= threshold and prev_tail and cur_head:
            # 边界重复：丢掉 cur 与 prev 重叠的开头词
            cur_words = cur.text.split()
            cur = Segment(
                start_time=cur.start_time,
                text=" ".join(cur_words[30:]),
                is_chunk_start=cur.is_chunk_start,
            )
        out.append(cur)
    return out
