"""CLI 入口（plan §11）。

串起 preprocess → transcribe → merge → build_sentences → translate → export，
带进度提示、成本预估、API 失败自动回退本地 Whisper、结束清理临时文件。

用法示例：
    python main.py input/talk.m4a --format md html docx
    python main.py input/talk.m4a --zh-only --mt-model gpt-4o-mini
    python main.py input/talk.m4a --asr-backend local --verbatim
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time

from dotenv import load_dotenv

import export as ex
import merge as mg
import preprocess as pp
import transcribe as tr
import translate as tl

OPENAI_RATE_PER_MIN = 0.006     # gpt-4o-transcribe 按分钟计费（plan §10）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))   # 脚本所在目录，便于从任意路径运行

# 把当前解释器所在目录（conda env 的 bin）加进 PATH，确保即使没 activate 也能找到
# 同环境里的 ffmpeg / ffprobe。
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")


def load_glossary(path: str) -> str:
    if not path or not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return "\n".join(
            ln.strip() for ln in f
            if ln.strip() and not ln.startswith("#")
        )


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="英文录音转写 + 中文翻译")
    ap.add_argument("input", help="输入音频文件（m4a / mp3 / wav 等）")
    ap.add_argument("--format", nargs="+", default=["md"],
                    choices=["md", "html", "docx"], help="输出格式，可多选")
    ap.add_argument("--asr-backend", default="auto",
                    choices=["auto", "openai", "local"], help="转写后端")
    ap.add_argument("--asr-model", default="gpt-4o-transcribe", help="OpenAI 转写模型")
    ap.add_argument("--local-model", default="large-v3-turbo", help="本地 Whisper 模型")
    ap.add_argument("--mt-model", default="gpt-4o", help="翻译模型（预览可用 gpt-4o-mini）")
    ap.add_argument("--glossary", default=os.path.join(SCRIPT_DIR, "glossary.txt"),
                    help="术语表路径")
    ap.add_argument("--output-dir", default=None,
                    help="输出目录（默认：和输入文件同目录）")
    ap.add_argument("--zh-only", action="store_true", help="只输出中文（默认中英对照）")
    ap.add_argument("--verbatim", action="store_true", help="保留口语磕巴，不润色")
    ap.add_argument("--keep-temp", action="store_true", help="保留临时切片文件")
    return ap.parse_args()


def main() -> None:
    load_dotenv(os.path.join(SCRIPT_DIR, ".env"))   # 始终读脚本目录下的 .env
    args = parse_args()

    if not os.path.exists(args.input):
        sys.exit(f"找不到输入文件：{args.input}")

    base = os.path.splitext(os.path.basename(args.input))[0]
    # 默认输出到输入文件所在目录；临时切片放脚本目录下的 .tmp
    out_dir = args.output_dir or os.path.dirname(os.path.abspath(args.input))
    work_dir = os.path.join(SCRIPT_DIR, ".tmp", base)
    os.makedirs(out_dir, exist_ok=True)
    glossary = load_glossary(args.glossary)

    t0 = time.time()

    print("① 预处理（转码 + 静音切片）…")
    chunks = pp.preprocess(args.input, work_dir)
    total_sec = sum(c.duration_sec for c in chunks)
    print(f"   切成 {len(chunks)} 段，总时长 {total_sec / 60:.1f} 分钟")
    if args.asr_backend in ("auto", "openai"):
        print(f"   预计转写成本 ≈ ${total_sec / 60 * OPENAI_RATE_PER_MIN:.2f}")

    print("② 转写…")
    segments = tr.transcribe(
        chunks, backend=args.asr_backend, glossary=glossary,
        openai_model=args.asr_model, local_model=args.local_model,
    )

    print("③ 合并…")
    segments = mg.merge(segments)

    print("④ 构建句级单元 + 翻译…")
    sentences = tl.build_sentences(segments)
    if not sentences:
        sys.exit("没有可翻译的内容（转写结果为空）。")
    sentences = tl.translate_sentences(
        sentences, glossary=glossary, model=args.mt_model, verbatim=args.verbatim,
    )

    print("⑤ 导出…")
    out_base = os.path.join(out_dir, base)
    paths = ex.export(
        sentences, out_base, formats=tuple(args.format),
        bilingual=not args.zh_only, zh_only=args.zh_only,
    )

    if not args.keep_temp:
        shutil.rmtree(work_dir, ignore_errors=True)

    print(f"\n完成（{time.time() - t0:.0f}s）。输出：")
    for p in paths:
        print(f"  - {p}")


if __name__ == "__main__":
    main()
