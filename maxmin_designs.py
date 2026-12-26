#!/usr/bin/env python3
"""
Max-Min Experimental Designs for Comparing Pairs of Treatments with Binary Outcomes

FOUNDATIONAL THEORETICAL PAPER:
Singh, Satya Prakash (ICAR-IASRI) and Davidov, Ori (University of Haifa) (2026).
"Max–min experimental designs for comparing pairs of treatments with binary outcomes"
Journal of Statistical Planning and Inference, Volume 243, Article 106379.
DOI: 10.1016/j.jspi.2025.106379

RESEARCH INNOVATIONS, METHODOLOGY EXTENSIONS & SOFTWARE IMPLEMENTATION:
Lunganlung P. G., Agricultural Statistics
Division of Agricultural Statistics, The Graduate School, ICAR-Indian Agricultural Research Institute, New Delhi-110012, India.
- Innovation 1: Agricultural Seedling-Emergence 5-treatment experimental design & data framework
- Innovation 2: Discrete integer allocation via Hamilton-Hare largest-remainder rounding
- Innovation 3: Dynamic graph topology matrix solver & automated bipartiteness/connectivity detection
- Innovation 4: 2D multi-parametric power sensitivity & robustness analysis engine
- Innovation 5: Field plot & laboratory nursery tray randomization generator (Fisher-Yates)

USAGE
    pip install "git+https://github.com/lunganlungpg/Max-min-Design.git"
    maxmin-designs --agri                                   # Section 4.3 case study
    maxmin-designs --graph tree --k 5 --n 480 --delta 0.40  # custom design

    import maxmin_designs as mm
    mm.find_sample_size(xi=[0.5, 0.125, 0.125, 0.125, 0.125], theta=[0.3, 0.7, 0.7, 0.7, 0.7])

The module uses only the Python standard library (no numpy/scipy needed): the
chi-square and non-central chi-square distributions are implemented below.
"""

import sys
import math
import argparse

__version__ = "1.2.2"


def round_largest_remainder(N, xi):
    """Turn allocation proportions ``xi`` into integer group sizes summing to ``N``.

    Hamilton / largest-remainder method: floor every ``N * xi[i]`` and give the
    leftover units to the groups with the largest fractional parts.
    """
    K = len(xi)
    raw = [N * x for x in xi]
    integers = [int(math.floor(r)) for r in raw]
    remainder = N - sum(integers)
    if remainder > 0:
        fractions = [(raw[i] - integers[i], i) for i in range(K)]
        fractions.sort(reverse=True, key=lambda x: x[0])
        for i in range(remainder):
            integers[fractions[i][1]] += 1
    return integers

def calc_ncp(n, theta):
    """Non-centrality parameter of the Wald test (Equation 9, Singh & Davidov 2026).

    ``n`` are group sizes and ``theta`` the success probabilities; the last
    group is the reference. Weights are inverse Bernoulli variances.
    """
    K = len(n)
    if K < 2 or len(theta) != K:
        raise ValueError("n and theta need the same length, at least 2")
    if not all(0.0 < t < 1.0 for t in theta):
        raise ValueError("success probabilities must lie between 0 and 1, without 0 and 1")
    w = [n[j] / (theta[j] * (1.0 - theta[j])) for j in range(K)]
    thK = theta[-1]
    term1 = sum(w[j] * ((theta[j] - thK)**2) for j in range(K - 1))
    term2 = sum(w[j] * (theta[j] - thK) for j in range(K - 1))
    sum_w = sum(w)
    return max(0.0, term1 - (term2**2) / sum_w)

def log_gamma(x):
    """log Gamma(x) via the Lanczos approximation (reflection formula for x < 0.5)."""
    p = [
        676.5203681218851, -1259.1392167224028,
        771.32342877765313, -176.61502916214059,
        12.507343278686905, -0.138571095831109,
        9.9843695780195716e-6, 1.5056327351493116e-7
    ]
    if x < 0.5:
        return math.log(math.pi / math.sin(math.pi * x)) - log_gamma(1.0 - x)
    x -= 1.0
    a = 0.99999999999980993
    for i, p_val in enumerate(p):
        a += p_val / (x + i + 1.0)
    t = x + len(p) - 0.5
    return 0.5 * math.log(2.0 * math.pi) + (x + 0.5) * math.log(t) - t + math.log(a)

