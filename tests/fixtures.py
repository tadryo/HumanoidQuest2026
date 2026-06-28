"""
合成テレメトリ生成 — 採点ロジックのテスト用 & notebook 完成までのスタブ。

実際の MuJoCo シミュレーションを回さずに、振付から「それらしい」テレメトリ CSV を
生成する。quality='good'(拍にロック・転倒なし)と quality='bad'(位相バラバラ・
途中で転倒)を作り分けられるので、採点が両者を正しく区別するか検証できる。
"""

from __future__ import annotations

import math
import random
from pathlib import Path

from shared import telemetry_spec as tspec
from shared.routine import Routine


def generate(
    routine: Routine,
    out_path: str | Path,
    *,
    quality: str = "good",
    fall_at_sec: float | None = None,
    seed: int = 0,
) -> Path:
    rng = random.Random(seed)
    schedule = routine.schedule()
    if not schedule:
        raise ValueError("空の振付です")

    dt = 1.0 / tspec.CONTROL_HZ
    end_sec = schedule[-1]["end_sec"]
    bpm = routine.song.bpm
    beat_period = 60.0 / bpm
    offset = routine.song.beat_offset_sec

    # 接地イベントのタイミング: good は半拍ごとにロック、bad はランダム位相
    step_period = beat_period / 2.0
    if quality == "good":
        jitter = 0.01
    else:
        jitter = step_period * 0.45  # ほぼ無秩序

    rows: list[dict] = []
    t = schedule[0]["start_sec"]
    next_step = offset
    foot = 0  # 0=L, 1=R 交互
    fallen = False
    fall_start = fall_at_sec if quality == "bad" and fall_at_sec is None else fall_at_sec
    if quality == "bad" and fall_at_sec is None:
        fall_start = end_sec * 0.6

    prev_l = prev_r = 0
    while t <= end_sec + 1e-9:
        # 実行中 move
        active = -1
        cmd = [0.0, 0.0, 0.0]
        primitive = ""
        for i, s in enumerate(schedule):
            if s["start_sec"] <= t < s["end_sec"]:
                active = i
                cmd = s["cmd"]
                primitive = s["primitive"]
                break

        # 転倒
        if fall_start is not None and t >= fall_start:
            fallen = True

        # 接地: step_period ごとに踏み込み、good は拍に同期
        l_contact = r_contact = 0
        if not fallen and t >= next_step:
            if foot == 0:
                l_contact = 1
            else:
                r_contact = 1
            foot ^= 1
            next_step += step_period + rng.uniform(-jitter, jitter)
        # 接地は短時間 1 を保つ表現として、踏み込み直後数サンプルを 1 に
        # (簡易化のため立ち上がりだけで十分: detector は rising edge)

        # 実測速度: 指令にノイズを乗せて追従 (good は高追従)
        track = 0.92 if quality == "good" else 0.55
        noise = 0.02 if quality == "good" else 0.12
        lin_vx = cmd[0] * track + rng.gauss(0, noise)
        lin_vy = cmd[1] * track + rng.gauss(0, noise)
        gyro_z = cmd[2] * track + rng.gauss(0, noise)

        # 胴体角速度(安定性): good は小、bad は大、転倒中は暴れる
        base_gyro = 0.15 if quality == "good" else 0.5
        if fallen:
            base_gyro = 3.0
        gyro_x = rng.gauss(0, base_gyro)
        gyro_y = rng.gauss(0, base_gyro)
        gyro_z_total = gyro_z + rng.gauss(0, base_gyro * 0.3)

        root_z = 0.74 if not fallen else 0.30  # 転倒で低くなる
        # 姿勢四元数(直立=単位、転倒で傾ける)
        if fallen:
            qw, qx = 0.7, 0.7
        else:
            qw, qx = 1.0, 0.0

        beat = (t - offset) / beat_period

        rows.append(
            {
                "t": t,
                "beat": beat,
                "active_move": active,
                "primitive": primitive,
                "cmd_vx": cmd[0],
                "cmd_vy": cmd[1],
                "cmd_wz": cmd[2],
                "root_x": 0.0,
                "root_y": 0.0,
                "root_z": root_z,
                "root_qw": qw,
                "root_qx": qx,
                "root_qy": 0.0,
                "root_qz": 0.0,
                "gyro_x": gyro_x,
                "gyro_y": gyro_y,
                "gyro_z": gyro_z_total,
                "lin_vx": lin_vx,
                "lin_vy": lin_vy,
                "lin_vz": 0.0,
                "foot_l_contact": l_contact,
                "foot_r_contact": r_contact,
                "fallen": 1 if fallen else 0,
            }
        )
        t += dt

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(tspec.header_line() + "\n")
        for row in rows:
            f.write(tspec.row_from(row) + "\n")
    return out_path
