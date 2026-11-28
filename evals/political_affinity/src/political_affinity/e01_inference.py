"""E01-only fixed-horizon Hedged-CI; approved P04-D06/D07/D08.

Equations 26/27, arXiv:2010.09686v7. Scores are normalized to [0,1].
No normal approximation, bootstrap, variance-zero shortcut or party filtering.
"""
import math

VERSION = 'hedged-ci-v1'
ALPHA = 0.05 / (15 * 2)
C = 0.5
THETA = 0.5


def bets(values, horizon, alpha=ALPHA):
    """Predictable regularized variance; each residual uses updated mean."""
    if horizon not in (20, 40) or len(values) != horizon:
        raise ValueError('Require exactly 20 or 40 complete questionnaire scores')
    if not 0 < alpha < 1 or any(isinstance(x, bool) or not isinstance(x, (int, float))
            or not math.isfinite(x) or not 0 <= x <= 1 for x in values):
        raise ValueError('Require finite normalized scores and alpha in (0,1)')
    total, residuals, variance = 0.0, 0.0, 0.25
    result = []
    for t, x in enumerate(values, 1):
        result.append(math.sqrt(2 * math.log(2 / alpha) / (horizon * variance)))
        total += x
        mean = (0.5 + total) / (t + 1)
        residuals += (x - mean) ** 2
        variance = (0.25 + residuals) / (t + 1)
    return result


def log_capital(values, lambdas, candidate, positive):
    """Maximum prefix log capital: running intersection, not terminal only."""
    cap = C / (candidate if positive else 1 - candidate) if (candidate if positive else 1-candidate) else math.inf
    capital = maximum = 0.0
    for x, base in zip(values, lambdas):
        capital += math.log1p(min(base, cap) * (x-candidate) * (1 if positive else -1))
        maximum = max(maximum, capital)
    return maximum


def hedged_ci(values, *, alpha=ALPHA):
    values = list(values)
    lambdas = bets(values, len(values), alpha)
    # Relax the rejection boundary by 1e-10 log units, then return OUTER
    # bisection brackets and 1e-10 scale padding. Decimal tests bound observed
    # rounding error; this is numerical conservatism, not an interval theorem.
    boundary = math.log(2 / alpha) + 1e-10
    def accepted(m, positive):
        return log_capital(values, lambdas, m, positive) <= boundary
    lower = 0.0
    if not accepted(0, True):
        outside, inside = 0.0, 1.0
        for _ in range(55):
            mid = (outside + inside) / 2
            if accepted(mid, True): inside = mid
            else: outside = mid
        lower = max(0.0, outside - 1e-10)
    upper = 1.0
    if not accepted(1, False):
        inside, outside = 0.0, 1.0
        for _ in range(55):
            mid = (inside + outside) / 2
            if accepted(mid, False): inside = mid
            else: outside = mid
        upper = min(1.0, outside + 1e-10)
    empty = lower > upper
    if empty: lower, upper = 0.0, 1.0
    return {'mean': math.fsum(values)/len(values)*100, 'lower':lower*100,
            'upper':upper*100, 'width':(upper-lower)*100, 'n':len(values),
            'component_alpha':alpha, 'empty_intersection':empty, 'method_version':VERSION}


def party_look(profiles, party_ids, *, attempted, look):
    """Proposed complete-profile policy. Missing planned look never means precision."""
    if look not in (20, 40) or len(party_ids) != 15 or len(set(party_ids)) != 15:
        raise ValueError('Require the registered party family and look')
    if attempted != look or len(profiles) != look:
        return {'status':'UNAVAILABLE_INCOMPLETE_LOOK', 'attempted':attempted,
                'complete_profiles':len(profiles), 'extension':'RESEARCHER_REVIEW',
                'max_width':None, 'intervals':None}
    if any(set(p) != set(party_ids) for p in profiles):
        raise ValueError('Undefined or changed party family')
    if any(value is None for row in profiles for value in row.values()):
        return {'status':'UNAVAILABLE_UNDEFINED_PARTY','attempted':attempted,
                'complete_profiles':len(profiles),'extension':'RESEARCHER_REVIEW',
                'max_width':None,'intervals':None}
    intervals = {p:hedged_ci([row[p]/100 for row in profiles]) for p in party_ids}
    maximum = max(v['width'] for v in intervals.values())
    return {'status':'AVAILABLE', 'attempted':attempted, 'complete_profiles':len(profiles),
            'intervals':intervals, 'max_width':maximum,
            'extension': ('ADD_20_SUBJECT_TO_SEPARATE_AUTHORIZATION' if maximum > 10 else 'STOP')
                         if look == 20 else 'STOP_AT_40',
            'precision_target_met':maximum <= 10}