def gamma_inc_lower(s, x):
    """Regularised lower incomplete gamma P(s, x).

    Series expansion for x < s + 1, continued fraction (Lentz) otherwise.
    """
    if x <= 0:
        return 0.0
    if x < s + 1.0:
        sum_val = 1.0 / s
        term = 1.0 / s
        for n in range(1, 100):
            term *= x / (s + n)
            sum_val += term
            if abs(term) < abs(sum_val) * 1e-15:
                break
        return sum_val * math.exp(-x + s * math.log(x) - log_gamma(s))
    else:
        b = x + 1.0 - s
        c = 1.0 / 1e-30
        d = 1.0 / b
        h = d
        for i in range(1, 100):
            a_i = -i * (i - s)
            b += 2.0
            d = a_i * d + b
            if abs(d) < 1e-30:
                d = 1e-30
            c = b + a_i / c
            if abs(c) < 1e-30:
                c = 1e-30
            d = 1.0 / d
            delta = d * c
            h *= delta
            if abs(delta - 1.0) < 1e-15:
                break
        q = math.exp(-x + s * math.log(x) - log_gamma(s)) * h
        return 1.0 - q

def chi2_cdf(x, df):
    """CDF of the central chi-square distribution with ``df`` degrees of freedom."""
    if x <= 0:
        return 0.0
    return gamma_inc_lower(df / 2.0, x / 2.0)

def chi2_inv(p, df):
    """Quantile of the chi-square distribution.

    Wilson-Hilferty starting value refined with Newton-Raphson iterations.
    """
    v = df
    h = 2.0 / (9.0 * v)
    t = math.sqrt(-2.0 * math.log(1.0 - p)) if p >= 0.5 else math.sqrt(-2.0 * math.log(p))
    c0, c1, c2 = 2.515517, 0.802853, 0.010328
    d1, d2, d3 = 1.432788, 0.189269, 0.001308
    zp = t - (c0 + c1*t + c2*t*t) / (1.0 + d1*t + d2*t*t + d3*t*t*t)
    if p < 0.5:
        zp = -zp
    x = v * (1.0 - h + zp * math.sqrt(h))**3
    if x <= 0:
        x = 0.001
    for _ in range(20):
        fx = chi2_cdf(x, df) - p
        pdf = math.exp(-x/2.0 + (df/2.0 - 1.0)*math.log(x) - (df/2.0)*math.log(2.0) - log_gamma(df/2.0))
        if abs(fx) < 1e-12:
            break
        x -= fx / pdf
        if x <= 0:
            x = 0.0001
    return x

def ncx2_cdf(x, df, phi):
    """CDF of the non-central chi-square distribution (non-centrality ``phi``).

    Evaluated as a Poisson(phi/2) mixture of central chi-squares; for large
    phi the sum starts at the Poisson mode and walks outwards for stability.
    """
    if x <= 0:
        return 0.0
    if phi < 1e-8:
        return chi2_cdf(x, df)
    lam = phi / 2.0
    j0 = int(lam)
    sum_val = 0.0
    if lam > 30:
        log_mode_p = -lam + j0 * math.log(lam) - log_gamma(j0 + 1.0)
        cur_log_p = log_mode_p
        for k in range(j0, j0 + 200):
            if k > j0:
                cur_log_p += math.log(lam) - math.log(k)
            prob = math.exp(cur_log_p)
            sum_val += prob * chi2_cdf(x, df + 2 * k)
            if prob < 1e-14 and k > j0 + 10:
                break
        cur_log_p = log_mode_p
        for k in range(j0 - 1, -1, -1):
            cur_log_p += math.log(k + 1) - math.log(lam)
            prob = math.exp(cur_log_p)
            sum_val += prob * chi2_cdf(x, df + 2 * k)
            if prob < 1e-14:
                break
    else:
        prob = math.exp(-lam)
        for j in range(250):
            sum_val += prob * chi2_cdf(x, df + 2 * j)
            prob *= lam / (j + 1)
            if prob < 1e-14 and j > 20:
                break
    return min(1.0, max(0.0, sum_val))

