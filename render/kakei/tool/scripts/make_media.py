#!/usr/bin/env python3
"""Instagram のカルーセル画像（1080x1350）と、縦動画（1080x1920・読み上げ付き）を作る。

使い方:
  python3 scripts/make_media.py <media-queue の id> <出力フォルダ>   # 画像と動画
  NO_VOICE=1 python3 scripts/make_media.py <id> <出力フォルダ>       # 音声なしで試す（無音・字幕だけ）

読み上げは VOICEVOX（http://localhost:50021）。声は 四国めたん（ノーマル）。
動画と説明文には「VOICEVOX:四国めたん」の表記を入れる（VOICEVOX の利用規約）。
数字は posts/media-queue.json に書いたものだけを使う（このスクリプトは文章を作らない）。
"""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.join(os.path.dirname(__file__), "..")
QUEUE = os.path.join(ROOT, "posts", "media-queue.json")
VOICEVOX = os.environ.get("VOICEVOX_URL", "http://localhost:50021")
SPEAKER = int(os.environ.get("VOICEVOX_SPEAKER", "2"))  # 2 = 四国めたん（ノーマル）
CREDIT = "音声：VOICEVOX:四国めたん"

BG = (250, 244, 234)
CARD = (255, 252, 246)
INK = (62, 48, 38)
BROWN = (150, 104, 72)
GREEN = (92, 128, 82)
SUB = (120, 104, 90)
YELLOW = (236, 214, 126)

FONTS = {
    "black": "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
    "bold": "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "medium": "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
}
EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"


def font(kind, size):
    return ImageFont.truetype(FONTS[kind], size, index=0)


