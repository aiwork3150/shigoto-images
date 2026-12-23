#!/usr/bin/env python3
"""ショート動画（1080x1920・30〜45秒が目安）を、台本 short.json から作る。声は VOICEVOX の読み上げ。

使い方: python3 scripts/make_short.py video/<日付>
  入力: <dir>/short.json
  出力: <dir>/short.mp4、<dir>/short_meta.json（長さ・使った声）

short.json の形:
{
  "theme": "kotoha",                # kotoha（ラベンダー）/ mina（夜空のネイビー）
  "voice": "四国めたん", "style": "あまあま", "speed": 1.05,   # ことはの声（2026-12-23〜。ミナは手順書の声）
  "tag": "送る前の一通",              # 上の小さなラベル
  "bg": "bg_main.jpg",                # 任意：全場面の背景（video/<日付>/ に置く Gemini の縦長画像）。場面ごとに "bg" で上書き可
  "teaser": "最後に、送っていい一文を見せます",   # 任意：全場面の上に出しっぱなしにする「結末の予告」（25字まで）
  "scenes": [
    {"type": "hook",    "text": "好きな人に\\nメリークリスマス、\\n送っていい？", "say": "読み上げる文"},
    {"type": "chat",    "label": "こんな下書き、ありませんか？", "bubbles": ["メリークリスマス🎄", "今日は何してるの？"], "say": "…"},
    {"type": "comment", "text": "返す場所が\\n4つもあるんです", "say": "…"},
    {"type": "chat",    "label": "直すと、こうなります", "bubbles": ["…"], "fixed": true, "say": "…"},
    {"type": "big",     "big": "5", "text": "今日の数字", "say": "…"},     # 大きな数字や言葉を見せる
    {"type": "summary", "title": "今日のまとめ", "items": ["…", "…", "…"], "say": "スクショしておいてね"},  # 一時停止して保存したくなる一覧（say は短く＝表示も短め）
    {"type": "cta",     "text": "全文はnoteで", "sub": "プロフィールのリンクから", "say": "…"}
  ]
}
VOICEVOX エンジン（http://127.0.0.1:50021）が動いていること。GitHub Actions では services で起動する。
"""
import html
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import wave

W, H = 1080, 1920
ENGINE = os.environ.get("VOICEVOX_URL", "http://127.0.0.1:50021")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")

THEMES = {
    # ことは：冬の窓辺の水彩に合う、ラベンダーとミルク色のすりガラス。見出しは丸ゴシック（Zen Maru Gothic）
    "kotoha": {"bg": "linear-gradient(170deg,#f6f1fb 0%,#ece3f6 55%,#e3d6f0 100%)", "ink": "#3b3346", "accent": "#8a68b8",
               "chipink": "#fff", "veil": "#f6effc", "dim": 0.18, "topfade": "rgba(40,24,60,.35)", "botfade": "rgba(40,24,60,.55)",
               "glass": "rgba(255,255,255,.62)", "glassline": "rgba(255,255,255,.75)", "ring": "#fff", "brandink": "#3b3346",
               "card": "rgba(255,255,255,.74)", "cardink": "#35293f", "labelink": "#3a2a50", "tshadow": "0 0 18px rgba(255,255,255,.9),0 0 6px rgba(255,255,255,.9)",
               "phonebg": "rgba(255,255,255,.9)", "phonebar": "rgba(246,240,252,.95)", "phonehead": "#5b4a70", "chatbg": "#c9d7ea", "metaink": "#5b6b80",
               "mark": "rgba(196,170,232,.55)", "bigfill": "linear-gradient(180deg,#fff 0%,#e6d6fb 100%)", "glow": "rgba(120,80,180,.6)",
               "dfont": "'Zen Maru Gothic','Noto Sans CJK JP',sans-serif", "dfont_pkg": "zen-maru-gothic", "dweights": (700, 900), "dw": 900,
               "kicker": "今日のLINE相談", "speaker": "ことは"},
    # ミナ：冬の夜空に金の差し色。見出しは明朝（Shippori Mincho B1）
    "mina": {"bg": "radial-gradient(900px 900px at 70% 10%,#24345a 0%,#141f3a 55%,#0b1226 100%)", "ink": "#f4efe2", "accent": "#e8c36a",
             "chipink": "#141f3a", "veil": "#0b1226", "dim": 0.3, "topfade": "rgba(5,10,25,.55)", "botfade": "rgba(5,10,25,.75)",
             "glass": "rgba(16,26,52,.55)", "glassline": "rgba(232,195,106,.45)", "ring": "#e8c36a", "brandink": "#f4efe2",
             "card": "rgba(14,22,46,.62)", "cardink": "#f6f0e0", "labelink": "#f6f0e0", "tshadow": "0 2px 18px rgba(0,0,0,.6)",
             "phonebg": "rgba(14,22,46,.85)", "phonebar": "rgba(20,31,58,.95)", "phonehead": "#e8c36a", "chatbg": "#1f2c4d", "metaink": "#c9c3b2",
             "mark": "rgba(232,195,106,.28)", "bigfill": "linear-gradient(180deg,#fff3cf 0%,#e8c36a 55%,#b8873a 100%)", "glow": "rgba(232,195,106,.45)",
             "dfont": "'Shippori Mincho B1','Noto Serif CJK JP',serif", "dfont_pkg": "shippori-mincho-b1", "dweights": (700, 800), "dw": 800,
             "kicker": "今日の暦", "speaker": "ミナ"},
}


