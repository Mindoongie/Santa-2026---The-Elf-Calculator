import json
import os
import sys
import time

import pandas as pd

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(THIS_DIR)
sys.path.insert(0, THIS_DIR)

from v5_solve import Solver, simulate  # noqa: E402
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

    # baseline: prefer v4 submission if present
    baseline_path = os.path.join(out_dir, 'submission_v4.csv')
    baseline_map = {}
    if os.path.exists(baseline_path):
        b = pd.read_csv(baseline_path)
        baseline_map = {row['id']: row['program'] for _, row in b.iterrows()}
        print(f'Using v4 as baseline: {baseline_path}')
    else:
        v3_path = os.path.join(out_dir, 'submission_v3.csv')
        if os.path.exists(v3_path):
            b = pd.read_csv(v3_path)
            baseline_map = {row['id']: row['program'] for _, row in b.iterrows()}
            print(f'Using v3 as baseline: {v3_path}')
        else:
            print('No v4/v3 baseline found, using sample+DCE')

    orders = ['asc', 'desc', 'short']  # try multiple orders, keep best per puzzle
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
        if pid in baseline_map:
            baseline = json.loads(baseline_map[pid])
        else:
            baseline = optimize_program(sv, targets, value_limit, sample_prog, nr)
        old_len = len(baseline)
        total_old += old_len

        best_prog = baseline
        best_len = old_len

        for order in orders:
            try:
                solver = Solver(sv, targets, value_limit, nr)
                prog = solver.solve(order=order)
                ok, err, cov, steps = simulate(sv, targets, value_limit, prog, nr)
                if not ok:
                    continue
                prog2 = optimize_program(sv, targets, value_limit, prog, nr)
                ok2, _, _, steps2 = simulate(sv, targets, value_limit, prog2, nr)
                if ok2:
                    prog = prog2
                    steps = steps2
                if steps < best_len:
                    best_prog = prog
                    best_len = steps
            except Exception:
                continue

        if best_len < old_len:
            improved += 1
        elif best_len == old_len and best_prog is not baseline:
            # equal but different; keep baseline
            best_prog = baseline
        else:
            # kept baseline
            if best_len > old_len:
                worse += 1
                best_prog = baseline
                best_len = old_len

        # final safety check
        ok, err, _, _ = simulate(sv, targets, value_limit, best_prog, nr)
        if not ok:
            best_prog = sample_prog
            ok2, err2, _, _ = simulate(sv, targets, value_limit, best_prog, nr)
            if not ok2:
                print(f'FATAL {pid}: {err2}')
                bad += 1
            best_len = len(best_prog)

        total_new += len(best_prog)
        rows.append({'id': pid, 'program': json.dumps(best_prog, separators=(',', ':'))})

        if (idx + 1) % 100 == 0:
            elapsed = time.time() - t0
            print(f'{idx+1}/1000 improved={improved} worse={worse} fallback={fallback} saved={total_old-total_new} elapsed={elapsed:.1f}s')

    dt = time.time() - t0
    sub = pd.DataFrame(rows)
    out_path = os.path.join(out_dir, 'submission_v5.csv')
    sub.to_csv(out_path, index=False)

    print('--- v5 result ---')
    print(f'puzzles: {len(rows)}')
    print(f'total_old(v4 baseline): {total_old}')
    print(f'total_new(v5):          {total_new}')
    print(f'saved: {total_old-total_new} ({(total_old-total_new)/max(1,total_old)*100:.4f}%)')
    print(f'improved puzzles: {improved}')
    print(f'worse (kept baseline): {worse}')
    print(f'fallback (solver failed): {fallback}')
    print(f'bad: {bad}')
    print(f'time: {dt:.1f}s')
    print(f'output: {out_path}')


if __name__ == '__main__':
    main()