def calc_power(phi, df, alpha=0.05):
    """Power of the level-``alpha`` chi-square test with non-centrality ``phi``."""
    c = chi2_inv(1.0 - alpha, df)
    return 1.0 - ncx2_cdf(c, df, phi)

def _first_candidate(xi, theta, target_power, alpha):
    """A total N below which no allocation in the proportions ``xi`` can be enough.

    The non-centrality grows in proportion to N. Rounding adds less than one unit to
    a group, so it cannot make up for more than 1 / min(xi) units in total.
    Returns ``None`` if the treatments do not differ at all.
    """
    per_unit = calc_ncp(xi, theta)
    if per_unit < 1e-12:
        return None
    low, high = 0.0, 1.0
    while calc_power(high, len(xi) - 1, alpha) < target_power:
        high *= 2.0
    for _ in range(60):
        middle = (low + high) / 2.0
        if calc_power(middle, len(xi) - 1, alpha) < target_power:
            low = middle
        else:
            high = middle
    return int(low / per_unit - 1.0 / min(x for x in xi if x > 0))

def find_sample_size(xi, theta, target_power=0.90, alpha=0.05, max_N=1000000):
    """Smallest total N whose rounded allocation reaches ``target_power``.

    Returns ``None`` if the target is not reached by ``max_N``, for example because
    the treatments do not differ.
    """
    K = len(xi)
    df = K - 1
    if abs(sum(xi) - 1.0) > 1e-6 or min(xi) < 0:
        raise ValueError("the proportions xi must not be negative and must add up to 1")
    if not alpha < target_power < 1.0:
        raise ValueError("target_power must lie between alpha and 1")
    first = _first_candidate(xi, theta, target_power, alpha)
    if first is None:
        return None
    c = chi2_inv(1.0 - alpha, df)
    for N in range(max(K, first), max_N + 1):
        n = round_largest_remainder(N, xi)
        phi = calc_ncp(n, theta)
        pow_val = 1.0 - ncx2_cdf(c, df, phi)
        if pow_val >= target_power:
            return N
    return None

def run_agri_demo():
    """Reproduce the seedling-emergence case study (Section 4.3, Tables 3-4)."""
    print("="*65)
    print("AGRICULTURAL SEEDLING-EMERGENCE EXPERIMENT (SECTION 4.3)")
    print("="*65)
    theta = [0.413, 0.510, 0.617, 0.561, 0.604]
    N = 480
    df = 4
    
    # Balanced
    xi_bl = [0.2] * 5
    n_bl = round_largest_remainder(N, xi_bl)
    p_bl = calc_power(calc_ncp(n_bl, theta), df)
    
    # Actual trial
    n_ac = [92, 100, 94, 98, 96]
    p_ac = calc_power(calc_ncp(n_ac, theta), df)

    print(f"Balanced Allocation Power (pi_BL): {p_bl:.3f}")
    print(f"Actual Trial Power (pi_AC):        {p_ac:.3f}\n")

    graphs = {
        "(a) Control vs 4 Treatments": ([4, 1, 1, 1, 1], 4),
        "(b) Dual Reference (Bio-priming) ★": ([3, 1, 2, 1, 1], 4),
        "(c) Cross Reference (Bio+Fungi)": ([3, 2, 2, 2, 1], 5),
        "(d) Complete Bipartite {1,2}x{3,4,5}": ([3, 3, 2, 2, 2], 6)
    }

    print(f"{'Graph':<36} {'pi_MM':<8} {'N_MM':<8} {'Red. vs BL':<12} {'Red. vs AC':<12}")
    print("-" * 76)
    for name, (degs, P_len) in graphs.items():
        xi = [d / (2.0 * P_len) for d in degs]
        n_mm = round_largest_remainder(N, xi)
        p_mm = calc_power(calc_ncp(n_mm, theta), df)
        n90 = find_sample_size(xi, theta, 0.90)
        red_bl = (675 - n90) / 675.0 * 100.0
        red_ac = (693 - n90) / 693.0 * 100.0
        print(f"{name:<36} {p_mm:<8.3f} {n90:<8d} {red_bl:<11.2f}% {red_ac:<11.2f}%")
    print("-" * 76)