def api(path, data=None, params=None):
    url = ENGINE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def speaker_id(name, style):
    for sp in json.loads(api("/speakers")):
        if sp["name"] == name:
            for st in sp["styles"]:
                if st["name"] == style:
                    return st["id"], sp["speaker_uuid"]
    raise SystemExit(f"声が見つかりません: {name} / {style}")


READ_FIX_PATH = os.path.join(ROOT, "data", "read_fix.json")


def read_fix(text):
    """読み間違いを直す置きかえ表（data/read_fix.json：{"数秘": "すうひ"}）。字幕はそのまま、読み上げだけ直す。"""
    if os.path.exists(READ_FIX_PATH):
        for k, v in sorted(json.load(open(READ_FIX_PATH, encoding="utf-8")).items(), key=lambda x: -len(x[0])):
            text = text.replace(k, v)
    return text


# 読みの確認（2026-12-23 運営者「読みが不安なものは、毎回確認してほしい」）
# 読み上げた文ごとに、VOICEVOX が実際に読んだカナを記録し、読み違えやすい語を含む文に印を付けて reading_check.md に出す。
READ_LOG = []
WATCH_PATH = os.path.join(ROOT, "data", "read_watch.json")
WATCH_DEFAULT = ["今日", "明日", "昨日", "一日", "1日", "何時", "何人", "何日", "上手", "下手", "辛い", "開く", "生物", "重複", "間に",
                 "後で", "行った", "入って", "一人", "二人", "今年", "来年", "人気", "大人", "最中", "本当", "汚れ", "人目", "目上",
                 "新月", "満月", "上弦", "下弦", "既読", "未読", "数秘", "誕生数", "通知", "本音", "元彼", "元カレ", "一言", "一通",
                 "初詣", "年末年始", "お正月", "素直", "大事", "分かる", "方が", "方法"]


def _watch_words():
    try:
        extra = json.load(open(WATCH_PATH, encoding="utf-8"))
    except Exception:
        extra = []
    return sorted(set(WATCH_DEFAULT + list(extra)), key=len, reverse=True)


def reading_flags(text):
    flags = []
    if re.search(r"[A-Za-z]", text):
        flags.append("英字")
    if re.search(r"[0-9０-９]", text):
        flags.append("数字")
    hit = [w for w in _watch_words() if w in text]
    if hit:
        flags.append("要確認の語：" + "・".join(hit[:6]))
    return flags


