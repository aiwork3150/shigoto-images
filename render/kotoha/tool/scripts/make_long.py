#!/usr/bin/env python3
"""長い動画（1920x1080・8〜10分が目安。終了画面込みで15分を超えたら作らずに止める）を、台本 long.json から作る。声は VOICEVOX の読み上げ（ショートと同じ声）。

使い方: python3 scripts/make_long.py video/long/<日付>
  入力: <dir>/long.json と、台本で指定した画像（Gemini で作った横長 16:9 の画像。<dir>/ に置く）
  出力: <dir>/long.mp4、<dir>/thumb.png（1280x720 サムネイル）、<dir>/long_meta.json（長さ・チャプター・クレジット）
  試し: MOCK_TTS=1 を付けると、声の代わりに無音で作る（見た目の確認用。公開には使わない）

long.json の形:
{
  "theme": "kotoha",                      # kotoha / mina（make_short.py と同じ）
  "name": "恋のLINE相談室 ことは", "tag": "今週のLINE相談まとめ",
  "voice": "四国めたん", "style": "あまあま", "speed": 1.05,   # ことはの声（2026-12-23〜）
  "title": "動画のタイトル（説明欄・サムネイルの元）",
  "thumb": {"text": "サムネイルの大きな文字\\n2行まで", "img": "thumb.jpg"},
  "scenes": [
    {"type": "opening", "title": "画面に出す題名", "sub": "小さな一言", "img": "img_1.jpg", "say": "…"},
    {"type": "chapter", "title": "チャプター名（説明欄の目次にも入る）", "say": "…"},
    {"type": "talk",    "text": "画面の見出し\\n2行まで", "img": "img_2.jpg", "say": "…"},
    {"type": "chat",    "label": "こんな下書き、ありませんか？", "bubbles": ["…"], "fixed": false, "img": "img_3.jpg", "say": "…"},
    {"type": "points",  "title": "送る前に3つだけ", "items": ["…", "…"], "say": "…"},
    {"type": "big",     "big": "3", "text": "上の小さな文字", "sub": "下の文字", "say": "…"},
    {"type": "cta",     "text": "チェックリストはLINEで", "sub": "概要欄のリンクから", "img": "img_9.jpg", "say": "…"}
  ],
  "end_say": "最後の終了画面で読み上げる一言（20秒の終了画面は自動で足す）"
}
- say が長いときは「。」ごとに区切って、字幕と読み上げを分ける（字幕は1画面60字まで）。
- 画像は「img」に書いた名前のファイルを使う。無い場面は、テーマ色の無地で作る。
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_short import THEMES, api, speaker_id, synth, CHROME, ROOT, write_reading_report  # noqa: E402

W, H = 1920, 1080
END_SEC = 20.0
MAX_SEC = 15 * 60  # 運営者決定 2026-12-22：長い動画は15分以内
MOCK = os.environ.get("MOCK_TTS") == "1"


def esc(s):
    return html.escape(s or "").replace("\\n", "<br>").replace("\n", "<br>")


def chunks(say, n=60):
    """読み上げを字幕1画面ぶん（n字まで）に区切る。「。」「？」「！」で切り、長すぎる文は「、」でさらに切る。"""
    out = []
    for s in re.split(r"(?<=[。？！?!])", say.strip()):
        s = s.strip()
        if not s:
            continue
        while len(s) > n:
            cut = s.rfind("、", 0, n)
            cut = cut + 1 if cut > 10 else n
            out.append(s[:cut])
            s = s[cut:]
        out.append(s)
    merged = []
    for s in out:  # 短すぎる文は前とつなげる
        if merged and len(merged[-1]) + len(s) <= n and len(s) < 18:
            merged[-1] += s
        else:
            merged.append(s)
    return merged or [""]


def mock_wav(text, out):
    sec = max(1.2, len(text) * 0.13)
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(b"\x00\x00" * int(24000 * sec))
    return sec


def imgurl(vdir, name):
    p = os.path.join(vdir, name) if name else ""
    return "file://" + os.path.abspath(p) if name and os.path.exists(p) else ""


def page(sc, spec, t, icon, vdir, cap, chapter):
    kind = sc["type"]
    img = imgurl(vdir, sc.get("img"))
    full = kind in ("opening", "chapter")  # 画像を全面に敷く場面
    if kind == "opening":
        body = f'<div class="op"><div class="opt">{esc(sc.get("title"))}</div><div class="ops">{esc(sc.get("sub"))}</div></div>'
    elif kind == "chapter":
        body = f'<div class="ch"><div class="chn">{esc(sc.get("label", "CHAPTER"))}</div><div class="cht">{esc(sc.get("title"))}</div></div>'
    elif kind == "talk":
        body = f'<div class="talk">{esc(sc.get("text"))}</div>'
    elif kind == "chat":
        bub = "".join(f'<div class="bub{" fixed" if sc.get("fixed") else ""}">{esc(b)}</div>' for b in sc.get("bubbles", []))
        body = f'<div class="label">{esc(sc.get("label"))}</div><div class="phone">{bub}</div>'
    elif kind == "points":
        items = "".join(f"<li>{esc(x)}</li>" for x in sc.get("items", []))
        body = f'<div class="pts"><div class="ptt">{esc(sc.get("title"))}</div><ol>{items}</ol></div>'
    elif kind == "big":
        body = f'<div class="bigw"><div class="s1">{esc(sc.get("text"))}</div><div class="big">{esc(sc.get("big"))}</div><div class="s2">{esc(sc.get("sub"))}</div></div>'
    elif kind == "cta":
        body = f'<div class="cta"><img class="face" src="{icon}"><div class="ctat">{esc(sc.get("text"))}</div><div class="ctas">{esc(sc.get("sub"))}</div></div>'
    else:
        raise SystemExit(f"知らない場面の種類: {kind}")
    split = bool(img) and not full
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{background:{t['bg']};font-family:'Noto Sans CJK JP','Noto Sans JP',sans-serif;color:{t['ink']};position:relative}}
.full{{position:absolute;inset:0;background:url("{img}") center/cover no-repeat}}
.fullshade{{position:absolute;inset:0;background:linear-gradient(90deg,rgba(0,0,0,.62) 0%,rgba(0,0,0,.35) 55%,rgba(0,0,0,.05) 100%)}}
.side{{position:absolute;top:0;right:0;width:820px;height:{H}px;background:url("{img}") center/cover no-repeat}}
.side::before{{content:"";position:absolute;inset:0;background:linear-gradient(90deg,{t['veil']} 0%,rgba(0,0,0,0) 22%)}}
.top{{position:absolute;top:44px;left:60px;display:flex;align-items:center;gap:20px;z-index:3}}
.top img{{width:84px;height:84px;border-radius:50%;border:4px solid #fff;object-fit:cover}}
.top .n{{font-size:32px;font-weight:800;{'color:#fff;text-shadow:0 2px 10px rgba(0,0,0,.5)' if full else ''}}}
.top .c{{display:inline-block;margin-top:6px;background:{t['chip']};color:{t['chipink']};font-size:22px;font-weight:700;padding:4px 16px;border-radius:24px}}
.chap{{position:absolute;top:56px;right:{'60px' if not split else '860px'};font-size:24px;font-weight:700;color:{t['sub'] if not full else '#fff'};z-index:3}}
.main{{position:absolute;top:170px;bottom:250px;left:90px;right:{'930px' if split else '90px'};display:flex;flex-direction:column;justify-content:center;z-index:2}}
.op .opt{{font-size:92px;font-weight:900;line-height:1.25;color:#fff;text-shadow:0 4px 24px rgba(0,0,0,.5);max-width:1250px}}
.op .ops{{margin-top:28px;display:inline-block;background:{t['chip']};color:{t['chipink']};font-size:40px;font-weight:800;padding:10px 28px;border-radius:40px}}
.ch .chn{{font-size:34px;font-weight:800;letter-spacing:.1em;color:{t['chip']}}}
.ch .cht{{font-size:86px;font-weight:900;line-height:1.25;color:#fff;text-shadow:0 4px 24px rgba(0,0,0,.5);margin-top:12px}}
.talk{{font-size:{'78px' if split else '96px'};font-weight:900;line-height:1.35}}
.label{{font-size:40px;font-weight:800;color:{t['accent']};margin-bottom:26px}}
.phone{{background:{t['card']};border-radius:36px;padding:40px;display:flex;flex-direction:column;align-items:flex-end;gap:18px;max-width:900px}}
.bub{{background:#8de055;color:#1b2b14;font-size:40px;line-height:1.45;padding:16px 28px;border-radius:28px 28px 8px 28px;max-width:92%}}
.bub.fixed{{background:{t['line']};color:#fff}}
.pts{{background:{t['card']};border-radius:36px;padding:44px 56px;max-width:1300px}}
.ptt{{font-size:52px;font-weight:900;color:{t['accent']};margin-bottom:18px}}
.pts ol{{padding-left:60px}} .pts li{{font-size:46px;font-weight:800;line-height:1.5;margin:10px 0}}
.bigw{{text-align:center}} .s1{{font-size:46px;font-weight:800;color:{t['sub']}}}
.big{{font-size:260px;font-weight:900;color:{t['accent']};line-height:1.1}} .s2{{font-size:46px;font-weight:700}}
.cta{{display:flex;flex-direction:column;align-items:flex-start;gap:24px}}
.face{{width:200px;height:200px;border-radius:50%;border:6px solid #fff;object-fit:cover}}
.ctat{{font-size:80px;font-weight:900;line-height:1.3}} .ctas{{font-size:40px;color:{t['sub']}}}
.cap{{position:absolute;left:90px;right:{'930px' if split else '90px'};bottom:50px;min-height:150px;background:rgba(0,0,0,.62);color:#fff;
 font-size:40px;line-height:1.5;font-weight:700;padding:20px 34px;border-radius:22px;display:flex;align-items:center;z-index:3}}
</style></head><body>
{'<div class="full"></div><div class="fullshade"></div>' if full and img else ''}
{'<div class="side"></div>' if split else ''}
<div class="top"><img src="{icon}"><div><div class="n">{html.escape(spec.get('name', ''))}</div><div class="c">{html.escape(spec.get('tag', ''))}</div></div></div>
{f'<div class="chap">{html.escape(chapter)}</div>' if chapter and kind != 'chapter' else ''}
<div class="main">{body}</div>
{f'<div class="cap">{esc(cap)}</div>' if cap else ''}
</body></html>"""