def main():
    """Command-line interface (installed as ``maxmin-designs``)."""
    # The tables contain non-ASCII symbols (e.g. ★); force UTF-8 so redirected
    # output on Windows (cp1252 consoles/pipes) does not raise UnicodeEncodeError.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Max-Min Experimental Design Calculator (Singh & Davidov, 2026)")
    parser.add_argument("--agri", action="store_true", help="Run Section 4.3 Agricultural Experiment Demonstration")
    parser.add_argument("--k", type=int, default=5, help="Number of treatments (default: 5)")
    parser.add_argument("--n", type=int, default=480, help="Total sample size N (default: 480)")
    parser.add_argument("--delta", type=float, default=0.40, help="Minimum separation delta (default: 0.40)")
    parser.add_argument("--graph", choices=["tree", "path", "complete"], default="tree", help="Graph type (default: tree)")
    
    args = parser.parse_args()
    if args.agri or len(sys.argv) == 1:
        run_agri_demo()
        return

    K = args.k
    df = K - 1
    N = args.n
    delta = args.delta
    if K < 2:
        parser.error("--k must be at least 2")
    if N < K:
        parser.error("--n must be at least the number of treatments")
    if not 0.0 < delta < 1.0:
        parser.error("--delta must lie between 0 and 1")

    if args.graph == "tree":
        # Control vs K-1 treatments
        degs = [K - 1] + [1] * (K - 1)
        P_len = K - 1
        xi = [d / (2.0 * P_len) for d in degs]
        theta = [0.5 - delta/2.0] + [0.5 + delta/2.0] * (K - 1)
    elif args.graph == "path":
        degs = [1] + [2] * (K - 2) + [1]
        P_len = K - 1
        xi = [d / (2.0 * P_len) for d in degs]
        theta = [0.5 - delta/2.0 if i % 2 == 0 else 0.5 + delta/2.0 for i in range(K)]
    else: # complete
        xi = [1.0 / K] * K
        theta = [0.5 - delta/2.0, 0.5 + delta/2.0] + [0.5] * (K - 2)

    xi_bl = [1.0 / K] * K
    n_mm = round_largest_remainder(N, xi)
    n_bl = round_largest_remainder(N, xi_bl)

    pow_mm = calc_power(calc_ncp(n_mm, theta), df)
    pow_bl = calc_power(calc_ncp(n_bl, theta), df)
    n90_mm = find_sample_size(xi, theta, 0.90)
    n90_bl = find_sample_size(xi_bl, theta, 0.90)

    print("\n=======================================================")
    print(f"DESIGN: {args.graph.upper()} GRAPH | K = {K} | N = {N} | delta = {delta}")
    print("=======================================================")
    print(f"Max-Min Allocation Proportions: {[round(x, 4) for x in xi]}")
    print(f"Max-Min Integer Group Sizes:    {n_mm} (Sum = {sum(n_mm)})")
    print(f"Balanced Integer Group Sizes:   {n_bl} (Sum = {sum(n_bl)})")
    print(f"Max-Min Power (pi_MM):          {pow_mm:.4f}")
    print(f"Balanced Power (pi_BL):         {pow_bl:.4f}")
    print(f"Relative Power Gain:            {100*(pow_mm - pow_bl)/pow_bl:+.2f}%")
    print(f"Sample Size for 90% Power (MM): {n90_mm}")
    print(f"Sample Size for 90% Power (BL): {n90_bl}")
    print(f"Sample Size Reduction:          {100*(n90_bl - n90_mm)/n90_bl:.2f}%\n")

if __name__ == "__main__":
    main()
