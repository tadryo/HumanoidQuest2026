"""
審査員コンソール — 審査員が E 得点(構成/音楽性/独創性/表現)を入力する CLI。

各審査員が自分の端末で実行し、チームごとに 4 軸を 0-10 で入力する。
結果は judges.json に追記され、run_scoring.py が読み込む。

使い方:
  python -m judging.judge_console --judge J1 --team T001 \
      --out submissions/T001/judges.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .scoring import AXIS_JA


def _ask_score(label: str) -> float:
    while True:
        raw = input(f"  {label} (0-10): ").strip()
        try:
            v = float(raw)
        except ValueError:
            print("    数値で入力してください。")
            continue
        if 0 <= v <= 10:
            return v
        print("    0〜10 の範囲で入力してください。")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="審査員 E 得点入力コンソール")
    ap.add_argument("--judge", required=True, help="審査員 ID")
    ap.add_argument("--team", required=True, help="対象チーム ID")
    ap.add_argument("--out", required=True, help="judges.json の出力先")
    args = ap.parse_args(argv)

    print(f"審査員 {args.judge} — チーム {args.team} の演技点 (E) を入力します。")
    print("各軸 0-10。芸術評価は主観ですが、軸に沿って評価してください。\n")

    sheet = {"judge_id": args.judge}
    for axis in ("composition", "musicality", "originality", "performance"):
        sheet[axis] = _ask_score(AXIS_JA[axis])
    sheet["comment"] = input("  コメント(任意): ").strip()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        data = json.loads(out.read_text(encoding="utf-8"))
        if isinstance(data, list):
            data = {"sheets": data}
    else:
        data = {"team_id": args.team, "sheets": []}

    # 同じ審査員の既存シートは上書き
    data["sheets"] = [s for s in data["sheets"] if s.get("judge_id") != args.judge]
    data["sheets"].append(sheet)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    mean = sum(sheet[a] for a in ("composition", "musicality", "originality", "performance")) / 4
    print(f"\n保存しました → {out}  (あなたの平均: {mean:.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
