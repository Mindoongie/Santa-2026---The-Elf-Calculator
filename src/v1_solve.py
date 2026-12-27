import json
import os
import time
from typing import List, Set

import pandas as pd


OPS = {'+', '-', '*', '/'}


def simulate(starting_values: List[int], targets: List[int], value_limit: int, program: List[list], num_registers: int = 48):
    """Simulate a program. Returns (ok, error_message, covered_count, steps)."""
    regs = [None] * num_registers
    for i, v in enumerate(starting_values):
        if i >= num_registers:
            return False, f'starting value index {i} out of range', 0, 0
        if not isinstance(v, int) or v <= 0 or v > value_limit:
            return False, f'bad starting value {v}', 0, 0
        regs[i] = v

    target_set = set(targets)
    remaining = set(targets)
    for v in regs:
        if v is not None and v in remaining:
            remaining.discard(v)

    for step, ins in enumerate(program):
        if not isinstance(ins, list) or len(ins) != 4:
            return False, f'step {step}: bad instruction format', len(target_set) - len(remaining), step
        op, i, j, d = ins
        if op not in OPS:
            return False, f'step {step}: bad op {op}', len(target_set) - len(remaining), step
        if not all(isinstance(x, int) for x in (i, j, d)):
            return False, f'step {step}: indices must be int', len(target_set) - len(remaining), step
        if not (0 <= i < num_registers and 0 <= j < num_registers and 0 <= d < num_registers):
            return False, f'step {step}: index out of range', len(target_set) - len(remaining), step
        a = regs[i]
        b = regs[j]
        if a is None or b is None:
            return False, f'step {step}: undefined source reg {i}={a} {j}={b}', len(target_set) - len(remaining), step
        if op == '+':
            res = a + b
        elif op == '-':
            if a <= b:
                return False, f'step {step}: illegal subtraction {a}-{b}', len(target_set) - len(remaining), step
            res = a - b
        elif op == '*':
            res = a * b
        else:
            if b == 0 or a % b != 0:
                return False, f'step {step}: illegal division {a}/{b}', len(target_set) - len(remaining), step
            res = a // b
        if res <= 0:
            return False, f'step {step}: non-positive result {res}', len(target_set) - len(remaining), step
        if res > value_limit:
            return False, f'step {step}: result {res} exceeds value_limit {value_limit}', len(target_set) - len(remaining), step
        regs[d] = res
        if res in remaining:
            remaining.discard(res)

    ok = len(remaining) == 0
    err = '' if ok else f'missing targets: {len(remaining)}'
    return ok, err, len(target_set) - len(remaining), len(program)


def dead_code_eliminate(starting_values: List[int], targets: List[int], value_limit: int, program: List[list], num_registers: int = 48):
    """Remove instructions that are not needed via backward liveness analysis.
    An instruction is needed if it produces a target value at the moment that target is first covered,
    or if some later needed instruction reads its destination before it is overwritten by another needed instruction.
    """
    n = len(program)
    if n == 0:
        return program

    reg_vals = [None] * num_registers
    for i, v in enumerate(starting_values):
        reg_vals[i] = v
    rem = set(targets)
    for v in reg_vals:
        if v is not None and v in rem:
            rem.discard(v)

    instr_info = []
    for ins in program:
        op, i, j, d = ins
        a, b = reg_vals[i], reg_vals[j]
        if op == '+':
            res = a + b
        elif op == '-':
            res = a - b
        elif op == '*':
            res = a * b
        else:
            res = a // b
        first = res in rem
        if first:
            rem.discard(res)
        instr_info.append((op, i, j, d, res, first))
        reg_vals[d] = res

    needed = [False] * n
    live_regs: Set[int] = set()
    for idx in range(n - 1, -1, -1):
        op, i, j, d, res, first = instr_info[idx]
        is_needed = first or (d in live_regs)
        if is_needed:
            needed[idx] = True
            # d is overwritten by this instruction before being read by later needed instr (we're going backward)
            if d in live_regs:
                live_regs.remove(d)
            live_regs.add(i)
            live_regs.add(j)
        # if not needed, skip

    new_prog = [program[i] for i in range(n) if needed[i]]
    ok, err, _, _ = simulate(starting_values, targets, value_limit, new_prog, num_registers)
    if ok:
        return new_prog
    return program


def optimize_program(starting_values, targets, value_limit, program, num_registers=48):
    # Run DCE until fixed point (sometimes enables more)
    cur = program
    for _ in range(5):
        new = dead_code_eliminate(starting_values, targets, value_limit, cur, num_registers)
        if len(new) == len(cur):
            break
        cur = new
    return cur


def main():
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(base, 'data')
    out_dir = os.path.join(base, 'submissions')
    os.makedirs(out_dir, exist_ok=True)

    puzzles = pd.read_csv(os.path.join(data_dir, 'puzzles.csv'))
    sample = pd.read_csv(os.path.join(data_dir, 'sample_submission.csv'))
    sample_map = {row['id']: row['program'] for _, row in sample.iterrows()}

    rows = []
    total_before = 0
    total_after = 0
    bad = 0
    improved = 0
    t0 = time.time()

    for idx, row in puzzles.iterrows():
        pid = row['id']
        sv = json.loads(row['starting_values'])
        targets = json.loads(row['targets'])
        value_limit = int(row['value_limit'])
        regs = int(row['registers'])

        prog = json.loads(sample_map[pid])
        total_before += len(prog)

        opt = optimize_program(sv, targets, value_limit, prog, regs)
        ok, err, covered, steps = simulate(sv, targets, value_limit, opt, regs)
        if not ok:
            # fallback to original
            opt = prog
            ok2, err2, _, _ = simulate(sv, targets, value_limit, opt, regs)
            if not ok2:
                print(f'ERROR: {pid} invalid even original: {err2}')
                bad += 1
        if len(opt) < len(prog):
            improved += 1
        total_after += len(opt)
        rows.append({'id': pid, 'program': json.dumps(opt, separators=(',', ':'))})

        if (idx + 1) % 100 == 0:
            print(f'  {idx+1}/1000 processed, improved={improved}, saved={total_before-total_after}')

    dt = time.time() - t0
    sub = pd.DataFrame(rows)
    out_path = os.path.join(out_dir, 'submission_v1.csv')
    sub.to_csv(out_path, index=False)

    print('--- v1 result ---')
    print(f'puzzles: {len(rows)}')
    print(f'total_before(sample): {total_before}')
    print(f'total_after(v1):      {total_after}')
    print(f'saved: {total_before - total_after} ({(total_before-total_after)/total_before*100:.4f}%)')
    print(f'improved puzzles: {improved}')
    print(f'bad: {bad}')
    print(f'time: {dt:.1f}s')
    print(f'output: {out_path}')


if __name__ == '__main__':
    main()
