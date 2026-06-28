# SBQ2026 HumanoidQuest — G1 ダンス競技システム

高校生が Unitree G1 にダンスをさせる大会の **競技 notebook ・ 審査システム ・ 表示システム**。
これまでの競技設計の議論(TikTok 拡散戦略 / 採点の客観性 / 松竹梅トラック)を、そのまま動くコードに落としたもの。

---

## 設計判断 → 実装の対応

| 設計で決めたこと | 実装での実現 |
| --- | --- |
| 採点は「再現度」でなく **普遍軸**(難度・同期・安定・芸術)で測る | `judging/scoring.py` の D/E 分離 |
| **技術点はセンサ計測で客観**、芸術点だけ人間 | `judging/telemetry.py`(D を自動算出)+ `JudgeSheet`(E のみ人間) |
| 体操の **D(難度)/E(出来栄え)** をスポンサーに説明 | `compute_d` / `aggregate_e`、難度表 = `shared/primitives.py` |
| 審査バイアス緩和(人間競技でも未解決) | E パネルの **最高・最低カット**(`aggregate_e`) |
| 楽曲自由 = 再現度では測れない | ビート同期・安定・難度の **曲非依存**な軸で採点 |
| お題の陳腐化に強い採点 | **Trivium 比較モード**(`trivium_compare`、ブレイキン方式) |
| 高校生はロボットに触れず **データだけ提出** | notebook が `routine.json` を生成 → 中央インフラで実行 |
| まず **松**(既製プリミティブの構成が技能)から | 標準歩行ポリシーの速度コマンドをプリミティブ化、上級技は `requires_policy` で封印 |
| 次に **竹**(モーキャップ転写)へ拡張 | `track` フィールド + 上級プリミティブ解禁の仕組み(下記ロードマップ) |

> スポンサー向けの一言:**「技術点はセンサ計測で恣意性ゼロ、芸術点だけ人間 — 人間競技より客観的」**

---

## 構成

```
HumanoidQuest2026/
├── shared/                  # 単一の真実源(3システムが共有)
│   ├── primitives.py        #   難度表 + プリミティブ登録
│   ├── routine.py           #   振付スキーマ + ビートグリッド + バリデーション
│   └── telemetry_spec.py    #   テレメトリ CSV の列契約
├── competition/             # ① 選手配布用
│   ├── build_notebook.py    #   notebook 生成スクリプト
│   └── notebooks/g1_dance_competition.ipynb
├── judging/                 # ② 審査システム
│   ├── telemetry.py         #   センサログ → 技術指標(同期・安定・難度遂行)
│   ├── scoring.py           #   D/E 採点 + Trivium 比較
│   ├── run_scoring.py       #   採点 CLI
│   └── judge_console.py     #   審査員 E 得点入力 CLI
├── display/                 # ③ 表示システム
│   ├── scoreboard.py        #   ライブスコアサーバ(stdlib のみ)
│   ├── scoreboard.html      #   リーダーボード(会場スクリーン)
│   └── reveal.html          #   得点発表リビール
├── samples/                 # デモ大会データ生成
└── tests/                   # 採点パイプラインのテスト
```

データの流れ:
```
選手 notebook ──routine.json + telemetry.csv──▶ judging/run_scoring.py ──score JSON──▶ display/
```

---

## 使い方

### ① 選手 notebook
`competition/notebooks/g1_dance_competition.ipynb` を Colab で開いて配布する。
選手は曲を選び、難度表のプリミティブを拍の上に並べて `routine.json` + `telemetry.csv` + 動画を提出する。
- notebook は `shared/` と `judging/` を取得するため、運営リポジトリを clone する
  (`build_notebook.py` の `REPO_URL` を運営の push 先に設定してから再生成)。
- 再生成: `python competition/build_notebook.py`

### ② 採点(審査システム)
```bash
# 審査員が E 得点を入力(各審査員の端末で)
python -m judging.judge_console --judge J1 --team T001 --out samples/submissions/T001/judges.json

# 技術点 D(客観)+ 演技点 E → 最終スコア
python -m judging.run_scoring \
    --routine   samples/submissions/T001/routine.json \
    --telemetry samples/submissions/T001/telemetry.csv \
    --judges    samples/submissions/T001/judges.json \
    --out       display/scores/T001.json

# --judges を省略すると D 得点(技術点)だけ確認できる
```

### ③ 表示(会場スクリーン)
```bash
python -m display.scoreboard --scores display/scores --port 8000
# http://localhost:8000/        リーダーボード(3秒ごと自動更新)
# http://localhost:8000/reveal  1チームずつ得点発表(→/Space で進行)
```

### デモ(動作確認)
```bash
PYTHONPATH=. python3 -m samples.generate_sample_event   # 3校分のスコアを生成
PYTHONPATH=. python3 -m display.scoreboard              # 表示して確認
PYTHONPATH=. python3 -m tests.test_scoring              # 採点ロジックのテスト
```

審査・表示・テストは **標準ライブラリのみ**(追加 pip 不要)。notebook 側だけ MuJoCo 等が必要。

---

## 採点モデル

```
総合 (0-20) = 技術点 D (0-10) + 演技点 E (0-10)

D(センサ自動・客観):
  難度       0-5   実効難度 = 申告難度 × 達成率(紙の上だけの難度を弾く)
  ビート同期 0-3   接地位相の拍ロック度 R(円統計の合成ベクトル長)
  安定性     0-2   満点から減点(転倒・胴体角速度・静止ポーズの乱れ)

E(審査員・主観だが枠内):
  構成 / 音楽性 / 独創性 / 表現 を各 0-10、パネルは最高・最低をカットして平均
```

しきい値・重みは `judging/scoring.py` の `ScoreConfig` で調整可能。

---

## ロードマップ(松 → 竹 → 梅)

- **松(実装済み)**: 既製プリミティブの構成。標準歩行ポリシーの速度コマンドで実行、技術点は遷移のビート同期と安定性。
- **竹(拡張点)**: スマホ単眼動画からのモーキャップ転写。`Move` を時系列関節軌道に拡張し、転写忠実度・転倒リスクを技術点に追加。`requires_policy` でジャンプ/床技を解禁。
  - 門戸を最大化する鍵はスマホ単眼転写(高価なラボ機材を要求しない)。TikTok ネイティブとも一致。
- **梅(別トラック)**: 自作モーション/プログラミング。招待制エキシビションとして並走。

> 内部符牒の「松竹梅」は対外名には使わない(本来 松>梅 の格付けで序列が逆に伝わるため)。
> 公開名はフェーズ番号や別称を推奨。