def endpage(spec, t, icon):
    """YouTube の終了画面（動画2つ＋登録）を置くための枠つき画面"""
    boxes = "".join(f'<div class="box" style="left:{x}px"><div class="bl">{lb}</div><div class="bi">▶</div></div>'
                    for x, lb in ((140, "次に見る動画"), (1060, "おすすめの動画")))
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{background:{t['bg']};font-family:'Noto Sans CJK JP','Noto Sans JP',sans-serif;color:{t['ink']};position:relative}}
.t{{position:absolute;top:70px;left:90px;font-size:62px;font-weight:900}}
.box{{position:absolute;top:480px;width:720px;height:405px;border:8px solid {t['accent']};border-radius:20px;background:{t['card']}}}
.bl{{position:absolute;top:-80px;left:0;background:{t['chip']};color:{t['chipink']};font-size:34px;font-weight:800;padding:8px 26px;border-radius:30px}}
.bi{{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:110px;color:{t['accent']};opacity:.4}}
.sub{{position:absolute;top:90px;right:180px;width:200px;height:200px;border-radius:50%;border:8px solid #fff;overflow:hidden}}
.sub img{{width:100%;height:100%;object-fit:cover}}
.f{{position:absolute;bottom:60px;left:0;right:0;text-align:center;font-size:40px;font-weight:800;color:{t['accent']}}}
</style></head><body>
<div class="t">見てくれて、ありがとう</div>
<div class="sub"><img src="{icon}"></div>
{boxes}
<div class="f">{html.escape(spec.get('end_note', '概要欄のリンクもあわせてどうぞ'))}</div>
</body></html>"""


def thumbpage(spec, t, vdir):
    th = spec.get("thumb", {})
    img = imgurl(vdir, th.get("img"))
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:1280px;height:720px;overflow:hidden}}
body{{background:{t['bg']};font-family:'Noto Sans CJK JP','Noto Sans JP',sans-serif;position:relative}}
.i{{position:absolute;inset:0;background:url("{img}") center/cover no-repeat}}
.s{{position:absolute;inset:0;background:linear-gradient(90deg,rgba(0,0,0,.7) 0%,rgba(0,0,0,.35) 60%,rgba(0,0,0,0) 100%)}}
.x{{position:absolute;left:56px;top:50%;transform:translateY(-50%);max-width:880px;font-size:86px;font-weight:900;line-height:1.22;color:#fff;
 text-shadow:0 4px 18px rgba(0,0,0,.6);-webkit-text-stroke:2px rgba(0,0,0,.25)}}
.c{{position:absolute;left:56px;top:40px;background:{t['chip']};color:{t['chipink']};font-size:32px;font-weight:900;padding:8px 24px;border-radius:30px}}
</style></head><body><div class="i"></div><div class="s"></div>
<div class="c">{html.escape(spec.get('tag', ''))}</div><div class="x">{esc(th.get('text', spec.get('title', '')))}</div></body></html>"""


def shot(htm_text, png, size, tmp):
    htm = png[:-4] + ".html"
    open(htm, "w", encoding="utf-8").write(htm_text)
    subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files",
                    f"--window-size={size[0]},{size[1]}", f"--screenshot={png}", "file://" + htm], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def clip(png, wav, dur, out):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-t", f"{dur:.2f}", "-i", png, "-i", wav,
                    "-filter_complex", f"[0:v]format=yuv420p,fade=t=in:st=0:d=0.15[v];[1:a]apad,atrim=0:{dur:.2f},aresample=44100[a]",
                    "-map", "[v]", "-map", "[a]", "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "22",
                    "-c:a", "aac", "-b:a", "160k", "-ac", "2", out], check=True)


