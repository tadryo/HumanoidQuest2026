"""
振付 (Routine) スキーマ — 選手が提出する成果物のデータ契約。

松トラックでは選手はロボットに触れない。「どのプリミティブを・どの拍で・どれだけ」
並べたかを記述した routine.json だけを提出する(= 中央インフラに data だけ送る構造)。
notebook がこのファイルを生成し、審査システムがこのファイルを読む。

ビートグリッド
--------------
曲の BPM と先頭ビートのオフセット (beat_offset_sec) から、各拍の実時刻を決める。
    t(beat) = beat_offset_sec + beat * 60 / bpm
プリミティブは「開始拍 (start_beat)」と「拍数 (duration_beats)」で配置する。
拍を基準にすることで、テンポの違う曲でも同じ言語で構成・採点できる。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import primitives as prim

SCHEMA_VERSION = "1.0"


@dataclass
class Team:
    team_id: str
    school: str
    members: list[str] = field(default_factory=list)
    track: str = "matsu"  # matsu(松) / take(竹) / ume(梅)


@dataclass
class Song:
    title: str
    artist: str = ""
    bpm: float = 120.0
    beat_offset_sec: float = 0.0  # 最初の拍が鳴る時刻
    duration_sec: float = 60.0

    def beat_time(self, beat: float) -> float:
        return self.beat_offset_sec + beat * 60.0 / self.bpm

    def total_beats(self) -> float:
        return (self.duration_sec - self.beat_offset_sec) * self.bpm / 60.0


@dataclass
class Move:
    """ビートグリッド上に置かれた 1 つのプリミティブ発火。"""

    start_beat: int
    duration_beats: int
    primitive: str
    params: dict[str, float] = field(default_factory=dict)

    @property
    def end_beat(self) -> int:
        return self.start_beat + self.duration_beats


@dataclass
class Routine:
    team: Team
    song: Song
    moves: list[Move] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION

    # ---- 直列化 ----
    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    @classmethod
    def from_dict(cls, d: dict) -> "Routine":
        return cls(
            team=Team(**d["team"]),
            song=Song(**d["song"]),
            moves=[Move(**m) for m in d["moves"]],
            schema_version=d.get("schema_version", SCHEMA_VERSION),
        )

    @classmethod
    def load(cls, path: str | Path) -> "Routine":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # ---- ビートグリッド → 実行スケジュール ----
    def schedule(self) -> list[dict]:
        """各 move を実時刻つきの実行命令に変換する。

        Returns: [{start_sec, end_sec, primitive, cmd, difficulty}, ...]
        """
        out = []
        for m in sorted(self.moves, key=lambda x: x.start_beat):
            cmd = prim.resolve_cmd(m.primitive, m.params)
            out.append(
                {
                    "start_beat": m.start_beat,
                    "end_beat": m.end_beat,
                    "start_sec": self.song.beat_time(m.start_beat),
                    "end_sec": self.song.beat_time(m.end_beat),
                    "primitive": m.primitive,
                    "cmd": cmd,
                    "difficulty": prim.get(m.primitive).difficulty,
                }
            )
        return out


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate(
    routine: Routine,
    *,
    allow_advanced: bool = False,
    available_policies: set[str] | None = None,
    max_duration_sec: float | None = None,
) -> ValidationResult:
    """提出された振付の妥当性を検査する。

    - 未知プリミティブ / パラメータ範囲外 → エラー
    - 重なり (同時刻に 2 つの move) → エラー
    - 上級プリミティブを使用ポリシーなしで使用 → エラー (嘘の難度を防ぐ)
    - 曲尺を超える配置 → エラー
    - 空白区間が長い → 警告
    """
    available_policies = available_policies or set()
    errors: list[str] = []
    warnings: list[str] = []

    if not routine.moves:
        errors.append("move が 1 つもありません。")

    # プリミティブ個別チェック
    for i, m in enumerate(sorted(routine.moves, key=lambda x: x.start_beat)):
        loc = f"move[{i}] (拍{m.start_beat}, {m.primitive})"
        try:
            p = prim.get(m.primitive)
        except KeyError as e:
            errors.append(f"{loc}: {e}")
            continue

        if m.duration_beats < p.min_beats:
            errors.append(
                f"{loc}: 拍数 {m.duration_beats} が最小 {p.min_beats} 未満。"
            )
        if m.duration_beats > p.max_beats:
            errors.append(
                f"{loc}: 拍数 {m.duration_beats} が最大 {p.max_beats} 超過。"
            )
        try:
            prim.resolve_cmd(m.primitive, m.params)
        except ValueError as e:
            errors.append(f"{loc}: {e}")

        if p.is_advanced:
            if not allow_advanced:
                errors.append(
                    f"{loc}: '{p.name_ja}' は上級プリミティブで松トラックでは使用不可。"
                )
            elif p.requires_policy not in available_policies:
                errors.append(
                    f"{loc}: '{p.name_ja}' に必要なポリシー "
                    f"'{p.requires_policy}' が運営側に未導入。"
                )

    # 時間軸の重なり / 曲尺チェック
    sorted_moves = sorted(routine.moves, key=lambda x: x.start_beat)
    prev_end = 0
    for m in sorted_moves:
        if m.start_beat < prev_end:
            errors.append(
                f"拍{m.start_beat} で move が重なっています (前の move は拍{prev_end}まで)。"
            )
        if m.start_beat - prev_end >= 4:
            warnings.append(
                f"拍{prev_end}〜{m.start_beat} に 1 小節以上の空白があります。"
            )
        prev_end = max(prev_end, m.end_beat)

    total_beats = routine.song.total_beats()
    if prev_end > total_beats + 1e-6:
        errors.append(
            f"最終拍 {prev_end} が曲尺 {total_beats:.1f} 拍を超えています。"
        )

    if max_duration_sec is not None:
        end_sec = routine.song.beat_time(prev_end)
        if end_sec > max_duration_sec + 1e-6:
            errors.append(
                f"演技長 {end_sec:.1f}s が制限 {max_duration_sec:.0f}s を超過。"
            )

    return ValidationResult(ok=not errors, errors=errors, warnings=warnings)
