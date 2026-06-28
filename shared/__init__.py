"""SBQ2026 HumanoidQuest 共有データ契約パッケージ。

notebook(選手配布) / judging(審査) / display(表示) の 3 システムが
共有する単一の真実源。難度表・振付スキーマ・テレメトリ仕様をここで定義する。
"""

from . import primitives, routine, telemetry_spec  # noqa: F401

__all__ = ["primitives", "routine", "telemetry_spec"]
