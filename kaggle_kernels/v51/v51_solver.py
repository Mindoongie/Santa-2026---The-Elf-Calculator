# Kaggle kernel: v51 solver (v50 + 53/59 prime powers + extra decimal anchors, safe runtime)
import os, signal, time
import pandas as pd

DATA_DIR = os.environ.get('SANTA_DATA_DIR', '/kaggle/input/santa-2026')
OUT_DIR = os.environ.get('SANTA_OUT_DIR', '/kaggle/working')
if not os.path.exists(os.path.join(DATA_DIR, 'puzzles.csv')):
    base = '/kaggle/input'
    for root, dirs, files in os.walk(base):
        if 'puzzles.csv' in files:
            DATA_DIR = root
            break

import json
import math
import random
import sys
import time
from typing import Dict, List, Optional, Set, Tuple

import pandas as pd

sys.setrecursionlimit(100000)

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


INF = 10 ** 18


def _sieve_primes(limit=1000):
    sieve = bytearray(b'\x01') * (limit + 1)
    sieve[0:2] = b'\x00\x00'
    for i in range(2, int(limit ** 0.5) + 1):
        if sieve[i]:
            step = i
            start = i * i
            sieve[start:limit + 1:step] = b'\x00' * ((limit - start) // step + 1)
    return [i for i in range(2, limit + 1) if sieve[i]]


_SMALL_PRIMES = _sieve_primes(1000)


def _is_prime(n):
    if n < 2:
        return False
    for q in _SMALL_PRIMES[:12]:
        if n % q == 0:
            return n == q
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 325, 9375, 28178, 450775, 9780504, 1795265022):
        if a % n == 0:
            continue
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = (x * x) % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _pollard(n):
    if n % 2 == 0:
        return 2
    if n % 3 == 0:
        return 3
    rng = random.Random(n & 0xFFFFFFFF)
    for _attempt in range(20):
        x = rng.randrange(2, n)
        y = x
        c = rng.randrange(1, n)
        d = 1
        steps = 0
        while d == 1 and steps < 200000:
            x = (x * x + c) % n
            y = (y * y + c) % n
            y = (y * y + c) % n
            d = math.gcd(abs(x - y), n)
            steps += 1
        if d != 1 and d != n:
            return d
    return n


