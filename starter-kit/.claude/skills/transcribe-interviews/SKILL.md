---
name: transcribe-interviews
description: Use when the client data includes interview audio (WAV, MP3, M4A, voice notes) or subtitle files. Transcribes French locally with Whisper, with timestamps, flags low-confidence lines, and writes one transcript per file plus a CSV of all segments. Audio never leaves the laptop.
---

# Transcribe interviews

## Run

```bash
python .claude/skills/transcribe-interviews/scripts/transcribe.py data/audio --out outputs/transcripts --model small
```

- **Engine:** `faster-whisper` (fastest on a laptop CPU). It falls back to `openai-whisper` if that's what is installed.
- **Night before:** `pip install faster-whisper`, then run it once on any short French clip so the model downloads. On the day there may be no Wi-Fi.
- **Model size:** `small` takes about 1 to 2 minutes per 10 minutes of audio on a recent laptop. Use `medium` only if names come out wrong and time allows.
- **Files that are already text:** `.srt`, `.vtt` and `.txt` transcripts are converted to the same format. Lines like `Name: text` keep the speaker.
- **Re-runs:** files are cached by hash, so a re-run skips what's done.

## Output

- `outputs/transcripts/<name>.md`: one line per segment with `[mm:ss]`. Low-confidence lines end with ⚠.
- `outputs/transcripts/<name>.json`: segments with start, end, text, confidence and an ID like `interview_02#14`.
- `outputs/transcripts/transcripts.csv`: every segment of every file, ready for DuckDB and `interview-to-table`.

## Rules

- **Check every ⚠ line against the audio** before quoting it.
- **Check names, numbers and amounts by ear.** Whisper is weakest exactly there. `asr-eval` measures this on 3 hand-corrected minutes.
- **Quote with the segment ID,** so the pitch can link a quote to its timestamp (method step M2).
- **No speaker labels by default.** Only add speaker separation (diarisation) if it was tested the night before.
- **Personal data stays local.** Run `pii-guard` on the transcripts before any text goes to a model.

## Test

```bash
python .claude/skills/transcribe-interviews/scripts/selftest.py
```

It checks the subtitle and text import and the output format without needing a speech model.