def emoji(ch, size):
    f = ImageFont.truetype(EMOJI, 109)
    im = Image.new("RGBA", (140, 140), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((6, 6), ch, font=f, embedded_color=True)
    im = im.crop(im.getbbox() or (0, 0, 140, 140))
    return im.resize((size, size), Image.LANCZOS)


def wrap(d, text, f, maxw):
    lines = []
    for para in text.split("\n"):
        line = ""
        for ch in para:
            if d.textlength(line + ch, font=f) > maxw and line:
                # 行頭に句読点を置かない
                if ch in "、。）」！？":
                    line += ch
                    ch = ""
                lines.append(line)
                line = ch
            else:
                line += ch
        if line:
            lines.append(line)
    return lines


def draw_lines(d, x, y, lines, f, fill, gap):
    for ln in lines:
        d.text((x, y), ln, font=f, fill=fill)
        y += f.size + gap
    return y


def frame(page, total):
    W, H = 1080, 1350
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((48, 48, W - 48, H - 48), 36, fill=CARD, outline=BROWN, width=5)
    d.text((88, H - 92), "家計やりくり｜やりこママの値上げ対策", font=font("bold", 26), fill=SUB, anchor="lm")
    d.text((W - 88, H - 92), f"{page}/{total}", font=font("bold", 28), fill=SUB, anchor="rm")
    return im, d


def cover(item, total):
    im, d = frame(1, total)
    W = 1080
    if item.get("icon"):
        im.paste(e := emoji(item["icon"], 190), ((W - 190) // 2, 150), e)
    y = 400
    size = 84
    while size > 56 and any(d.textlength(t, font=font("black", size)) > W - 200 for t in item["title"].split("\n")):
        size -= 4  # 改行を指定した行が1行に収まるまで文字を小さくする
    f = font("black", size)
    lines = wrap(d, item["title"], f, W - 200)
    for ln in lines:
        d.text((W // 2, y), ln, font=f, fill=INK, anchor="ma")
        y += 110
    y += 30
    f2 = font("bold", 44)
    for ln in wrap(d, item.get("subtitle", ""), f2, W - 220):
        d.text((W // 2, y), ln, font=f2, fill=BROWN, anchor="ma")
        y += 64
    d.rounded_rectangle((W // 2 - 230, 1080, W // 2 + 230, 1160), 40, fill=GREEN)
    d.text((W // 2, 1120), "めくって確認 ▶", font=font("black", 38), fill="white", anchor="mm")
    return im


def slide(item, k, s, total):
    im, d = frame(k, total)
    W = 1080
    col = GREEN if s.get("color") == "green" else BROWN
    head = s["head"]
    fh = font("black", 56)
    tw = d.textlength(head, font=fh) + 80
    d.rounded_rectangle(((W - tw) // 2, 110, (W + tw) // 2, 210), 50, fill=col)
    d.text((W // 2, 160), head, font=fh, fill="white", anchor="mm")
    y = 270
    if s.get("icon"):
        im.paste(e := emoji(s["icon"], 170), ((W - 170) // 2, y), e)
        y += 210
    if s.get("big"):
        fb = font("black", 120)
        d.text((W // 2, y), s["big"], font=fb, fill=col, anchor="ma")
        y += 170
    fbody = font("bold", 46)
    lines = wrap(d, s["body"], fbody, W - 220)
    y = draw_lines(d, 110, y + 10, lines, fbody, INK, 26)
    if s.get("note"):
        fn = font("medium", 30)
        draw_lines(d, 110, max(y + 30, 1060), wrap(d, s["note"], fn, W - 220), fn, SUB, 12)
    return im


def last(item, total):
    im, d = frame(total, total)
    W = 1080
    d.rounded_rectangle((110, 130, 330, 195), 30, fill=YELLOW)
    d.text((220, 162), "今日やること", font=font("black", 32), fill=INK, anchor="mm")
    f = font("black", 58)
    y = draw_lines(d, 110, 240, wrap(d, item["today"], f, W - 220), f, GREEN, 30)
    y = max(y + 60, 640)
    d.line((110, y, W - 110, y), fill=(225, 214, 198), width=3)
    f2 = font("bold", 40)
    y = draw_lines(d, 110, y + 50, wrap(d, item["cta"], f2, W - 220), f2, INK, 22)
    fs = font("medium", 28)
    draw_lines(d, 110, 1110, wrap(d, "出典：" + item["source"], fs, W - 220), fs, SUB, 10)
    return im


GEMINI_DIR = os.path.join(ROOT, "posts", "media-images")


def gemini_pages(item, total):
    """Gemini で作った画像（posts/media-images/<id>/1.jpg〜）がそろっていれば、それを使う。"""
    d = os.path.join(GEMINI_DIR, item["id"])
    paths = [os.path.join(d, f"{i}.jpg") for i in range(1, total + 1)]
    if not all(os.path.exists(p) for p in paths):
        return None
    pages = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        w, h = im.size  # 4:5 に合わせて中央を切り抜く
        tw, th = (w, round(w * 1.25)) if h >= w * 1.25 else (round(h / 1.25), h)
        im = im.crop(((w - tw) // 2, (h - th) // 2, (w + tw) // 2, (h + th) // 2)).resize((1080, 1350), Image.LANCZOS)
        pages.append(im)
    return pages


def make_images(item, out):
    total = len(item["slides"]) + 2
    pages = gemini_pages(item, total)
    if pages:
        print(f"Gemini の画像を使う：{item['id']}", file=sys.stderr)
    else:
        print(f"Gemini の画像がないので、テンプレートで作る：{item['id']}", file=sys.stderr)
        pages = [cover(item, total)] + [slide(item, i + 2, s, total) for i, s in enumerate(item["slides"])] + [last(item, total)]
    paths = []
    for i, im in enumerate(pages, 1):
        p = os.path.join(out, f"{item['id']}_{i}.jpg")
        im.save(p, quality=92)
        paths.append(p)
    return pages, paths


def voice(text, path):
    q = urllib.parse.urlencode({"text": text, "speaker": SPEAKER})
    with urllib.request.urlopen(urllib.request.Request(f"{VOICEVOX}/audio_query?{q}", method="POST"), timeout=120) as r:
        query = json.loads(r.read())
    query["speedScale"] = 1.15
    req = urllib.request.Request(f"{VOICEVOX}/synthesis?speaker={SPEAKER}", data=json.dumps(query).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as r:
        open(path, "wb").write(r.read())


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    return float(out)


def video_frame(page, caption):
    W, H = 1080, 1920
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((W // 2, 150), "家計やりくり", font=font("black", 60), fill=BROWN, anchor="mm")
    d.text((W // 2, 225), "やりこママの値上げ対策", font=font("bold", 36), fill=SUB, anchor="mm")
    im.paste(page, (0, 285))
    # 字幕
    f = font("black", 46)
    lines = wrap(d, caption, f, W - 140)[:3]
    top = 1660
    d.rounded_rectangle((40, top - 20, W - 40, top + len(lines) * 62 + 10), 24, fill=(62, 48, 38))
    y = top
    for ln in lines:
        d.text((W // 2, y), ln, font=f, fill="white", anchor="ma")
        y += 62
    d.text((W - 40, H - 30), CREDIT, font=font("medium", 26), fill=SUB, anchor="rb")
    return im


def sentences(text):
    out, cur = [], ""
    for ch in text:
        cur += ch
        if ch in "。！？":
            out.append(cur.strip())
            cur = ""
    if cur.strip():
        out.append(cur.strip())
    return out


def make_video(item, pages, out):
    narr = item["narration"]
    assert len(narr) == len(pages), "narration は画像の枚数と同じ数にする"
    parts, tmp = [], []
    n = 0
    for page, line in zip(pages, narr):
        for sent in sentences(line):
            n += 1
            png = os.path.join(out, f"v{n}.png")
            wav = os.path.join(out, f"v{n}.wav")
            mp4 = os.path.join(out, f"v{n}.mp4")
            video_frame(page, sent).save(png)
            if os.environ.get("NO_VOICE") == "1":
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                                "-t", f"{max(1.5, len(sent) / 7):.2f}", wav], check=True)
            else:
                voice(sent, wav)
            secs = duration(wav) + 0.35
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", png, "-i", wav,
                            "-af", "volume=2.0,apad", "-t", f"{secs:.2f}", "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
                            "-tune", "stillimage", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", mp4],
                           check=True)
            parts.append(mp4)
            tmp += [png, wav, mp4]
    lst = os.path.join(out, "list.txt")
    open(lst, "w").write("".join(f"file '{os.path.abspath(p)}'\n" for p in parts))
    final = os.path.join(out, f"{item['id']}.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", final], check=True)
    for p in tmp + [lst]:
        os.remove(p)
    return final, duration(final)


def main(item_id, out):
    os.makedirs(out, exist_ok=True)
    item = next(q for q in json.load(open(QUEUE, encoding="utf-8")) if q["id"] == item_id)
    pages, paths = make_images(item, out)
    final, secs = make_video(item, pages, out)
    print(json.dumps({"images": paths, "video": final, "seconds": round(secs, 1)}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