def write_reading_report(d):
    lines = ["# 読みの確認", "",
             "VOICEVOX が実際に読んだカナ（' はアクセント、/ と 、 は区切り）。印のある文は、読み違いがないか必ず目で確かめる。",
             "読み違いがあれば data/read_fix.json に「語」→「よみ」を足して作り直す（shigoto-images の render/<名>/tool/data/ にも同じものを置く）。", ""]
    n = sum(1 for r in READ_LOG if r["flags"])
    lines.insert(1, f"確認が必要な文：{n} / {len(READ_LOG)}")
    for i, r in enumerate(READ_LOG, 1):
        mark = "⚠ " + "／".join(r["flags"]) if r["flags"] else "OK"
        lines += [f"## {i}. {mark}", f"- 字幕：{r['text']}"]
        if r["fixed"] != r["text"]:
            lines.append(f"- 置きかえ後：{r['fixed']}")
        lines += [f"- 読み：{r['kana']}", ""]
    open(os.path.join(d, "reading_check.md"), "w", encoding="utf-8").write("\n".join(lines))
    print(f"[読みの確認] 確認が必要な文 {n} / {len(READ_LOG)}（reading_check.md）")


def synth(text, sid, speed, out):
    orig = text
    text = read_fix(text)
    q = json.loads(api("/audio_query", data=b"", params={"text": text, "speaker": sid}))
    READ_LOG.append({"text": orig, "fixed": text, "kana": q.get("kana", ""), "flags": reading_flags(orig)})
    q["speedScale"] = speed
    q["prePhonemeLength"] = 0.15
    q["postPhonemeLength"] = 0.35
    open(out, "wb").write(api("/synthesis", data=json.dumps(q).encode(), params={"speaker": sid}))
    with wave.open(out) as w:
        return w.getnframes() / w.getframerate()


def esc(s):
    return html.escape(s).replace("\\n", "<br>").replace("\n", "<br>")


FONTS_DIR = os.environ.get("FONTS_DIR", "")  # npm の @fontsource を置いた場所（Actions で入れる）。無ければ Noto で描く


def font_links(t):
    if not FONTS_DIR:
        return ""
    out = []
    for fam, ws in ((t["dfont_pkg"], t["dweights"]), ("zen-kaku-gothic-new", (500, 700, 900))):
        for w in ws:
            p = os.path.join(FONTS_DIR, fam, f"japanese-{w}.css")
            if os.path.exists(p):
                out.append(f'<link rel="stylesheet" href="file://{p}">')
            p = os.path.join(FONTS_DIR, fam, f"latin-{w}.css")
            if os.path.exists(p):
                out.append(f'<link rel="stylesheet" href="file://{p}">')
    return "\n".join(out)


