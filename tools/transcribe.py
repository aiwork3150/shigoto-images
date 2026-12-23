#!/usr/bin/env python3
"""NotebookLM の音声解説（video/<日付>/audio.*）を文字起こしして transcript.json / transcript.txt を作る。

使い方: python3 scripts/transcribe.py video/2026-12-16
"""
import json
import os
import subprocess
import sys

import numpy as np

from faster_whisper import WhisperModel


def main(d):
    audio = next(os.path.join(d, f) for f in sorted(os.listdir(d)) if f.startswith("audio."))
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", audio, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"])
    pcm = np.frombuffer(raw, dtype=np.float32)  # av を使わずに ffmpeg で読み込む
    segs, info = model.transcribe(pcm, language="ja", vad_filter=True, beam_size=1)
    out = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs]
    json.dump({"duration": round(info.duration, 2), "segments": out},
              open(os.path.join(d, "transcript.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(d, "transcript.txt"), "w", encoding="utf-8") as f:
        for s in out:
            m, sec = divmod(int(s["start"]), 60)
            f.write(f"[{m}:{sec:02d}] {s['text']}\n")
    print(f"{len(out)} 区切り・{info.duration:.0f}秒")


if __name__ == "__main__":
    main(sys.argv[1])
