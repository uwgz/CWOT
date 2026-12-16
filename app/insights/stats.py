"""The arithmetic behind AI suggests (no database, no AI), chosen for short, uneven histories:
    median, trimmed_mean    a normal month that one big bill doesn't drag around
    mad_z                   how unusual a value is, with medians
    theil_sen               a trend one odd month can't tip over
    block_bootstrap         a low / likely / high range, by re-drawing whole weeks
    percentile              linear between ranks, like spreadsheets
"""
import math
import random


def median(values):
    xs = sorted(values)
    n = len(xs)
    if not n:
        return 0.0
    mid = n // 2
    return float(xs[mid]) if n % 2 else (xs[mid - 1] + xs[mid]) / 2


def trimmed_mean(values, share=0.1):
    """The mean once the lowest and highest `share` of the values are left out (at least one each side from 5)."""
    xs = sorted(values)
    n = len(xs)
    if not n:
        return 0.0
    cut = int(n * share)
    if cut == 0 and n >= 5:
        cut = 1
    kept = xs[cut:n - cut] or xs
    return sum(kept) / len(kept)


def percentile(values, p):
    """p in 0..100, linear between ranks."""
    xs = sorted(values)
    if not xs:
        return 0.0
    if len(xs) == 1:
        return float(xs[0])
    k = (len(xs) - 1) * p / 100
    lo = math.floor(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def mad(values):
    """Median absolute deviation."""
    m = median(values)
    return median([abs(x - m) for x in values])


def mad_z(value, values):
    """Modified z-score (Iglewicz & Hoaglin): 0.6745 (x - median) / MAD. Above 3.5 is an outlier.
    When over half the values are equal (MAD 0), the mean absolute deviation stands in (× 1.2533)."""
    m = median(values)
    d = mad(values)
    if d:
        return 0.6745 * (value - m) / d
    mean_dev = sum(abs(x - m) for x in values) / len(values) if values else 0
    if not mean_dev:
        return 0.0
    return (value - m) / (1.2533 * mean_dev)


def theil_sen(ys):
    """Slope per step of ys (one value per month, in order): the median of the slopes of every pair of points.
    Returns (slope, intercept) with the intercept at step 0. Needs 2 points; fewer gives (0, value)."""
    n = len(ys)
    if n < 2:
        return 0.0, float(ys[0]) if ys else 0.0
    slopes = [(ys[j] - ys[i]) / (j - i) for i in range(n) for j in range(i + 1, n)]
    slope = median(slopes)
    intercept = median([y - slope * i for i, y in enumerate(ys)])
    return slope, intercept


def block_bootstrap(daily, block=7, draws=2000, seed=0):
    """Monthly paces from histories re-drawn in whole weeks (with repeats), one per draw. Same seed, same answer."""
    n = len(daily)
    if not n:
        return []
    blocks = [daily[i:i + block] for i in range(0, n, block)]
    rng = random.Random(seed)
    paces = []
    for _ in range(draws):
        total, days = 0.0, 0
        while days < n:
            b = blocks[rng.randrange(len(blocks))]
            take = b[:n - days]
            total += sum(take)
            days += len(take)
        paces.append(total / n * 30.44)
    return paces


def months_between(start, end):
    """Calendar months from one date to another, with the part month as a fraction (Jan 15 → Mar 1 ≈ 1.5)."""
    return (end.year - start.year) * 12 + (end.month - start.month) + (end.day - start.day) / 30.44


def add_months(d, months):
    """A date `months` (may be a fraction) after d, by days: months × 30.44. None when it is too far to show."""
    from datetime import timedelta
    try:
        return d + timedelta(days=round(months * 30.44))
    except OverflowError:
        return None


def per_year(rate_whole_loan, start, due):
    """A loan's rate for its whole length (10 = 10% on top in all) as a yearly rate, compounded:
    (1 + r) ^ (365 / days) - 1. Loans shorter than a month are counted as a month (a 2-day loan at 1% is not 500%)."""
    days = max((due - start).days, 30) if start and due else 365
    r = (rate_whole_loan or 0) / 100
    if r <= -1:
        return 0.0
    try:
        return ((1 + r) ** (365 / days) - 1) * 100
    except OverflowError:
        return float("inf")
