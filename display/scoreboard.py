"""
表示システム — 大会用ライブスコアボードサーバ (標準ライブラリのみ)。

judging/run_scoring.py が出力したスコア JSON 群 (display/scores/*.json) を読み込み、
会場スクリーン向けのリーダーボードと演出用リビール画面を配信する。

使い方:
  python -m display.scoreboard --scores display/scores --port 8000
  → ブラウザで http://localhost:8000/        (リーダーボード)
                http://localhost:8000/reveal  (1 チームずつ得点発表)

エンドポイント:
  GET /              リーダーボード HTML
  GET /reveal        リビール HTML
  GET /api/scores    集計 JSON (全チームを総合降順)
  GET /api/scores/<team_id>  単一チーム
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).parent


def load_scores(scores_dir: Path) -> list[dict]:
    items = []
    for p in sorted(scores_dir.glob("*.json")):
        try:
            items.append(json.loads(p.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    items.sort(key=lambda x: x.get("total", 0), reverse=True)
    for rank, it in enumerate(items, 1):
        it["rank"] = rank
    return items


class Handler(BaseHTTPRequestHandler):
    scores_dir: Path = Path("display/scores")

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, obj) -> None:
        self._send(200, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _send_file(self, name: str) -> None:
        path = HERE / name
        if not path.exists():
            self._send(404, b"not found", "text/plain")
            return
        self._send(200, path.read_bytes(), "text/html; charset=utf-8")

    def do_GET(self):  # noqa: N802
        route = urlparse(self.path).path
        if route in ("/", "/index.html"):
            self._send_file("scoreboard.html")
        elif route == "/reveal":
            self._send_file("reveal.html")
        elif route == "/api/scores":
            self._send_json(load_scores(self.scores_dir))
        elif route.startswith("/api/scores/"):
            tid = route.rsplit("/", 1)[-1]
            match = next(
                (s for s in load_scores(self.scores_dir) if s.get("team_id") == tid),
                None,
            )
            if match:
                self._send_json(match)
            else:
                self._send(404, b'{"error":"not found"}',
                           "application/json; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def log_message(self, *args):  # 静かに
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="G1 ダンス競技 表示システム")
    ap.add_argument("--scores", default="display/scores", help="スコア JSON ディレクトリ")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="0.0.0.0")
    args = ap.parse_args(argv)

    scores_dir = Path(args.scores)
    scores_dir.mkdir(parents=True, exist_ok=True)
    Handler.scores_dir = scores_dir

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"表示システム起動: http://localhost:{args.port}/")
    print(f"  リーダーボード : http://localhost:{args.port}/")
    print(f"  リビール       : http://localhost:{args.port}/reveal")
    print(f"  スコア監視     : {scores_dir.resolve()}  (Ctrl+C で停止)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n停止しました。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
