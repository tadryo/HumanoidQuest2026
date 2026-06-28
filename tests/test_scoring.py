"""採点パイプラインのテスト: 良い演技 > 悪い演技 を正しく区別できるか。"""

from __future__ import annotations

import tempfile
from pathlib import Path

from shared.routine import Routine, Team, Song, Move, validate
from judging.telemetry import analyze
from judging.scoring import JudgeSheet, compute_d, aggregate_e, score, trivium_compare, TriviumVote
from tests.fixtures import generate


def sample_routine() -> Routine:
    return Routine(
        team=Team(team_id="T001", school="サンプル高校", members=["田中", "鈴木"]),
        song=Song(title="サンプルダンス", artist="VA", bpm=120, duration_sec=24.0),
        moves=[
            Move(0, 4, "pose"),
            Move(4, 8, "walk", {"vx": 0.5}),
            Move(12, 4, "side_step", {"vy": 0.4}),
            Move(16, 4, "turn", {"wz": 1.0}),
            Move(20, 4, "spin", {"wz": 1.5}),
        ],
    )


def test_validation_passes():
    r = sample_routine()
    v = validate(r)
    assert v.ok, v.errors


def test_good_beats_bad():
    r = sample_routine()
    with tempfile.TemporaryDirectory() as d:
        good = generate(r, Path(d) / "good.csv", quality="good", seed=1)
        bad = generate(r, Path(d) / "bad.csv", quality="bad", seed=1)

        d_good = compute_d(analyze(good, r))
        d_bad = compute_d(analyze(bad, r))

    print(f"\nD(good)={d_good.d_score}  D(bad)={d_bad.d_score}")
    print(f"  good: diff={d_good.difficulty_points} beat={d_good.beat_sync_points} stab={d_good.stability_points}")
    print(f"  bad : diff={d_bad.difficulty_points} beat={d_bad.beat_sync_points} stab={d_bad.stability_points}")
    print(f"  bad deductions: {d_bad.deductions}")

    # 良い演技は全 D 得点が高い
    assert d_good.d_score > d_bad.d_score, "良い演技が悪い演技を上回るべき"
    # 転倒は安定性で確実に減点される
    assert d_good.stability_points > d_bad.stability_points
    # ビート同期: ロックした方が高い
    assert d_good.beat_sync_points > d_bad.beat_sync_points
    # 転倒検出
    assert any("転倒" in x for x in d_bad.deductions)


def test_e_panel_trimming():
    # 5 名: 1 名が極端な高得点、1 名が極端な低得点 → トリミングで緩和
    sheets = [
        JudgeSheet("J1", 7, 7, 7, 7),
        JudgeSheet("J2", 7, 8, 7, 7),
        JudgeSheet("J3", 8, 7, 7, 8),
        JudgeSheet("J4", 0, 0, 0, 0),   # 外れ値(低)
        JudgeSheet("J5", 10, 10, 10, 10),  # 外れ値(高)
    ]
    e = aggregate_e(sheets)
    print(f"\nE={e.e_score}  trimmed={e.trimmed_judges}  per_axis={e.per_axis}")
    assert set(e.trimmed_judges) == {"J4", "J5"}
    assert 7.0 <= e.e_score <= 7.8  # 中央 3 名のみで安定


def test_full_score():
    r = sample_routine()
    with tempfile.TemporaryDirectory() as d:
        good = generate(r, Path(d) / "good.csv", quality="good", seed=2)
        summary = analyze(good, r)
        sheets = [
            JudgeSheet("J1", 8, 7, 8, 8),
            JudgeSheet("J2", 7, 8, 7, 7),
            JudgeSheet("J3", 8, 8, 7, 8),
        ]
        final = score(
            team_id=r.team.team_id, school=r.team.school,
            song_title=r.song.title, summary=summary, judge_sheets=sheets,
        )
    print(f"\n総合={final.total} (D={final.d.d_score} E={final.e.e_score})")
    assert 0 <= final.total <= 20
    assert final.d.d_score > 0
    assert final.e.e_score > 0


def test_trivium():
    votes = [
        TriviumVote("J1", "A", "A", "B"),
        TriviumVote("J2", "A", "B", "B"),
        TriviumVote("J3", "A", "A", "A"),
    ]
    res = trivium_compare("青葉高校", "桜丘高校", votes)
    print(f"\nTrivium winner={res['winner']} domains={res['domain_winner']}")
    # physical: A 3-0, artistic: A 2-1, interpretive: B 2-1 → A が 2 ドメイン
    assert res["winner"] == "青葉高校"


if __name__ == "__main__":
    test_validation_passes()
    test_good_beats_bad()
    test_e_panel_trimming()
    test_full_score()
    test_trivium()
    print("\n✅ 全テスト通過")