def ts(sec):
    s = int(sec)
    return f"{s // 60}:{s % 60:02d}"


def main(d):
    d = os.path.abspath(d)
    spec = json.load(open(os.path.join(d, "long.json"), encoding="utf-8"))
    t = dict(THEMES[spec.get("theme", "kotoha")])
    # make_short.py のデザイン一新（2026-12-22）で消えた色の名前を、新しい色から補う
    t.setdefault("chip", t["accent"])
    t.setdefault("sub", t.get("metaink", t["ink"]))
    t.setdefault("line", t["accent"])  # 直した一通の吹き出し（白文字）
    icon = "file://" + os.path.join(ROOT, "assets", "icon_face.jpg")
    if MOCK:
        sid = uuid = None
        say = mock_wav
    else:
        sid, uuid = speaker_id(spec["voice"], spec.get("style", "ノーマル"))
        say = lambda text, out: synth(text, sid, spec.get("speed", 1.05), out)  # noqa: E731
    tmp = tempfile.mkdtemp()
    parts, total, n = [], 0.0, 0
    chapters = [{"t": "0:00", "title": "はじめに"}]
    chapter = ""
    for sc in spec["scenes"]:
        if sc["type"] == "chapter":
            chapter = sc.get("title", "")
            if total > 0:
                chapters.append({"t": ts(total), "title": chapter})
        for cap in chunks(sc.get("say", "")):
            n += 1
            wav, png, mp4 = (os.path.join(tmp, f"{n:03d}.{x}") for x in ("wav", "png", "mp4"))
            dur = (say(cap, wav) if cap else mock_wav("　" * 12, wav)) + 0.3
            shot(page(sc, spec, t, icon, d, cap, chapter), png, (W, H), tmp)
            clip(png, wav, dur, mp4)
            parts.append(mp4)
            total += dur
            if total + END_SEC > MAX_SEC:
                sys.exit(f"[止めました] 長さが15分を超えます（ここまでで {total / 60:.1f} 分）。台本の say を減らしてください（目安2,400〜3,000字）")
    # 終了画面（20秒以上）
    n += 1
    wav, png, mp4 = (os.path.join(tmp, f"{n:03d}.{x}") for x in ("wav", "png", "mp4"))
    end_text = spec.get("end_say", "見てくれて、ありがとうございました。チャンネル登録も、よろしくお願いします。")
    sec = say(end_text, wav)
    shot(endpage(spec, t, icon), png, (W, H), tmp)
    clip(png, wav, max(END_SEC, sec + 1.0), mp4)
    parts.append(mp4)
    total += max(END_SEC, sec + 1.0)
    if total > MAX_SEC:
        sys.exit(f"[止めました] 長さが {total / 60:.1f} 分で、15分を超えます。台本の say を減らしてください")

    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    out = os.path.join(d, "long.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", out], check=True)
    shot(thumbpage(spec, t, d), os.path.join(d, "thumb.png"), (1280, 720), tmp)
    meta = {"seconds": round(total, 1), "title": spec.get("title", ""), "chapters": chapters,
            "voice": spec.get("voice"), "credit": f"VOICEVOX:{spec.get('voice')}", "mock": MOCK}
    json.dump(meta, open(os.path.join(d, "long_meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not MOCK:
        policy = json.loads(api("/speaker_info", params={"speaker_uuid": uuid})).get("policy", "")
        open(os.path.join(d, "voice_policy.md"), "w", encoding="utf-8").write(policy)
    write_reading_report(d)
    shutil.rmtree(tmp)
    print(json.dumps({"long": out, "seconds": round(total, 1), "chapters": chapters}, ensure_ascii=False))
    if len(chapters) < 3:
        print("[注意] チャプターが3つ未満（YouTube の目次は 0:00 から3つ以上で表示される）")
    if not 360 <= total <= 900:
        print(f"[注意] 長さが {total / 60:.1f} 分（目安は8〜10分・上限15分）")


if __name__ == "__main__":
    main(sys.argv[1])
