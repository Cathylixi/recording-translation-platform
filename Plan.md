# 英文录音转写 + 中文翻译平台 —— 构建计划

本地命令行运行：英文音频 → 英文文字 → 中文文字，导出 Markdown / HTML / Word。
转写默认走 OpenAI API（gpt-4o-transcribe），并支持本地 Whisper 作为 fallback；
翻译走 OpenAI chat 模型。本地负责切片、合并、编排。

## 1. 目标

- 输入：一个英文音频文件（m4a / mp3 / wav 等），时长可达数小时。
- 输出：中文译文（默认中英对照，可切纯中文）为 .md / .html / .docx。
- 中英对照以**句级对齐**呈现（英文句 ↔ 中文句），核对靠句子对齐而非时间戳。
- 主路径只有「转写」「翻译」两次走 OpenAI；fallback 路径可完全本地、不联网。

## 2. 整体流程

    英文音频
      ↓ preprocess.py     转码 + 静音处切片（v1 不加 overlap）
      ↓ transcribe.py     ASR（主：gpt-4o-transcribe / 备：本地 Whisper）
      ↓ merge.py          v1：按 offset 拼接（去重为可选项，见 §5）
      ↓ translate.py      英文 → 中文（句级编号对齐 + 术语一致 + 可选 verbatim）
      ↓ export.py         md / html / docx，bilingual（句级并排）/ zh-only

注：转写和翻译是**两个不同的模型、两次调用**；没有单一模型能把英文音频
一步变成中文（/translations 端点只转英文且仅支持 whisper-1，用不上）。

## 3. 转写后端：主 + fallback

transcribe.py 用统一接口，无论哪个后端都返回 `[(start_time, text), ...]`，
下游 merge/translate/export 不需要关心是谁转的。

### 主后端：OpenAI gpt-4o-transcribe（API）
- 比 whisper-1 准（WER 约 4.1% vs 5.3%）。
- 参数：`language="en"`；`prompt = glossary + 上一段结尾`（提专名拼写 + 边界连贯）。
- 限制：单文件 ≤25 MB，只返回 json/纯文本、**无词/句级时间戳**；
  时间精度退到 chunk 级（仅用作每个 chunk 开头的章节锚点，不做句级定位）。
- 因为有 25MB 上限，所以这条路必须切片（见第 4 节）。
- **防 prompt 幻觉**：gpt-4o-transcribe 在接近静音 / 超短片段上，可能把 prompt
  （glossary + 上段结尾）当成转写结果吐出来，污染结果。对每个 chunk 转写结果做一个
  sanity check：若输出与 prompt 高度重合、且该段能量极低（用 §4 silencedetect 信息判定），
  判为幻觉、置空。

### Fallback：本地 Whisper large-v3 / large-v3-turbo
- 触发：API 报错 / 限流 / 离线，或显式 `--asr-backend local`。
- 运行：通过 faster-whisper（CTranslate2，快且省内存）在本地跑，**不上传、免费**。
- 特点与主路径不同：
  - **没有 25MB 限制**，可整段或大块处理，切片仅为内存/进度，非必须。
  - **原生有 segment / word 级时间戳**——需要精确到句的时间戳时走这条路即可。
  - `large-v3`：最准，但要 GPU 才快；`large-v3-turbo`：快很多、精度略降、更适合 CPU。
  - 默认 fallback 用 `large-v3-turbo`（速度优先），要最高精度时切 `large-v3`。
  - 首次运行会下载几 GB 模型权重。
- 因为本地路径可在静音处干净切、且无尺寸限制，**不需要 overlap/去重**。

## 4. 切片（主要服务于 OpenAI 路径）

1. 转码为 16 kHz 单声道 MP3。
2. ffmpeg `silencedetect` 在**停顿处**切成 8–12 分钟 chunk，每段 <15–20 MB
   （留余量，不贴 25MB 硬上限）。记录每段起始 offset。
3. **v1 不加 overlap。** 在真正的静音处切，边界本就没词可丢，无需重叠。
   只有当实测发现某段连续无停顿、确实掉词时，再针对性加 1–2 秒 overlap
   并启用 §5 的去重（见下）。

## 5. 合并（merge.py）

- **v1：只按 offset 拼接**，保留每个 chunk 的起始时间作章节锚点。
  因为不加 overlap，没有重复内容，merge 退化成简单拼接——复杂度和 bug 面都小一截。
- **可选的去重（仅在 v1 实测掉词、回头加了 overlap 后才启用）：**
  - 只比对边界区域：上一段末尾 1–3 句 vs 下一段开头 1–3 句；相似度超阈值才删。
    **不要全局去重**，否则会误删口语里本来就重复的话（"so, so" / 重复强调）。
  - 模糊匹配（同段音频转两遍，标点/个别词会有出入，不会逐字相同）。
  - 在**英文阶段**去重，翻译之前做。
  - 这是整套逻辑里最脆的一段，所以默认不做，确有必要再加。

## 6. 翻译（translate.py）

- **模型做成 flag**（`--mt-model`）：
  - 最终成稿**默认用更强的 chat 模型**（如 gpt-4o 或更新的旗舰 GPT，按当前可用为准），
    中文成文、术语一致、语气都明显更好。
  - `gpt-4o-mini` 只当**快速预览 / 省钱档**，用来跑通流程、快速看效果。
  - 翻译这步本来就便宜（一小时文字成本几美分级别），用强模型出最终稿几乎不增成本。
