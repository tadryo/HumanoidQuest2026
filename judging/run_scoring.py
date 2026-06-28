"""
採点 CLI — 提出物(振付 + テレメトリ)と審査員シートから最終スコアを算出する。

使い方:
  python -m judging.run_scoring \
      --routine submissions/T001/routine.json \
      --telemetry submissions/T001/telemetry.csv \
      --judges submissions/T001/judges.json \
      --out display/scores/T001.json

--judges を省略すると D 得点(技術点・客観)のみ算出して表示する。
出力 JSON はそのまま表示システム(display/scoreboard.py)が読み込む。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from shared.routine import Routine, validate
from .telemetry import analyze
from .scoring import JudgeSheet, score, compute_d, aggregate_e


def load_judges(path: str | None) -> list[JudgeSheet]:
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    # 形式: {"sheets": [{judge_id, composition, ...}, ...]}  または  [...]
    sheets = data["sheets"] if isinstance(data, dict) else data
    return [JudgeSheet(**s) for s in sheets]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="G1 ダンス競技 採点ツール")
    ap.add_argument("--routine", required=True)
    ap.add_argument("--telemetry", required=True)
    ap.add_argument("--judges", default=None)
    ap.add_argument("--out", default=None, help="スコア JSON 出力先")
    ap.add_argument("--track", default="matsu")
    ap.add_argument(
        "--skip-validate", action="store_true", help="振付バリデーションを省略"
    )
    args = ap.parse_args(argv)

    routine = Routine.load(args.routine)

    if not args.skip_validate:
        v = validate(routine)
        for w in v.warnings:
            print(f"[警告] {w}", file=sys.stderr)
        if not v.ok:
            print("[エラー] 振付が不正です:", file=sys.stderr)
            for e in v.errors:
                print(f"  - {e}", file=sys.stderr)
            return 2

    summary = analyze(args.telemetry, routine)
    judges = load_judges(args.judges)

    if judges:
        final = score(
            team_id=routine.team.team_id,
            school=routine.team.school,
            song_title=routine.song.title,
            summary=summary,
            judge_sheets=judges,
            track=args.track,
        )
        _print_full(final)
        if args.out:
            p = final.save(args.out)
            print(f"\n保存: {p}")
    else:
        d = compute_d(summary)
        print("=== D 得点(技術点・客観)のみ ===")
        print(f"  難度        : {d.difficulty_points:.2f} / 5")
        print(f"  ビート同期  : {d.beat_sync_points:.2f} / 3  "
              f"(R={d.detail['beat_sync_R']}, {d.detail['locked_period']})")
        print(f"  安定性      : {d.stability_points:.2f} / 2")
        print(f"  --- D 合計  : {d.d_score:.2f} / 10")
        if d.deductions:
            print("  減点:")
            for ded in d.deductions:
                print(f"    - {ded}")
        print("\n(審査員シート --judges を渡すと E 得点を含む総合を算出します)")

    return 0


def _print_full(final) -> None:
    d, e = final.d, final.e
    print(f"=== {final.school} / {final.team_id} — 『{final.song_title}』 ===")
    print(f"トラック: {final.track}")
    print("\n[D 得点 — テレメトリ自動算出 / 客観]")
    print(f"  難度        : {d.difficulty_points:.2f} / 5")
    print(f"  ビート同期  : {d.beat_sync_points:.2f} / 3  "
          f"(R={d.detail['beat_sync_R']}, {d.detail['locked_period']})")
    print(f"  安定性      : {d.stability_points:.2f} / 2")
    if d.deductions:
        for ded in d.deductions:
            print(f"    - {ded}")
    print(f"  D 合計      : {d.d_score:.2f} / 10")
    print("\n[E 得点 — 審査員パネル / 主観・枠内]")
    for axis, val in e.per_axis.items():
        print(f"  {axis:<6}: {val:.2f} / 10")
    if e.trimmed_judges:
        print(f"  (高低カット: {', '.join(e.trimmed_judges)})")
    print(f"  E 合計      : {e.e_score:.2f} / 10")
    print(f"\n★ 総合 (D+E): {final.total:.2f} / 20")


if __name__ == "__main__":
    raise SystemExit(main())
