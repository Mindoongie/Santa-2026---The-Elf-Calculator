
# Kaggle kernel: v19 solver (real-cost + reverse-beam + shared-basis + wider-beam + stronger DCE)
import json, os, time, math
import pandas as pd

DATA_DIR = '/kaggle/input/santa-2026'
OUT_DIR = '/kaggle/working'
if not os.path.exists(os.path.join(DATA_DIR,'puzzles.csv')):
    base='/kaggle/input'
    for root,dirs,files in os.walk(base):
        if 'puzzles.csv' in files:
            DATA_DIR=root
            break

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

    def snapshot(self):
        return (list(self.regs), list(self.program), set(self.remaining), dict(self.val_reg), self.one_reg, set(self.reserved), set(getattr(self,'protected_vals',set())))

    def restore(self, snap):
        if len(snap) == 7:
            regs, program, remaining, val_reg, one_reg, reserved, protected_vals = snap
        else:
            regs, program, remaining, val_reg, one_reg, reserved = snap
            protected_vals = set()
        self.regs = list(regs)
        self.program = list(program)
        self.remaining = set(remaining)
        self.val_reg = dict(val_reg)
        self.one_reg = one_reg
        self.reserved = set(reserved)
        self.protected_vals = set(protected_vals)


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
        # prefer evicting non-useful values
        protected = getattr(self, 'protected_vals', set())
        best = None
        best_score = None
        for i in range(self.n):
            if i in forbid or i in self.reserved:
                continue
            if self.one_reg is not None and i == self.one_reg:
                continue
            v = self.regs[i]
            # score: lower = better to evict
            score = 0
            if v is None:
                score -= 100
            else:
                if v in protected: score += 50
                if v in self.remaining: score += 20
                if v in self.target_set: score += 5
                # prefer evicting large unprotected junk
                if isinstance(v,int):
                    score += min(v.bit_length(), 20) * 0.1
            if best_score is None or score < best_score:
                best_score = score; best = i
        if best is not None:
            return best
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

    def estimate_val_cost(self, v: int, depth: int = 0) -> int:
        """Rough cost to obtain value v given current register contents."""
        if v <= 0 or v > self.limit:
            return 10**9
        if self.find_reg_with_value(v) is not None:
            return 0
        # 1-op?
        # cheap check: small scan
        if depth <= 0:
            # just estimate via bit length
            return max(1, v.bit_length() - 1)
        # try to detect 1-op
        vals = [rv for rv in self.regs if rv is not None]
        vset = set(vals)
        for a in vals:
            b = v - a
            if b > 0 and b in vset:
                return 1
            if a > v and (a - v) in vset:
                return 1
            b = v + a
            if b <= self.limit and b in vset:
                return 1
            if a != 0 and v % a == 0 and (v // a) in vset:
                return 1
            if v != 0 and a % v == 0 and (a // v) in vset:
                return 1
            if a != 0:
                b2 = v * a
                if b2 <= self.limit and b2 in vset:
                    return 1
        return max(2, v.bit_length() - 1)

    def estimate_horner_cost(self, target: int, base: int) -> int:
        if base <= 1 or base > self.limit:
            return 10**9
        cost = 0
        if self.find_reg_with_value(base) is None:
            cost += max(1, base.bit_length())  # rough
        dcount = 0
        tmp = target
        while tmp > 0:
            d = tmp % base
            tmp //= base
            dcount += 1
            if d == 0 or d == 1:
                pass
            elif self.find_reg_with_value(d) is not None:
                pass
            else:
                cost += max(1, d.bit_length())
        cost += max(0, dcount - 1) * 2  # mul + maybe add
        # subtract for trailing/zero digits (no add)
        tmp = target
        while tmp > 0:
            d = tmp % base
            tmp //= base
            if d == 0:
                cost -= 1  # no add
        return max(cost, 1)

    def try_build_direct_decomp(self, target: int, one: int) -> bool:
        """Try target = a*b (+/- c) or target = a+b etc using existing values."""
        vals = []
        for i, v in enumerate(self.regs):
            if v is not None:
                vals.append((v, i))
        vset = {v for v, _ in vals}
        # a*b == target
        for v1, i in vals:
            if v1 <= 1 or v1 > target:
                continue
            if target % v1 == 0:
                v2 = target // v1
                j = self.find_reg_with_value(v2)
                if j is not None:
                    dst = self.get_scratch(forbid={i, j})
                    self.emit('*', i, j, dst)
                    return True
        # a*b + c == target or a*b - c == target
        # try existing a,b
        lim = min(len(vals), 80)
        vals2 = vals[:lim]
        best = None
        for idx1 in range(len(vals2)):
            v1, i = vals2[idx1]
            if v1 <= 1:
                continue
            for idx2 in range(idx1, len(vals2)):
                v2, j = vals2[idx2]
                prod = v1 * v2
                if prod <= 0 or prod > self.limit:
                    continue
                if prod == target:
                    dst = self.get_scratch(forbid={i, j})
                    self.emit('*', i, j, dst)
                    return True
                # +c
                c = target - prod
                if 0 < c <= self.limit:
                    rc = self.find_reg_with_value(c)
                    if rc is not None:
                        # cost 2
                        cand = (2, ('*+', i, j, rc))
                        if best is None or cand[0] < best[0]:
                            best = cand
                    elif c == 1:
                        cand = (2, ('*+1', i, j, one))
                        if best is None or cand[0] < best[0]:
                            best = cand
                # -c
                c = prod - target
                if 0 < c <= self.limit:
                    rc = self.find_reg_with_value(c)
                    if rc is not None:
                        cand = (2, ('*-', i, j, rc))
                        if best is None or cand[0] < best[0]:
                            best = cand
        if best is not None:
            _, opinfo = best
            kind = opinfo[0]
            if kind == '*+':
                _, i, j, rc = opinfo
                dst1 = self.get_scratch(forbid={i, j, rc})
                self.emit('*', i, j, dst1)
                dst2 = self.get_scratch(forbid={dst1, rc})
                self.emit('+', dst1, rc, dst2)
                return True
            if kind == '*+1':
                _, i, j, rc = opinfo
                dst1 = self.get_scratch(forbid={i, j, rc})
                self.emit('*', i, j, dst1)
                dst2 = self.get_scratch(forbid={dst1, rc})
                self.emit('+', dst1, rc, dst2)
                return True
            if kind == '*-':
                _, i, j, rc = opinfo
                dst1 = self.get_scratch(forbid={i, j, rc})
                self.emit('*', i, j, dst1)
                dst2 = self.get_scratch(forbid={dst1, rc})
                self.emit('-', dst1, rc, dst2)
                return True
        return False


    def _real_cost_plan(self, target, plan):
        if getattr(self,'_eval_depth',0) > 0:
            # avoid nested expensive evaluation; use heuristic
            return 10**8
        self._eval_depth = getattr(self,'_eval_depth',0) + 1
        snap = self.snapshot()
        before = len(self.program)
        ok = False
        try:
            ok = self._execute_plan(target, plan)
        except Exception:
            ok = False
        after = len(self.program)
        self.restore(snap)
        self._eval_depth -= 1
        return (after-before) if ok else 10**9

    def _execute_plan(self, target, plan):
        # assumes target not already present
        one = self.ensure_one()
        kind = plan[0]
        if kind == 'oneop':
            r = self.try_make_one_op(target, set())
            return r is not None
        if kind == 'direct':
            # try direct decomp
            return self.try_build_direct_decomp(target, one)
        if kind == 'horner':
            base = plan[1]
            dst = self.get_scratch()
            self.build_horner_into(target, base, one, None, dst, forbid_extra=set())
            return self.find_reg_with_value(target) is not None
        if kind == 'quotrem':
            _, base, q, rem = plan
            breg = self.find_reg_with_value(base)
            if breg is None:
                breg = self.ensure_const_small(base)
            qreg = self.find_reg_with_value(q)
            if qreg is None:
                self.build_value(q)
                qreg = self.find_reg_with_value(q)
            if qreg is None:
                return False
            breg = self.find_reg_with_value(base)
            if breg is None:
                breg = self.ensure_const_small(base)
            dst = self.get_scratch(forbid={qreg, breg})
            self.emit('*', qreg, breg, dst)
            if rem != 0:
                rreg = self.find_reg_with_value(rem)
                if rreg is None:
                    self.build_value(rem)
                    rreg = self.find_reg_with_value(rem)
                if rreg is None:
                    return False
                dst2 = self.get_scratch(forbid={dst, rreg})
                self.emit('+', dst, rreg, dst2)
            return self.find_reg_with_value(target) is not None
        if kind == 'quotrem_sub':
            _, base, q2, rem2 = plan
            breg = self.find_reg_with_value(base)
            if breg is None:
                breg = self.ensure_const_small(base)
            qreg = self.find_reg_with_value(q2)
            if qreg is None:
                self.build_value(q2)
                qreg = self.find_reg_with_value(q2)
            if qreg is None:
                return False
            breg = self.find_reg_with_value(base)
            if breg is None:
                breg = self.ensure_const_small(base)
            dst = self.get_scratch(forbid={qreg, breg})
            self.emit('*', qreg, breg, dst)
            rreg = self.find_reg_with_value(rem2)
            if rreg is None:
                self.build_value(rem2)
                rreg = self.find_reg_with_value(rem2)
            if rreg is None:
                return False
            dst2 = self.get_scratch(forbid={dst, rreg})
            self.emit('-', dst, rreg, dst2)
            return self.find_reg_with_value(target) is not None
        return False

    def _candidate_plans(self, target):
        plans = []
        # 1-op / direct
        plans.append(('oneop',))
        plans.append(('direct',))
        # base candidates
        base_candidates = [2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 16, 32, 64, 100, 128, 256, 512, 1000, 1024, 2048, 4096, 8192, 10**4, 10**5, 10**6]
        pb = getattr(self, 'preferred_base', None)
        if pb is not None and 2 <= pb <= self.limit:
            base_candidates.insert(0, pb)
        for v in self.sv:
            if 2 <= v <= self.limit:
                base_candidates.append(v)
        for v, _ in list(self.val_reg.items()):
            if isinstance(v, int) and 2 <= v <= self.limit:
                base_candidates.append(v)
        seen=set(); bc=[]
        for b in base_candidates:
            if b not in seen and 2 <= b <= self.limit:
                seen.add(b); bc.append(b)

        # heuristic scoring for beam pruning (prefer shared/existing components)
        def shared_bonus(v):
            if v == 0: return 0
            if self.find_reg_with_value(v) is not None: return -2
            if v in self.target_set: return -1
            return 0

        scored=[]
        for b in bc:
            c = self.estimate_horner_cost(target, b) + shared_bonus(b)
            scored.append((c, ('horner', b)))
            q, rem = divmod(target, b)
            if q > 0:
                cq = self.estimate_val_cost(q, 1)
                cr = self.estimate_val_cost(rem, 1) if rem != 0 else 0
                cb = 0 if self.find_reg_with_value(b) is not None else max(1, b.bit_length())
                c2 = cq + cb + 1 + cr + (1 if rem != 0 else 0) + shared_bonus(b) + shared_bonus(q) + shared_bonus(rem)
                scored.append((c2, ('quotrem', b, q, rem)))
            if rem != 0:
                q2 = q + 1
                rem2 = b - rem
                prod2 = q2 * b
                if q2 > 0 and rem2 > 0 and prod2 <= self.limit:
                    cq = self.estimate_val_cost(q2, 1)
                    cr = self.estimate_val_cost(rem2, 1)
                    cb = 0 if self.find_reg_with_value(b) is not None else max(1, b.bit_length())
                    c2 = cq + cb + 1 + cr + 1 + shared_bonus(b) + shared_bonus(q2) + shared_bonus(rem2)
                    scored.append((c2, ('quotrem_sub', b, q2, rem2)))

        # reverse beam: use existing values as factors/bases (q*b close to target)
        existing = []
        for v in self.val_reg.keys():
            if isinstance(v,int) and 2 <= v <= min(self.limit, 10**6):
                existing.append(v)
        # keep a small diverse set
        existing = sorted(set(existing))
        if len(existing) > 60:
            # sample around sqrt(target) and include small/large
            st = sorted(existing, key=lambda x:(abs(x - int(target**0.5) if target>0 else 0), x))
            existing = st[:60]
        for b in existing:
            q = target // b
            rem = target - q*b
            if q > 0:
                scored.append((self.estimate_val_cost(q,1) + (0 if rem==0 else self.estimate_val_cost(abs(rem),1)) + 1 + (0 if rem==0 else 1), ('quotrem', b, q, rem)))
            q2 = q+1
            rem2 = q2*b - target
            if q2>0 and rem2>=0 and q2*b <= self.limit:
                scored.append((self.estimate_val_cost(q2,1) + (0 if rem2==0 else self.estimate_val_cost(rem2,1)) + 2, ('quotrem_sub', b, q2, rem2)))

        scored.sort(key=lambda x:x[0])
        # keep unique plans, beam width
        seenp=set()
        for c,pl in scored:
            key=str(pl)
            if key in seenp: continue
            seenp.add(key)
            plans.append(pl)
            if len(plans) >= 10: # 2 + 8 candidates
                break
        return plans

    def build_value(self, target: int) -> bool:
        if target <= 0 or target > self.limit:
            return False
        r = self.find_reg_with_value(target)
        if r is not None:
            if target in self.remaining:
                self.remaining.discard(target)
            return True

        one = self.ensure_one()

        # fast path
        r = self.try_make_one_op(target, set())
        if r is not None:
            return True
        if self.try_build_direct_decomp(target, one):
            return True

        plans = self._candidate_plans(target)
        # real-cost selection on top plans (snapshot/restore, no contamination)
        best_plan = None
        best_cost = 10**9
        # evaluate a limited beam by real cost (time-controlled)
        eval_n = min(len(plans), 6)
        if target < 100:
            eval_n = 0
        t0 = time.time()
        for pl in plans[:eval_n]:
            if pl[0] in ('oneop','direct'):
                continue
            rc = self._real_cost_plan(target, pl)
            if rc < best_cost:
                best_cost = rc
                best_plan = pl
                if rc <= 2:
                    break
            if time.time() - t0 > 0.15:
                break
        # fallback to heuristic first horner
        if best_plan is None:
            # pick heuristic best from plans
            for pl in plans:
                if pl[0] in ('horner','quotrem','quotrem_sub'):
                    best_plan = pl
                    break
            if best_plan is None:
                best_plan = ('horner', 2)

        # execute chosen plan
        try:
            ok = self._execute_plan(target, best_plan)
            if ok and self.find_reg_with_value(target) is not None:
                return True
        except Exception:
            pass

        # fallbacks: try other plans
        for pl in plans:
            if str(pl) == str(best_plan):
                continue
            if pl[0] in ('oneop','direct'):
                continue
            try:
                if self.find_reg_with_value(target) is not None:
                    return True
                ok = self._execute_plan(target, pl)
                if ok and self.find_reg_with_value(target) is not None:
                    return True
            except Exception:
                continue

        # final fallback
        try:
            dst = self.get_scratch()
            self.build_horner_into(target, 2, one, None, dst, forbid_extra=set())
            return self.find_reg_with_value(target) is not None
        except Exception:
            return False

    def _target_est_cost(self, t):
        if self.find_reg_with_value(t) is not None:
            return 0
        # cheap estimate: 1-op or horner base2
        c = self.estimate_horner_cost(t, 2)
        # quick 1-op check via val set
        vals = [rv for rv in self.regs if rv is not None]
        vset = set(vals)
        for a in vals:
            if (t-a) in vset or (a-t) in vset or (t+a) in vset:
                return 1
            if a != 0 and t % a == 0 and (t//a) in vset:
                return 1
            if t != 0 and a % t == 0 and (a//t) in vset:
                return 1
            if a != 0:
                b2=t*a
                if b2 <= self.limit and b2 in vset:
                    return 1
        return c

    def _solve_order(self, order):
        remaining = [t for t in self.targets if t in self.remaining]
        if order == 'asc':
            remaining.sort()
        elif order == 'desc':
            remaining.sort(reverse=True)
        elif order == 'short':
            remaining.sort(key=lambda x: x.bit_length())
        elif order == 'dynamic_cheap':
            pass # handled below
        elif order == 'dynamic_expensive':
            pass
        elif order == 'mod':
            b = max(self.sv) if self.sv else 2
            remaining.sort(key=lambda x:(x % b, x))
        elif order == 'revmod':
            b = max(self.sv) if self.sv else 2
            remaining.sort(key=lambda x:(-(x % b), x))
        elif order == 'q_asc':
            b = max(self.sv) if self.sv else 2
            remaining.sort(key=lambda x:(x // b, x % b))
        elif order == 'q_desc':
            b = max(self.sv) if self.sv else 2
            remaining.sort(key=lambda x:(-(x // b), x % b))
        else:
            remaining.sort()

        if order in ('dynamic_cheap','dynamic_expensive'):
            while True:
                rem = [t for t in self.targets if t in self.remaining]
                if not rem:
                    break
                scored = [(self._target_est_cost(t), t) for t in rem]
                scored.sort(reverse=(order=='dynamic_expensive'))
                t = scored[0][1]
                ok = self.build_value(t)
                if not ok:
                    one = self.ensure_one()
                    for base in [2, 3, 10, max(2, min(self.sv))]:
                        try:
                            dst = self.get_scratch()
                            self.build_horner_into(t, base, one, None, dst, forbid_extra=set())
                            break
                        except Exception:
                            continue
            return self.program

        for t in remaining:
            if t not in self.remaining:
                continue
            ok = self.build_value(t)
            if not ok:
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
        return self.program

    def prebuild_shared_bases(self):
        self.protected_vals = set(getattr(self,'protected_vals', set()))
        for v in self.sv:
            self.protected_vals.add(v)
        self.protected_vals.add(1)
        candidates = [2,3,4,5,6,8,10,12,16,32,64,100,256,1000,1024,4096]
        for v in self.sv:
            if 2 <= v <= self.limit: candidates.append(v)
        # derive some bases from targets
        if self.targets:
            mx=max(self.targets)
            for k in [2,3,4,5,6,8,10]:
                b=int(round(mx**(1/k)))
                for d in (-1,0,1):
                    bb=b+d
                    if 2<=bb<=self.limit: candidates.append(bb)
        scores={}
        target_set=set(self.targets)
        for b in set(candidates):
            sc=0
            for t in self.targets:
                q,r=divmod(t,b)
                if q<=0: continue
                if r==0: sc+=3
                else:
                    # close remainder is good
                    if r<=b//4 or (b-r)<=b//4: sc+=2
                    else: sc+=1
                if q in target_set: sc+=2
            scores[b]=sc
        good = sorted(scores.items(), key=lambda x:(-x[1], x[0]))[:5]
        built=0
        for b,_ in good:
            if b<=0 or b>self.limit: continue
            try:
                if self.find_reg_with_value(b) is None:
                    # only build cheap constants
                    if b.bit_length() <= 12:
                        self.ensure_const_small(b)
                r=self.find_reg_with_value(b)
                if r is not None:
                    self.protected_vals.add(b)
                    # reserve only if plenty of regs free
                    free = sum(1 for i in range(self.n) if i not in self.reserved and self.regs[i] is None)
                    if free > 8 and r not in self.reserved:
                        self.reserved.add(r)
                        built+=1
            except Exception:
                pass

    def solve(self, order='asc', preferred_base=None) -> List[list]:
        self.preferred_base = preferred_base
        try:
            self.ensure_one()
        except Exception:
            pass
        try:
            self.prebuild_shared_bases()
        except Exception:
            pass
        return self._solve_order(order)


def optimize_program(starting_values, targets, value_limit, program, num_registers=48):
    n = len(program)
    if n == 0:
        return program
    def simulate_prog(prog):
        regs=[None]*num_registers
        for i,v in enumerate(starting_values): regs[i]=v
        rem=set(targets)
        for v in regs:
            if v is not None and v in rem: rem.discard(v)
        instr_info=[]
        ok=True
        for ins in prog:
            op,i,j,d=ins
            a,b=regs[i],regs[j]
            if a is None or b is None: ok=False; break
            if op=='+': res=a+b
            elif op=='-':
                if a<=b: ok=False; break
                res=a-b
            elif op=='*': res=a*b
            else:
                if b==0 or a%b!=0: ok=False; break
                res=a//b
            if res<=0 or res>value_limit: ok=False; break
            first=res in rem
            if first: rem.discard(res)
            instr_info.append((op,i,j,d,res,first))
            regs[d]=res
        if not ok or rem: return None
        return instr_info
    cur=list(program)
    for _ in range(8):
        info=simulate_prog(cur)
        if info is None: return program
        needed=[False]*len(cur)
        live=set()
        for idx in range(len(cur)-1,-1,-1):
            op,i,j,d,res,first=info[idx]
            if first or d in live:
                needed[idx]=True
                if d in live: live.remove(d)
                live.add(i); live.add(j)
        new=[cur[k] for k in range(len(cur)) if needed[k]]
        # forward redundant-removal: drop instruction if it recomputes value already present in dst and dst not needed before overwritten
        info2=simulate_prog(new)
        if info2 is not None:
            regs=[None]*num_registers
            for i,v in enumerate(starting_values): regs[i]=v
            keep=[]
            rem=set(targets)
            for v in regs:
                if v is not None and v in rem: rem.discard(v)
            for ins,(op,i,j,d,res,first) in zip(new,info2):
                # if dst already holds res and this is not first-hit target, skip
                if regs[d]==res and not first:
                    # but only safe if operands same? res already there means no-op
                    pass_flag = True
                    # ensure removing doesn't break later uses by keeping reg as is
                    if pass_flag:
                        continue
                keep.append(ins)
                regs[d]=res
                if first and res in rem: rem.discard(res)
            new=keep
        if len(new)==len(cur): break
        cur=new
    return cur


def base_candidates_for_puzzle(sv, targets, limit):
    cands=[2,3,4,5,6,8,10,12,16,32,64,100,256,1000,1024,4096]
    for v in sv:
        if 2 <= v <= limit: cands.append(v)
    g=None
    for t in targets:
        g=t if g is None else math.gcd(g,t)
        if g==1: break
    if g and g>1: cands.append(g)
    if targets:
        mx=max(targets)
        for k in [2,3,4,5,6,8,10]:
            b=int(round(mx**(1/k)))
            for d in (-1,0,1):
                bb=b+d
                if bb>=2: cands.append(bb)
    out=[]; seen=set()
    for b in cands:
        if isinstance(b,int) and 2<=b<=limit and b not in seen:
            seen.add(b); out.append(b)
    return out[:8]


def main():
    puzzles = pd.read_csv(os.path.join(DATA_DIR, 'puzzles.csv'))
    sample_path = os.path.join(DATA_DIR, 'sample_submission.csv')
    sample = pd.read_csv(sample_path)
    sample_map = {row['id']: row['program'] for _, row in sample.iterrows()}

    orders = ['asc','desc','dynamic_cheap','dynamic_expensive','mod','revmod','q_asc','q_desc']
    rows=[]
    total_old=0; total_new=0; improved=0
    t0=time.time()
    for idx,row in puzzles.iterrows():
        pid=row['id']
        sv=json.loads(row.starting_values); tg=json.loads(row.targets)
        vl=int(row.value_limit); nr=int(row.registers)
        baseline=json.loads(sample_map[pid])
        baseline=optimize_program(sv,tg,vl,baseline,nr)
        best=baseline; best_len=len(best)
        total_old+=best_len

        def try_one(order, preferred_base=None):
            nonlocal best, best_len
            try:
                solver=Solver(sv,tg,vl,nr)
                prog=solver.solve(order=order, preferred_base=preferred_base)
                ok,err,cov,steps=simulate(sv,tg,vl,prog,nr)
                if not ok: return
                prog2=optimize_program(sv,tg,vl,prog,nr)
                ok2,_,_,steps2=simulate(sv,tg,vl,prog2,nr)
                if ok2: prog=prog2; steps=steps2
                if steps < best_len:
                    best=prog; best_len=steps
            except Exception:
                return

        t_puzzle=time.time()
        for order in orders:
            if time.time()-t_puzzle > 35: break
            try_one(order, None)
        for pb in base_candidates_for_puzzle(sv,tg,vl):
            if time.time()-t_puzzle > 35: break
            for order in ('asc','desc','dynamic_cheap'):
                if time.time()-t_puzzle > 35: break
                try_one(order, pb)

        ok,err,_,_=simulate(sv,tg,vl,best,nr)
        if not ok:
            best=json.loads(sample_map[pid])
        if len(best) < len(baseline): improved+=1
        total_new+=len(best)
        rows.append({'id':pid,'program':json.dumps(best,separators=(',',':'))})
        if (idx+1)%25==0:
            print(f'{idx+1}/1000 improved={improved} saved={total_old-total_new} elapsed={time.time()-t0:.1f}s', flush=True)
    sub=pd.DataFrame(rows)
    out=os.path.join(OUT_DIR,'submission.csv')
    sub.to_csv(out,index=False)
    print('TOTAL_OLD',total_old,'TOTAL_NEW',total_new,'SAVED',total_old-total_new, flush=True)
    print('WROTE',out, flush=True)

if __name__ == '__main__':
    main()
