# 動画づくり（ことは・ミナ）

2026-12-23 から、ことは・ミナのショートと長い動画は、このリポジトリの GitHub Actions「動画を作る」で作る（公開リポジトリは Actions の時間が無料枠に数えられないため）。

- ショート：`render/<kotoha|mina>/short/<日付>/` に short.json と背景画像（bg_main.jpg・bg_soft.jpg）を置いて push → `shorts/<名>/<日付>.mp4` ができる（short_meta.json・voice_policy.md は同じフォルダに保存）。
- 長い動画：`render/<kotoha|mina>/long/<日付>/` に long.json・画像・thumb.jpg を置いて push → `long/<名>/<日付>.mp4` と `long/<名>/<日付>_thumb.png`。
- 置いてよいのは公開してよいもの（公開する動画の台本・画像）だけ。
- 作る道具は `render/<名>/tool/`。正本は note-renai-kit・note-spi-kit の scripts/。向こうで make_short.py・make_long.py を直したら、ここにも同じものをコピーする。
