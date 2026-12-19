#!/usr/bin/env python3
"""Transcribe French interview audio locally, with timestamps. Audio never leaves the laptop.

Usage:
    python transcribe.py AUDIO_DIR [--out outputs/transcripts] [--model small] [--language fr]

Also converts existing .srt / .vtt / .txt transcripts into the same output format.
Engine: faster-whisper if installed (fastest on CPU), else openai-whisper.
Outputs per file: <name>.json (segments), <name>.md ([mm:ss] lines), plus transcripts.csv for all files.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm", ".mp4"}
TEXT_EXT = {".srt", ".vtt", ".txt"}
LOW_LOGPROB = -1.0       # below this, a segment is flagged for a human check
HIGH_NO_SPEECH = 0.6


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def clock(seconds):
    seconds = int(seconds or 0)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}" if seconds >= 3600 \
        else f"{seconds // 60:02d}:{seconds % 60:02d}"


def ts_to_seconds(ts):
    ts = ts.strip().replace(",", ".")
    parts = [float(p) for p in ts.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    h, m, s = parts
    return h * 3600 + m * 60 + s


def parse_subtitles(text):
    """Parse SRT or WebVTT into segments."""
    segs = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip())
    for b in blocks:
        lines = [l for l in b.splitlines() if l.strip() and l.strip() != "WEBVTT"]
        times = next((l for l in lines if "-->" in l), None)
        if not times:
            continue
        start, end = [t.split()[0] for t in times.split("-->")]
        body = " ".join(l for l in lines[lines.index(times) + 1:]).strip()
        body = re.sub(r"<[^>]+>", "", body)
        speaker = None
        m = re.match(r"^\s*(?:<v\s+([^>]+)>|([A-Z][\w .'-]{0,30}):\s)", " ".join(lines[lines.index(times) + 1:]))
        if m:
            speaker = (m.group(1) or m.group(2)).strip()
            body = re.sub(r"^\s*[A-Z][\w .'-]{0,30}:\s", "", body)
        if body:
            segs.append({"start": ts_to_seconds(start), "end": ts_to_seconds(end), "text": body, "speaker": speaker,
                         "avg_logprob": None, "no_speech_prob": None})
    return segs


def parse_plain(text):
    """Plain text: one segment per non-empty line, no timestamps. 'Name: text' keeps the speaker."""
    segs = []
    for line in text.splitlines():
        if not line.strip():
            continue
        m = re.match(r"^\s*([A-Z][\w .'-]{0,30}):\s+(.*)$", line)
        segs.append({"start": None, "end": None, "text": (m.group(2) if m else line).strip(),
                     "speaker": m.group(1).strip() if m else None, "avg_logprob": None, "no_speech_prob": None})
    return segs


def load_engine(model_size):
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(model_size, device="cpu", compute_type="int8")

        def run(path, language):
            segments, _ = model.transcribe(str(path), language=language, vad_filter=True, beam_size=5)
            return [{"start": s.start, "end": s.end, "text": s.text.strip(), "speaker": None,
                     "avg_logprob": s.avg_logprob, "no_speech_prob": s.no_speech_prob} for s in segments]
        return run, f"faster-whisper {model_size}"
    except ImportError:
        pass
    try:
        import whisper
        model = whisper.load_model(model_size)

        def run(path, language):
            r = model.transcribe(str(path), language=language)
            return [{"start": s["start"], "end": s["end"], "text": s["text"].strip(), "speaker": None,
                     "avg_logprob": s.get("avg_logprob"), "no_speech_prob": s.get("no_speech_prob")} for s in r["segments"]]
        return run, f"openai-whisper {model_size}"
    except ImportError:
        return None, None


def flag(seg):
    lp, ns = seg.get("avg_logprob"), seg.get("no_speech_prob")
    return bool((lp is not None and lp < LOW_LOGPROB) or (ns is not None and ns > HIGH_NO_SPEECH))


def write_outputs(out_dir, name, source, file_hash, engine, segments):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(segments):
        s["id"] = f"{name}#{i + 1}"
        s["check"] = flag(s)
    (out_dir / f"{name}.json").write_text(json.dumps(
        {"source": str(source), "sha256": file_hash, "engine": engine, "segments": segments},
        ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# Transcript: {name}", "", f"Source: `{Path(source).name}` (sha256 {file_hash[:12]}), engine: {engine}.",
             "Lines marked ⚠ have low confidence: check them against the audio before quoting.", ""]
    for s in segments:
        t = f"[{clock(s['start'])}] " if s["start"] is not None else ""
        who = f"**{s['speaker']}:** " if s.get("speaker") else ""
        lines.append(f"{t}{who}{s['text']}{' ⚠' if s['check'] else ''}")
    (out_dir / f"{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return segments


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio_dir")
    ap.add_argument("--out", default="outputs/transcripts")
    ap.add_argument("--model", default="small", help="tiny, base, small, medium, large-v3")
    ap.add_argument("--language", default="fr")
    args = ap.parse_args()

    files = sorted(p for p in Path(args.audio_dir).rglob("*") if p.suffix.lower() in AUDIO_EXT | TEXT_EXT)
    if not files:
        sys.exit(f"No audio or transcript files in {args.audio_dir}")
    engine_run, engine_name = None, None
    rows = []
    for p in files:
        name = re.sub(r"\W+", "_", p.stem).strip("_")
        h = sha256(p)
        cached = Path(args.out) / f"{name}.json"
        if cached.exists() and json.loads(cached.read_text(encoding="utf-8")).get("sha256") == h:
            segs = json.loads(cached.read_text(encoding="utf-8"))["segments"]
            print(f"cached       {p.name}")
        elif p.suffix.lower() in TEXT_EXT:
            text = p.read_text(encoding="utf-8", errors="replace")
            segs = parse_subtitles(text) if "-->" in text else parse_plain(text)
            segs = write_outputs(args.out, name, p, h, f"imported {p.suffix}", segs)
            print(f"imported     {p.name}: {len(segs)} segments")
        else:
            if engine_run is None:
                engine_run, engine_name = load_engine(args.model)
                if engine_run is None:
                    sys.exit("No speech engine. Install one: pip install faster-whisper  (or openai-whisper), "
                             "and download the model the night before.")
            segs = write_outputs(args.out, name, p, h, engine_name, engine_run(p, args.language))
            print(f"transcribed  {p.name}: {len(segs)} segments, {sum(s['check'] for s in segs)} to check")
        for s in segs:
            rows.append([name, s["id"], s.get("start"), s.get("end"), s.get("speaker") or "", s["text"], s.get("check", False)])
    with open(Path(args.out) / "transcripts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "segment_id", "start_s", "end_s", "speaker", "text", "check"])
        w.writerows(rows)
    print(f"{len(rows)} segments -> {args.out}/transcripts.csv")


if __name__ == "__main__":
    main()
