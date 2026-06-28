"""
テレメトリ解析 — G1 のセンサログから機械可読の技術指標を抽出する。

「技術点は審査員から奪ってセンサに渡す」を実装する層。pandas/numpy に依存せず
標準ライブラリだけで動く(運営 PC でそのまま実行できるように)。

抽出する指標
------------
1. ビート同期 (beat sync): 接地イベント(足の踏み込み)の位相が曲の拍に
   どれだけロックしているか。円統計の合成ベクトル長 R で測る (0=無秩序, 1=完全同期)。
2. 安定性 (stability): 胴体角速度の RMS と転倒の有無。
3. 難度遂行 (difficulty execution): 指令速度を実際にどれだけ達成したか
   (= 紙の上だけの難度を弾く。spin と書いて実際は回っていなければ減点)。
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from pathlib import Path

from shared import telemetry_spec as tspec
from shared.routine import Routine
from shared import primitives as prim


@dataclass
class MoveExecution:
    """move 1 つの遂行品質。"""

    index: int
    primitive: str
    difficulty: float
    cmd: list[float]
    achieved_ratio: float  # 指令に対する達成率 (0-1+)
    fell_during: bool


@dataclass
class TelemetrySummary:
    duration: float
    n_samples: int
    # ビート同期
    beat_sync_R: float           # 合成ベクトル長 (0-1)
    n_footfalls: int
    locked_period: str           # 'beat' or 'half-beat'
    # 安定性
    fall_count: int
    fallen_fraction: float
    gyro_rms: float              # 全体 [rad/s]
    pose_gyro_rms: float         # 静止ポーズ中のみ [rad/s]
    # 難度
    counted_difficulty: float    # routine 由来の難度値合計 (上位カウント)
    executed_difficulty: float   # 達成率で重み付けした実効難度
    moves: list[MoveExecution] = field(default_factory=list)


def _load_rows(csv_path: str | Path) -> list[dict]:
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = []
        for r in reader:
            parsed = {}
            for k, v in r.items():
                if k in ("primitive",):
                    parsed[k] = v
                else:
                    try:
                        parsed[k] = float(v)
                    except (ValueError, TypeError):
                        parsed[k] = 0.0
            rows.append(parsed)
        return rows


def _circular_R(phases: list[float]) -> float:
    """位相リスト [0,1) の合成ベクトル長 R (0-1)。"""
    if not phases:
        return 0.0
    sx = sum(math.cos(2 * math.pi * p) for p in phases)
    sy = sum(math.sin(2 * math.pi * p) for p in phases)
    return math.hypot(sx, sy) / len(phases)


def _detect_footfalls(rows: list[dict]) -> list[float]:
    """接地フラグの立ち上がり(踏み込み)時刻を検出する。"""
    times = []
    prev_l = prev_r = 0.0
    for row in rows:
        l = row.get("foot_l_contact", 0.0)
        r = row.get("foot_r_contact", 0.0)
        if l > 0.5 and prev_l <= 0.5:
            times.append(row["t"])
        if r > 0.5 and prev_r <= 0.5:
            times.append(row["t"])
        prev_l, prev_r = l, r
    return sorted(times)


def analyze(csv_path: str | Path, routine: Routine) -> TelemetrySummary:
    rows = _load_rows(csv_path)
    if not rows:
        raise ValueError("テレメトリが空です")

    duration = rows[-1]["t"] - rows[0]["t"]
    bpm = routine.song.bpm
    beat_period = 60.0 / bpm
    offset = routine.song.beat_offset_sec

    # --- ビート同期 ---
    footfalls = _detect_footfalls(rows)
    phases_beat = [((t - offset) % beat_period) / beat_period for t in footfalls]
    half = beat_period / 2.0
    phases_half = [((t - offset) % half) / half for t in footfalls]
    R_beat = _circular_R(phases_beat)
    R_half = _circular_R(phases_half)
    if R_half >= R_beat:
        beat_sync_R, locked = R_half, "half-beat"
    else:
        beat_sync_R, locked = R_beat, "beat"

    # --- 安定性 ---
    def gyro_mag(row):
        return math.sqrt(
            row.get("gyro_x", 0) ** 2
            + row.get("gyro_y", 0) ** 2
            + row.get("gyro_z", 0) ** 2
        )

    gyro_vals = [gyro_mag(r) for r in rows]
    gyro_rms = math.sqrt(sum(g * g for g in gyro_vals) / len(gyro_vals))

    pose_gyros = [
        gyro_mag(r) for r in rows if r.get("primitive") == "pose"
    ]
    pose_gyro_rms = (
        math.sqrt(sum(g * g for g in pose_gyros) / len(pose_gyros))
        if pose_gyros
        else 0.0
    )

    fallen_samples = sum(1 for r in rows if r.get("fallen", 0) > 0.5)
    fallen_fraction = fallen_samples / len(rows)
    # 転倒イベント数 (立ち上がりエッジ)
    fall_count = 0
    prev_f = 0.0
    for r in rows:
        f = r.get("fallen", 0.0)
        if f > 0.5 and prev_f <= 0.5:
            fall_count += 1
        prev_f = f

    # --- 難度遂行 (move ごと) ---
    schedule = routine.schedule()
    move_execs: list[MoveExecution] = []
    for idx, s in enumerate(schedule):
        seg = [
            r for r in rows if s["start_sec"] <= r["t"] < s["end_sec"]
        ]
        achieved = _achieved_ratio(seg, s["cmd"])
        fell = any(r.get("fallen", 0) > 0.5 for r in seg)
        move_execs.append(
            MoveExecution(
                index=idx,
                primitive=s["primitive"],
                difficulty=s["difficulty"],
                cmd=s["cmd"],
                achieved_ratio=achieved,
                fell_during=fell,
            )
        )

    # 体操式: 異なる難度要素の上位 N をカウント (水増しを防ぐ)
    TOP_N = 8
    by_prim_best: dict[str, float] = {}
    for me in move_execs:
        by_prim_best[me.primitive] = max(
            by_prim_best.get(me.primitive, 0.0), me.difficulty
        )
    counted_vals = sorted(by_prim_best.values(), reverse=True)[:TOP_N]
    counted_difficulty = sum(counted_vals)

    # 実効難度: 各カウント要素を達成率で割引
    best_ratio: dict[str, float] = {}
    for me in move_execs:
        best_ratio[me.primitive] = max(
            best_ratio.get(me.primitive, 0.0), min(me.achieved_ratio, 1.0)
        )
    executed_difficulty = sum(
        d * best_ratio.get(p, 0.0)
        for p, d in sorted(by_prim_best.items(), key=lambda x: -x[1])[:TOP_N]
    )

    return TelemetrySummary(
        duration=duration,
        n_samples=len(rows),
        beat_sync_R=beat_sync_R,
        n_footfalls=len(footfalls),
        locked_period=locked,
        fall_count=fall_count,
        fallen_fraction=fallen_fraction,
        gyro_rms=gyro_rms,
        pose_gyro_rms=pose_gyro_rms,
        counted_difficulty=counted_difficulty,
        executed_difficulty=executed_difficulty,
        moves=move_execs,
    )


def _achieved_ratio(seg: list[dict], cmd: list[float]) -> float:
    """指令速度 cmd に対して実測がどれだけ達成されたか (0-1+)。

    pose (cmd 全 0) は「静止できたか」= 速度が小さいほど高得点に反転。
    """
    if not seg:
        return 0.0
    cmd_mag = math.sqrt(sum(c * c for c in cmd))

    # 実測の対応量: lin_vx, lin_vy, gyro_z
    def meas(row):
        return [
            row.get("lin_vx", 0.0),
            row.get("lin_vy", 0.0),
            row.get("gyro_z", 0.0),
        ]

    if cmd_mag < 1e-6:
        # 静止指令: 実測速度が小さいほど良い
        speeds = [math.sqrt(sum(m * m for m in meas(r))) for r in seg]
        avg = sum(speeds) / len(speeds)
        # 0 m/s→1.0, 0.3 m/s→0 付近 に線形マップ
        return max(0.0, 1.0 - avg / 0.3)

    # 動作指令: 指令方向への射影平均 / 指令大きさ
    proj = []
    for r in seg:
        m = meas(r)
        dot = sum(c * mi for c, mi in zip(cmd, m))
        proj.append(dot / cmd_mag)
    avg_proj = sum(proj) / len(proj)
    return max(0.0, avg_proj / cmd_mag)
