"""
サンプル大会データ生成 — デモ・動作確認用。

3 校分の振付・テレメトリ・審査員シートを作り、採点して
display/scores/ に書き出す。表示システムの動作確認にそのまま使える。

  python -m samples.generate_sample_event
  python -m display.scoreboard   # 別ターミナルで起動して確認
"""

from __future__ import annotations

from pathlib import Path

from shared.routine import Routine, Team, Song, Move
from judging.telemetry import analyze
from judging.scoring import JudgeSheet, score
from tests.fixtures import generate

ROOT = Path(__file__).resolve().parent.parent
SUB = ROOT / "samples" / "submissions"
SCORES = ROOT / "display" / "scores"

TEAMS = [
    # (team_id, 校名, 曲, BPM, quality, seed, 審査員平均の傾向)
    ("T001", "青葉総合高校", "Neon Pulse", 128, "good", 11, 8.0),
    ("T002", "桜丘高校", "ヒカリ", 100, "good", 22, 7.0),
    ("T003", "港工業高校", "Breakdown", 140, "bad", 33, 5.5),
]


def routine_for(team_id, school, song, bpm) -> Routine:
    return Routine(
        team=Team(team_id=team_id, school=school, members=["生徒A", "生徒B"]),
        song=Song(title=song, bpm=bpm, duration_sec=28.0),
        moves=[
            Move(0, 4, "pose"),
            Move(4, 8, "walk", {"vx": 0.5}),
            Move(12, 4, "side_step", {"vy": 0.4}),
            Move(16, 4, "arc_walk", {"vx": 0.4, "wz": 0.4}),
            Move(20, 4, "turn", {"wz": 1.0}),
            Move(24, 4, "spin", {"wz": 1.5}),
        ],
    )


def judges_for(base: float) -> list[JudgeSheet]:
    # 5 名(高低カットが効く構成)
    return [
        JudgeSheet("J1", base, base - 0.5, base + 0.5, base),
        JudgeSheet("J2", base + 0.5, base, base, base + 0.5),
        JudgeSheet("J3", base, base + 0.5, base - 0.5, base),
        JudgeSheet("J4", base - 2, base - 2, base - 2, base - 2),  # 辛口(カット候補)
        JudgeSheet("J5", min(10, base + 2.5), 10, 10, 10),         # 甘口(カット候補)
    ]


def main() -> int:
    SCORES.mkdir(parents=True, exist_ok=True)
    for tid, school, song, bpm, quality, seed, base in TEAMS:
        r = routine_for(tid, school, song, bpm)
        sub_dir = SUB / tid
        r.save(sub_dir / "routine.json")
        tele = generate(r, sub_dir / "telemetry.csv", quality=quality, seed=seed)
        summary = analyze(tele, r)
        final = score(
            team_id=tid, school=school, song_title=song,
            summary=summary, judge_sheets=judges_for(base),
        )
        final.save(SCORES / f"{tid}.json")
        print(f"{school:<10} D={final.d.d_score:5.2f}  E={final.e.e_score:5.2f}  "
              f"総合={final.total:5.2f}")
    print(f"\nスコア出力: {SCORES}")
    print("表示確認: python -m display.scoreboard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
