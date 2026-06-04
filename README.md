# Recording Translation Platform

A local command-line tool that transcribes long **English** audio recordings and
translates them into **Chinese**, exporting the result as Markdown, HTML, or Word.

Transcription runs on the OpenAI API (`gpt-4o-transcribe`) by default, with a
fully local **faster-whisper** fallback that needs no API key and no internet.
Translation runs on an OpenAI chat model. Audio slicing, merging, and
orchestration all happen locally.

---

## Features

- 🎙️ Handles multi-hour recordings (auto-splits on silence to stay under the API's 25 MB limit).
- 🌐 English → Chinese, sentence-aligned bilingual output (or Chinese-only).
- 📄 Exports to **Markdown / HTML / Word (.docx)**.
- 🔒 Offline fallback: `--asr-backend local` runs entirely on your machine, free.
- 📑 Glossary support for consistent names/terms across the whole transcript.
- 🛟 Auto-fallback: if the API fails (error / rate limit / offline), it switches to local Whisper.

## How it works

```
English audio
  ↓ preprocess.py   transcode to 16 kHz mono + split on silence
  ↓ transcribe.py   ASR (main: gpt-4o-transcribe / fallback: local Whisper)
  ↓ merge.py        stitch chunks back together by offset
  ↓ translate.py    EN → ZH, sentence-numbered alignment + glossary
  ↓ export.py       md / html / docx, bilingual / zh-only
```

---

## Requirements

- **Python 3.10+** (recommended via Conda/Miniforge — see below)
- **ffmpeg** (installed automatically through Conda, or via Homebrew/apt)
- An **OpenAI API key** with billing enabled — *only* if you use the API backend.
  The local backend (`--asr-backend local`) needs no key.

---

## 1. Download (clone the repo)

```bash
git clone https://github.com/<your-username>/recording-translation-platform.git
cd recording-translation-platform
```

> Replace `<your-username>` with your GitHub username after you push the project.

---

## 2. Installation

### Option A — Conda (recommended)

Conda installs **ffmpeg and the Python dependencies together** in one isolated
environment, so you don't need Homebrew.

```bash
# create an isolated environment
conda create -n RecordingTranslationPlatform python=3.11 -y
conda activate RecordingTranslationPlatform

# install ffmpeg into the environment
conda install -c conda-forge ffmpeg -y

# install Python dependencies
pip install -r requirements.txt
```

### Option B — venv + system ffmpeg

```bash
# install ffmpeg first
#   macOS:        brew install ffmpeg
#   Ubuntu/Debian: sudo apt install ffmpeg
#   Windows:      download from https://ffmpeg.org and add it to PATH

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure your API key

Copy the template and paste your key:

```bash
cp .env.example .env
```

Then open `.env` and set your key (no spaces, no quotes):

```
OPENAI_API_KEY=sk-your-real-key-here
```

- Get a key at <https://platform.openai.com/api-keys>.
- **Add billing/credits** at <https://platform.openai.com/settings/organization/billing>
  — the API is billed separately from ChatGPT Plus. A `$5` top-up lasts a long time.
- `.env` is git-ignored, so your key is never committed.

> Skipping this step? You can still run fully offline with `--asr-backend local`.

---

## 3. Run

Make sure the environment is active (`conda activate RecordingTranslationPlatform`),
then point the tool at an audio file:

```bash
python main.py "path/to/recording.m4a"
```

The output (e.g. `recording.md`) is written **next to the input file** by default.

### Common variations

```bash
# multiple output formats
python main.py recording.m4a --format md html docx

# Chinese only (no English column)
python main.py recording.m4a --zh-only

# cheaper translation model (preview quality)
python main.py recording.m4a --mt-model gpt-4o-mini

# fully local, no API key, no internet (downloads a Whisper model on first run)
python main.py recording.m4a --asr-backend local

# keep the original speech rhythm (don't smooth out um/uh, repeats)
python main.py recording.m4a --verbatim
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `input` | — | Path to the audio file (m4a / mp3 / wav / …) |
| `--format` | `md` | One or more of `md` `html` `docx` |
| `--asr-backend` | `auto` | `auto` (API, fall back to local) / `openai` / `local` |
| `--asr-model` | `gpt-4o-transcribe` | OpenAI transcription model |
| `--local-model` | `large-v3-turbo` | Local Whisper model (`large-v3` for best accuracy) |
| `--mt-model` | `gpt-4o` | Translation model (`gpt-4o-mini` for cheap preview) |
| `--glossary` | `glossary.txt` | Term/name glossary for consistent translation |
| `--output-dir` | input's folder | Where to write the results |
| `--zh-only` | off | Output Chinese only (default is bilingual) |
| `--verbatim` | off | Preserve spoken-language disfluencies |
| `--keep-temp` | off | Keep intermediate audio chunks |

### Optional: a short `transcribe` command

Add an alias so you can run it from anywhere without typing the full path
(replace the paths with your own):

```bash
# ~/.zshrc  (or ~/.bashrc)
alias transcribe='/opt/anaconda3/envs/RecordingTranslationPlatform/bin/python "/absolute/path/to/recording-translation-platform/main.py"'
```

Then:

```bash
source ~/.zshrc
transcribe "path/to/recording.m4a"
```

---

## Glossary

Edit `glossary.txt` to keep names and technical terms consistent. One per line:

```
OpenAI => OpenAI
Whisper => Whisper
transformer => Transformer
```

It's used both in the transcription prompt and during translation.

---

## Cost

- OpenAI transcription: ~$0.006/min ≈ **$0.36/hour**; translation a few cents.
  A one-hour recording typically costs **< $1** end to end.
- Local backend (`--asr-backend local`): **free** (uses your own CPU/GPU).

---

## Project structure

```
recording-translation-platform/
├── main.py            # CLI entry point / orchestration
├── preprocess.py      # ffmpeg transcode + silence-based slicing
├── transcribe.py      # OpenAI gpt-4o-transcribe / local Whisper
├── merge.py           # stitch chunks back together
├── translate.py       # batched EN→ZH with sentence alignment
├── export.py          # md / html / docx writers
├── glossary.txt       # names/terms (optional)
├── requirements.txt
├── .env.example       # copy to .env and add your key
└── Plan.md            # design notes
```

---

## Troubleshooting

| Symptom | Cause / Fix |
|---------|-------------|
| `invalid_api_key` (401) | Key is wrong/partial. Regenerate at platform.openai.com and recopy the whole string. |
| `insufficient_quota` (429) | No API credit. Add billing at the OpenAI billing page (separate from ChatGPT Plus). |
| `ffmpeg ... failed` / not found | ffmpeg isn't installed or not on PATH. Install it (see Installation) and activate the env. |
| First local run is slow | `faster-whisper` downloads a multi-GB model once, then caches it. |

---

## License

MIT (or choose your own).
