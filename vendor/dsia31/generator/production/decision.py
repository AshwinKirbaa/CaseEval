"""Draft allocator for divisible inventory with supported booking terms."""

from collections import Counter
from decimal import Decimal
from fractions import Fraction
import re

from clearance import approved_storefront_crop, caption_only_rule, current_limit, signed_media_rule
from feasibility import ARM_QUOTE, QUOTE

UNCONDITIONAL_APPROVALS = frozenset({
    'placement approval for this variant and segment', 'current signed spend clearance for this placement',
    'current approved ceiling for this delivery line', 'approved local backup capacity',
    'signed placement clearance for the current rollout',
})
INDIVISIBLE = re.compile(r'Signed indivisible booking for the next flight: \$(\d+(?:\.\d{1,2})?) total, one market and ad\. '
                         r'This is the full block price, not a per-arm test fee\. Capacity is already included in the quote\. No partial placement\.')
LOCAL_APPROVAL = re.compile(r'Updated operations approval for [^.]+\. Availability is local and cannot be transferred\.')


def indivisible_quote(limits):
    limit, issue = current_limit(limits)
    match = INDIVISIBLE.fullmatch(limit['reason']) if limit and not issue else None
    if match and limit['max_spend_usd'] is not None and cents(match[1]) == cents(limit['max_spend_usd']):
        return cents(match[1])
    return None


def fixed_block(request):
    match = re.search(r'\bcan run one more \$(\d+(?:\.\d{1,2})?) block\b', request['question'], re.I)
    return cents(match[1]) if match else None


def outcome_value(request, ad_id):
    if request['outcome_value_usd']:
        return Fraction(request['outcome_value_usd']) - Fraction(request['incentive_cost_usd'] or '0')
    terms = re.search(
        r'The signed contribution terms published and effective on (\d{4}-\d{2}-\d{2}) are '
        r'((?:\$\d+(?:\.\d{1,2})?(?: per qualifying unit)? for ad_\d+(?: and |, )?)+)'
        r'\. These amounts already reflect returns and offer credits\.', request['question'],
    )
    if not terms or terms[1] > request['as_of']:
        return None
    values = dict((ad, Fraction(amount)) for amount, ad in re.findall(
        r'\$(\d+(?:\.\d{1,2})?)(?: per qualifying unit)? for (ad_\d+)', terms[2]))
    return values.get(ad_id)


def cents(value):
    amount = Decimal(str(value)) * 100
    if not amount.is_finite() or amount != amount.to_integral_value() or amount < 0:
        raise ValueError(f'Invalid nonnegative cent amount: {value}')
    return int(amount)


def latest(rows, **filters):
    matches = (row for row in rows if all(row.get(key) == value for key, value in filters.items()))
    return max(matches, key=lambda row: row['reported_on'], default=None)


def qualifying_report(request, reports):
    if 'latest signed seven-day reconciliation' in request['question'].casefold():
        reports = [row for row in reports if
                   (row.get('measurement_definition') or '').casefold().startswith('signed seven-day reconciliation')]
    return latest(reports, event=request['success_event'], stage='outcome')


def finance_reservation(request, performance, cpa):
    if request['objective'] != 'net_value' or 'reservations are full-budget alternatives' not in request['question'].casefold():
        return None
    limit, issue = current_limit(performance['ad_limits'])
    if not limit or issue or cpa is None:
        return None
    terms = re.fullmatch(r'Signed account finance terms for this full \$([\d.]+) booking\. '
                         r'Contribution is \$([\d.]+) per qualifying order, after merchandise and fulfillment costs '
                         r'and before the per-order incentive\. Use these terms for this reservation only\.', limit['reason'])
    if not terms or limit['max_spend_usd'] is None:
        return None
    price = Fraction(terms[1])
    if cents(terms[1]) != cents(request['budget_usd']) or cents(terms[1]) != cents(limit['max_spend_usd']):
        return None
    if limit['remaining_capacity'] is not None:
        return None
    count = int(price / cpa)
    contribution = Fraction(terms[2])
    incentive = Fraction(request['incentive_cost_usd'] or '0')
    return price, count, contribution, incentive, count * (contribution - incentive) - price, limit['limit_id']


def shared_booking_cap(request):
    question = request['question']
    group = re.search(r'\bshared cap covers (ad_\d+) and (ad_\d+) together\b', question, re.I)
    if not group:
        return None
    terms = [(date, cents(amount)) for date, amount in re.findall(
        r'\bshared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:is|was) \$([\d.]+?)(?=\.\s|[.!?]?$)',
        question, re.I) if date <= request['as_of']]
    if not terms:
        return None
    effective = max(date for date, _ in terms)
    return frozenset(group.groups()), min(amount for date, amount in terms if date == effective), effective


