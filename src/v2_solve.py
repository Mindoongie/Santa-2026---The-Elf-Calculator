import json
import os
import time
from typing import List, Optional, Dict, Set, Tuple

import pandas as pd

OPS = {'+', '-', '*', '/'}


def apply_op(op, a, b):
    if op == '+':
        return a + b
    if op == '-':
        return a - b if a > b else None
    if op == '*':
        return a * b
    if op == '/':
        return a // b if b != 0 and a % b == 0 else None
    return None


def simulate(starting_values: List[int], targets: List[int], value_limit: int, program: List[list], num_registers: int = 48):
    regs = [None] * num_registers
    for i, v in enumerate(starting_values):
        if i >= num_registers:
            return False, f'starting value index {i} out of range', 0, 0
        regs[i] = v
    target_set = set(targets)
    remaining = set(targets)
    for v in regs:
        if v is not None and v in remaining:
            remaining.discard(v)
    for step, ins in enumerate(program):
        if not isinstance(ins, list) or len(ins) != 4:
            return False, f'step {step}: bad format', len(target_set) - len(remaining), step
        op, i, j, d = ins
        if op not in OPS or not all(isinstance(x, int) for x in (i, j, d)):
            return False, f'step {step}: bad op/indices', len(target_set) - len(remaining), step
        if not (0 <= i < num_registers and 0 <= j < num_registers and 0 <= d < num_registers):
            return False, f'step {step}: oob', len(target_set) - len(remaining), step
        a, b = regs[i], regs[j]
        if a is None or b is None:
            return False, f'step {step}: undef src i={i} v={a} j={j} v={b}', len(target_set) - len(remaining), step
        res = apply_op(op, a, b)
        if res is None or res <= 0 or res > value_limit:
            return False, f'step {step}: bad result op={op} a={a} b={b} res={res} limit={value_limit}', len(target_set) - len(remaining), step
        regs[d] = res
        if res in remaining:
            remaining.discard(res)
    ok = len(remaining) == 0
    return ok, ('' if ok else f'missing {len(remaining)}'), len(target_set) - len(remaining), len(program)


