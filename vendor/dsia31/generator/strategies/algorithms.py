"""Domain-independent exact algorithms for evidence-derived decisions."""
from fractions import Fraction
from itertools import combinations
from datetime import timedelta

def portfolio(options, conflicts, budget, check):
    """Enumerate indivisible selections; constraints are supplied by the caller."""
    results=[]
    for n in range(len(options)+1):
        for chosen in combinations(range(len(options)),n):
            if any(a in chosen and b in chosen for a,b in conflicts):continue
            legs=[v for j in chosen for v in options[j]]
            cost=sum(x["spend"] for x in legs)
            objectives=sum(x["outcomes"] for x in legs)
            issues=(["budget"] if cost>budget else [])+list(check(legs))
            results.append({"options":list(chosen),"legs":legs,"spend":cost,"outcomes":objectives,"feasible":not issues,"rejections":issues})
    return results

def bounded_rate(denominator, known, unresolved, per_item_limit=1):
    if denominator<=0 or known<0 or unresolved<0 or known+unresolved*per_item_limit>denominator:
        raise ValueError("invalid fixed-denominator cohort")
    return Fraction(known*100,denominator),Fraction((known+unresolved*per_item_limit)*100,denominator)

def result_date(start, minimum, daily, lag):
    if minimum<=0 or daily<=0 or lag<0:raise ValueError("invalid experiment schedule")
    days=(minimum+daily-1)//daily
    return days,start+timedelta(days=days+lag)

def union_count_bounds(counts):
    if not counts or any(c<0 for c in counts):raise ValueError("invalid counts")
    return max(counts),sum(counts)