def calculate_metrics(request, performance):
    delivery = performance['delivery']
    outcome = qualifying_report(request, performance['outcome_reports'])
    secondary = latest(performance['secondary_reports'], metric=request['secondary_metric'])
    spend = cents(delivery['spend_usd'])
    count = outcome['count'] if outcome else None
    cpa = Fraction(spend, count * 100) if count and spend else None
    rate = None
    if secondary and secondary['numerator'] is not None and secondary['denominator']:
        rate = Fraction(100 * secondary['numerator'], secondary['denominator'])
    limit = Fraction(request['secondary_limit_pct'])
    comparison = request['secondary_operator']
    meets_limit = None
    if rate is not None and comparison in {'<=', '>='}:
        meets_limit = rate <= limit if comparison == '<=' else rate >= limit
    primary_status = 'confirmed' if cpa is not None else 'unavailable'
    if outcome and count is None and outcome['settles_on'] and outcome['settles_on'] > request['as_of']:
        primary_status = 'pending'
    secondary_status = 'confirmed' if rate is not None else 'unavailable'
    if secondary and rate is None and secondary['settles_on'] and secondary['settles_on'] > request['as_of']:
        secondary_status = 'pending'
    entry = {
        'ad_variant_id': delivery['ad_id'], 'scope': {'scope_id': delivery['scope_id']},
        'primary': {'name': 'cost_per_outcome', 'value': float(cpa) if cpa is not None else None,
                    'unit': 'USD', 'status': primary_status},
        'secondary': {'name': request['secondary_metric'], 'value': float(rate) if rate is not None else None,
                      'unit': 'percent', 'status': secondary_status, 'operator': comparison,
                      'limit': float(limit), 'meets_limit': meets_limit},
    }
    source_ids = [row['report_id'] for row in (outcome, secondary) if row]
    return cpa, meets_limit, entry, source_ids


def approved_cap(limits, cpa, verified_limits=()):
    """Return the applicable spend cap, or defer ambiguous signed terms."""
    limit, issue = current_limit(limits)
    if not limit:
        return None, issue
    if limit['max_spend_usd'] == 0 or limit['remaining_capacity'] == 0:
        return 0, None
    if limit['max_spend_usd'] is None:
        return None, 'no approved dollar cap for this capacity limit'
    reason = limit['reason'].strip().rstrip('.')
    amounts = (
        r'.+ operations cleared up to \$([\d.]+) of additional spend for this placement and variant',
        r'The available stock supports only \$([\d.]+) of additional spend for this version in the scope',
        r'The dealer can support \$([\d.]+) of additional spend in this window',
    )
    cap = cents(limit['max_spend_usd'])
    verified_visual = limit.get('limit_id') in verified_limits and (
        signed_media_rule(limit['reason']) is not None or approved_storefront_crop(limit['reason']) is not None
        or caption_only_rule(limit['reason']))
    match = next((result for pattern in amounts if (result := re.fullmatch(pattern, reason, re.IGNORECASE))), None)
    explicit_clearance = re.fullmatch(r'Signed .+ rollout clearance for the [\w-]+ ad', reason, re.IGNORECASE)
    recognized_quote = QUOTE.fullmatch(reason + '.') or ARM_QUOTE.fullmatch(reason + '.')
    if (not verified_visual and not explicit_clearance and reason.casefold() not in UNCONDITIONAL_APPROVALS
            and not LOCAL_APPROVAL.fullmatch(limit['reason']) and indivisible_quote(limits) is None
            and not recognized_quote and (not match or cents(match.group(1)) != cap)):
        return None, 'effective ad-specific booking terms need validation'
    if limit['remaining_capacity'] is not None:
        cap = min(cap, int(cpa * 100 * limit['remaining_capacity']))
    return cap, None


def objective_rank(request, cpa, entry, performance):
    objective = request['objective']
    if objective == 'cost_per_outcome':
        return cpa
    report = qualifying_report(request, performance['outcome_reports'])
    count = report['count'] if report else None
    item = entry['primary']
    item['name'] = objective
    if objective == 'max_confirmed_outcomes':
        item['unit'] = 'count'
        item['value'] = count
        if count is not None:
            item['status'] = 'confirmed'
        return cpa
    item['value'] = None
    item['status'] = 'unavailable'
    finance = finance_reservation(request, performance, cpa)
    if finance:
        net = finance[4]
        item.update(value=float(net), status='projected')
        return -net if net > 0 else None
    value = outcome_value(request, performance['delivery']['ad_id']) if objective == 'net_value' else None
    if value is None or cpa is None:
        return None
    spend = Fraction(cents(performance['delivery']['spend_usd']), 100)
    net = value * count - spend
    item.update(value=float(net), status='confirmed')
    return -net / spend if net > 0 else None


