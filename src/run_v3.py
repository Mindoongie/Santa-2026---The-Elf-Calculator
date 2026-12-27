import json
import os
import sys
import time

import pandas as pd

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(THIS_DIR)
sys.path.insert(0, THIS_DIR)

from v3_solve import Solver, simulate  # noqa: E402
from v1_solve import optimize_program  # noqa: E402


def load_puzzles():
    data_dir = os.path.join(ROOT, 'data')
    puzzles = pd.read_csv(os.path.join(data_dir, 'puzzles.csv'))
    sample = pd.read_csv(os.path.join(data_dir, 'sample_submission.csv'))
    sample_map = {row['id']: row['program'] for _, row in sample.iterrows()}
    return puzzles, sample_map


def main():
    puzzles, sample_map = load_puzzles()
    out_dir = os.path.join(ROOT, 'submissions')
    os.makedirs(out_dir, exist_ok=True)

    # baseline: prefer v2 submission if present
    v2_path = os.path.join(out_dir, 'submission_v2.csv')
    v2_map = {}
    if os.path.exists(v2_path):
        v2 = pd.read_csv(v2_path)
        v2_map = {row['id']: row['program'] for _, row in v2.iterrows()}
        print(f'Using v2 as baseline: {v2_path}')
    else:
        print('v2 not found, using sample+DCE as baseline')

    rows = []
    total_old = 0
    total_new = 0
    improved = 0
    worse = 0
    fallback = 0
    bad = 0
    t0 = time.time()

    for idx, row in puzzles.iterrows():
        pid = row['id']
        sv = json.loads(row['starting_values'])
        targets = json.loads(row['targets'])
        value_limit = int(row['value_limit'])
        nr = int(row['registers'])

        sample_prog = json.loads(sample_map[pid])
        if pid in v2_map:
            baseline = json.loads(v2_map[pid])
        else:
            baseline = optimize_program(sv, targets, value_limit, sample_prog, nr)
        old_len = len(baseline)
        total_old += old_len

        new_prog = None
        try:
            solver = Solver(sv, targets, value_limit, nr)
            prog = solver.solve()
            ok, err, cov, steps = simulate(sv, targets, value_limit, prog, nr)
            if ok:
                prog2 = optimize_program(sv, targets, value_limit, prog, nr)
                ok2, _, _, steps2 = simulate(sv, targets, value_limit, prog2, nr)
                if ok2:
                    prog = prog2
                new_prog = prog
        except Exception:
            new_prog = None

        if new_prog is None:
            chosen = baseline
            fallback += 1
        else:
            if len(new_prog) <= old_len:
                chosen = new_prog
                if len(new_prog) < old_len:
                    improved += 1
            else:
                chosen = baseline
                worse += 1

        ok, err, _, _ = simulate(sv, targets, value_limit, chosen, nr)
        if not ok:
            chosen = sample_prog
            ok2, err2, _, _ = simulate(sv, targets, value_limit, chosen, nr)
            if not ok2:
                print(f'FATAL {pid}: {err2}')
                bad += 1

        total_new += len(chosen)
        rows.append({'id': pid, 'program': json.dumps(chosen, separators=(',', ':'))})

        if (idx + 1) % 100 == 0:
            elapsed = time.time() - t0
            print(f'{idx+1}/1000 improved={improved} worse={worse} fallback={fallback} saved={total_old-total_new} elapsed={elapsed:.1f}s')

    dt = time.time() - t0
    sub = pd.DataFrame(rows)
    out_path = os.path.join(out_dir, 'submission_v3.csv')
    sub.to_csv(out_path, index=False)

    print('--- v3 result ---')
    print(f'puzzles: {len(rows)}')
    print(f'total_old(v2 baseline): {total_old}')
    print(f'total_new(v3):          {total_new}')
    print(f'saved: {total_old-total_new} ({(total_old-total_new)/max(1,total_old)*100:.4f}%)')
    print(f'improved puzzles: {improved}')
    print(f'worse (kept baseline): {worse}')
    print(f'fallback (solver failed): {fallback}')
    print(f'bad: {bad}')
    print(f'time: {dt:.1f}s')
    print(f'output: {out_path}')


if __name__ == '__main__':
    main()
