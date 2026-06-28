"""
プリミティブ登録 & 難度表 (Difficulty Table) — 競技システムの単一の真実源。

設計上の位置づけ
----------------
体操の D 得点(難度=技の表で客観決定)と同じ発想で、G1 が実行できる動作を
「難度値つきのカタログ」として定義する。選手 notebook・審査システム・表示システムは
すべてこのファイルを import して同じ定義を参照する。ここを直せば全システムが揃う。

松トラック (既製モーションの構成が技能) における「プリミティブ」とは
unitree_rl_gym の学習済み歩行ポリシーに与える速度コマンド cmd = [vx, vy, wz] の
ことである。歩行ポリシーは全 23 DOF を制御して転倒を防ぐので、選手は
「どのプリミティブを・どの拍で・どれだけ」発火させるかを設計する = 構成が技能になる。

ジャンプや床技は別ポリシーが必要なため `requires_policy` で明示し、
そのポリシーが運営側で用意されていない限りバリデーションで弾く(嘘の難度を
許さない)。将来トラック(竹=モーキャップ転写, 梅=自作モーション)で解禁する拡張点。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Group(str, Enum):
    """難度グループ。会話で整理した低/中/高/最高に対応。"""

    STATIC = "static"        # 静止・ポーズ
    LOCOMOTION = "locomotion"  # 移動 (歩行・サイドステップ)
    ROTATION = "rotation"      # 回転 (ターン・スピン)
    AERIAL = "aerial"          # 空中 (ジャンプ) — 上級
    FLOOR = "floor"            # 床技・復帰 — 上級


@dataclass(frozen=True)
class Primitive:
    """1 つの動作プリミティブの定義。

    Attributes:
        key:          振付 JSON で参照する一意キー。
        name_ja:      表示名 (日本語)。
        group:        難度グループ。
        difficulty:   難度値 (D-score の素点)。体操の要素価値に相当。
        cmd_template: 歩行ポリシーへ渡す速度コマンド [vx, vy, wz] のテンプレート。
                      params で上書きされる軸は None。
        params_schema: 選手が指定できるパラメータと (最小, 最大) 範囲。
        min_beats / max_beats: 1 回の発火で占有できる拍数の範囲。
        requires_policy: 標準歩行ポリシー以外に必要なポリシー名。None なら標準で実行可。
        note:         備考。
    """

    key: str
    name_ja: str
    group: Group
    difficulty: float
    cmd_template: tuple[float | None, float | None, float | None]
    params_schema: dict[str, tuple[float, float]] = field(default_factory=dict)
    min_beats: int = 1
    max_beats: int = 32
    requires_policy: str | None = None
    note: str = ""

    @property
    def is_advanced(self) -> bool:
        return self.requires_policy is not None


# --- 難度表本体 ------------------------------------------------------------
# difficulty 値は体操の要素価値 (A=0.1 ... ) を参考にした相対値。
# 松トラックで標準歩行ポリシーから実際に出せるのは static/locomotion/rotation。
# aerial/floor は上級トラック用に予約 (requires_policy で実行を制限)。

PRIMITIVES: dict[str, Primitive] = {
    p.key: p
    for p in [
        Primitive(
            key="pose",
            name_ja="静止ポーズ",
            group=Group.STATIC,
            difficulty=0.3,
            cmd_template=(0.0, 0.0, 0.0),
            min_beats=1,
            max_beats=8,
            note="cmd=0 で直立静止。決めポーズ・タメに使う。",
        ),
        Primitive(
            key="walk",
            name_ja="リズム歩行 (前後)",
            group=Group.LOCOMOTION,
            difficulty=0.4,
            cmd_template=(None, 0.0, 0.0),
            params_schema={"vx": (-0.8, 0.8)},
            min_beats=2,
            note="前進/後退。歩行そのものが周期運動なのでビート同期の主舞台。",
        ),
        Primitive(
            key="side_step",
            name_ja="サイドステップ",
            group=Group.LOCOMOTION,
            difficulty=0.6,
            cmd_template=(0.0, None, 0.0),
            params_schema={"vy": (-0.6, 0.6)},
            min_beats=2,
            note="左右移動。横方向のバランスが要るので歩行より上。",
        ),
        Primitive(
            key="arc_walk",
            name_ja="曲線移動",
            group=Group.LOCOMOTION,
            difficulty=0.8,
            cmd_template=(None, 0.0, None),
            params_schema={"vx": (0.0, 0.7), "wz": (-0.6, 0.6)},
            min_beats=4,
            note="前進しながら旋回。並進と回転の合成。",
        ),
        Primitive(
            key="turn",
            name_ja="ターン (≤180°)",
            group=Group.ROTATION,
            difficulty=1.0,
            cmd_template=(0.0, 0.0, None),
            params_schema={"wz": (-1.2, 1.2)},
            min_beats=2,
            note="その場回転。半回転程度。",
        ),
        Primitive(
            key="spin",
            name_ja="スピン (≥360°)",
            group=Group.ROTATION,
            difficulty=1.5,
            cmd_template=(0.0, 0.0, None),
            params_schema={"wz": (-2.0, 2.0)},
            min_beats=2,
            note="高速その場回転。角速度が大きく安定性リスクが上がる。",
        ),
        # --- 上級 (松トラックでは既定で無効。上級ポリシー導入で解禁) ---
        Primitive(
            key="jump",
            name_ja="ジャンプ",
            group=Group.AERIAL,
            difficulty=2.5,
            cmd_template=(0.0, 0.0, 0.0),
            min_beats=1,
            max_beats=2,
            requires_policy="g1_jump",
            note="滞空を伴う。専用ジャンプポリシーが必要。竹/梅トラックで解禁。",
        ),
        Primitive(
            key="floor_recover",
            name_ja="床技・転倒からの復帰",
            group=Group.FLOOR,
            difficulty=3.0,
            cmd_template=(0.0, 0.0, 0.0),
            min_beats=2,
            requires_policy="g1_getup",
            note="意図的に低姿勢→復帰。最高難度。専用ポリシーが必要。",
        ),
    ]
}


# 松トラックで標準的に利用可能なプリミティブ群 (上級を除く)
STANDARD_KEYS: list[str] = [k for k, p in PRIMITIVES.items() if not p.is_advanced]


def get(key: str) -> Primitive:
    if key not in PRIMITIVES:
        raise KeyError(
            f"未知のプリミティブ '{key}'。利用可能: {', '.join(PRIMITIVES)}"
        )
    return PRIMITIVES[key]


def resolve_cmd(key: str, params: dict[str, float] | None) -> list[float]:
    """プリミティブ + パラメータから速度コマンド [vx, vy, wz] を確定する。"""
    p = get(key)
    params = params or {}
    axes = ["vx", "vy", "wz"]
    cmd: list[float] = []
    for axis, template_val in zip(axes, p.cmd_template):
        if template_val is None:
            if axis not in params:
                raise ValueError(f"'{key}' は params['{axis}'] が必須です")
            lo, hi = p.params_schema[axis]
            v = float(params[axis])
            if not (lo <= v <= hi):
                raise ValueError(
                    f"'{key}'.{axis}={v} が範囲 [{lo}, {hi}] 外です"
                )
            cmd.append(v)
        else:
            cmd.append(float(template_val))
    return cmd


def difficulty_table_rows() -> list[dict]:
    """難度表を表示用の行リストに変換 (notebook / 表示システム / 資料用)。"""
    group_ja = {
        Group.STATIC: "静止",
        Group.LOCOMOTION: "移動",
        Group.ROTATION: "回転",
        Group.AERIAL: "空中(上級)",
        Group.FLOOR: "床(上級)",
    }
    rows = []
    for p in sorted(PRIMITIVES.values(), key=lambda x: x.difficulty):
        rows.append(
            {
                "key": p.key,
                "name_ja": p.name_ja,
                "group": group_ja[p.group],
                "difficulty": p.difficulty,
                "advanced": p.is_advanced,
                "params": ", ".join(
                    f"{k}∈[{lo},{hi}]" for k, (lo, hi) in p.params_schema.items()
                )
                or "—",
                "note": p.note,
            }
        )
    return rows


if __name__ == "__main__":
    # 難度表をテキストで確認
    print(f"{'key':<14}{'名称':<18}{'群':<10}{'難度':>5}  備考")
    print("-" * 80)
    for r in difficulty_table_rows():
        flag = " [上級]" if r["advanced"] else ""
        print(
            f"{r['key']:<14}{r['name_ja']:<18}{r['group']:<10}"
            f"{r['difficulty']:>5.1f}  {r['note']}{flag}"
        )