def page(scene, spec, t, icon, vdir, idx=0, total=1):
    """2026-12-23 デザインを一新（運営者「ショート動画のデザインをオシャレに」）。
    Gemini の背景を全面に敷き、すりガラスのカード・表示用の書体・ストーリー風の進み具合で見せる。"""
    kind = scene["type"]
    bgname = scene.get("bg", spec.get("bg"))
    bgimg = "file://" + os.path.abspath(os.path.join(vdir, bgname)) if bgname and os.path.exists(os.path.join(vdir, bgname)) else ""
    blur = scene.get("blur", 0 if kind in ("hook", "cta") else 5)
    dim = scene.get("veil", 0.0 if kind in ("hook", "cta") else t["dim"])
    body = ""
    if kind == "hook":
        body = (f'<div class="hookbox"><div class="kick">{html.escape(t["kicker"])}</div>'
                f'<div class="hook">{esc(scene["text"])}</div></div>')
    elif kind == "chat":
        fixed = scene.get("fixed")
        bubbles = "".join(f'<div class="row"><span class="meta">{"既読" if k == len(scene["bubbles"]) - 1 else ""}</span>'
                          f'<div class="bub{" fixed" if fixed else ""}">{esc(b)}</div></div>' for k, b in enumerate(scene["bubbles"]))
        body = (f'<div class="label">{esc(scene.get("label", ""))}</div>'
                f'<div class="phone{" after" if fixed else ""}"><div class="ph-head"><span class="dot"></span>{"送る前に直した一通" if fixed else "送る前の下書き"}'
                f'<span class="badge">{"AFTER" if fixed else "BEFORE"}</span></div><div class="ph-body">{bubbles}</div></div>')
    elif kind == "comment":
        body = (f'<div class="comment"><div class="who"><img class="face" src="{icon}"><span>{html.escape(t["speaker"])}</span></div>'
                f'<div class="say">{esc(scene["text"])}</div></div>')
    elif kind == "big":
        body = (f'<div class="bigwrap"><div class="small">{esc(scene.get("text", ""))}</div><div class="big">{esc(scene["big"])}</div>'
                f'<div class="orn"></div><div class="small2">{esc(scene.get("sub", ""))}</div></div>')
    elif kind == "summary":
        items = "".join(f'<li><b>{k + 1}</b><span>{esc(x)}</span></li>' for k, x in enumerate(scene.get("items", [])))
        body = f'<div class="sum"><div class="sumt">{esc(scene.get("title", "今日のまとめ"))}</div><ol>{items}</ol><div class="save">保存して、あとで見返してね</div></div>'
    elif kind == "cta":
        body = (f'<div class="ctabox"><div class="ctat">{esc(scene["text"])}</div>'
                f'<div class="ctas">{esc(scene.get("sub", ""))}</div></div>')
    cap = esc(scene.get("say", ""))
    segs = "".join(f'<i class="{"on" if k < idx else ("now" if k == idx else "")}"></i>' for k in range(total))
    D, B = t["dfont"], "'Zen Kaku Gothic New','Noto Sans CJK JP','Noto Sans JP',sans-serif"
    return f"""<!doctype html><html><head><meta charset="utf-8">{font_links(t)}<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{background:{t['bg']};font-family:{B};color:{t['ink']};position:relative;-webkit-font-smoothing:antialiased}}
.bgimg{{position:absolute;inset:-30px;background:url("{bgimg}") center/cover no-repeat;filter:blur({blur}px) saturate(1.05)}}
.dim{{position:absolute;inset:0;background:{t['veil']};opacity:{dim}}}
.grad{{position:absolute;inset:0;background:linear-gradient(180deg,{t['topfade']} 0%,rgba(0,0,0,0) 22%,rgba(0,0,0,0) 58%,{t['botfade']} 100%)}}
.prog{{position:absolute;top:58px;left:56px;right:56px;display:flex;gap:10px;z-index:4}}
.prog i{{flex:1;height:7px;border-radius:7px;background:rgba(255,255,255,.35)}}
.prog i.on{{background:rgba(255,255,255,.95)}} .prog i.now{{background:linear-gradient(90deg,#fff 0 55%,rgba(255,255,255,.35) 55%)}}
.top{{position:absolute;top:100px;left:56px;display:flex;align-items:center;gap:20px;z-index:4;padding:12px 30px 12px 12px;border-radius:80px;
 background:{t['glass']};backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);border:1.5px solid {t['glassline']}}}
.top img{{width:92px;height:92px;border-radius:50%;object-fit:cover;border:3px solid {t['ring']}}}
.top .n{{font-family:{D};font-size:38px;font-weight:700;color:{t['brandink']};letter-spacing:.02em}}
.top .c{{font-size:26px;font-weight:700;color:{t['accent']};margin-top:2px}}
.main{{position:absolute;left:64px;right:64px;top:300px;bottom:560px;display:flex;flex-direction:column;justify-content:center;z-index:3}}
.hookbox{{position:absolute;left:56px;right:56px;bottom:560px;padding:46px 50px 54px;border-radius:44px;background:{t['card']};
 backdrop-filter:blur(22px);-webkit-backdrop-filter:blur(22px);border:1.5px solid {t['glassline']};box-shadow:0 30px 80px rgba(0,0,0,.28)}}
.kick{{display:inline-block;font-size:30px;font-weight:700;color:{t['accent']};border:2px solid {t['accent']};padding:6px 22px;border-radius:40px;margin-bottom:22px}}
.hook{{font-family:{D};font-size:88px;font-weight:{t['dw']};line-height:1.32;color:{t['cardink']};letter-spacing:.01em}}
.label{{font-family:{D};font-size:50px;font-weight:{t['dw']};color:{t['labelink']};margin-bottom:30px;text-align:center;text-shadow:{t['tshadow']}}}
.phone{{border-radius:46px;overflow:hidden;background:{t['phonebg']};box-shadow:0 30px 80px rgba(0,0,0,.3);border:1.5px solid {t['glassline']}}}
.ph-head{{display:flex;align-items:center;gap:16px;padding:26px 34px;font-size:32px;font-weight:700;color:{t['phonehead']};background:{t['phonebar']}}}
.ph-head .dot{{width:18px;height:18px;border-radius:50%;background:#06c755}}
.badge{{margin-left:auto;font-size:24px;letter-spacing:.12em;padding:6px 16px;border-radius:30px;background:rgba(0,0,0,.08)}}
.phone.after .badge{{background:#06c755;color:#fff}}
.ph-body{{padding:40px 34px 46px;display:flex;flex-direction:column;gap:22px;background:{t['chatbg']}}}
.row{{display:flex;justify-content:flex-end;align-items:flex-end;gap:12px}}
.meta{{font-size:22px;color:{t['metaink']};min-width:50px;text-align:right}}
.bub{{position:relative;background:#e9ecef;color:#1f2a1a;font-size:44px;line-height:1.45;padding:20px 30px;border-radius:34px;max-width:86%}}
.bub.fixed{{background:#06c755;color:#fff}}
.phone:not(.after) .bub{{background:#8de055}}
.comment{{display:flex;flex-direction:column;gap:26px}}
.who{{display:flex;align-items:center;gap:18px;font-size:32px;font-weight:700;color:{t['labelink']};text-shadow:{t['tshadow']}}}
.face{{width:110px;height:110px;border-radius:50%;object-fit:cover;border:4px solid {t['ring']}}}
.say{{position:relative;font-family:{D};font-size:76px;font-weight:{t['dw']};line-height:1.38;padding:50px 54px;border-radius:12px 46px 46px 46px;
 background:{t['card']};color:{t['cardink']};backdrop-filter:blur(22px);-webkit-backdrop-filter:blur(22px);border:1.5px solid {t['glassline']};box-shadow:0 30px 80px rgba(0,0,0,.25)}}
.bigwrap{{text-align:center;color:{t['labelink']};text-shadow:{t['tshadow']}}}
.small{{font-size:50px;font-weight:700}}
.big{{font-family:{D};font-size:380px;font-weight:{t['dw']};line-height:1.05;background:{t['bigfill']};-webkit-background-clip:text;background-clip:text;color:transparent;
 filter:drop-shadow(0 10px 40px {t['glow']})}}
.orn{{width:220px;height:3px;margin:10px auto 26px;background:linear-gradient(90deg,transparent,{t['accent']},transparent)}}
.small2{{font-size:46px;font-weight:700;line-height:1.5}}
.sum{{padding:54px 54px 46px;border-radius:46px;background:{t['card']};color:{t['cardink']};backdrop-filter:blur(22px);-webkit-backdrop-filter:blur(22px);
 border:1.5px solid {t['glassline']};box-shadow:0 30px 80px rgba(0,0,0,.25)}}
.sumt{{font-family:{D};font-size:58px;font-weight:{t['dw']};color:{t['accent']};margin-bottom:24px}}
.sum ol{{list-style:none}} .sum li{{display:flex;gap:22px;align-items:flex-start;font-size:48px;font-weight:700;line-height:1.45;padding:18px 0;border-top:1.5px solid {t['glassline']}}}
.sum li b{{flex:none;width:64px;height:64px;border-radius:50%;display:grid;place-content:center;font-size:34px;background:{t['accent']};color:{t['chipink']};margin-top:4px}}
.save{{margin-top:18px;font-size:30px;font-weight:700;color:{t['accent']};text-align:right}}
.ctabox{{position:absolute;left:56px;right:56px;bottom:560px;text-align:center;padding:50px 40px;border-radius:44px;background:{t['card']};color:{t['cardink']};
 backdrop-filter:blur(22px);-webkit-backdrop-filter:blur(22px);border:1.5px solid {t['glassline']};box-shadow:0 30px 80px rgba(0,0,0,.28)}}
.ctat{{font-family:{D};font-size:84px;font-weight:{t['dw']};line-height:1.3}}
.ctas{{display:inline-block;margin-top:26px;font-size:40px;font-weight:700;padding:16px 46px;border-radius:60px;background:{t['accent']};color:{t['chipink']}}}
.cap{{position:absolute;left:70px;right:70px;bottom:250px;min-height:150px;z-index:4;font-size:44px;line-height:1.55;font-weight:700;color:#fff;text-align:center;
 display:flex;align-items:center;justify-content:center;padding:22px 34px;border-radius:30px;background:rgba(18,16,24,.42);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
 text-shadow:0 2px 10px rgba(0,0,0,.35)}}
.teaser{{position:absolute;top:226px;left:56px;right:56px;z-index:4;font-size:36px;font-weight:700;color:{t['brandink']};text-align:center;padding:14px 24px;border-radius:24px;
 background:{t['glass']};backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);border:1.5px solid {t['glassline']}}}
.teaser::before{{content:"▶ ";color:{t['accent']}}}
</style></head><body>
{f'<div class="bgimg"></div>' if bgimg else ''}<div class="dim"></div><div class="grad"></div>
<div class="prog">{segs}</div>
<div class="top"><img src="{icon}"><div><div class="n">{html.escape(spec.get('name', ''))}</div><div class="c">{html.escape(spec.get('tag', ''))}</div></div></div>
{f'<div class="teaser">{esc(spec["teaser"])}</div>' if spec.get("teaser") and kind not in ("hook", "cta") else ''}
{body if kind in ("hook", "cta") else f'<div class="main">{body}</div>'}
<div class="cap">{cap}</div>
</body></html>"""


