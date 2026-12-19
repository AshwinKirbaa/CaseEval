"""Deterministic evaluation of a supported approved two-slot quote format."""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal


QUOTE = re.compile(
    r'Both slots attach to this general PDF version and share the same US population rules\. '
    r'Start (?P<start>[A-Za-z]+ \d{1,2}) and allow (?P<lag>one|two|three|\d+) more days? after delivery for confirmed download and failure reports\. '
    r'Standard costs \$(?P<standard_cost>\d+(?:\.\d{1,2})?) total, needs (?P<standard_min>\d+) assigned users per arm, '
    r'has (?P<standard_capacity>\d+) available per arm in total, and delivers (?P<standard_rate>\d+) per arm per day\. '
    r'Accelerated costs \$(?P<accelerated_cost>\d+(?:\.\d{1,2})?) total, needs (?P<accelerated_min>\d+) per arm, '
    r'can deliver (?P<accelerated_rate>\d+) per arm per day, and has (?P<accelerated_capacity>\d+) approved unique users per arm in total for the entire slot\. '
    r'The slots are mutually exclusive and the minimums apply to both arms\. '
    r'Compute the result date by adding full delivery days and then full review days to the start date\. The start date is day zero\.'
)

ARM_QUOTE = re.compile(
    r'Signed placement clearance for the current rollout\. The separate [^.]+ test slot is (?P<start>[A-Za-z]+ \d{1,2})\. '
    r'The agreed media floor is \$(?P<arm>\d+(?:\.\d{1,2})?) for each arm and the experiment readout setup is \$(?P<fee>\d+(?:\.\d{1,2})?) once\. '
    r'Each arm must book (?P<minimum>\d+) distinct eligible recipients, with (?P<capacity>\d+) available per arm in total '
    r'and (?P<daily>\d+) assigned per arm per day\. Allow (?P<lag>one|two|three|\d+) days? after delivery for fulfillment and eligibility reports\. '
    r'Compute the result date by adding full delivery days and then full review days to the start date\. The start date is day zero\.'
)


def approved_slots(reason, year):
    single = ARM_QUOTE.fullmatch(reason)
    if single:
        minimum, capacity, daily = (int(single[field]) for field in ('minimum', 'capacity', 'daily'))
        if not minimum or not daily:
            return []
        start = datetime.strptime(f'{single["start"]} {year}', '%B %d %Y').date()
        lag = int({'one': 1, 'two': 2, 'three': 3}.get(single['lag'], single['lag']))
        return [{'name': 'signed slot', 'cost': Decimal(single['arm']) * 2 + Decimal(single['fee']),
                 'arm_cost': Decimal(single['arm']), 'setup_fee': Decimal(single['fee']),
                 'minimum': minimum, 'capacity': capacity, 'daily': daily, 'start': start, 'lag': lag}]
    match = QUOTE.fullmatch(reason)
    if not match:
        return []
    start = datetime.strptime(f'{match["start"]} {year}', '%B %d %Y').date()
    lag = int({'one': 1, 'two': 2, 'three': 3}.get(match['lag'], match['lag']))
    slots = []
    for name in ('standard', 'accelerated'):
        minimum, capacity, daily = (int(match[f'{name}_{field}']) for field in ('min', 'capacity', 'rate'))
        if not minimum or not daily:
            return []
        slots.append({'name': name, 'cost': Decimal(match[f'{name}_cost']), 'minimum': minimum,
                      'capacity': capacity, 'daily': daily, 'start': start, 'lag': lag})
    return slots


def assess_slots(slots, deadline, balance, as_of):
    deadline, as_of = date.fromisoformat(deadline), date.fromisoformat(as_of)
    balance = Decimal(str(balance))
    results = []
    for slot in slots:
        minimum, daily = slot['minimum'], slot['daily']
        start = slot['start']
        delivery_days = (minimum + daily - 1) // daily
        earliest = start + timedelta(days=delivery_days + slot['lag'])
        usable_days = max(0, (deadline - start).days - slot['lag']) if start >= as_of else 0
        samples = min(slot['capacity'], usable_days * daily)
        fits_budget = slot['cost'] <= balance
        fits_roster = slot['capacity'] >= minimum
        fits_deadline = earliest <= deadline and start >= as_of
        results.append({**slot, 'earliest': earliest, 'samples': samples, 'delivery_days': delivery_days, 'fits_budget': fits_budget,
                        'fits_roster': fits_roster, 'fits_deadline': fits_deadline,
                        'eligible': fits_budget and fits_roster and fits_deadline})
    return results
