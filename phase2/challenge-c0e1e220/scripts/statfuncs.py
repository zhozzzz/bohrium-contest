#!/usr/bin/env python3
"""statfuncs.py — 纯标准库的统计分布函数（不依赖 scipy）。

提供:
  norm_cdf(x), norm_sf2(z)                  正态
  betai(a,b,x)                              regularized incomplete beta（连分式，Lentz）
  t_cdf(t,df), t_sf2(t,df), t_ppf(p,df)     t 分布（双侧 p 用 t_sf2）
  f_cdf(x,d1,d2)                            F 分布
  chi2_cdf(x,k)                             卡方（正则化下不完全 gamma，级数/连分式）
  norm_ppf(p)                               正态分位数（bisection）

数值精度：double，连分式收敛判据 3e-12；对 df>=1 的常见取值误差远小于 1e-6。
"""
import math

EPS = 3.0e-12
FPMIN = 1.0e-300


def norm_cdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def norm_sf2(z):
    """双侧 p 值 = 2*(1-Phi(|z|))"""
    return 2.0 * (1.0 - norm_cdf(abs(z)))


def norm_ppf(p):
    lo, hi = -8.0, 8.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betai(a, b, x):
    """正则化不完全 beta 函数 I_x(a,b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_cdf(t, df):
    x = df / (df + t * t)
    p = 0.5 * betai(df / 2.0, 0.5, x)
    return 1.0 - p if t > 0 else p


def t_sf2(t, df):
    """双侧 p 值 P(|T| >= |t|)。"""
    x = df / (df + t * t)
    return betai(df / 2.0, 0.5, x)


def t_ppf(p, df):
    """t 分位数（0<p<1）。"""
    lo, hi = -100.0, 100.0
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def f_cdf(x, d1, d2):
    if x <= 0:
        return 0.0
    return betai(d1 / 2.0, d2 / 2.0, d1 * x / (d1 * x + d2))


def f_sf(x, d1, d2):
    """上尾概率 P(F > x)（数值稳定：直接用互补的 betai）。"""
    if x <= 0:
        return 1.0
    return betai(d2 / 2.0, d1 / 2.0, d2 / (d2 + d1 * x))


def _gser(a, x):
    """下不完全 gamma P 的级数展开。"""
    if x <= 0:
        return 0.0
    ap = a
    s = 1.0 / a
    d = s
    for _ in range(500):
        ap += 1.0
        d *= x / ap
        s += d
        if abs(d) < abs(s) * EPS:
            break
    return s * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a, x):
    """上不完全 gamma Q 的连分式。"""
    b = x + 1.0 - a
    c = 1.0 / FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < FPMIN:
            d = FPMIN
        c = b + an / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def chi2_cdf(x, k):
    if x <= 0:
        return 0.0
    a = k / 2.0
    xx = x / 2.0
    if xx < a + 1.0:
        return _gser(a, xx)
    return 1.0 - _gcf(a, xx)


def chi2_sf(x, k):
    """上尾概率 P(Chi2_k > x)。"""
    if x <= 0:
        return 1.0
    a = k / 2.0
    xx = x / 2.0
    if xx < a + 1.0:
        return 1.0 - _gser(a, xx)
    return _gcf(a, xx)
