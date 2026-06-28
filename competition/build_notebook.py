"""
選手配布用 notebook のビルドスクリプト。

g1_dance_competition.ipynb を生成する。参考 notebook
(unitree_rl_gym / deploy_mujoco) の環境・制御ループ構造を踏襲しつつ、
速度コマンドを「振付スケジュール」から時間変化で与え、テレメトリ仕様 (shared.telemetry_spec)
に従って CSV を記録するように拡張している。

  python competition/build_notebook.py
"""

from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).parent / "notebooks" / "g1_dance_competition.ipynb"
# 運営がこのリポジトリを push したあとの URL を入れる(shared/ と judging/ を取得するため)
REPO_URL = "https://github.com/Aizawa-Shun/sbq2026-humanoid-quest.git"


def md(*lines: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": _src(lines)}


def code(*lines: str) -> dict:
    return {
        "cell_type": "code",
        "metadata": {},
        "execution_count": None,
        "outputs": [],
        "source": _src(lines),
    }


def _src(lines):
    text = "\n".join(lines)
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + [parts[-1]]


cells = []

# ---------------------------------------------------------------- 0. イントロ
cells.append(md(
    "# 🤖 SBQ2026 HumanoidQuest — G1 ダンス競技 (松トラック)",
    "",
    "Unitree G1 にダンスをさせる競技の **選手用ノートブック** です。",
    "あなたがやることは **「振付を設計する」** こと。ロボットには触りません。",
    "曲を選び、用意された動作プリミティブを拍の上に並べて、提出データを作ります。",
    "",
    "## このトラックのルール (松)",
    "- ロボットの動作は **検証済みプリミティブ**(歩く・回る・横移動・静止など)から選ぶ",
    "- あなたの腕の見せどころ = **構成**(どの動きを・どの拍で・どう繋ぐか)と **選曲**",
    "- 採点は2本立て:",
    "  - **技術点 D(10点)** … ロボットのセンサから **自動計算**(難度・ビート同期・安定性)",
    "  - **演技点 E(10点)** … 審査員が評価(構成・音楽性・独創性・表現)",
    "",
    "## 手順",
    "| Section | 内容 |",
    "| --- | --- |",
    "| 1 | 環境構築(参考 notebook と同じ)|",
    "| 2 | 難度表を見る |",
    "| 3 | 自分の振付を作る(ここがメイン)|",
    "| 4 | シミュレーション実行 → テレメトリ & 動画 |",
    "| 5 | 技術点 D の自己採点プレビュー |",
    "| 6 | 提出パッケージを書き出す |",
    "",
    "> Section 1 を実行したら **一度ランタイムを再起動** し、Section 2 以降を順に実行してください。",
))

# ---------------------------------------------------------------- 1. 環境構築
cells.append(md("## Section 1. 環境構築", "",
                "実行後、`ランタイム > ランタイムを再起動` を一度だけ実行する。"))
cells.append(code(
    "import subprocess",
    "",
    "def sh(cmd):",
    "    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)",
    "    if r.returncode != 0:",
    "        print(r.stderr[-400:])",
    "    return r.returncode == 0",
    "",
    "steps = [",
    '    ("MuJoCo + Playground", "pip install -q mujoco playground"),',
    '    ("Visualization",       \'pip install -q mediapy "imageio[ffmpeg]" Pillow matplotlib\'),',
    '    ("ipywidgets",          "pip install -q ipywidgets"),',
    '    ("Audio (BPM解析)",      "pip install -q librosa"),',
    '    ("PyTorch (CPU)",       "pip install -q torch --index-url https://download.pytorch.org/whl/cpu"),',
    '    ("Headless GL",         "apt-get install -qq -y libgl1-mesa-glx libegl1-mesa libgles2-mesa-dev 2>/dev/null"),',
    "]",
    "for label, cmd in steps:",
    "    print(f\"{label:<22} {'ok' if sh(cmd) else 'failed'}\")",
    "",
    "# 競技共有コード (難度表・採点) を取得",
    f'REPO_URL = "{REPO_URL}"',
    'sh(f"git clone -q {REPO_URL} /content/sbq2026 2>&1 || true")',
    "",
    'print("\\nDone. ランタイムを再起動してから Section 2 へ。")',
))

# ---------------------------------------------------------------- 2. 難度表
cells.append(md("## Section 2. 難度表を見る", "",
                "使えるプリミティブと難度値。技術点 D の「難度」はここから決まる。"))
cells.append(code(
    "import sys",
    'sys.path.insert(0, "/content/sbq2026")  # shared / judging を import 可能に',
    "",
    "from shared import primitives as prim",
    "import pandas as pd",
    "",
    "rows = prim.difficulty_table_rows()",
    "df = pd.DataFrame(rows)[['key','name_ja','group','difficulty','params','advanced','note']]",
    "df.columns = ['キー','名称','群','難度','パラメータ','上級','備考']",
    "df",
))

# ---------------------------------------------------------------- 3. 振付作成
cells.append(md(
    "## Section 3. 自分の振付を作る ★ ここがメイン",
    "",
    "### 3-1. 曲の情報",
    "曲の **BPM**(テンポ)と、最初の拍が鳴る時刻 `beat_offset_sec` を入れる。",
    "BPM が分からなければ、下の自動解析セルに音源ファイルをアップロードして調べられる。",
))
cells.append(code(
    "# (任意) 音源から BPM を自動推定したい場合のみ実行",
    "from google.colab import files",
    "import librosa",
    "up = files.upload()   # mp3 / wav を選択",
    "if up:",
    "    fn = list(up.keys())[0]",
    "    y, srate = librosa.load(fn, sr=None, mono=True)",
    "    tempo, beats = librosa.beat.beat_track(y=y, sr=srate)",
    "    beat_times = librosa.frames_to_time(beats, sr=srate)",
    "    offset = float(beat_times[0]) if len(beat_times) else 0.0",
    "    print(f'推定 BPM = {float(tempo):.1f},  最初の拍 = {offset:.2f}s')",
    "    print('→ 下のセルの bpm / beat_offset_sec に転記してください。')",
))
cells.append(code(
    "from shared.routine import Routine, Team, Song, Move, validate",
    "",
    "# ▼▼ ここを自分たちのチーム情報に書き換える ▼▼",
    "team = Team(",
    '    team_id="T999",            # 運営から配布される ID',
    '    school="○○高校",',
    '    members=["山田", "佐藤"],',
    '    track="matsu",',
    ")",
    "song = Song(",
    '    title="あなたの選んだ曲",',
    '    artist="アーティスト名",',
    "    bpm=120.0,                 # ← Section 3-1 で調べた値",
    "    beat_offset_sec=0.0,",
    "    duration_sec=30.0,         # 演技に使う長さ(秒)",
    ")",
    "print(f'1拍 = {60/song.bpm:.3f}s,  全 {song.total_beats():.0f} 拍')",
))
cells.append(md(
    "### 3-2. 振付(プリミティブを拍の上に並べる)",
    "",
    "`Move(start_beat, duration_beats, primitive, params)` を時系列に並べる。",
    "- `start_beat`: 開始する拍(0 から)",
    "- `duration_beats`: 何拍続けるか",
    "- `primitive`: 難度表のキー",
    "- `params`: 速度などのパラメータ(例 `{'vx': 0.5}`)",
    "",
    "重ならないように、前の Move が終わる拍から次を始めるのがコツ。",
))
cells.append(code(
    "moves = [",
    '    Move(0,  4, "pose"),                       # 0-4拍: 静止で構え',
    '    Move(4,  8, "walk", {"vx": 0.5}),          # 4-12拍: 前進',
    '    Move(12, 4, "side_step", {"vy": 0.4}),     # 12-16拍: 横移動',
    '    Move(16, 4, "arc_walk", {"vx": 0.4, "wz": 0.4}),  # 曲線移動',
    '    Move(20, 4, "turn", {"wz": 1.0}),          # ターン',
    '    Move(24, 4, "spin", {"wz": 1.5}),          # スピンで締め',
    "]",
    "routine = Routine(team=team, song=song, moves=moves)",
    "",
    "# バリデーション(ルール違反がないかチェック)",
    "v = validate(routine, max_duration_sec=song.duration_sec)",
    "for w in v.warnings: print('⚠', w)",
    "if v.ok:",
    "    print('✅ 振付は有効です')",
    "else:",
    "    print('❌ 修正が必要:')",
    "    for e in v.errors: print('  -', e)",
))
cells.append(md("### 3-3. タイムラインを確認"))
cells.append(code(
    "import matplotlib.pyplot as plt",
    "import matplotlib",
    "matplotlib.rcParams['font.family'] = 'DejaVu Sans'",
    "",
    "sched = routine.schedule()",
    "fig, ax = plt.subplots(figsize=(12, 2.4))",
    "colors = plt.cm.tab10.colors",
    "keys = list({s['primitive'] for s in sched})",
    "for s in sched:",
    "    ci = keys.index(s['primitive'])",
    "    ax.barh(0, s['end_beat']-s['start_beat'], left=s['start_beat'],",
    "            color=colors[ci % 10], edgecolor='white')",
    "    ax.text((s['start_beat']+s['end_beat'])/2, 0, s['primitive'],",
    "            ha='center', va='center', fontsize=8, color='white')",
    "# 拍グリッド",
    "for b in range(int(routine.song.total_beats())+1):",
    "    ax.axvline(b, color='#ddd', lw=0.5, zorder=0)",
    "ax.set_yticks([]); ax.set_xlabel('beat'); ax.set_title('Routine timeline')",
    "plt.tight_layout(); plt.show()",
))

# ---------------------------------------------------------------- 4. シミュレーション
cells.append(md(
    "## Section 4. シミュレーション実行 → テレメトリ & 動画",
    "",
    "学習済み歩行ポリシーに、振付スケジュールの速度コマンドを時間どおりに与えて G1 を動かす。",
    "実行中、テレメトリ仕様(`shared.telemetry_spec`)に従って各制御ステップを記録する。",
    "",
    "観測ベクトル(47次元)と制御レート 50Hz は参考 notebook と同一。",
))
cells.append(code(
    "import os",
    "os.environ['MUJOCO_GL'] = 'egl'",
    "import numpy as np, mujoco, torch, yaml",
    "",
    "# unitree_rl_gym の取得(歩行ポリシー motion.pt と設定 g1.yaml)",
    "import subprocess",
    "subprocess.run('git clone -q https://github.com/unitreerobotics/unitree_rl_gym.git "
    "/content/unitree_rl_gym 2>/dev/null || true', shell=True)",
    "",
    "ROBOT = 'g1'",
    "cfg_path = f'/content/unitree_rl_gym/deploy/deploy_mujoco/configs/{ROBOT}.yaml'",
    "with open(cfg_path) as f:",
    "    cfg = yaml.safe_load(f)",
    "cfg['policy_path'] = cfg['policy_path'].replace('{LEGGED_GYM_ROOT_DIR}', '/content/unitree_rl_gym')",
    "if not os.path.exists(cfg['policy_path']):",
    "    cfg['policy_path'] = f'/content/unitree_rl_gym/deploy/pre_train/{ROBOT}/motion.pt'",
    "xml_path = cfg['xml_path'].replace('{LEGGED_GYM_ROOT_DIR}', '/content/unitree_rl_gym')",
    "print('policy:', os.path.exists(cfg['policy_path']), '| xml:', os.path.exists(xml_path))",
))
cells.append(code(
    "# --- 制御パラメータ(参考 notebook と同じ)---",
    "simulation_dt      = cfg.get('simulation_dt', 0.002)",
    "control_decimation = cfg.get('control_decimation', 10)",
    "num_actions        = cfg.get('num_actions', 23)",
    "num_obs            = cfg.get('num_obs', 47)",
    "action_scale       = cfg.get('action_scale', 0.25)",
    "ang_vel_scale      = cfg.get('ang_vel_scale', 0.25)",
    "dof_pos_scale      = cfg.get('dof_pos_scale', 1.0)",
    "dof_vel_scale      = cfg.get('dof_vel_scale', 0.05)",
    "cmd_scale          = np.array(cfg.get('cmd_scale', [2.0, 2.0, 0.25]))",
    "kps                = np.array(cfg.get('kps', [200]*num_actions), dtype=np.float32)",
    "kds                = np.array(cfg.get('kds', [5]*num_actions), dtype=np.float32)",
    "default_angles     = np.array(cfg.get('default_angles', [0.0]*num_actions), dtype=np.float32)",
    "",
    "def gravity_orientation(quat):",
    "    qw, qx, qy, qz = quat",
    "    return np.array([2*(-qz*qx+qw*qy), -2*(qz*qy+qw*qx), 1-2*(qw*qw+qz*qz)])",
    "",
    "def pd_control(target_q, q, kp, dq, kd):",
    "    return (target_q - q)*kp - dq*kd",
    "",
    "def cmd_at(t, schedule):",
    "    '''時刻 t における速度コマンド [vx,vy,wz] を振付から引く。'''",
    "    for s in schedule:",
    "        if s['start_sec'] <= t < s['end_sec']:",
    "            return np.array(s['cmd'], dtype=np.float32), s['primitive'], s['start_beat']",
    "    return np.zeros(3, dtype=np.float32), '', -1",
))
cells.append(code(
    "from shared import telemetry_spec as tspec",
    "import mediapy",
    "",
    "schedule = routine.schedule()",
    "SIM_DURATION = schedule[-1]['end_sec']",
    "beat_period = 60.0 / routine.song.bpm",
    "offset = routine.song.beat_offset_sec",
    "",
    "m = mujoco.MjModel.from_xml_path(xml_path)",
    "m.opt.timestep = simulation_dt",
    "d = mujoco.MjData(m)",
    "d.qpos[7:7+num_actions] = default_angles",
    "policy = torch.jit.load(cfg['policy_path'])",
    "",
    "# 足のボディ ID(接地検出用)",
    "def body_id(name_substrs):",
    "    for i in range(m.nbody):",
    "        nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, i) or ''",
    "        if any(s in nm for s in name_substrs):",
    "            return i",
    "    return -1",
    "lfoot = body_id(['left_ankle_roll', 'left_ankle', 'left_foot'])",
    "rfoot = body_id(['right_ankle_roll', 'right_ankle', 'right_foot'])",
    "FOOT_Z = 0.12  # この高さ未満を接地とみなす",
    "",
    "renderer = mujoco.Renderer(m, height=480, width=640)",
    "frames, telem = [], []",
    "target_dof_pos = default_angles.copy()",
    "action = np.zeros(num_actions, dtype=np.float32)",
    "obs = np.zeros(num_obs, dtype=np.float32)",
    "counter = 0",
    "RENDER_EVERY = int((1/30) / simulation_dt)  # 30fps",
    "",
    "nsteps = int(SIM_DURATION / simulation_dt)",
    "for _ in range(nsteps):",
    "    tau = pd_control(target_dof_pos, d.qpos[7:7+num_actions], kps, d.qvel[6:6+num_actions], kds)",
    "    d.ctrl[:num_actions] = tau",
    "    mujoco.mj_step(m, d)",
    "    counter += 1",
    "    t = counter * simulation_dt",
    "    cmd, prim_name, _ = cmd_at(t, schedule)",
    "    if counter % control_decimation == 0:",
    "        qj  = (d.qpos[7:7+num_actions] - default_angles) * dof_pos_scale",
    "        dqj = d.qvel[6:6+num_actions] * dof_vel_scale",
    "        quat = d.qpos[3:7]",
    "        omega = d.qvel[3:6] * ang_vel_scale",
    "        grav = gravity_orientation(quat)",
    "        phase = (t % 0.8) / 0.8",
    "        obs[:3] = omega; obs[3:6] = grav; obs[6:9] = cmd * cmd_scale",
    "        obs[9:9+num_actions] = qj",
    "        obs[9+num_actions:9+2*num_actions] = dqj",
    "        obs[9+2*num_actions:9+3*num_actions] = action",
    "        obs[9+3*num_actions:] = [np.sin(2*np.pi*phase), np.cos(2*np.pi*phase)]",
    "        action = policy(torch.from_numpy(obs).unsqueeze(0)).detach().numpy().squeeze()",
    "        target_dof_pos = action * action_scale + default_angles",
    "",
    "        # --- テレメトリ記録 ---",
    "        root = d.qpos[:3]; lin = d.qvel[:3]; gyro = d.qvel[3:6]",
    "        lz = d.xpos[lfoot][2] if lfoot >= 0 else 1.0",
    "        rz = d.xpos[rfoot][2] if rfoot >= 0 else 1.0",
    "        tilt = gravity_orientation(quat)[2]",
    "        fallen = (root[2] < tspec.FALL_HEIGHT_THRESHOLD) or (tilt < tspec.FALL_TILT_THRESHOLD)",
    "        telem.append({",
    "            't': t, 'beat': (t-offset)/beat_period, 'active_move': -1,",
    "            'primitive': prim_name,",
    "            'cmd_vx': cmd[0], 'cmd_vy': cmd[1], 'cmd_wz': cmd[2],",
    "            'root_x': root[0], 'root_y': root[1], 'root_z': root[2],",
    "            'root_qw': quat[0], 'root_qx': quat[1], 'root_qy': quat[2], 'root_qz': quat[3],",
    "            'gyro_x': gyro[0], 'gyro_y': gyro[1], 'gyro_z': gyro[2],",
    "            'lin_vx': lin[0], 'lin_vy': lin[1], 'lin_vz': lin[2],",
    "            'foot_l_contact': 1 if lz < FOOT_Z else 0,",
    "            'foot_r_contact': 1 if rz < FOOT_Z else 0,",
    "            'fallen': 1 if fallen else 0,",
    "        })",
    "    if counter % RENDER_EVERY == 0:",
    "        renderer.update_scene(d, camera=-1)",
    "        frames.append(renderer.render())",
    "",
    "print(f'記録 {len(telem)} ステップ, 動画 {len(frames)} フレーム')",
    "mediapy.show_video(frames, fps=30)",
))
cells.append(code(
    "# テレメトリを CSV に保存(提出物)",
    "TELEMETRY_CSV = '/content/telemetry.csv'",
    "with open(TELEMETRY_CSV, 'w', encoding='utf-8') as f:",
    "    f.write(tspec.header_line() + '\\n')",
    "    for row in telem:",
    "        f.write(tspec.row_from(row) + '\\n')",
    "print('保存:', TELEMETRY_CSV)",
))

# ---------------------------------------------------------------- 5. 自己採点
cells.append(md(
    "## Section 5. 技術点 D の自己採点プレビュー",
    "",
    "本番と同じ採点エンジンで、**技術点 D(客観)** を自分で確認できる。",
    "提出前にここでビート同期や安定性を見て、振付を改善しよう。",
    "(演技点 E は審査員がつけるのでここには出ません)",
))
cells.append(code(
    "from judging.telemetry import analyze",
    "from judging.scoring import compute_d",
    "",
    "summary = analyze(TELEMETRY_CSV, routine)",
    "d = compute_d(summary)",
    "print(f'難度       : {d.difficulty_points:.2f} / 5')",
    "print(f'ビート同期 : {d.beat_sync_points:.2f} / 3   (R={d.detail[\"beat_sync_R\"]}, {d.detail[\"locked_period\"]})')",
    "print(f'安定性     : {d.stability_points:.2f} / 2')",
    "print(f'--- 技術点 D 合計: {d.d_score:.2f} / 10')",
    "if d.deductions:",
    "    print('改善ポイント:')",
    "    for x in d.deductions: print('  -', x)",
))

# ---------------------------------------------------------------- 6. 提出
cells.append(md(
    "## Section 6. 提出パッケージを書き出す",
    "",
    "`routine.json`(振付)・`telemetry.csv`(センサログ)・`dance.mp4`(動画)を",
    "1 つの zip にまとめてダウンロードする。これを運営に提出する。",
))
cells.append(code(
    "import os, zipfile, imageio",
    "from google.colab import files",
    "",
    "outdir = f'/content/submission_{team.team_id}'",
    "os.makedirs(outdir, exist_ok=True)",
    "routine.save(f'{outdir}/routine.json')",
    "import shutil; shutil.copy(TELEMETRY_CSV, f'{outdir}/telemetry.csv')",
    "imageio.mimsave(f'{outdir}/dance.mp4', frames, fps=30)",
    "",
    "zip_path = f'/content/submission_{team.team_id}.zip'",
    "with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:",
    "    for n in ['routine.json', 'telemetry.csv', 'dance.mp4']:",
    "        z.write(f'{outdir}/{n}', n)",
    "print('提出ファイル:', zip_path)",
    "files.download(zip_path)",
))

nb = {
    "cells": cells,
    "metadata": {
        "accelerator": "CPU",
        "colab": {"provenance": []},
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.10"},
    },
    "nbformat": 4,
    "nbformat_minor": 0,
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"wrote {OUT}  ({len(cells)} cells)")