- **分批，不一次全发**（长输入会漂移、漏段、把翻译做成概括）：
  - v1：chunk-level 整段翻译（先跑通）。
  - v2：把英文按句切成对齐单元，约 20–40 句一批带编号，
    要求返回同编号中文（JSON 结构化输出），保证英↔中一一对应。
    这份句级对齐同时是导出 bilingual 和核对的基础。
  - 每批带上一批结尾几句作上下文，保持指代/语气连贯。
- **术语一致**：全程带 glossary，保证人名/术语整篇翻译一致。
- **口语开关**：
  - 默认**通顺版**——自动抹平 um/uh、重复、半截话，输出干净中文。
  - `--verbatim`——保留口语磕巴感（翻译指令明确"保留犹豫/重复/不润色"；
    注意英文磕巴难 1:1 映射到中文，逐字保留会偏生硬）。

## 7. 术语表（glossary）来源

glossary 在转写 prompt 和翻译两处都用到，来源支持两种（可叠加）：
1. **手动**：用户提供一份 `glossary.txt`（英文术语/人名 → 期望中文）。
2. **自动 seed**：先跑一遍快速转写，自动抽取高频专有名词/人名，
   生成候选 glossary 供用户确认后回填。
注意 prompt 别堆太长，glossary 过长时只放最相关条目。

## 8. 导出（export.py）

- md / html / docx 三种格式。
- 默认 `--bilingual`：**句级并排**（英文句紧挨其中文译文，复用 §6 v2 的编号对齐），
  这是核对的主要抓手；每个 chunk 开头标**一个时间锚点**当章节标记，不做句级时间戳。
- `--zh-only`：输出纯中文。
- 若需要精确到句的时间戳对照，用本地 Whisper 路径（原生 segment 级）跑一版。

## 9. 技术栈

| 模块 | 选择 |
|------|------|
| 语言 | Python 3.10+ |
| 音频 | ffmpeg（silencedetect 切分 + 转码） |
| 转写（主） | OpenAI /audio/transcriptions，gpt-4o-transcribe |
| 转写（备） | 本地 Whisper large-v3 / large-v3-turbo（faster-whisper） |
| 翻译 | OpenAI chat 模型（强模型成稿 / gpt-4o-mini 预览） |
| Word | python-docx |
| HTML/MD | Python 字符串模板 |
| CLI | argparse |
| 密钥 | .env + python-dotenv |

## 10. 成本

- OpenAI 转写：约 $0.006/分钟 ≈ $0.36/小时；翻译几美分；一小时总计一般 < $1。
- 本地 Whisper fallback：免费（只耗本机算力）。

## 11. 实现步骤

- Step 0 环境：装 ffmpeg；`pip install openai python-docx python-dotenv faster-whisper`；
  `.env` 放 OPENAI_API_KEY（加进 .gitignore）。
- Step 1 `preprocess.py`：转码 + silencedetect 静音切片（不加 overlap），返回片段路径 + offset。
- Step 2 `transcribe.py`：统一接口；主 = gpt-4o-transcribe（language=en，
  prompt=glossary+上段结尾），备 = 本地 Whisper；输出带起始时间的 segment 列表。
- Step 3 `merge.py`：v1 按 offset 拼接，保留 chunk 时间；去重为可选项。
- Step 4 `translate.py`：v1 整段 → v2 句级编号对齐；glossary 一致；--verbatim；--mt-model。
- Step 5 `export.py`：md/html/docx；--bilingual（句级并排）/ --zh-only。
- Step 6 `main.py`：串全流程，带进度提示，API 失败自动回退本地 Whisper，结束清理临时文件。

## 12. 文件结构

    transcribe-translate/
    ├── PLAN.md
    ├── .env                 # OPENAI_API_KEY（gitignore）
    ├── .gitignore
    ├── requirements.txt
    ├── glossary.txt         # 人名/术语表（可手动或自动 seed）
    ├── main.py
    ├── preprocess.py        # ffmpeg 转码 + silencedetect 静音切分
    ├── transcribe.py        # 主：gpt-4o-transcribe / 备：本地 Whisper
    ├── merge.py             # v1 offset 拼接（可选边界去重）
    ├── translate.py         # 分批翻译 + glossary + verbatim + 模型 flag
    ├── export.py            # md / html / docx
    ├── input/
    └── output/

## 13. 里程碑

1. 5 分钟（或 30 秒）片段跑通：转写 → 翻译 → .md 句级中英对照。✅
2. 加静音切片，跑通完整一小时（OpenAI 路径，merge 仅按 offset 拼接）。
3. 接入本地 Whisper fallback，验证 API 失败自动回退。
4. 翻译 v2 句级编号对齐 + glossary 一致；加 --zh-only / --verbatim / --mt-model。
5. 加进度条、临时文件清理、成本/耗时提示。
6. （仅在实测掉词时）回头加 overlap + 边界去重。

## 14. 模型可用性（已查证 2026/06）
- **gpt-4o-transcribe / gpt-4o-mini-transcribe 直连 OpenAI API 可用**，跑在
  `/audio/transcriptions`，是当前推荐的新默认；`prompt` + `language` 参数均支持。
- 定价：transcribe $0.006/分钟（≈$0.36/小时）或 token $2.50/$10 每百万；
  mini-transcribe token $1.25/$5 每百万。25MB 上限仍在（切片必须）。
- 退役安排仅涉及 **Azure** 上的部分变体（含 gpt-4o-transcribe-diarize），
  直连 OpenAI 不受影响；本地 Whisper fallback 进一步兜底。