"""
テレメトリ仕様 — 競技 notebook が記録し、審査システムが読む CSV の契約。

「技術点はセンサ計測で恣意性ゼロ」を成立させる中核。G1 のジョイントエンコーダ・
IMU・接地センサから、人間審査では原理的に不可能だった機械可読の技術指標を取る。

CSV の各行 = シミュレーション 1 制御ステップ (既定 50Hz)。
列は CSV_COLUMNS の通り。notebook 側は MuJoCo の mj_data から各値を埋める。

審査側はこの列名だけに依存する(MuJoCo の内部表現には依存しない)ので、
将来 notebook の実装が変わっても、この仕様さえ守れば採点は動く。
"""

from __future__ import annotations

# テレメトリ CSV の列定義 (順序つき)
CSV_COLUMNS: list[str] = [
    "t",              # 経過時間 [s]
    "beat",           # その時刻の拍位置 (連続値, ビートグリッド由来)
    "active_move",    # 実行中の move インデックス (-1=なし)
    "primitive",      # 実行中プリミティブ key
    "cmd_vx", "cmd_vy", "cmd_wz",   # 指令速度
    "root_x", "root_y", "root_z",   # 胴体位置 [m] (root_z=高さ)
    "root_qw", "root_qx", "root_qy", "root_qz",  # 胴体姿勢 (四元数)
    "gyro_x", "gyro_y", "gyro_z",   # 胴体角速度 [rad/s] (IMU)
    "lin_vx", "lin_vy", "lin_vz",   # 胴体並進速度 [m/s]
    "foot_l_contact", "foot_r_contact",  # 接地フラグ (0/1)
    "fallen",         # 転倒フラグ (0/1)
]

# 判定しきい値 (採点・notebook 共通)
FALL_HEIGHT_THRESHOLD = 0.45   # root_z がこれ未満なら転倒とみなす [m]
FALL_TILT_THRESHOLD = 0.85     # 胴体傾斜 cos がこれ未満なら転倒 (≈32°超)
CONTROL_HZ = 50.0              # 既定制御レート (telemetry のサンプリングレート)


def header_line() -> str:
    return ",".join(CSV_COLUMNS)


def row_from(values: dict) -> str:
    """dict から CSV 1 行を組み立てる。欠損列は 0。"""
    cells = []
    for col in CSV_COLUMNS:
        v = values.get(col, 0)
        if isinstance(v, str):
            cells.append(v)
        elif isinstance(v, bool):
            cells.append("1" if v else "0")
        else:
            cells.append(f"{float(v):.6g}")
    return ",".join(cells)