class Solver:
    def __init__(self, starting_values: List[int], targets: List[int], value_limit: int, num_registers: int = 48):
        self.sv = list(starting_values)
        self.targets = list(targets)
        self.limit = value_limit
        self.n = num_registers
        self.regs: List[Optional[int]] = [None] * num_registers
        for i, v in enumerate(starting_values):
            self.regs[i] = v
        self.program: List[list] = []
        self.target_set = set(targets)
        self.remaining: Set[int] = set(targets)
        for v in self.regs:
            if v is not None and v in self.remaining:
                self.remaining.discard(v)
        # reserved registers: keep starting values at their positions
        self.reserved: Set[int] = set(range(len(starting_values)))
        # we also reserve a register for constant 1 if we create it
        self.one_reg: Optional[int] = None
        # map value -> some register holding it (best-effort)
        self.val_reg: Dict[int, int] = {}
        for i, v in enumerate(self.regs):
            if v is not None:
                self.val_reg.setdefault(v, i)

    def emit(self, op: str, i: int, j: int, d: int):
        a, b = self.regs[i], self.regs[j]
        res = apply_op(op, a, b)
        if res is None or res <= 0 or res > self.limit:
            raise ValueError(f'bad emit {op} {i}({a}) {j}({b})->{d} = {res} limit={self.limit}')
        self.program.append([op, i, j, d])
        # update val_reg: remove old mapping for d if it pointed here
        old = self.regs[d]
        if old is not None and self.val_reg.get(old) == d:
            del self.val_reg[old]
        self.regs[d] = res
        self.val_reg.setdefault(res, d)
        if res in self.remaining:
            self.remaining.discard(res)
        return res

    def find_reg_with_value(self, v: int) -> Optional[int]:
        r = self.val_reg.get(v)
        if r is not None and self.regs[r] == v:
            return r
        # scan
        for i, rv in enumerate(self.regs):
            if rv == v:
                self.val_reg[v] = i
                return i
        return None

    def get_scratch(self, forbid: Set[int] = None) -> int:
        forbid = forbid or set()
        # prefer undefined non-reserved
        for i in range(self.n):
            if i not in forbid and i not in self.reserved and self.regs[i] is None:
                return i
        # prefer defined but non-reserved, non-one_reg, not holding a target-needed? (targets only need to appear once)
        for i in range(self.n):
            if i in forbid or i in self.reserved:
                continue
            if self.one_reg is not None and i == self.one_reg:
                continue
            return i
        # last resort: any not in forbid
        for i in range(self.n):
            if i not in forbid:
                return i
        return self.n - 1

    def ensure_one(self) -> int:
        r = self.find_reg_with_value(1)
        if r is not None:
            self.one_reg = r
            return r
        # create 1 from any starting value: s / s = 1
        src = None
        for i in range(self.n):
            if self.regs[i] is not None and self.regs[i] > 0:
                src = i
                break
        if src is None:
            raise ValueError('no defined register to create 1')
        dst = self.get_scratch()
        self.emit('/', src, src, dst)
        self.one_reg = dst
        self.reserved.add(dst)
        return dst

    def ensure_const_small(self, val: int) -> int:
        """Ensure a small constant (>=1) exists in some register. Returns reg."""
        r = self.find_reg_with_value(val)
        if r is not None:
            return r
        if val == 1:
            return self.ensure_one()
        one = self.ensure_one()
        # build by adding 1s or doubling; simple for small val
        # find best way using existing small values
        # try 1-op from existing
        r2 = self.try_make_one_op(val, set())
        if r2 is not None:
            return r2
        # build up from 1: use binary decomposition for the constant
        dst = self.get_scratch(forbid={one})
        self.build_horner_into(val, 2, one, None, dst, forbid_extra=set())
        return self.find_reg_with_value(val)

    def try_make_one_op(self, target: int, forbid: Set[int]) -> Optional[int]:
        if target <= 0 or target > self.limit:
            return None
        r = self.find_reg_with_value(target)
        if r is not None:
            return r
        # scan existing values
        vals = []
        for i, v in enumerate(self.regs):
            if v is not None:
                vals.append((v, i))
        # limit scan size
        for v1, i in vals:
            # plus
            v2 = target - v1
            if v2 > 0:
                j = self.find_reg_with_value(v2)
                if j is not None:
                    dst = self.get_scratch(forbid=forbid | {i, j})
                    self.emit('+', i, j, dst)
                    return dst
            # minus v1 - v2 = target
            v2 = v1 - target
            if v2 > 0:
                j = self.find_reg_with_value(v2)
                if j is not None:
                    dst = self.get_scratch(forbid=forbid | {i, j})
                    self.emit('-', i, j, dst)
                    return dst
            # minus v2 - v1 = target
            v2 = target + v1
            if v2 <= self.limit:
                j = self.find_reg_with_value(v2)
                if j is not None:
                    dst = self.get_scratch(forbid=forbid | {i, j})
                    self.emit('-', j, i, dst)
                    return dst
            # mul
            if v1 != 0 and target % v1 == 0:
                v2 = target // v1
                j = self.find_reg_with_value(v2)
                if j is not None:
                    dst = self.get_scratch(forbid=forbid | {i, j})
                    self.emit('*', i, j, dst)
                    return dst
            # div v1 / v2 = target
            if target != 0 and v1 % target == 0:
                v2 = v1 // target
                j = self.find_reg_with_value(v2)
                if j is not None:
                    dst = self.get_scratch(forbid=forbid | {i, j})
                    self.emit('/', i, j, dst)
                    return dst
            # div v2 / v1 = target
            v2 = target * v1
            if 0 < v2 <= self.limit:
                j = self.find_reg_with_value(v2)
                if j is not None:
                    dst = self.get_scratch(forbid=forbid | {i, j})
                    self.emit('/', j, i, dst)
                    return dst
        return None

    def build_horner_into(self, target: int, base: int, one_reg: int, base_reg: Optional[int], dst: int, forbid_extra: Set[int]):
        """Build target into dst using Horner base representation. Assumes 1 exists. base>=2."""
        if target <= 0 or target > self.limit:
            raise ValueError(f'target out of range {target}')
        r = self.find_reg_with_value(target)
        if r is not None:
            if r != dst:
                # copy via +0? no zero. Or *1. Or /1.
                self.emit('*', r, one_reg, dst)
            return dst

        # decompose target in base
        digits = []
        t = target
        while t > 0:
            digits.append(t % base)
            t //= base
        digits = list(reversed(digits))  # most significant first

        # ensure base reg
        if base == 1:
            raise ValueError('base 1')
        breg = base_reg
        if breg is None or self.regs[breg] != base:
            breg = self.find_reg_with_value(base)
        if breg is None:
            # build base
            breg = self.get_scratch(forbid={dst, one_reg} | forbid_extra)
            if base == 2:
                self.emit('+', one_reg, one_reg, breg)
            else:
                # build base itself via horner base 2
                self.build_horner_into(base, 2, one_reg, None, breg, forbid_extra | {dst})
            breg = self.find_reg_with_value(base)

        # build most significant digit
        def ensure_digit(dval: int, forbid: Set[int]) -> int:
            if dval < 0 or dval > self.limit:
                raise ValueError('bad digit')
            rr = self.find_reg_with_value(dval)
            if rr is not None:
                return rr
            if dval == 0:
                # need 0? but we only use positive integers; 0 not allowed as value.
                raise ValueError('digit 0 should not be materialized')
            if dval == 1:
                return one_reg
            # try 1-op
            rr = self.try_make_one_op(dval, forbid)
            if rr is not None:
                return rr
            # build digit (small) via base 2
            tmp = self.get_scratch(forbid=forbid)
            self.build_horner_into(dval, 2, one_reg, None, tmp, forbid)
            rr = self.find_reg_with_value(dval)
            if rr is None:
                raise ValueError(f'failed to build digit {dval}')
            return rr

        # start with most significant digit
        msd = digits[0]
        if msd == 0:
            # shouldn't happen
            msd_reg = one_reg
            self.emit('-', one_reg, one_reg, dst)  # impossible
        msd_reg = ensure_digit(msd, forbid={dst, breg, one_reg} | forbid_extra)
        if msd_reg != dst:
            # move msd into dst: dst = msd * 1
            self.emit('*', msd_reg, one_reg, dst)
        # Horner steps
        for dval in digits[1:]:
            # dst = dst * base
            self.emit('*', dst, breg, dst)
            if dval == 0:
                continue
            dreg = ensure_digit(dval, forbid={dst, breg, one_reg} | forbid_extra)
            # dst = dst + dreg
            self.emit('+', dst, dreg, dst)
        return dst

    def build_value(self, target: int) -> bool:
        if target in self.remaining:
            pass
        # already present?
        r = self.find_reg_with_value(target)
        if r is not None:
            if target in self.remaining:
                self.remaining.discard(target)
            return True
        if target <= 0 or target > self.limit:
            return False

        one = self.ensure_one()

        # try 1-op
        r = self.try_make_one_op(target, set())
        if r is not None:
            return True

        # try 2-op: target = (a op b) op c  -- limited
        # skip for now, go to Horner

        # choose base
        # candidates: 2, and some starting values / existing values that are >1 and reasonable
        base_candidates = [2]
        # add small integers
        for b in (3, 4, 5, 6, 8, 10, 16, 100, 256, 1000, 1024):
            if b <= self.limit:
                base_candidates.append(b)
        # add starting values
        for v in self.sv:
            if 2 <= v <= self.limit:
                base_candidates.append(v)
        # add a few existing values
        for v, _ in list(self.val_reg.items())[:20]:
            if isinstance(v, int) and 2 <= v <= min(self.limit, 10**6):
                base_candidates.append(v)
        # unique
        seen = set()
        bc = []
        for b in base_candidates:
            if b not in seen and b >= 2:
                seen.add(b)
                bc.append(b)

        # estimate cost for base b: number of digits * (avg digit cost) + (digits-1)*(mul+add)
        def estimate_cost(tgt, base):
            if base <= 1:
                return 10**9
            # count digits
            dcount = 0
            tmp = tgt
            while tmp > 0:
                dcount += 1
                tmp //= base
            # rough: each digit ~log2(digit) cost if built, but 0 is free, 1 is free
            # mul+add per digit after first: 2 steps (or 1 if digit 0)
            # plus cost to build base if not exists
            cost = (dcount - 1) * 2  # mul per step + maybe add
            # rough digit build cost
            tmp = tgt
            while tmp > 0:
                d = tmp % base
                tmp //= base
                if d == 0:
                    cost += 0
                elif d == 1:
                    cost += 0
                elif self.find_reg_with_value(d) is not None:
                    cost += 0
                else:
                    # approx log2(d)
                    cost += max(1, d.bit_length())
            # base build cost
            if self.find_reg_with_value(base) is None:
                cost += max(1, base.bit_length())
            return cost

        best_base = 2
        best_cost = estimate_cost(target, 2)
        for b in bc:
            c = estimate_cost(target, b)
            if c < best_cost:
                best_cost = c
                best_base = b

        # build using horner
        dst = self.get_scratch()
        try:
            self.build_horner_into(target, best_base, one, None, dst, forbid_extra=set())
            return self.find_reg_with_value(target) is not None
        except Exception:
            # fallback: try base 2
            try:
                dst = self.get_scratch()
                self.build_horner_into(target, 2, one, None, dst, forbid_extra=set())
                return self.find_reg_with_value(target) is not None
            except Exception:
                return False

    def solve(self) -> List[list]:
        # ensure 1 exists (useful)
        try:
            self.ensure_one()
        except Exception:
            pass

        # order: try to build targets in increasing order; but also try to use existing values
        remaining = [t for t in self.targets if t in self.remaining]
        # heuristic: ascending
        remaining.sort()

        for t in remaining:
            if t not in self.remaining:
                continue
            ok = self.build_value(t)
            if not ok:
                # last resort: try to build with different bases
                one = self.ensure_one()
                built = False
                for base in [2, 3, 10, max(2, min(self.sv))]:
                    try:
                        dst = self.get_scratch()
                        self.build_horner_into(t, base, one, None, dst, forbid_extra=set())
                        built = True
                        break
                    except Exception:
                        continue
                if not built:
                    # give up on this puzzle (should not happen) - will fallback
                    pass

        return self.program