def _factor_into(n, res):
    if n == 1:
        return
    for q in _SMALL_PRIMES:
        if q * q > n:
            break
        while n % q == 0:
            res.append(q)
            n //= q
        if n == 1:
            return
    if n == 1:
        return
    if _is_prime(n):
        res.append(n)
        return
    d = _pollard(n)
    if d == n:
        res.append(n)
        return
    _factor_into(d, res)
    _factor_into(n // d, res)


class V20Planner:
    """Global DAG planner: DP over a value universe + liveness-aware emission."""

    def __init__(self, starting_values, targets, value_limit, num_registers=48, universe_cap=60000):
        self.sv = list(starting_values)
        self.sv_set = set(self.sv)
        self.targets = list(targets)
        self.target_set = set(self.targets)
        self.limit = int(value_limit)
        self.n = int(num_registers)
        self.nsv = len(self.sv)
        self.universe_cap = universe_cap
        self.pow2_list = []
        k = 0
        while (1 << k) <= self.limit:
            self.pow2_list.append(1 << k)
            k += 1
        # v46: decimal/mixed anchors for subtraction decomposition (cheap)
        dec = []
        p10 = 1
        while p10 <= self.limit:
            for m in (1, 2, 4, 5, 8):
                v = m * p10
                if v <= self.limit:
                    dec.append(v)
            if p10 > self.limit // 10:
                break
            p10 *= 10
        self.dec_pow_list = sorted(set(dec))
        self._pow2_memo = {}
        self._phase2_seeds = set()
        # reduced bases for quotrem DP
        bases = set()
        for s in self.sv:
            if 2 <= s <= self.limit:
                bases.add(s)
        for k in range(1, 41):
            b = 1 << k
            if 2 <= b <= self.limit:
                bases.add(b)
        p = 10
        while p <= self.limit and p <= 10 ** 12:
            bases.add(p)
            if p > self.limit // 10:
                break
            p *= 10
        for b in (3, 5, 6, 7, 9, 12, 20, 50, 100, 1000, 10000, 100000, 1000000):
            if 2 <= b <= self.limit:
                bases.add(b)
        for q in _SMALL_PRIMES:
            if q <= 97 and q <= self.limit:
                bases.add(q)
        # v47: a few prime powers as bases (very small)
        for p in (3,5,7):
            x = p*p
            while x <= self.limit and x <= 10**12:
                bases.add(x)
                x *= p
        # v48: a couple more prime powers
        for p in (11,13):
            x = p*p
            while x <= self.limit and x <= 10**12:
                bases.add(x)
                x *= p
        # v49: a few more prime powers
        for p in (17,19):
            x = p*p
            while x <= self.limit and x <= 10**12:
                bases.add(x)
                x *= p
        # v50: more small prime powers (still tiny set)
        for p in (23,29,31):
            x = p*p
            while x <= self.limit and x <= 10**12:
                bases.add(x)
                x *= p
        # v51: a few more prime powers
        for p in (53,59):
            x = p*p
            while x <= self.limit and x <= 10**12:
                bases.add(x)
                x *= p
        # pairwise products of starting values as extra bases
        sv_prods = set()
        for i, s1 in enumerate(self.sv):
            for s2 in self.sv[i:]:
                pr = s1 * s2
                if 2 <= pr <= self.limit:
                    sv_prods.add(pr)
                    bases.add(pr)
        self.sv_prods = sorted(sv_prods)
        self.bases_global = sorted(bases)
        self.U = []
        self.U_set = set()
        self.cost = {}
        self.choice = {}
        self.nodes = {}

    # ---------- helpers ----------
    def _exact(self, nodes) -> int:
        c = 0
        for nd in nodes:
            if isinstance(nd, int):
                if nd not in self.sv_set:
                    c += 1
            else:
                c += 1
        return c

    def pow2_cost(self, k):
        if k in self._pow2_memo:
            return self._pow2_memo[k]
        val = 1 << k
        if val in self.sv_set:
            res = (0, frozenset([val]))
        elif k == 0:
            res = (1, frozenset([1]))
        elif k == 1:
            nodes = frozenset([1, 2])
            res = (self._exact(nodes), nodes)
        elif k % 2 == 0:
            _, nn = self.pow2_cost(k // 2)
            nodes = nn | {val}
            res = (self._exact(nodes), nodes)
        else:
            _, n1 = self.pow2_cost(k - 1)
            _, n2 = self.pow2_cost(1)
            nodes = n1 | n2 | {val}
            res = (self._exact(nodes), nodes)
        self._pow2_memo[k] = res
        return res

    def _gen_bases(self, v):
        s = set()
        bits = v.bit_length()
        for kb in (bits // 2, bits // 3, (2 * bits) // 3):
            if kb >= 2:
                b = 1 << kb
                if 2 <= b < v:
                    s.add(b)
        for b in (16, 256, 4096):
            if b < v:
                s.add(b)
        for svv in self.sv:
            if 2 <= svv < v:
                s.add(svv)
        return s

    def build_universe(self):
        U = set()
        lim = self.limit

        def add(x):
            if isinstance(x, int) and 1 <= x <= lim:
                U.add(x)

        for t in self.targets:
            add(t)
        for s in self.sv:
            add(s)
        add(1)
        for x in range(1, 513):
            if x <= lim:
                U.add(x)
        for b in self.pow2_list:
            U.add(b)
        for b in self.bases_global:
            U.add(b)
        tg = self.targets
        for i in range(len(tg)):
            for j in range(i + 1, len(tg)):
                a, b = tg[i], tg[j]
                if a != b:
                    add(abs(a - b))
                g = 0
                x, y = a, b
                # gcd
                while y:
                    x, y = y, x % y
                g = x
                if g > 1:
                    add(g)
        # quotrem parts of targets w.r.t. starting-value-pair products
        for t in tg:
            for B in self.sv_prods:
                if 2 <= B < t:
                    qq, rr = divmod(t, B)
                    add(qq)
                    add(rr)
                    q2 = qq + 1
                    rem2 = q2 * B - t
                    if rem2 > 0:
                        add(q2)
                        add(rem2)
        # extended target bases: pow2<=2^40, decimal powers, small primes (quotrem parts for targets)
        ext_bases = set()
        for k in range(1, 41):
            b = 1 << k
            if 2 <= b <= lim:
                ext_bases.add(b)
        pd10 = 10
        while pd10 <= lim and pd10 <= 10 ** 12:
            ext_bases.add(pd10)
            if pd10 > lim // 10:
                break
            pd10 *= 10
        for q in _SMALL_PRIMES:
            if q <= 97:
                ext_bases.add(q)
        for t in tg:
            for B in ext_bases:
                if 2 <= B < t:
                    qq, rr = divmod(t, B)
                    add(qq)
                    add(rr)
                    q2 = qq + 1
                    rem2 = q2 * B - t
                    if rem2 > 0:
                        add(q2)
                        add(rem2)
        # factorization of targets: divisors and cofactors into universe
        self._target_divisors = {}
        for t in tg:
            if t < 4:
                self._target_divisors[t] = [1, t] if t > 1 else [1]
                continue
            fac = []
            try:
                _factor_into(t, fac)
            except Exception:
                fac = []
            fac.sort()
            divs = [1]
            if fac:
                from collections import Counter
                for prime, exp in Counter(fac).items():
                    cur = []
                    mult = 1
                    for _e in range(exp + 1):
                        for d0 in divs:
                            cur.append(d0 * mult)
                            if len(cur) > 2048:
                                break
                        mult *= prime
                        if len(cur) > 2048:
                            break
                    divs = cur
                    if len(divs) > 2048:
                        break
            self._target_divisors[t] = divs
            for d in divs:
                add(d)
                if d > 1:
                    add(t // d)
            if divs:
                sq_t = math.isqrt(t)
                d_best_t = min(divs, key=lambda d: abs(d - sq_t))
                if 1 < d_best_t < t:
                    for _v in (d_best_t, t // d_best_t):
                        if _v > 512:
                            self._phase2_seeds.add(_v)
        # shifted targets S = T?a (a in {1} ? sv): add S and its balanced divisor pair
        self._shift_as = sorted(set([1] + [svv for svv in self.sv if svv >= 1]))
        self._shifted_pairs = []
        from collections import Counter as _Counter
        for t in tg:
            for a in self._shift_as:
                for S in (t - a, t + a):
                    if S < 2 or S > lim:
                        continue
                    add(S)
                    fac = []
                    try:
                        _factor_into(S, fac)
                    except Exception:
                        fac = []
                    if not fac:
                        continue
                    fac.sort()
                    divs_s = [1]
                    too_many = False
                    for prime, exp in _Counter(fac).items():
                        cur = []
                        mult = 1
                        for _e in range(exp + 1):
                            for d0 in divs_s:
                                cur.append(d0 * mult)
                                if len(cur) > 4096:
                                    too_many = True
                                    break
                            mult *= prime
                            if too_many:
                                break
                        divs_s = cur
                        if too_many:
                            break
                    if too_many:
                        continue
                    sq = math.isqrt(S)
                    d_best = min(divs_s, key=lambda d: abs(d - sq))
                    if 1 < d_best < S:
                        e_best = S // d_best
                        add(d_best)
                        add(e_best)
                        if d_best > 512:
                            self._phase2_seeds.add(d_best)
                        if e_best > 512:
                            self._phase2_seeds.add(e_best)
                        self._shifted_pairs.append((S, d_best, e_best))
        # balanced factorization of target quotients q = T//B for key bases
        self._quotient_pairs = []
        for t in tg:
            bits_t = t.bit_length()
            qbases = set()
            b_sqrt = 1 << (bits_t // 2)
            if 2 <= b_sqrt < t:
                qbases.add(b_sqrt)
            if self.sv:
                smax_q = max(self.sv)
                if 2 <= smax_q < t:
                    qbases.add(smax_q)
            if (1 << 20) < t:
                qbases.add(1 << 20)
            b_dec = 10 ** (len(str(t)) // 2)
            if 2 <= b_dec < t:
                qbases.add(b_dec)
            for _k in (15, 25, 30, 35):
                _b = 1 << _k
                if 2 <= _b < t:
                    qbases.add(_b)
            for _e in (4, 6, 8, 10):
                _b = 10 ** _e
                if 2 <= _b < t:
                    qbases.add(_b)
            if self.sv:
                smin_q = min(self.sv)
                if 2 <= smin_q < t:
                    qbases.add(smin_q)
            for B in qbases:
                qv = t // B
                rv = t % B
                for val in (qv, rv):
                    if val <= 10 ** 6:
                        continue
                    fac = []
                    try:
                        _factor_into(val, fac)
                    except Exception:
                        fac = []
                    if not fac:
                        continue
                    fac.sort()
                    divs_q = [1]
                    too_many_q = False
                    for prime, exp in _Counter(fac).items():
                        cur = []
                        mult = 1
                        for _e in range(exp + 1):
                            for d0 in divs_q:
                                cur.append(d0 * mult)
                                if len(cur) > 4096:
                                    too_many_q = True
                                    break
                            mult *= prime
                            if too_many_q:
                                break
                        divs_q = cur
                        if too_many_q:
                            break
                    if too_many_q:
                        continue
                    sq_q = math.isqrt(val)
                    d_best_q = min(divs_q, key=lambda d: abs(d - sq_q))
                    if 1 < d_best_q < val:
                        e_best_q = val // d_best_q
                        add(d_best_q)
                        add(e_best_q)
                        if d_best_q > 512:
                            self._phase2_seeds.add(d_best_q)
                        if e_best_q > 512:
                            self._phase2_seeds.add(e_best_q)
                        self._quotient_pairs.append((val, d_best_q, e_best_q))
        # balanced factorization of adjacent target differences (sorted)
        _sorted_tg = sorted(set(tg))
        for _i in range(len(_sorted_tg) - 1):
            dv = _sorted_tg[_i + 1] - _sorted_tg[_i]
            if dv <= 10 ** 6 or dv > 10 ** 12:
                continue
            fac = []
            try:
                _factor_into(dv, fac)
            except Exception:
                fac = []
            if not fac:
                continue
            fac.sort()
            divs_d = [1]
            too_many_d = False
            for prime, exp in _Counter(fac).items():
                cur = []
                mult = 1
                for _e in range(exp + 1):
                    for d0 in divs_d:
                        cur.append(d0 * mult)
                        if len(cur) > 4096:
                            too_many_d = True
                            break
                    mult *= prime
                    if too_many_d:
                        break
                divs_d = cur
                if too_many_d:
                    break
            if too_many_d:
                continue
            sq_d = math.isqrt(dv)
            d_best_d = min(divs_d, key=lambda d: abs(d - sq_d))
            if 1 < d_best_d < dv:
                e_best_d = dv // d_best_d
                add(d_best_d)
                add(e_best_d)
                if d_best_d > 512:
                    self._phase2_seeds.add(d_best_d)
                if e_best_d > 512:
                    self._phase2_seeds.add(e_best_d)
                self._quotient_pairs.append((dv, d_best_d, e_best_d))
        # balanced factorization of adjacent target sums (sorted pairs)
        self._sum_pairs = []
        for _i in range(len(_sorted_tg) - 1):
            sumv = _sorted_tg[_i] + _sorted_tg[_i + 1]
            if sumv > lim or sumv <= 10 ** 6:
                continue
            add(sumv)
            fac = []
            try:
                _factor_into(sumv, fac)
            except Exception:
                fac = []
            if not fac:
                continue
            fac.sort()
            divs_sv = [1]
            too_many_sv = False
            for prime, exp in _Counter(fac).items():
                cur = []
                mult = 1
                for _e in range(exp + 1):
                    for d0 in divs_sv:
                        cur.append(d0 * mult)
                        if len(cur) > 4096:
                            too_many_sv = True
                            break
                    mult *= prime
                    if too_many_sv:
                        break
                divs_sv = cur
                if too_many_sv:
                    break
            if too_many_sv:
                continue
            sq_sv = math.isqrt(sumv)
            d_best_sv = min(divs_sv, key=lambda d: abs(d - sq_sv))
            if 1 < d_best_sv < sumv:
                e_best_sv = sumv // d_best_sv
                add(d_best_sv)
                add(e_best_sv)
                if d_best_sv > 512:
                    self._phase2_seeds.add(d_best_sv)
                if e_best_sv > 512:
                    self._phase2_seeds.add(e_best_sv)
                self._quotient_pairs.append((sumv, d_best_sv, e_best_sv))
                self._sum_pairs.append((_sorted_tg[_i], _sorted_tg[_i + 1], sumv))
        # v45: target-to-target quotrem decomposition (cheap, only adds q,r values)
        tg_sorted = sorted(set(tg))
        for i, b in enumerate(tg_sorted):
            if b < 2: continue
            for t in tg_sorted[i+1:]:
                if t <= b: continue
                qq, rr = divmod(t, b)
                add(qq); add(rr)
                q2 = qq + 1; rem2 = q2 * b - t
                if rem2 > 0:
                    add(q2); add(rem2)
        # closure by quotrem splitting for values > 512
        # phase1: target closures; phase2: balanced-factor seeds (descending)
        from collections import deque
        q = deque(sorted(set(tg), reverse=True))
        expanded = set()
        queued = set(q)
        phase2_done = False
        phase1_cap = int(self.universe_cap * 0.75)
        while len(U) < self.universe_cap:
            if not q:
                if phase2_done:
                    break
                phase2_done = True
                extra = sorted([x for x in self._phase2_seeds if x in U and x not in expanded and x not in queued], reverse=True)
                for x in extra:
                    q.append(x)
                    queued.add(x)
                if not q:
                    break
                continue
            if not phase2_done and len(U) >= phase1_cap:
                phase2_done = True
                extra = sorted([x for x in self._phase2_seeds if x in U and x not in expanded and x not in queued], reverse=True)
                for x in extra:
                    q.append(x)
                    queued.add(x)
                continue
            v = q.popleft()
            if v in expanded:
                continue
            expanded.add(v)
            if v <= 512:
                continue
            for B in self._gen_bases(v):
                qq, r = divmod(v, B)
                for x in (qq, r):
                    if isinstance(x, int) and 1 <= x <= lim:
                        if x not in U:
                            U.add(x)
                        if x > 512 and x not in queued and x not in expanded:
                            q.append(x)
                            queued.add(x)
                q2 = qq + 1
                rem2 = q2 * B - v
                if 0 < rem2 <= lim:
                    for x in (q2, rem2):
                        if x not in U:
                            U.add(x)
                        if x > 512 and x not in queued and x not in expanded:
                            q.append(x)
                            queued.add(x)
                if len(U) >= self.universe_cap:
                    break
        # v45: add targets as quotrem bases (small fixed set)
        extra = set(self.bases_global)
        for t in self.targets:
            if 2 <= t <= lim:
                extra.add(t)
        self.bases_global = sorted(extra)
        self.U_set = U
        self.U = sorted(U)
        return U

    def build_pair_candidates(self):
        U_set = self.U_set
        lim = self.limit
        padd_set = set()
        for u in self.U:
            if u <= 512:
                padd_set.add(u)
        for t in self.targets:
            padd_set.add(t)
        for s in self.sv:
            padd_set.add(s)
        for b in self.pow2_list:
            if b <= 512:
                padd_set.add(b)
        # pairwise target differences (<=1e12) as add operands: enables T2 = T1 + d clusters
        tg_list = self.targets
        for i in range(len(tg_list)):
            for j in range(i + 1, len(tg_list)):
                d = abs(tg_list[i] - tg_list[j])
                if 1 <= d <= 10 ** 12:
                    padd_set.add(d)
        padd = sorted(padd_set)
        add_cand = {}
        for i, a in enumerate(padd):
            # b >= a (symmetry), break when a+b > lim
            for b in padd[i:]:
                s = a + b
                if s > lim:
                    break
                if s in U_set:
                    lst = add_cand.get(s)
                    if lst is None:
                        add_cand[s] = [(a, b)]
                    elif len(lst) < 128:
                        lst.append((a, b))
        pmul_set = set(padd_set)
        for u in self.U:
            if u <= 4096:
                pmul_set.add(u)
        for b in self.pow2_list:
            if b <= (1 << 40):
                pmul_set.add(b)
        pmul = sorted(x for x in pmul_set if x >= 2)
        mul_cand = {}
        for i, a in enumerate(pmul):
            if a * a > lim and a not in self.target_set:
                # still need pairs with larger b? product >= a*a > lim -> break outer if a sorted asc and min b=a
                # since b>=a, all further products > lim
                break
            for b in pmul[i:]:
                pr = a * b
                if pr > lim:
                    break
                if pr in U_set:
                    lst = mul_cand.get(pr)
                    if lst is None:
                        mul_cand[pr] = [(a, b)]
                    elif len(lst) < 128:
                        lst.append((a, b))
        # direct candidates v = a*b +/- c (only small puzzles, where greedy direct decomp wins)
        direct_cand = {}
        if self.targets and max(self.targets) <= 10 ** 10:
            import bisect
            pa_set = set()
            for u in self.U:
                if u <= 512:
                    pa_set.add(u)
            for t in self.targets:
                pa_set.add(t)
            for s in self.sv:
                pa_set.add(s)
            for b in self.pow2_list:
                if b <= 512:
                    pa_set.add(b)
            pa = sorted(x for x in pa_set if x >= 2)
            for v in self.U:
                if v > 10 ** 10:
                    continue
                if v < 4:
                    continue
                root = int(v ** 0.5)
                lo_a = max(2, root // 16)
                hi_a = root * 16 + 16
                lo_i = bisect.bisect_left(pa, lo_a)
                hi_i = bisect.bisect_right(pa, hi_a)
                cand_a = pa[lo_i:hi_i]
                # also try starting values outside window
                extra = [s for s in self.sv_set if 2 <= s < v and not (lo_a <= s <= hi_a)]
                lst = None
                for a in cand_a + extra:
                    if a >= v or a < 2:
                        continue
                    qq, r = divmod(v, a)
                    if r == 0:
                        continue
                    if qq in U_set and r in U_set:
                        if lst is None:
                            lst = []
                            direct_cand[v] = lst
                        if len(lst) < 48:
                            lst.append((a, qq, r, 1))
                    q2 = qq + 1
                    c2 = a * q2 - v
                    if c2 > 0 and q2 in U_set and c2 in U_set:
                        if lst is None:
                            lst = []
                            direct_cand[v] = lst
                        if len(lst) < 48:
                            lst.append((a, q2, c2, -1))
        # general subtraction candidates v = a - b (a from large anchors, b small/diff operands)
        sub_cand = {}
        big_ops = sorted(set(self.targets) | set(self.pow2_list) | set(self.sv))
        small_set = set(u for u in self.U if u <= 4096)
        for x in padd_set:
            if x <= 10 ** 12:
                small_set.add(x)
        small_ops = sorted(small_set)
        for a in big_ops:
            for b in small_ops:
                if b >= a:
                    break
                d = a - b
                if d >= 1 and d in U_set:
                    lst = sub_cand.get(d)
                    if lst is None:
                        sub_cand[d] = [(a, b)]
                    elif len(lst) < 24:
                        lst.append((a, b))
        # balanced factorization splits for target quotients
        for (qv, d, e) in getattr(self, '_quotient_pairs', []): 
            lst = mul_cand.get(qv)
            if lst is None:
                lst = []
                mul_cand[qv] = lst
            if (d, e) not in lst and len(lst) < 160:
                lst.append((d, e))
        # adjacent-sum candidates: T = S - other with S built via balanced split
        for (ta, tb, sumv) in getattr(self, '_sum_pairs', []): 
            for (tt, oo) in ((ta, tb), (tb, ta)):
                lst = sub_cand.get(tt)
                if lst is None:
                    lst = []
                    sub_cand[tt] = lst
                if (sumv, oo) not in lst and len(lst) < 40:
                    lst.append((sumv, oo))
        # shifted-value candidates: balanced mul split for S, inverse add/sub steps for T
        for (S, d, e) in getattr(self, '_shifted_pairs', []): 
            lst = mul_cand.get(S)
            if lst is None:
                lst = []
                mul_cand[S] = lst
            if (d, e) not in lst and len(lst) < 160:
                lst.append((d, e))
        for t in self.targets:
            for a in getattr(self, '_shift_as', []): 
                x = t - a
                if x >= 1 and x in U_set:
                    lst = add_cand.get(t)
                    if lst is None:
                        lst = []
                        add_cand[t] = lst
                    if (x, a) not in lst and len(lst) < 160:
                        lst.append((x, a))
                y = t + a
                if y <= lim and y in U_set:
                    lst = sub_cand.get(t)
                    if lst is None:
                        lst = []
                        sub_cand[t] = lst
                    if (y, a) not in lst and len(lst) < 40:
                        lst.append((y, a))
        # divisor-pair multiplication candidates for targets (from factorization)
        for t, divs in getattr(self, '_target_divisors', {}).items():
            lst = mul_cand.get(t)
            if lst is None:
                lst = []
                mul_cand[t] = lst
            for d in divs:
                if d <= 1 or d > t:
                    continue
                e = t // d
                if e < d or e < 2:
                    continue
                if (d, e) not in lst and len(lst) < 160:
                    lst.append((d, e))
            # v36: divisor-product candidates for values composed of two target divisors
            ds = sorted(set(d for d in divs if 2 <= d <= lim))
            dset = set(ds)
            for i, a in enumerate(ds):
                if a * a > lim:
                    break
                for b in ds[i:]:
                    prod = a * b
                    if prod > lim:
                        break
                    if prod in U_set and (prod == t or prod in dset):
                        lst2 = mul_cand.get(prod)
                        if lst2 is None:
                            lst2 = []
                            mul_cand[prod] = lst2
                        if (a, b) not in lst2 and len(lst2) < 96:
                            lst2.append((a, b))
        # v36: also add factor pairs for shifted/quotient/sum helper values when their factors are in U
        for (qv, d, e) in getattr(self, '_quotient_pairs', []):
            if qv in U_set:
                lst = mul_cand.get(qv)
                if lst is None:
                    lst = []
                    mul_cand[qv] = lst
                if (d, e) not in lst and len(lst) < 160:
                    lst.append((d, e))
        for (S, d, e) in getattr(self, '_shifted_pairs', []):
            if S in U_set:
                lst = mul_cand.get(S)
                if lst is None:
                    lst = []
                    mul_cand[S] = lst
                if (d, e) not in lst and len(lst) < 160:
                    lst.append((d, e))
        return add_cand, mul_cand, direct_cand, sub_cand

    def known(self, x):
        """Return (cost, nodes) if known, else None."""
        if x in self.cost:
            c = self.cost[x]
            if c >= INF // 2:
                return None
            return c, self.nodes[x]
        if x in self.sv_set:
            return 0, frozenset([x])
        if x == 1:
            return 1, frozenset([1])
        if isinstance(x, int) and x > 0 and (x & (x - 1)) == 0:
            k = x.bit_length() - 1
            if (1 << k) <= self.limit:
                return self.pow2_cost(k)
        return None

    def run_dp(self):
        # v31: fast inline DP (same candidate space as v30, much lower overhead)
        add_cand, mul_cand, direct_cand, sub_cand = self.build_pair_candidates()
        self._sub_cand = sub_cand
        self._add_cand = add_cand
        self._mul_cand = mul_cand
        self._direct_cand = direct_cand
        cost = {}
        choice = {}
        nodes = {}
        self.alt = {}
        self.cost, self.choice, self.nodes = cost, choice, nodes
        sv_set = self.sv_set
        bases = self.bases_global
        HALF = INF // 2
        lim = self.limit
        pow2_list = self.pow2_list
        bases = self.bases_global
        base_idx = 0
        nb = len(bases)
        active_bases = []
        p2_idx = 0
        np2 = len(pow2_list)

        def known_fast(x):
            c = cost.get(x)
            if c is not None:
                if c >= HALF:
                    return None
                return c, nodes[x]
            if x in sv_set:
                return 0, frozenset([x])
            if x == 1:
                return 1, frozenset([1])
            if isinstance(x, int) and x > 0 and (x & (x - 1)) == 0:
                k = x.bit_length() - 1
                if (1 << k) <= lim:
                    return self.pow2_cost(k)
            return None

        for v in self.U:
            if v in sv_set:
                cost[v] = 0
                choice[v] = ('sv',)
                nodes[v] = frozenset([v])
                continue
            if v == 1:
                cost[v] = 1
                choice[v] = ('one',)
                nodes[v] = frozenset([1])
                continue
            while base_idx < nb and bases[base_idx] < v:
                B0 = bases[base_idx]
                cB0 = cost.get(B0)
                if cB0 is not None and cB0 < HALF:
                    active_bases.append((B0, cB0))
                base_idx += 1
            while p2_idx < np2 and pow2_list[p2_idx] <= v:
                p2_idx += 1
            cand = []
            nodes_get = nodes.get

            def try_add(tree_extra, ch, operands, pseudo):
                total = tree_extra
                seen = None
                for o in operands:
                    c = cost.get(o)
                    if c is None or c >= HALF:
                        kn = known_fast(o)
                        if kn is None:
                            return
                        c, on = kn
                        if v in on:
                            return
                    else:
                        if v in nodes[o]:
                            return
                    if len(operands) > 1:
                        if seen is None:
                            seen = {o}
                        elif o in seen:
                            continue
                        else:
                            seen.add(o)
                    total += c
                cand.append((total, ch, tuple(operands), tuple(pseudo)))

            # add pairs
            for (a, b) in add_cand.get(v, ()):
                try_add(1, ('add', a, b), (a, b), ())
            # mul pairs
            for (a, b) in mul_cand.get(v, ()):
                try_add(1, ('mul', a, b), (a, b), ())
            # direct a*b +/- c
            for (a, b, c, sign) in direct_cand.get(v, ()):
                try_add(2, ('direct', a, b, c, sign), (a, b, c), (('w', a, b),))
            # quotrem / quotrem_sub over bases (inline fast path)
            for B, cB in active_bases:
                q, r = divmod(v, B)
                if r == 0:
                    cq = cost.get(q)
                    if cq is not None and cq < HALF:
                        total = 1 + cB + (0 if q == B else cq)
                        cand.append((total, ('mul', q, B), (q, B), ()))
                else:
                    cq = cost.get(q)
                    if cq is not None and cq < HALF:
                        cr = cost.get(r)
                        if cr is not None and cr < HALF:
                            total = 2 + cB
                            if q != B:
                                total += cq
                            if r != B and r != q:
                                total += cr
                            cand.append((total, ('quotrem', B, q, r), (B, q, r), (('w', q, B),)))
                q2 = q + 1
                rem2 = q2 * B - v
                w = q2 * B
                if rem2 > 0 and w <= lim and rem2 < v:
                    cq2 = cost.get(q2)
                    if cq2 is not None and cq2 < HALF:
                        crem = cost.get(rem2)
                        if crem is not None and crem < HALF:
                            total = 2 + cB
                            if q2 != B:
                                total += cq2
                            if rem2 != B and rem2 != q2:
                                total += crem
                            cand.append((total, ('quotrem_sub', B, q2, rem2), (B, q2, rem2), (('w', q2, B),)))
            # sub_pow / sv subtraction: v = B - rem with B = next pow2 > v or sv > v
            if p2_idx < np2:
                b = pow2_list[p2_idx]
                rem = b - v
                if rem >= 1:
                    knB = known_fast(b)
                    knR = known_fast(rem)
                    if knB is not None and knR is not None and v not in knB[1] and v not in knR[1]:
                        total = 1 + knB[0]
                        if rem != b:
                            total += knR[0]
                        cand.append((total, ('sub', b, rem), (b, rem), ()))
            for sb in sv_set:
                if sb > v:
                    rem = sb - v
                    if rem >= 1:
                        knR = known_fast(rem)
                        if knR is not None and v not in knR[1]:
                            total = 1 + knR[0]
                            cand.append((total, ('sub', sb, rem), (sb, rem), ()))
            # v46: subtraction from decimal anchors (10^k, 2*10^k, 5*10^k)
            for b in self.dec_pow_list:
                if b <= v:
                    continue
                rem = b - v
                if rem < 1:
                    break
                knB = known_fast(b)
                knR = known_fast(rem)
                if knB is not None and knR is not None and v not in knB[1] and v not in knR[1]:
                    total = 1 + knB[0]
                    if rem != b:
                        total += knR[0]
                    cand.append((total, ('sub', b, rem), (b, rem), ()))
                if b > v * 4:
                    break
            if not cand:
                cost[v] = INF
                choice[v] = None
                nodes[v] = frozenset([v])
                continue
            cand.sort(key=lambda x: x[0])
            eval_list = []
            seen_ch = set()
            for item in cand:
                key = str(item[1])
                if key in seen_ch:
                    continue
                seen_ch.add(key)
                eval_list.append(item)
                if len(eval_list) >= 10:
                    break
            kinds_seen = set(it[1][0] for it in eval_list)
            for item in cand:
                if item[1][0] not in kinds_seen:
                    key = str(item[1])
                    if key not in seen_ch:
                        seen_ch.add(key)
                        eval_list.append(item)
                        kinds_seen.add(item[1][0])
            best_exact = None
            best_choice = None
            best_nodes = None
            for _tree, ch, operands, pseudo in eval_list:
                union = {v}
                if pseudo:
                    union.update(pseudo)
                ok = True
                for o in operands:
                    nn = nodes_get(o)
                    if nn is None:
                        kn = known_fast(o)
                        if kn is None:
                            ok = False
                            break
                        nn = kn[1]
                    union |= nn
                if not ok:
                    continue
                ex = len(union) - len(union & sv_set)
                if best_exact is None or ex < best_exact:
                    best_exact = ex
                    best_choice = ch
                    best_nodes = frozenset(union)
            if best_choice is None:
                cost[v] = INF
                choice[v] = None
                nodes[v] = frozenset([v])
            else:
                cost[v] = best_exact
                choice[v] = best_choice
                nodes[v] = best_nodes
                alt_list = [ch for (_tr, ch, _ops, _ps) in eval_list]
                seen_alt = set(str(ch) for ch in alt_list)
                for (_tr, ch, _ops, _ps) in cand:
                    if len(alt_list) >= 64:
                        break
                    ks = str(ch)
                    if ks in seen_alt:
                        continue
                    seen_alt.add(ks)
                    alt_list.append(ch)
                self.alt[v] = alt_list

        # general subtraction relaxation: v = a - b with a > v (descending = topological)
        for v in reversed(self.U):
            lst = sub_cand.get(v)
            if not lst:
                continue
            best = cost.get(v, INF)
            best_ch = None
            best_nodes = None
            for (a, b) in lst:
                ca = cost.get(a, INF)
                cb = cost.get(b, INF)
                if ca >= HALF or cb >= HALF:
                    continue
                na = nodes.get(a)
                nb = nodes.get(b)
                if na is None or nb is None:
                    continue
                if v in na or v in nb:
                    continue
                union = {v} | na | nb
                ex = len(union) - len(union & sv_set)
                if ex < best:
                    best = ex
                    best_ch = ('sub', a, b)
                    best_nodes = frozenset(union)
            if best_ch is not None:
                cost[v] = best
                choice[v] = best_ch
                nodes[v] = best_nodes

    # ---------- emission ----------
    def _edges_for_target(self, t):
        """Return dict node->operands for nodes in DAG of t."""
        edges = {}
        stack = [t]
        seen = set()
        while stack:
            nd = stack.pop()
            if nd in seen:
                continue
            seen.add(nd)
            if isinstance(nd, tuple):  # pseudo w
                _, qq, B = nd
                ops = [qq, B]
                edges[nd] = ops
                stack.extend(ops)
                continue
            ch = self.choice.get(nd)
            if ch is None:
                continue
            kind = ch[0]
            if kind == 'sv' or kind == 'one':
                edges[nd] = []
            elif kind in ('add', 'mul', 'sub'):
                ops = [ch[1], ch[2]]
                edges[nd] = ops
                stack.extend(ops)
            elif kind == 'quotrem':
                B, qq, r = ch[1], ch[2], ch[3]
                w = ('w', qq, B)
                ops = [w, r]
                edges[nd] = ops
                stack.extend(ops)
            elif kind == 'quotrem_sub':
                B, qq, r = ch[1], ch[2], ch[3]
                w = ('w', qq, B)
                ops = [w, r]
                edges[nd] = ops
                stack.extend(ops)
            elif kind == 'direct':
                a, b, c = ch[1], ch[2], ch[3]
                w = ('w', a, b)
                ops = [w, c]
                edges[nd] = ops
                stack.extend(ops)
            else:
                edges[nd] = []
        return edges

    def _union_nodes(self, choice_map):
        seen = set()
        onstack = set()

        def dfs(nd):
            if nd in seen:
                return True
            if nd in onstack:
                return False
            onstack.add(nd)
            if isinstance(nd, tuple):
                ops = [nd[1], nd[2]]
            else:
                ch = choice_map.get(nd)
                if ch is None:
                    if nd in self.sv_set or nd == 1:
                        ops = []
                    else:
                        return False
                elif ch[0] in ('sv', 'one'):
                    ops = []
                elif ch[0] in ('add', 'mul', 'sub'):
                    ops = [ch[1], ch[2]]
                elif ch[0] in ('quotrem', 'quotrem_sub'):
                    ops = [('w', ch[2], ch[1]), ch[3]]
                elif ch[0] == 'direct':
                    ops = [('w', ch[1], ch[2]), ch[3]]
                else:
                    ops = []
            for o in ops:
                if not dfs(o):
                    return False
            onstack.discard(nd)
            seen.add(nd)
            return True

        for t in self.targets:
            if t in self.sv_set:
                continue
            if not dfs(t):
                return None
        return seen

    def _descent(self, choice_map, deadline, max_sweeps, rng=None):
        # v33: incremental bitmask DAG-union evaluator (fast LS trial evaluation)
        sv_set = self.sv_set
        cm = choice_map
        node_id = {}
        id_node = []
        sv_mask = 0
        mask_cache = {}

        def get_id(nd):
            nonlocal sv_mask
            i = node_id.get(nd)
            if i is None:
                i = len(id_node)
                node_id[nd] = i
                id_node.append(nd)
                if isinstance(nd, int) and nd in sv_set:
                    sv_mask |= (1 << i)
            return i

        def deps_from_choice(ch):
            if ch is None:
                return None
            k = ch[0]
            if k == 'sv' or k == 'one':
                return ()
            if k == 'add' or k == 'mul' or k == 'sub':
                return (ch[1], ch[2])
            if k == 'quotrem' or k == 'quotrem_sub':
                return (('w', ch[2], ch[1]), ch[3])
            if k == 'direct':
                return (('w', ch[1], ch[2]), ch[3])
            return None

        def deps_node(nd):
            if isinstance(nd, tuple):
                return (nd[1], nd[2])
            ch = cm.get(nd)
            if ch is None:
                if nd in sv_set or nd == 1:
                    return ()
                return None
            return deps_from_choice(ch)

        stack = set()

        def get_mask(nd):
            m = mask_cache.get(nd)
            if m is not None:
                return m
            if nd in stack:
                return None
            i = get_id(nd)
            stack.add(nd)
            deps = deps_node(nd)
            if deps is None:
                stack.discard(nd)
                return None
            m = 1 << i
            for d in deps:
                dm = get_mask(d)
                if dm is None:
                    stack.discard(nd)
                    return None
                m |= dm
            stack.discard(nd)
            mask_cache[nd] = m
            return m

        roots = []
        seen_root = set()
        for t in self.targets:
            if t in sv_set:
                continue
            if t not in seen_root:
                seen_root.add(t)
                roots.append(t)
        total_mask = 0
        for t in roots:
            m = get_mask(t)
            if m is None:
                return None
            total_mask |= m

        def exact_of(mask):
            return (mask & ~sv_mask).bit_count()

        best_size = exact_of(total_mask)
        trials = 0
        for _sweep in range(max_sweeps):
            improved = False
            vals = []
            mm = total_mask
            while mm:
                lsb = mm & -mm
                idx = lsb.bit_length() - 1
                nd = id_node[idx]
                if isinstance(nd, int):
                    vals.append(nd)
                mm ^= lsb
            if rng is not None:
                rng.shuffle(vals)
            for v in vals:
                if deadline is not None:
                    trials += 1
                    if trials % 16 == 0 and time.time() > deadline:
                        return best_size
                cur_ch = cm.get(v)
                if cur_ch is None or cur_ch[0] in ('sv', 'one'):
                    continue
                alts = list(self.alt.get(v, ()))
                for (sa, sb) in getattr(self, '_sub_cand', {}).get(v, ()):
                    alts.append(('sub', sa, sb))
                alts = list(dict.fromkeys(alts))
                if rng is not None:
                    rng.shuffle(alts)
                vid = get_id(v)
                vb = 1 << vid
                for alt in alts:
                    if alt == cur_ch:
                        continue
                    deps = deps_from_choice(alt)
                    if deps is None:
                        continue
                    dm = 0
                    bad = False
                    for d in deps:
                        dmm = get_mask(d)
                        if dmm is None or (dmm & vb):
                            bad = True
                            break
                        dm |= dmm
                    if bad:
                        continue
                    new_v_mask = vb | dm
                    ov_cache = {v: new_v_mask}
                    def overlay(nd):
                        if nd == v:
                            return new_v_mask
                        got = ov_cache.get(nd)
                        if got is not None:
                            return got
                        m2 = mask_cache.get(nd)
                        if m2 is not None and (m2 & vb) == 0:
                            return m2
                        i = get_id(nd)
                        deps2 = deps_node(nd)
                        if deps2 is None:
                            return None
                        res = 1 << i
                        for d2 in deps2:
                            x2 = overlay(d2)
                            if x2 is None:
                                return None
                            res |= x2
                        ov_cache[nd] = res
                        return res
                    new_total = 0
                    ok2 = True
                    for t in roots:
                        rm = overlay(t)
                        if rm is None:
                            ok2 = False
                            break
                        new_total |= rm
                    if not ok2:
                        continue
                    sz = exact_of(new_total)
                    if sz < best_size:
                        best_size = sz
                        cm[v] = alt
                        cur_ch = alt
                        for nd0 in [nd0 for nd0, m0 in mask_cache.items() if m0 & vb]:
                            del mask_cache[nd0]
                        mask_cache.update(ov_cache)
                        total_mask = new_total
                        improved = True
            if not improved:
                break
        return best_size

    def _augment_alt_from_dag(self, deadline=None):
        # v36: add dynamic recombination alternatives using values already present in DAG union.
        try:
            union = self._union_nodes(self.choice)
        except Exception:
            return 0
        if not union:
            return 0
        pool_vals = set()
        for nd in union:
            if isinstance(nd, int) and nd >= 1:
                pool_vals.add(nd)
        pool_vals.update(v for v in self.sv if isinstance(v, int) and v >= 1)
        pool = sorted(pool_vals)
        pool_set = set(pool)
        lim = self.limit
        t_end = None
        if deadline is not None:
            now = time.time()
            if now >= deadline:
                return 0
            t_end = min(deadline, now + 1.0)
        added = 0
        vals_to_change = [x for x in pool if x > 1 and x not in self.sv_set]
        for idx_v, v in enumerate(vals_to_change):
            if t_end is not None and (idx_v & 15) == 0 and time.time() > t_end:
                break
            ch_list = self.alt.get(v)
            if ch_list is None:
                ch_list = []
                self.alt[v] = ch_list
            existing = set(ch_list)
            new_opts = []
            for a in pool:
                if a >= v:
                    break
                b = v - a
                if b >= 1 and b in pool_set:
                    altch = ('add', a, b)
                    if altch not in existing:
                        new_opts.append(altch)
            for a in pool:
                if a <= v:
                    continue
                b = a - v
                if b >= 1 and b in pool_set:
                    altch = ('sub', a, b)
                    if altch not in existing:
                        new_opts.append(altch)
            for a in pool:
                if a < 2 or a >= v:
                    break
                if v % a == 0:
                    b = v // a
                    if b >= 2 and b in pool_set:
                        altch = ('mul', a, b)
                        if altch not in existing:
                            new_opts.append(altch)
            for B in pool:
                if B < 2:
                    continue
                if B >= v:
                    break
                q, r = divmod(v, B)
                if r == 0:
                    continue
                if q in pool_set and r in pool_set:
                    altch = ('quotrem', B, q, r)
                    if altch not in existing:
                        new_opts.append(altch)
                q2 = q + 1
                rem2 = q2 * B - v
                if rem2 > 0 and q2 * B <= lim and q2 in pool_set and rem2 in pool_set:
                    altch = ('quotrem_sub', B, q2, rem2)
                    if altch not in existing:
                        new_opts.append(altch)
            if new_opts:
                seen_new = set(); uniq = []
                for altch in new_opts:
                    if altch in seen_new:
                        continue
                    seen_new.add(altch); uniq.append(altch)
                uniq.sort(key=lambda ch: (1 if ch[0] in ('quotrem','quotrem_sub') else 0,))
                for altch in uniq[:24]:
                    if altch not in existing:
                        ch_list.append(altch); existing.add(altch); added += 1
        return added

    def _local_search(self, max_sweeps=16, deadline=None):
        cm = self.choice
        orig_choice = dict(cm)
        best_size = self._descent(cm, deadline, max_sweeps, rng=None)
        if best_size is None:
            return
        best_snapshot = dict(cm)
        rng = random.Random((sum(self.targets) + sum(self.sv) + 7777777) & 0xFFFFFFFF)
        max_restarts = 20 if deadline is not None else 4
        no_improve = 0
        for _start in range(max_restarts):
            if deadline is not None and time.time() > deadline:
                break
            cm.clear()
            cm.update(orig_choice)
            sz = self._descent(cm, deadline, max_sweeps, rng=rng)
            if sz is not None and sz < best_size:
                best_size = sz
                best_snapshot = dict(cm)
                no_improve = 0
            else:
                no_improve += 1
                if no_improve >= 10:
                    break
        cm.clear()
        cm.update(best_snapshot)

    def solve(self, deadline=None):
        if any(t in self.sv_set for t in self.targets):
            # targets already present still need program containing them (starting regs count)
            pass
        self.build_universe()
        self.run_dp()
        for t in self.targets:
            if self.cost.get(t, INF) >= INF // 2 and t not in self.sv_set:
                raise ValueError(f'no DP choice for target {t}')
        try:
            self._augment_alt_from_dag(deadline=deadline)
        except Exception:
            pass
        try:
            self._local_search(deadline=deadline)
        except Exception:
            pass
        # remaining_use: count edges across per-target DAGs
        remaining_use = {}
        per_target_nodes = {}
        for t in self.targets:
            if t in self.sv_set:
                per_target_nodes[t] = frozenset([t])
                continue
            edges = self._edges_for_target(t)
            per_target_nodes[t] = self.nodes.get(t, frozenset([t]))
            for dep, ops in edges.items():
                for o in ops:
                    remaining_use[o] = remaining_use.get(o, 0) + 1
        n = self.n
        nsv = self.nsv
        reg_owner = [None] * n
        for i in range(nsv):
            reg_owner[i] = ('reserved', i)
        regmap = {}
        for i, val in enumerate(self.sv):
            if val not in regmap:
                regmap[val] = i
        program = []
        emitted_ever = set()
        current_emitted = set()
        visiting = set()
        pin_stack = []

        def alloc_dest(forbidden):
            forbidden = set(forbidden)
            for pins in pin_stack:
                forbidden |= pins
            for i in range(nsv, n):
                if reg_owner[i] is None and i not in forbidden:
                    return i
            best = None
            best_key = None
            for i in range(nsv, n):
                if i in forbidden:
                    continue
                owner = reg_owner[i]
                if owner is None:
                    return i
                ru = remaining_use.get(owner, 0)
                key = (ru, i)
                if best_key is None or key < best_key:
                    best_key = key
                    best = i
            if best is None:
                raise ValueError('no dest register')
            return best

        def emit_op(op, op_regs, node):
            dest = alloc_dest(set(op_regs))
            old = reg_owner[dest]
            if old is not None and old in regmap and regmap[old] == dest:
                del regmap[old]
            program.append([op, op_regs[0], op_regs[1], dest])
            reg_owner[dest] = node
            regmap[node] = dest
            return dest

        def dec_use(ops_nodes):
            for o in ops_nodes:
                if o in remaining_use:
                    remaining_use[o] = max(0, remaining_use[o] - 1)

        def ensure(node):
            if node in regmap:
                return regmap[node]
            if node in visiting:
                raise ValueError(f'cycle at {node}')
            visiting.add(node)
            try:
                if isinstance(node, tuple):
                    _, qq, B = node
                    rq = ensure(qq)
                    pin_stack.append({rq})
                    try:
                        rB = ensure(B)
                    finally:
                        pin_stack.pop()
                    first = node not in current_emitted
                    dest = emit_op('*', [rq, rB], node)
                    if first:
                        dec_use([qq, B])
                        current_emitted.add(node)
                        emitted_ever.add(node)
                    return dest
                v = node
                if v == 1:
                    src = None
                    for i in range(n):
                        if reg_owner[i] is not None:
                            src = i
                            break
                    if src is None:
                        raise ValueError('no src for 1')
                    first = v not in current_emitted
                    dest = emit_op('/', [src, src], v)
                    if first:
                        current_emitted.add(v)
                        emitted_ever.add(v)
                    return dest
                ch = self.choice.get(v)
                if ch is None:
                    raise ValueError(f'no choice for {v}')
                kind = ch[0]
                first = v not in current_emitted
                if kind == 'sv':
                    # reserved regs never overwritten as dest (dest>=nsv), should be resident
                    if v in regmap:
                        return regmap[v]
                    raise ValueError(f'sv {v} lost')
                elif kind == 'add':
                    a, b = ch[1], ch[2]
                    ra = ensure(a)
                    pin_stack.append({ra})
                    try:
                        rb = ensure(b)
                    finally:
                        pin_stack.pop()
                    dest = emit_op('+', [ra, rb], v)
                    ops_nodes = [a, b]
                elif kind == 'mul':
                    a, b = ch[1], ch[2]
                    ra = ensure(a)
                    pin_stack.append({ra})
                    try:
                        rb = ensure(b)
                    finally:
                        pin_stack.pop()
                    dest = emit_op('*', [ra, rb], v)
                    ops_nodes = [a, b]
                elif kind == 'sub':
                    a, b = ch[1], ch[2]
                    ra = ensure(a)
                    pin_stack.append({ra})
                    try:
                        rb = ensure(b)
                    finally:
                        pin_stack.pop()
                    dest = emit_op('-', [ra, rb], v)
                    ops_nodes = [a, b]
                elif kind == 'quotrem':
                    B, qq, r = ch[1], ch[2], ch[3]
                    w = ('w', qq, B)
                    rw = ensure(w)
                    pin_stack.append({rw})
                    try:
                        rr = ensure(r)
                    finally:
                        pin_stack.pop()
                    dest = emit_op('+', [rw, rr], v)
                    ops_nodes = [w, r]
                elif kind == 'quotrem_sub':
                    B, qq, r = ch[1], ch[2], ch[3]
                    w = ('w', qq, B)
                    rw = ensure(w)
                    pin_stack.append({rw})
                    try:
                        rr = ensure(r)
                    finally:
                        pin_stack.pop()
                    dest = emit_op('-', [rw, rr], v)
                    ops_nodes = [w, r]
                elif kind == 'direct':
                    a, b, c, sign = ch[1], ch[2], ch[3], ch[4]
                    w = ('w', a, b)
                    rw = ensure(w)
                    pin_stack.append({rw})
                    try:
                        rc = ensure(c)
                    finally:
                        pin_stack.pop()
                    dest = emit_op('+' if sign > 0 else '-', [rw, rc], v)
                    ops_nodes = [w, c]
                else:
                    raise ValueError(f'unknown choice {ch}')
                if first:
                    dec_use(ops_nodes)
                    current_emitted.add(v)
                    emitted_ever.add(v)
                return dest
            finally:
                visiting.discard(node)

        remaining_targets = [t for t in self.targets if t not in self.sv_set]
        # greedy order by marginal nodes
        while remaining_targets:
            best_t = None
            best_marg = None
            for t in remaining_targets:
                marg = len(set(per_target_nodes.get(t, ())) - emitted_ever)
                if best_marg is None or marg < best_marg:
                    best_marg = marg
                    best_t = t
            t = best_t
            remaining_targets.remove(t)
            current_emitted = set()
            ensure(t)
        return program


def solve_puzzle(sv, tg, lim, nr=48, deadline=None):
    planner = V20Planner(sv, tg, lim, nr)
    prog = planner.solve(deadline=deadline)
    ok, err, _, steps = simulate(sv, tg, lim, prog, nr)
    if not ok:
        raise ValueError(f'invalid program: {err}')
    return prog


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
    for _ in range(5):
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
        if len(new)==len(cur): break
        cur=new
    # redundant recompute removal: drop instructions whose destination already holds the result
    for _ in range(3):
        regs2=[None]*num_registers
        for i2,v2 in enumerate(starting_values): regs2[i2]=v2
        keep2=[]; changed2=False
        for ins2 in cur:
            op2,i2,j2,d2 = ins2
            a2,b2 = regs2[i2],regs2[j2]
            if a2 is None or b2 is None:
                return program
            if op2=='+': res2=a2+b2
            elif op2=='-': res2=a2-b2
            elif op2=='*': res2=a2*b2
            else: res2=a2//b2 if b2!=0 else None
            if res2 is None or res2<=0 or res2>value_limit:
                return program
            if regs2[d2]==res2:
                changed2=True
                continue
            keep2.append(ins2)
            regs2[d2]=res2
        cur=keep2
        if not changed2:
            break
    return cur


class _Timeout(Exception):
    pass


def _alarm_handler(signum, frame):
    raise _Timeout()


def main():
    puzzles = pd.read_csv(os.path.join(DATA_DIR, 'puzzles.csv'))
    sample = pd.read_csv(os.path.join(DATA_DIR, 'sample_submission.csv'))
    sample_map = {row['id']: row['program'] for _, row in sample.iterrows()}

    HAS_ALARM = hasattr(signal, 'SIGALRM')
    if HAS_ALARM:
        signal.signal(signal.SIGALRM, _alarm_handler)
    rows = []
    total_old = 0
    total_new = 0
    improved = 0
    fallbacks = 0
    t0 = time.time()
    out = os.path.join(OUT_DIR, 'submission.csv')
    # Whole-run wall-clock target: 26000s (7.22h), hard skip at 31000s (8.61h), safety under Kaggle ~9.5h cap.
    TOTAL_BUDGET = 26000.0
    EMERGENCY_SKIP = 31000.0
    MAX_SHARE = 32.0
    n_total = len(puzzles)
    for idx, row in puzzles.iterrows():
        pid = row['id']
        sv = json.loads(row['starting_values'])
        tg = json.loads(row['targets'])
        vl = int(row['value_limit'])
        nr = int(row['registers'])
        baseline = json.loads(sample_map[pid])
        baseline = optimize_program(sv, tg, vl, baseline, nr)
        best = baseline
        best_len = len(best)
        total_old += best_len
        elapsed = time.time() - t0
        remaining_puzzles = n_total - idx
        if elapsed > EMERGENCY_SKIP:
            fallbacks += 1
        else:
            puzzle_start = time.time()
            try:
                remaining_budget = TOTAL_BUDGET - elapsed
                share = remaining_budget / max(1, remaining_puzzles)
                share = max(0.0, min(MAX_SHARE, share))
                if remaining_budget <= 0:
                    share = 0.0
                dl = puzzle_start + share
                alarm_sec = max(70.0, min(180.0, share + 50.0))
                if HAS_ALARM:
                    signal.setitimer(signal.ITIMER_REAL, alarm_sec)
                try:
                    prog = solve_puzzle(sv, tg, vl, nr, deadline=dl)
                finally:
                    if HAS_ALARM:
                        signal.setitimer(signal.ITIMER_REAL, 0)
                ok, err, cov, steps = simulate(sv, tg, vl, prog, nr)
                if ok:
                    prog2 = optimize_program(sv, tg, vl, prog, nr)
                    ok2, _, _, steps2 = simulate(sv, tg, vl, prog2, nr)
                    if ok2 and steps2 < steps:
                        prog = prog2
                        steps = steps2
                    if steps < best_len:
                        best = prog
                        best_len = steps
                else:
                    fallbacks += 1
            except Exception:
                fallbacks += 1
                try:
                    if HAS_ALARM:
                        signal.setitimer(signal.ITIMER_REAL, 0)
                except Exception:
                    pass
        ok, err, _, _ = simulate(sv, tg, vl, best, nr)
        if not ok:
            best = json.loads(sample_map[pid])
        if len(best) < len(baseline):
            improved += 1
        total_new += len(best)
        rows.append({'id': pid, 'program': json.dumps(best, separators=(',', ':'))})
        if (idx + 1) % 25 == 0:
            pd.DataFrame(rows).to_csv(out, index=False)
            print(f'{idx+1}/{n_total} improved={improved} fallbacks={fallbacks} saved={total_old-total_new} elapsed={time.time()-t0:.1f}s', flush=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    print('TOTAL_OLD', total_old, 'TOTAL_NEW', total_new, 'SAVED', total_old - total_new, 'FALLBACKS', fallbacks, flush=True)
    print('WROTE', out, flush=True)

if __name__ == '__main__':
    main()