def main(d):
    spec = json.load(open(os.path.join(d, "short.json"), encoding="utf-8"))
    t = THEMES[spec.get("theme", "kotoha")]
    icon = "file://" + os.path.join(ROOT, "assets", "icon_face.jpg")
    sid, uuid = speaker_id(spec["voice"], spec.get("style", "ノーマル"))
    tmp = tempfile.mkdtemp()
    parts = []
    total = 0.0
    for i, sc in enumerate(spec["scenes"]):
        wav = os.path.join(tmp, f"a{i}.wav")
        dur = synth(sc["say"], sid, spec.get("speed", 1.05), wav) + 0.25
        htm = os.path.join(tmp, f"s{i}.html")
        png = os.path.join(tmp, f"s{i}.png")
        open(htm, "w", encoding="utf-8").write(page(sc, spec, t, icon, d, i, len(spec["scenes"])))
        subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files", "--virtual-time-budget=4000",
                        f"--window-size={W},{H}", f"--screenshot={png}", "file://" + htm], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        clip = os.path.join(tmp, f"c{i}.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-t", f"{dur:.2f}", "-i", png, "-i", wav,
                        "-filter_complex", f"[0:v]scale={W*2}:{H*2},zoompan=z='1+0.05*on/{max(1,int(dur*30))}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps=30,format=yuv420p,fade=t=in:st=0:d=0.2[v];[1:a]apad,atrim=0:{dur:.2f},aresample=44100[a]",
                        "-map", "[v]", "-map", "[a]", "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-c:a", "aac", "-b:a", "160k", "-ac", "2", clip], check=True)
        parts.append(clip)
        total += dur
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    out = os.path.join(d, "short.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", out], check=True)
    policy = json.loads(api("/speaker_info", params={"speaker_uuid": uuid})).get("policy", "")
    json.dump({"seconds": round(total, 1), "voice": spec["voice"], "style": spec.get("style", "ノーマル"),
               "credit": f"VOICEVOX:{spec['voice']}"}, open(os.path.join(d, "short_meta.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    open(os.path.join(d, "voice_policy.md"), "w", encoding="utf-8").write(policy)
    write_reading_report(d)
    shutil.rmtree(tmp)
    print(json.dumps({"short": out, "seconds": round(total, 1)}, ensure_ascii=False))
    if not 10 <= total <= 59:
        raise SystemExit(f"長さが {total:.1f} 秒（10〜59秒にする）")
    if not 30 <= total <= 45:
        print(f"[注意] 長さが {total:.1f} 秒（最後まで見てもらいやすい 30〜45 秒が目安）")


if __name__ == "__main__":
    main(sys.argv[1])