def draft_allocation(evidence):
    request = evidence.request
    budget = cents(request['budget_usd'])
    block = fixed_block(request)
    if 'reservations are full-budget alternatives' in request['question'].casefold():
        block = budget
    quoted_blocks = request['objective'] == 'max_confirmed_outcomes' and 'No partial blocks.' in request['question']
    unresolved = ['Development draft. Request-specific booking terms, creative clearance, and comparisons require review.']
    minimum_match = re.search(r'Require at least (\d+) confirmed outcomes before funding an unproven option', request['question'], re.I)
    minimum = int(minimum_match[1]) if minimum_match else None
    pairs = Counter((row['scope_id'], row['ad_id']) for row in evidence.deliveries.values())
    scope_balance, candidates, metrics = {}, [], []
    for delivery_id, delivery in evidence.deliveries.items():
        scope_id, ad_id = delivery['scope_id'], delivery['ad_id']
        performance = evidence.get_performance(delivery_id)
        scope = performance['scope']
        if not scope['eligible']:
            continue
        if pairs[scope_id, ad_id] != 1:
            unresolved.append(f'{ad_id} in {scope_id}: multiple deliveries require a comparability check.')
            continue
        cpa, passes, entry, sources = calculate_metrics(request, performance)
        rank = objective_rank(request, cpa, entry, performance)
        quote = indivisible_quote(performance['ad_limits'])
        if quoted_blocks and quote and cpa is not None:
            projected = int(Fraction(quote, 100) / cpa)
            entry['primary'].update(value=projected, status='projected')
            rank = -projected
        metrics.append(entry)
        if cpa is None or rank is None or passes is not True:
            continue
        if minimum is not None and qualifying_report(request, performance['outcome_reports'])['count'] < minimum:
            unresolved.append(f'{ad_id}: confirmed outcomes below required minimum {minimum}.')
            continue
        creative = evidence.get_creative(delivery_id).get('creative', {})
        if creative.get('ad_source') != 'campaign':
            continue
        clearances = {limit: source for (current_delivery, limit), source in evidence.media_clearances.items()
                      if current_delivery == delivery_id}
        cap, issue = approved_cap(performance['ad_limits'], cpa, clearances)
        finance = finance_reservation(request, performance, cpa)
        if finance:
            cap, issue = budget, None
        if issue:
            unresolved.append(f'{ad_id} in {scope_id}: {issue}.')
            continue
        scope_balance[scope_id] = cents(scope['max_spend_usd']) if scope['max_spend_usd'] is not None else budget
        if quote and not quoted_blocks:
            unresolved.append(f'{ad_id} in {scope_id}: indivisible terms require a supported objective.')
            continue
        if quoted_blocks:
            if not quote or quote > min(budget, scope_balance[scope_id], cap):
                continue
        candidates.append((rank, scope_id, ad_id, delivery_id, sources, cap, list(clearances.values()), quote))

    remaining, allocations = budget, []
    shared = shared_booking_cap(request)
    shared_remaining = shared[1] if shared else None
    for _, scope_id, ad_id, delivery_id, sources, cap, media_sources, quote in sorted(candidates):
        allocation = min(remaining, scope_balance[scope_id], cap if cap is not None else budget)
        shared_member = bool(shared and ad_id in shared[0])
        if shared_member:
            allocation = min(allocation, shared_remaining)
        if block is not None:
            allocation = block if allocation >= block and not allocations else 0
        if quoted_blocks:
            allocation = quote if not allocations and allocation >= quote else 0
        if allocation:
            allocations.append({'ad_variant_id': ad_id, 'scope': {'scope_id': scope_id}, 'allocation_usd': allocation / 100,
                                'delivery_id': delivery_id, 'report_ids': sources, 'media_source_ids': media_sources})
            remaining -= allocation
            scope_balance[scope_id] -= allocation
            if shared_member:
                shared_remaining -= allocation
    return {'allocations': allocations, 'unallocated_budget_usd': remaining / 100,
            'decision_metrics': metrics, 'unresolved': unresolved}
