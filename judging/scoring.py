"""
採点エンジン — 体操式の D/E 分離。

  Total = D (技術点) + E (演技点)

D 得点 (0-10) : テレメトリから完全自動算出。審査員は関与しない = 恣意性ゼロ。
    - 難度 (0-5)      : 実効難度 (達成率で割引いた難度値合計)
    - ビート同期 (0-3): 接地位相の拍ロック度 R
    - 安定性 (0-2)    : 転倒・胴体角速度からの減点方式
E 得点 (0-10) : 審査員パネル。主観だが「枠に閉じ込める」。
    - 構成 / 音楽性 / 独創性 / 表現 の 4 軸を各審査員が 0-10
    - パネル集計は最高・最低をカット (順序効果・自国びいき等のバイアス緩和)

スポンサー説明用の殺し文句:
  「技術点はセンサ計測で恣意性ゼロ、芸術点だけ人間 — 人間競技より客観的」

Trivium モード (松トラック決勝向け・任意):
  絶対点を装わず 2 作品を直接比較。体(Physical)/心(Artistic)/魂(Interpretive)
  の 3 ドメインで審査員多数決。お題の陳腐化に構造的に強い (ブレイキン方式)。
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .telemetry import TelemetrySummary


# ============================================================
# 設定
# ============================================================
@dataclass
class ScoreConfig:
    # 難度: この実効難度で満点(5.0)。松トラックの標準上限に合わせる。
    difficulty_full: float = 4.6
    difficulty_max_points: float = 5.0
    # ビート同期: R をこの下限〜上限で 0〜満点に線形マップ
    beat_R_floor: float = 0.30
    beat_R_ceiling: float = 0.85
    beat_max_points: float = 3.0
    # 安定性: 満点から減点
    stability_max_points: float = 2.0
    fall_penalty: float = 1.0           # 転倒 1 回あたり
    gyro_rms_ref: float = 1.5           # この角速度 RMS で安定点を 1.0 失う [rad/s]
    pose_gyro_ref: float = 0.6          # 静止中この角速度 RMS で 0.5 失う
    # E 得点パネル
    e_axes: tuple[str, ...] = ("composition", "musicality", "originality", "performance")
    e_trim: bool = True                 # 最高・最低をカットするか


DEFAULT_CONFIG = ScoreConfig()

AXIS_JA = {
    "composition": "構成",
    "musicality": "音楽性",
    "originality": "独創性",
    "performance": "表現",
}


# ============================================================
# E 得点 (審査員パネル)
# ============================================================
@dataclass
class JudgeSheet:
    """審査員 1 名の採点シート。各軸 0-10。"""

    judge_id: str
    composition: float = 0.0
    musicality: float = 0.0
    originality: float = 0.0
    performance: float = 0.0
    comment: str = ""

    def axis_mean(self, axes: tuple[str, ...]) -> float:
        return statistics.mean(getattr(self, a) for a in axes)


@dataclass
class EScore:
    e_score: float                       # 0-10
    per_axis: dict[str, float]           # 軸別パネル平均
    per_judge: dict[str, float]          # 審査員別合計
    trimmed_judges: list[str] = field(default_factory=list)


def aggregate_e(sheets: list[JudgeSheet], cfg: ScoreConfig = DEFAULT_CONFIG) -> EScore:
    if not sheets:
        return EScore(0.0, {AXIS_JA[a]: 0.0 for a in cfg.e_axes}, {})

    per_judge = {s.judge_id: s.axis_mean(cfg.e_axes) for s in sheets}

    # トリミング: 最高・最低 1 名ずつを除外 (4 名以上のときのみ)
    trimmed: list[str] = []
    used = sheets
    if cfg.e_trim and len(sheets) >= 4:
        ordered = sorted(sheets, key=lambda s: per_judge[s.judge_id])
        trimmed = [ordered[0].judge_id, ordered[-1].judge_id]
        used = ordered[1:-1]

    per_axis = {
        AXIS_JA[a]: statistics.mean(getattr(s, a) for s in used)
        for a in cfg.e_axes
    }
    e_score = statistics.mean(per_axis.values())
    return EScore(
        e_score=round(e_score, 3),
        per_axis={k: round(v, 3) for k, v in per_axis.items()},
        per_judge={k: round(v, 3) for k, v in per_judge.items()},
        trimmed_judges=trimmed,
    )


# ============================================================
# D 得点 (テレメトリ自動算出)
# ============================================================
@dataclass
class DScore:
    d_score: float                       # 0-10
    difficulty_points: float
    beat_sync_points: float
    stability_points: float
    deductions: list[str] = field(default_factory=list)
    detail: dict = field(default_factory=dict)


def compute_d(summary: TelemetrySummary, cfg: ScoreConfig = DEFAULT_CONFIG) -> DScore:
    deductions: list[str] = []

    # 難度
    diff_ratio = (
        summary.executed_difficulty / cfg.difficulty_full
        if cfg.difficulty_full > 0
        else 0.0
    )
    difficulty_points = round(min(1.0, diff_ratio) * cfg.difficulty_max_points, 3)
    if summary.executed_difficulty < summary.counted_difficulty * 0.7:
        deductions.append(
            f"難度遂行不足: 申告 {summary.counted_difficulty:.1f} に対し "
            f"実効 {summary.executed_difficulty:.1f}"
        )

    # ビート同期
    span = cfg.beat_R_ceiling - cfg.beat_R_floor
    r_norm = (summary.beat_sync_R - cfg.beat_R_floor) / span if span > 0 else 0.0
    beat_sync_points = round(
        max(0.0, min(1.0, r_norm)) * cfg.beat_max_points, 3
    )

    # 安定性 (満点から減点)
    stability = cfg.stability_max_points
    if summary.fall_count:
        pen = min(cfg.stability_max_points, summary.fall_count * cfg.fall_penalty)
        stability -= pen
        deductions.append(f"転倒 {summary.fall_count} 回 (-{pen:.1f})")
    gyro_pen = min(1.0, summary.gyro_rms / cfg.gyro_rms_ref) * 1.0
    stability -= gyro_pen
    if gyro_pen > 0.3:
        deductions.append(f"胴体ぐらつき (gyro RMS {summary.gyro_rms:.2f}, -{gyro_pen:.2f})")
    pose_pen = min(0.5, summary.pose_gyro_rms / cfg.pose_gyro_ref * 0.5)
    stability -= pose_pen
    if pose_pen > 0.1:
        deductions.append(f"静止ポーズの乱れ (-{pose_pen:.2f})")
    stability_points = round(max(0.0, stability), 3)

    d_score = round(difficulty_points + beat_sync_points + stability_points, 3)
    return DScore(
        d_score=d_score,
        difficulty_points=difficulty_points,
        beat_sync_points=beat_sync_points,
        stability_points=stability_points,
        deductions=deductions,
        detail={
            "executed_difficulty": round(summary.executed_difficulty, 3),
            "counted_difficulty": round(summary.counted_difficulty, 3),
            "beat_sync_R": round(summary.beat_sync_R, 3),
            "locked_period": summary.locked_period,
            "gyro_rms": round(summary.gyro_rms, 3),
            "fall_count": summary.fall_count,
        },
    )


# ============================================================
# 総合
# ============================================================
@dataclass
class FinalScore:
    team_id: str
    school: str
    song_title: str
    d: DScore
    e: EScore
    total: float
    track: str = "matsu"

    def to_dict(self) -> dict:
        return {
            "team_id": self.team_id,
            "school": self.school,
            "song_title": self.song_title,
            "track": self.track,
            "total": self.total,
            "d": asdict(self.d),
            "e": asdict(self.e),
        }

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path


def score(
    *,
    team_id: str,
    school: str,
    song_title: str,
    summary: TelemetrySummary,
    judge_sheets: list[JudgeSheet],
    track: str = "matsu",
    cfg: ScoreConfig = DEFAULT_CONFIG,
) -> FinalScore:
    d = compute_d(summary, cfg)
    e = aggregate_e(judge_sheets, cfg)
    total = round(d.d_score + e.e_score, 3)
    return FinalScore(
        team_id=team_id,
        school=school,
        song_title=song_title,
        d=d,
        e=e,
        total=total,
        track=track,
    )


# ============================================================
# Trivium 比較モード (任意 / 決勝向け)
# ============================================================
TRIVIUM_DOMAINS = {
    "physical": "体 (技術・体力)",
    "artistic": "心 (構成・音楽性)",
    "interpretive": "魂 (独創・表現)",
}


@dataclass
class TriviumVote:
    judge_id: str
    physical: str   # 'A' or 'B'
    artistic: str
    interpretive: str


def trivium_compare(
    a_label: str, b_label: str, votes: list[TriviumVote]
) -> dict:
    """2 作品の直接対決。ドメインごとに多数決し、総合の勝者を返す。"""
    tally = {d: {"A": 0, "B": 0} for d in TRIVIUM_DOMAINS}
    for v in votes:
        for d in TRIVIUM_DOMAINS:
            tally[d][getattr(v, d)] += 1

    domain_winner = {}
    a_domains = 0
    for d in TRIVIUM_DOMAINS:
        if tally[d]["A"] > tally[d]["B"]:
            domain_winner[d] = "A"
            a_domains += 1
        elif tally[d]["B"] > tally[d]["A"]:
            domain_winner[d] = "B"
        else:
            domain_winner[d] = "tie"
    winner = "A" if a_domains >= 2 else "B" if a_domains <= 1 else "tie"
    return {
        "a_label": a_label,
        "b_label": b_label,
        "winner": a_label if winner == "A" else b_label,
        "tally": tally,
        "domain_winner": domain_winner,
    }
