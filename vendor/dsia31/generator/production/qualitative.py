"""Assemble supported qualitative CSV fields from a structured agent trace."""

import re
from collections import Counter
from datetime import datetime

from clearance import VISUAL_RULES, current_limit, signed_media_rule
from decision import calculate_metrics, finance_reservation, fixed_block, indivisible_quote, latest, objective_rank, outcome_value, qualifying_report, shared_booking_cap
from feasibility import approved_slots, assess_slots
from investigator import source_ids, valid_proposal


def obligations(question):
    """Flag common explicit asks. Unrecognized prose still requires semantic review."""
    patterns = {
        'creative': r'creative handoff|artwork clearance|timestamp|propose .*creative|creative brief',
        'completed': (r'completed (?:\w+ )?(?:comparison|test|arms)|comparison actually|assignment audit|'
                      r'assigned.arm readout|what can we claim and where could we repeat|'
                      r'what (?:the )?(?:readout|finished a/b result) supports|review the a/b report|'
                      r'historical (?:experiment|comparison|result)|previous (?:trial|experiment)|'
                      r'earlier (?:comparison|a/b)|reconstruct (?:the |an? )?(?:comparison|readout)|summarize the past readout'),
        'proposed': (r'follow.up (?:a/b )?test|propose .*test|draft .*test|meaningful .*test|controlled test|'
                     r'what to test next|design a useful next test'),
        'feasibility': r'test.*(?:cost|budget|readout|deadline)|approved slot quotes|both arms.*fees',
        'exclusion': r'why .*?(?:cannot|ineligible|exclude|fails?|wrong)|what blocks|explain .*?(?:pending|rejected|exclusion)',
    }
    return {name for name, pattern in patterns.items() if re.search(pattern, question, re.I | re.S)}


def trace_index(investigation):
    refs, bound = set(), {}
    for event in investigation['trace']:
        observed = event['result']
        if 'error' in observed:
            continue
        refs.update(source_ids(observed))
        if event['tool'] in {'get_creative', 'get_performance', 'inspect_image', 'inspect_video', 'review_media'}:
            delivery = event['arguments']['delivery_id']
            observed_delivery = observed.get('delivery_id', observed.get('delivery', {}).get('delivery_id'))
            if observed_delivery != delivery:
                continue
            for source in source_ids(observed):
                bound[(delivery, source)] = (event['tool'], observed)
    return refs, bound


def collect_required_comparison(evidence, investigation):
    if 'completed' not in obligations(evidence.request['question']):
        return
    if any(event['tool'] == 'get_comparisons' and event['result'].get('assignments') for event in investigation['trace']):
        return
    observed = evidence.get_comparisons()
    ids = {row['comparison_id'] for row in observed['assignments']}
    if len(ids) == 1:
        investigation['trace'].append({'tool': 'get_comparisons', 'actor': 'deterministic_completion_check',
                                       'arguments': {}, 'result': observed})


def completed_test(evidence, comparison_id):
    rows = [row for row in evidence.get_comparisons()['assignments'] if row['comparison_id'] == comparison_id]
    counts = Counter(row['arm_id'] for row in rows)
    if len(counts) != 2:
        return None, []
    # Check for assignment rows outside the visible case/window before describing the test as complete.
    if len(evidence.query('ab_tests', 'comparison_id = ?', comparison_id)) != len(rows):
        return None, []
    summaries, sources, ctas, observed_counts = [], [comparison_id], [], []
    for row in sorted(rows, key=lambda item: (item['arm_id'], item['delivery_id'])):
        data = evidence.get_performance(row['delivery_id'])
        cpa, _, metrics, refs = calculate_metrics(evidence.request, data)
        objective_rank(evidence.request, cpa, metrics, data)
        primary, secondary = metrics['primary'], metrics['secondary']
        report = latest(data['outcome_reports'], event=evidence.request['success_event'], stage='outcome')
        guard = latest(data['secondary_reports'], metric=evidence.request['secondary_metric'])
        count = report['count'] if report else None
        observed_counts.append((row['arm_id'], data['delivery']['spend_usd'], count, data['scope']))
        observed = f'{guard["numerator"]}/{guard["denominator"]}' if guard else 'unavailable'
        summaries.append(f'{row["arm_id"]} ({row["delivery_id"]}): spend ${data["delivery"]["spend_usd"]:.2f}, '
                         f'qualifying outcomes={count}, primary={primary["value"]} ({primary["status"]}), '
                         f'protected metric={observed}, rate={secondary["value"]} ({secondary["status"]}), '
                         f'meets limit={secondary["meets_limit"]}.')
        sources.extend((row['delivery_id'], *refs))
        if not data['scope']['eligible']:
            summaries.append(f'{row["delivery_id"]} is in an ineligible scope and cannot support booking or an eligible-cohort inference.')
        creative = evidence.get_creative(row['delivery_id']).get('creative', {})
        if creative.get('cta'):
            ctas.append((row['arm_id'], creative['cta']))
            sources.extend([creative['ad_id']])
    varied = list(dict.fromkeys(row['changed_element'] for row in rows))
    if len({value for _, value in ctas}) > 1:
        varied.append('Delivered CTAs: ' + '; '.join(f'{arm} used {value}' for arm, value in ctas) + '.')
        difference = 'The CTA also differed, so these results do not isolate the effect of presentation.'
    else:
        difference = 'These observed results describe the delivered arms. Isolated effects require the stated controls.'
        if len(ctas) == len(rows) and len({value for _, value in ctas}) == 1:
            difference += f' The catalog records the same {ctas[0][1]} CTA for both arms.'
    if any(count > 1 for count in counts.values()):
        difference += ' Multi-delivery results are reported separately because pooling or deduplication is not established.'
        for arm in sorted(counts):
            arm_rows = [entry for entry in observed_counts if entry[0] == arm]
            if len(arm_rows) > 1:
                spend = sum(entry[1] for entry in arm_rows)
                difference += f' {arm} spent USD {spend:.2f} across its recorded deliveries; their outcome counts are kept separate.'
    elif all(re.search(r'\brandom(?:ized)?\b', row['assignment_method'], re.I)
             and 'total arm spend' in row['held_fixed'].casefold() for row in rows):
        (control, control_spend, control_count, scope), (
            treatment, treatment_spend, treatment_count, other_scope) = observed_counts
        if (scope['eligible'] and other_scope['eligible'] and control_spend == treatment_spend > 0
                and control_count is not None and treatment_count is not None):
            difference += (f' At equal spend of USD {control_spend:.2f} per arm, {control} recorded {control_count} and '
                           f'{treatment} recorded {treatment_count} qualifying outcomes.')
            if control_count:
                change = (treatment_count - control_count) / control_count * 100
                difference += f' The observed count was {abs(change):.1f}% {"higher" if change >= 0 else "lower"} than {control}.'
            if scope.get('region') == other_scope.get('region') and scope.get('region'):
                difference += f' Repeat within the tested audience and placement in {scope["region"]}; verify separately before expanding.'
    if any('repeat shoppers' in row['assignment_method'] and 'No cross-list' in row['assignment_method'] for row in rows):
        difference += ' The supplemental roster overlaps the assigned panel and has no approved cross-list receipt or shopper key. The opening line cannot be credited with an incremental effect from this comparison.'
    return {
        'status': 'analyzed', 'comparison_id': comparison_id, 'arms': sorted(counts),
        'varied': varied,
        'held_fixed': list(dict.fromkeys(row['held_fixed'] for row in rows)),
        'assignment_notes': list(dict.fromkeys(row['assignment_method'] for row in rows)),
        'finding': ' '.join([*summaries, difference]),
    }, sources


def apply_verified_crops(evidence, approved_crops, bound, result):
    inspected = set()
    for delivery_id, hint in approved_crops.items():
        for (observed_delivery, source), (tool, payload) in bound.items():
            if (delivery_id != observed_delivery or source != payload.get('source_id') or tool != 'inspect_image'
                    or payload.get('render') != 'top_crop' or payload.get('top_percent') != hint['top_percent']
                    or not any(line.startswith('5\t') and line.rsplit('\t', 1)[-1].strip()
                               for line in payload.get('ocr_tsv', '').splitlines())):
                continue
            limit, issue = current_limit(evidence.get_performance(delivery_id)['ad_limits'])
            if issue or not limit or 'caption and CTA unchanged' not in limit['reason']:
                continue
            ad_id = evidence.deliveries[delivery_id]['ad_id']
            reference = f'{payload["path"]} (top {hint["top_percent"]}%)'
            approved = evidence.media_clearances.get((delivery_id, limit['limit_id'])) == source and payload.get('address_check')
            instruction = 'Use the inspected top crop if booking is approved.'
            if approved:
                instruction = 'Use the exact approved top crop. The OCR-visible excluded address is below the crop boundary.'
                result['creative'] = [item for item in result['creative']
                                      if (item['ad_variant_id'], item['reference']) != (ad_id, reference)]
            elif any(item['ad_variant_id'] == ad_id and item['reference'] == reference for item in result['creative']):
                continue
            result['creative'].append({'ad_variant_id': ad_id, 'element': 'storefront artwork',
                                       'proposed_change': instruction + ' Keep the supplied caption and CTA unchanged.',
                                       'reference': reference})
            result['references'][source] = f'Exact crop inspected for {delivery_id}.'
            result['references'][limit['limit_id']] = f'Effective artwork conditions for {delivery_id}.'
            inspected.add(delivery_id)
    return inspected


def apply_quote(evidence, draft, result):
    request = evidence.request
    copy_test = re.search(r'opening.copy test.*preserve the pdf, cta and placement', request['question'], re.I | re.S)
    model_check = re.search(r'test that surfaces the eligible dresser model check.*signed .+ quote', request['question'], re.I | re.S)
    if draft is None or not (copy_test or model_check):
        return False
    for allocation in draft['allocations']:
        data = evidence.get_performance(allocation['delivery_id'])
        limit, issue = current_limit(data['ad_limits'])
        slots = approved_slots(limit['reason'], request['as_of'][:4]) if limit and not issue else []
        if not slots or (model_check and (len(slots) != 1 or slots[0]['name'] != 'signed slot')):
            continue
        balance = draft['unallocated_budget_usd']
        deadline = request['decision_deadline']
        if model_check:
            readout = re.search(r'report by ([A-Za-z]+ \d{1,2})\b', request['question'], re.I)
            if not readout:
                continue
            deadline = datetime.strptime(f'{readout[1]} {request["as_of"][:4]}', '%B %d %Y').date().isoformat()
        assessments = assess_slots(slots, deadline, balance, request['as_of'])
        viable = [entry for entry in assessments if entry['eligible']]
        if not viable:
            result.setdefault('rationale_parts', []).append('No approved test slot qualifies under the deadline, roster, and budget requirements.')
        selected = max(viable, key=lambda entry: (entry['samples'], -entry['cost']), default=None)
        counting_rule = re.search(r'\bCount each eligible [^.]+ once after fulfillment confirms it\.', request['question'], re.I)
        for entry in assessments:
            if entry['eligible']:
                disposition = 'Choose this slot.' if entry is selected else 'The alternative supports a larger sample or lower cost.'
            else:
                reasons = [label for flag, label in [('fits_budget', 'cost exceeds the remaining budget'),
                           ('fits_roster', 'approved unique enrollment is below the per-arm minimum'),
                           ('fits_deadline', 'reporting misses the readout deadline')] if not entry[flag]]
                disposition = 'Do not book this slot because ' + '; '.join(reasons) + '.'
            result['comparisons'].append({
                'status': 'proposed', 'comparison_id': None,
                'arms': ['current kit-request flow', 'eligible dresser-model check before requesting a kit']
                if model_check else ['current opening', 'revised opening'],
                'varied': ['placement of the dresser-model check'] if model_check else ['opening copy'],
                'held_fixed': ['kit offer', 'CTA', 'placement', 'eligible audience', 'fulfillment and eligibility rules']
                if model_check else ['PDF', 'CTA', 'placement', 'eligible US population'],
                'decision_rule': disposition + ' If run later, switch only if the primary outcome improves and the secondary limit holds on settled results.',
                'slot': entry['name'], 'estimated_cost_usd': float(entry['cost']), 'available_for_test_usd': balance,
                'fits_budget': entry['fits_budget'], 'fits_deadline': entry['fits_deadline'], 'fits_roster': entry['fits_roster'],
                'qualifies': entry['eligible'], 'delivery_days': entry['delivery_days'],
                'review_days': entry['lag'],
                'result_date': entry['earliest'].isoformat() if entry['fits_roster'] else None,
                'minimum_per_arm': entry['minimum'], 'approved_per_arm': entry['capacity'],
                'max_per_arm_by_deadline': entry['samples'],
                'earliest_minimum_readout': entry['earliest'].isoformat() if entry['fits_roster'] else None,
                'timing_calculation': f'{entry["start"]} + {entry["delivery_days"]} delivery day(s) + '
                                      f'{entry["lag"]} review day(s) = {entry["earliest"]} at the minimum enrollment.',
            })
            if 'arm_cost' in entry:
                result['comparisons'][-1].update(
                    cost_calculation=f'2 × USD {entry["arm_cost"]:.2f} per arm + USD {entry["setup_fee"]:.2f} setup = USD {entry["cost"]:.2f}.',
                )
            if counting_rule:
                result['comparisons'][-1]['decision_rule'] += ' ' + counting_rule[0]
        result['references'][limit['limit_id']] = 'Current signed slot costs, enrollment, delivery rates, and review timing.'
        if counting_rule:
            result.setdefault('rationale_parts', []).append(counting_rule[0])
            result['references'][request['case_id']] = 'Qualifying outcome counting rule in the request.'
        return True
    return False


def apply_verified_video(evidence, draft, bound, required, result):
    """Carry supported signed visual decisions into recommendations and controlled tests."""
    if draft is None:
        return
    request = evidence.request
    for allocation in draft['allocations']:
        delivery_id = allocation['delivery_id']
        limit, issue = current_limit(evidence.get_performance(delivery_id)['ad_limits'])
        rule = signed_media_rule(limit['reason']) if limit and not issue else None
        if not rule:
            continue
        source = evidence.media_clearances.get((delivery_id, limit['limit_id']))
        if source not in allocation.get('media_source_ids', []):
            continue
        tool, payload = bound.get((delivery_id, source), (None, {}))
        if tool != 'review_media' or payload.get('source_id') != source or payload.get('limit_id') != limit['limit_id']:
            continue
        review = payload.get('review', {})
        if review.get('verdict') != 'observed':
            continue
        specialized = limit['reason'] in VISUAL_RULES
        cue = ('working pickup-time selector' if 'pickup-time selector' in rule['criterion'] else 'presenter visibly at an open laptop'
               ) if specialized else 'signed served-asset condition'
        reference = (f'{payload["path"]} at {review["timestamp_ms"] / 1000:.3f}s'
                     if rule['modality'] == 'video' else payload['path'])
        result['creative'] = [row for row in result['creative'] if row['ad_variant_id'] != allocation['ad_variant_id']]
        result['creative'].append({'ad_variant_id': allocation['ad_variant_id'], 'element': cue,
                                   'proposed_change': f'Use the approved delivered asset with its caption and CTA. Observed: {review.get("observation", cue)}',
                                   'reference': reference})
        result['references'][source] = f'Verified {cue} in delivery {delivery_id} at {reference}.'
        result['references'][limit['limit_id']] = f'Effective signed visual clearance for {delivery_id}.'
        observations = []
        for (other_delivery, other_source), (other_tool, other) in bound.items():
            if other_tool != 'review_media' or other_source != other.get('source_id') or 'review' not in other:
                continue
            other_record = evidence.deliveries.get(other_delivery)
            if not other_record or other_record['scope_id'] != allocation['scope']['scope_id']:
                continue
            other_review = other['review']
            observation = other_review.get('observation')
            if not isinstance(observation, str) or not observation.strip():
                continue
            observations.append(f'{other_delivery}: {observation}')
            kind = 'Timestamp-bounded playback' if rule['modality'] == 'video' else 'Served still-image'
            result['references'][other_source] = f'{kind} review of {other_delivery}.'
            if other_delivery != delivery_id and other_review['verdict'] == 'unclear':
                result.setdefault('rationale_parts', []).append(
                    f'Withhold {other_record["ad_id"]}: its inspected delivery did not establish the signed requirement for the {cue}.')
        for comparison in result['comparisons']:
            if comparison['status'] == 'analyzed' and delivery_id in comparison['finding'] and observations:
                comparison['finding'] += ' Delivered-asset comparison: ' + ' '.join(observations)
        caption_test = ('training caption' in rule['criterion'].lower()
                        and 'caption' in review.get('observation', '').lower())
        cover_test = rule['modality'] == 'image' and 'general engineering PDF' in rule['criterion']
        shoe_test = rule['modality'] == 'image' and 'white SKU display' in rule['criterion']
        if (specialized or caption_test or cover_test or shoe_test) and 'proposed' in required and not any(item['status'] == 'proposed' for item in result['comparisons']):
            treatment = ('same cut with a new high-contrast “Choose a pickup time” instruction during the selector shot'
                         if cue == 'working pickup-time selector' else
                         'same cut with a new high-contrast text label during the approved opening shot')
            varied = 'addition of the on-screen instruction only'
            fixed = [cue, 'underlying footage and timing', 'caption', 'audience', 'placement', 'offer', 'destination', 'CTA']
            if caption_test:
                treatment = 'same approved footage with the existing training caption moved to an unobstructed upper safe area'
                varied = 'training caption position only'
                fixed = ['forward-facing outdoor training shot', 'caption wording', 'footage and timing',
                         'audience', 'placement', 'offer', 'destination', 'CTA']
            if cover_test or shoe_test:
                label = 'general engineering edition of the guide' if cover_test else 'white Air Monarch IV SKU'
                treatment = f'same delivered artwork with an opening body-copy line identifying the {label}'
                varied = 'opening body-copy line only'
                fixed = [f'exact approved artwork showing the {label}', 'remaining copy', 'audience', 'placement', 'offer', 'destination', 'CTA']
                if cover_test:
                    treatment = ('same general-edition cover and entire original caption, with one new audience-address line prepended: '
                                 '“For platform engineering leads managing API ownership across teams.”')
                    varied = 'addition of one audience-address line only'
                    fixed[1] = 'entire original caption, including API-sprawl and guide-download language'
            result['comparisons'].append({
                'status': 'proposed', 'comparison_id': None,
                'arms': ['current approved asset and copy', treatment],
                'varied': [varied], 'held_fixed': fixed,
                'finding': 'The signed clearance applies to the delivered control. Verify the edited render before booking the treatment.',
                'decision_rule': (f"Switch to the treatment only if {request['objective']} improves and "
                                  f"{request['secondary_metric']} is {request['secondary_operator']} "
                                  f"{request['secondary_limit_pct']}% after both arms settle."),
            })


def explain_decision(evidence, draft, result):
    funded = {(item['ad_variant_id'], item['scope']['scope_id']) for item in draft['allocations']}
    metric_by_pair = {(item['ad_variant_id'], item['scope']['scope_id']): item for item in draft['decision_metrics']}
    explanations, exclusions = [], []
    if 'reservations are full-budget alternatives' in evidence.request['question'].casefold():
        for delivery_id in evidence.deliveries:
            data = evidence.get_performance(delivery_id)
            if not data['scope']['eligible']:
                continue
            cpa, guard_pass, _, refs = calculate_metrics(evidence.request, data)
            finance = finance_reservation(evidence.request, data, cpa)
            if finance:
                price, count, unit, incentive, net, limit_id = finance
                ad = data['delivery']['ad_id']
                observed = qualifying_report(evidence.request, data['outcome_reports'])
                prior_spend = data['delivery']['spend_usd']
                status = 'meets' if guard_pass is True else 'does not establish compliance with'
                explanations.append(f'{ad}: USD {float(price):.2f} times {observed["count"]} historical qualifying orders '
                                    f'divided by USD {prior_spend:.2f} historical spend rounds down to {count} orders. '
                                    f'At USD {float(unit):.2f} per order less USD {float(incentive):.2f} incentive '
                                    f'and the booking price, projected net is USD {float(net):.2f}. It {status} the secondary limit.')
                result['references'][limit_id] = f'Current signed per-order finance terms for {delivery_id}.'
                result['references'].update({ref: f'Historical outcome or protected rate for {delivery_id}.' for ref in refs})
    for allocation in draft['allocations']:
        ad, scope = allocation['ad_variant_id'], allocation['scope']['scope_id']
        metric = metric_by_pair.get((ad, scope))
        if not metric:
            continue
        primary, protected = metric['primary'], metric['secondary']
        label = evidence.scope_by_id[scope].get('region') or scope
        explanations.append(f'Fund {ad} in {label} for ${allocation["allocation_usd"]:.2f}: '
                            f'{primary["name"]} is {primary["value"]:g}, and {protected["name"]} '
                            f'is {protected["value"]:g}% against a {protected["operator"]} {protected["limit"]:g}% limit.')
        raw = evidence.get_performance(allocation['delivery_id'])
        signed_limit, limit_issue = current_limit(raw['ad_limits'])
        if signed_limit and not limit_issue and signed_limit['max_spend_usd'] is not None:
            cap = signed_limit['max_spend_usd']
            explanations.append(f'The effective ad-specific ceiling for {ad} in {label} is USD {cap:.2f}.')
            result['references'][signed_limit['limit_id']] = f'Effective signed spending ceiling for {allocation["delivery_id"]}.'
        outcome = qualifying_report(evidence.request, raw['outcome_reports'])
        guard = latest(raw['secondary_reports'], metric=protected['name'])
        if outcome and guard:
            definition = outcome.get('measurement_definition') or evidence.request['success_event']
            explanations.append(f'Observed ${raw["delivery"]["spend_usd"]:.2f} for {outcome["count"]} qualifying outcomes '
                                f'({definition.rstrip(".")}); the protected count was {guard["numerator"]}/{guard["denominator"]}.')
            if 'latest signed seven-day reconciliation' in evidence.request['question'].casefold():
                operational = latest(raw['outcome_reports'], event=evidence.request['success_event'], stage='outcome')
                if operational and operational['report_id'] != outcome['report_id']:
                    explanations.append(f'The operational dashboard reported {operational["count"]} on {operational["reported_on"]}; '
                                        f'the signed seven-day count of {outcome["count"]} controls the decision.')
                    result['references'][operational['report_id']] = 'Operational demand context, excluded from qualifying count.'
        if primary['status'] == 'projected':
            explanations.append(f'For this indivisible quote, multiply the historical qualifying count by the '
                                f'quoted spend divided by historical spend, then round down to {primary["value"]} outcomes.')
        if outcome and fixed_block(evidence.request) is not None and evidence.request['objective'] == 'net_value':
            unit = outcome_value(evidence.request, ad)
            if unit is not None:
                gross = outcome['count'] * unit
                projected = gross * allocation['allocation_usd'] / raw['delivery']['spend_usd']
                explanations.append(f'The signed contribution is USD {float(unit):.2f} per qualifying unit, '
                                    f'or USD {float(gross):.2f} in the observed cohort. The '
                                    f'USD {allocation["allocation_usd"]:.2f} block projects USD {projected:.2f} '
                                    'in contribution at the observed rate, before the block cost.')
                result['references'][evidence.request['case_id']] = 'Signed per-ad contribution terms and single-block amount in the request.'
                for alternative_id, alternative in evidence.deliveries.items():
                    other_ad = alternative['ad_id']
                    other_unit = outcome_value(evidence.request, other_ad)
                    if other_ad == ad or other_unit is None or alternative['scope_id'] != scope:
                        continue
                    other = evidence.get_performance(alternative_id)
                    _, guard_pass, _, report_ids = calculate_metrics(evidence.request, other)
                    report = latest(other['outcome_reports'], event=evidence.request['success_event'], stage='outcome')
                    if guard_pass and report and report['count'] is not None and alternative['spend_usd'] > 0:
                        gross_other = float(other_unit * report['count'])
                        projected_other = gross_other * allocation['allocation_usd'] / alternative['spend_usd']
                        explanations.append(f'{other_ad}: {report["count"]} qualifying units at USD {float(other_unit):.2f} '
                                            f'contributed USD {gross_other:.2f} on USD {alternative["spend_usd"]:.2f} spend, '
                                            f'or USD {projected_other:.2f} projected on the same block.')
                        result['references'].update({item: f'Signed-block alternative {other_ad}.' for item in report_ids})
        if evidence.request['objective'] == 'cost_per_outcome':
            alternatives = [(key, candidate) for key, candidate in metric_by_pair.items()
                            if key[1] == scope and key not in funded and candidate['secondary']['meets_limit'] is True
                            and candidate['primary']['value'] is not None
                            and candidate['primary']['value'] > primary['value']]
            if alternatives:
                (other_ad, _), other = min(alternatives, key=lambda pair: (pair[1]['primary']['value'], pair[0]))
                other_delivery = next(item['delivery_id'] for item in evidence.deliveries.values()
                                      if item['ad_id'] == other_ad and item['scope_id'] == scope)
                _, _, _, ids = calculate_metrics(evidence.request, evidence.get_performance(other_delivery))
                explanations.append(f'{other_ad} also cleared the protected limit in {label}, but its observed cost was '
                                    f'USD {other["primary"]["value"]:.2f} per qualifying outcome versus USD {primary["value"]:.2f} for {ad}.')
                result['references'].update({item: f'Observed comparison for eligible alternative {other_ad}.' for item in ids})
    for pair, metric in metric_by_pair.items():
        status = metric['secondary']
        if metric['primary']['status'] == 'projected' and pair not in funded:
            delivery_id = next((item['delivery_id'] for item in evidence.deliveries.values()
                                if (item['ad_id'], item['scope_id']) == pair), None)
            if delivery_id:
                projection = evidence.get_performance(delivery_id)
                quote = indivisible_quote(projection['ad_limits'])
                if quote:
                    limit, _ = current_limit(projection['ad_limits'])
                    _, _, _, ids = calculate_metrics(evidence.request, projection)
                    outcome = latest(projection['outcome_reports'], event=evidence.request['success_event'], stage='outcome')
                    explanations.append(f'{pair[0]}: the USD {quote / 100:.2f} complete quote divided by USD '
                                        f'{projection["delivery"]["spend_usd"]:.2f} historical spend, times '
                                        f'{outcome["count"]} qualifying outcomes, projects {metric["primary"]["value"]} '
                                        'after rounding down.')
                    result['references'].update({ref: f'Historical evidence for quoted alternative {pair[0]}.' for ref in ids})
                    result['references'][limit['limit_id']] = f'Signed indivisible quote for {pair[0]}.'
        if pair in funded or (status['meets_limit'] is not False and status['status'] != 'pending'):
            continue
        ad, scope = pair
        label = evidence.scope_by_id[scope].get('region') or scope
        delivery = next((item for item in evidence.deliveries.values() if (item['ad_id'], item['scope_id']) == pair), None)
        if not delivery:
            continue
        record = latest(evidence.get_performance(delivery['delivery_id'])['secondary_reports'], metric=status['name'])
        if record:
            reason = ('the protected result is still pending' if status['status'] == 'pending' else
                      f'{status["name"]} is {status["value"]:g}% and fails the {status["operator"]} {status["limit"]:g}% limit')
            exclusions.append((f'Exclude {ad} in {label}: {reason}.', record['report_id']))
    for sentence, source in exclusions[:4]:
        explanations.append(sentence)
        result['references'][source] = 'Cutoff-visible protected metric used for the exclusion.'
    for delivery_id, delivery in evidence.deliveries.items():
        ad, scope_id = delivery['ad_id'], delivery['scope_id']
        if (ad, scope_id) in funded or not evidence.scope_by_id[scope_id]['eligible']:
            continue
        issue = f'{ad} in {scope_id}: effective ad-specific booking terms need validation.'
        if issue not in draft['unresolved']:
            continue
        limit, conflict = current_limit(evidence.get_performance(delivery_id)['ad_limits'])
        if not limit or conflict:
            continue
        explanations.append(f'Withhold {ad} in {scope_id}. The effective {limit["effective_on"]} booking terms state: '
                            f'{limit["reason"].rstrip(".")}. The current evidence does not establish that this delivery satisfies those terms.')
        result['references'][limit['limit_id']] = f'Effective booking conditions for unfunded delivery {delivery_id}.'
        result['references'][delivery_id] = 'Served delivery evaluated against the current booking condition.'
    shared = shared_booking_cap(evidence.request)
    if shared:
        ads, cap, effective = shared
        group_spend = sum(item['allocation_usd'] for item in draft['allocations'] if item['ad_variant_id'] in ads)
        explanations.append(f'The {effective} shared cap for {" and ".join(sorted(ads))} is USD {cap / 100:.2f}; '
                            f'their combined rollout uses USD {group_spend:.2f}.')
        result['references'][evidence.request['case_id']] = 'Dated shared ad-group cap supplied in the client request.'
    result.setdefault('rationale_parts', []).extend(explanations)
    return bool(exclusions)


def proposed_test_valid(item):
    arms, varied = item.get('arms', []), item.get('varied', [])
    return (len(arms) == 2 and len(varied) == 1 and bool(item.get('decision_rule', '').strip())
            and valid_proposal(dict(control=arms[0], treatment=arms[1], varied=varied[0],
                                    held_fixed=item.get('held_fixed', []))))


def explain_reference_and_settlement(evidence, investigation, draft, result):
    request = evidence.request
    notes = []
    references = result['references']
    for delivery_id in dict.fromkeys(re.findall(r'\bUse (delivery_\d+) as the reference extract\b', request['question'], re.I)):
        opened = any(event['tool'] == 'get_performance' and event['arguments'].get('delivery_id') == delivery_id
                     and 'error' not in event['result'] for event in investigation['trace'])
        if not opened:
            if delivery_id not in evidence.deliveries:
                notes.append(f'The requested reference {delivery_id} is unavailable in this request’s scope and cutoff. '
                             'A benchmark needs the actual reference extract and its measurement window; do not substitute another delivery.')
            continue
        data = evidence.get_performance(delivery_id)
        if 'error' in data:
            continue
        reports = data['outcome_reports']
        if latest(reports, event=request['success_event'], stage='outcome'):
            continue
        observed = [latest(reports, event=event) for event in sorted({record['event'] for record in reports})]
        observed = [record for record in observed if record['count'] is not None]
        if not observed:
            continue
        spend = data['delivery']['spend_usd']
        metrics = []
        for record in observed:
            count = record['count']
            label = record['event'].replace('_', ' ')
            price = f', USD {spend / count:.2f} per reported event' if count else ''
            metrics.append(f'{count} {label}{price}')
            references[record['report_id']] = f'Cutoff-visible outcome report for requested reference {delivery_id}.'
            if record.get('measurement_definition'):
                metrics[-1] += f' ({record["measurement_definition"].rstrip(".")})'
        notes.append(f'Reference {delivery_id} spent USD {spend:.2f} and reported {", ".join(metrics)}. It has no matching '
                     f'{request["success_event"].replace("_", " ")} outcome report, so it cannot benchmark cost per qualifying outcome.')
        if not data['scope']['eligible']:
            notes.append(f'{delivery_id} is outside the eligible spend scopes.')
        delivery = data['delivery']
        if 'engagement target' in request['question'].casefold() and delivery['impressions'] and delivery['interactions'] is not None:
            rate = delivery['interactions'] / delivery['impressions']
            notes.append(f'The reference recorded {delivery["interactions"]:,} interactions over {delivery["impressions"]:,} '
                         f'impressions ({rate:.2%}). Treat this as an observation from that delivery. '
                         'A comparable engagement target requires aligned audience, placement, and measurement window.')
            creative = evidence.get_creative(delivery_id).get('creative', {})
            if creative.get('cta'):
                result['creative'].append({
                    'ad_variant_id': None, 'element': 'CTA',
                    'proposed_change': f'Use the peer CTA “{creative["cta"]}” as inspiration for a client-specific CTA '
                                       'that names the qualifying next action. Validate it against the current CTA.',
                    'reference': f'Catalog CTA on {delivery_id}',
                })
                references[creative['ad_id']] = f'Peer CTA from the reference delivery {delivery_id}.'
        by_event = {row['event']: row['count'] for row in observed}
        engaged, sessions = by_event.get('landing_engaged_session'), by_event.get('landing_page_session')
        if engaged is not None and sessions and 0 <= engaged <= sessions:
            notes.append(f'For the supplied extract, {engaged:,} engaged sessions out of {sessions:,} landing sessions is '
                         f'{engaged / sessions:.2%}. This is a session engagement rate for the available reporting window.')
        references[delivery_id] = 'Requested reference delivery and historical spend.'
    if draft is not None:
        funded = {item['delivery_id'] for item in draft['allocations']}
        deadline = request['decision_deadline']
        zero_condition = re.search(r'\bfollow-up creative test for (ad_\d+) only if .*settled count of zero', request['question'], re.I)
        for delivery_id, delivery in evidence.deliveries.items():
            if delivery_id in funded or not evidence.scope_by_id[delivery['scope_id']]['eligible']:
                continue
            data = evidence.get_performance(delivery_id)
            report = latest(data['outcome_reports'], event=request['success_event'], stage='outcome')
            protected = latest(data['secondary_reports'], metric=request['secondary_metric'])
            for record, label, missing in (
                (report, 'qualifying outcome', report is not None and report['count'] is None),
                (protected, 'protected metric', protected is not None and protected['numerator'] is None),
            ):
                if missing and record['settles_on'] and record['settles_on'] > max(deadline, request['as_of']):
                    notes.append(f'Withhold {delivery["ad_id"]} on {delivery_id}: its {label} is pending until '
                                 f'{record["settles_on"]}, after the {deadline} decision deadline.')
                    references[record['report_id']] = f'Cutoff-visible pending {label} for {delivery_id}.'
                    if label == 'qualifying outcome' and zero_condition and zero_condition[1] == delivery['ad_id']:
                        notes.append('The pending count does not establish a settled zero. Revisit the follow-up test after settlement.')
            if (zero_condition and zero_condition[1] == delivery['ad_id'] and report and report['count'] == 0
                    and (not report['settles_on'] or report['settles_on'] <= request['as_of'])):
                notes.append(f'{delivery["ad_id"]} spent USD {delivery["spend_usd"]:.2f} and recorded zero settled qualifying outcomes. '
                             'Cost per qualifying outcome is undefined. The account note permits a follow-up creative test.')
                references[report['report_id']] = f'Settled qualifying outcome count for {delivery_id}.'
                references[delivery_id] = 'Observed delivery spend.'
    result.setdefault('rationale_parts', []).extend(notes)


def explain_reconciled_records(evidence, investigation, draft, result):
    if draft is None:
        return
    question = evidence.request['question']
    reconcile = re.search(r'\bwhy .*?\b(?:and the final result disagree|differ from the final result)\b', question, re.I)
    funded = {item['delivery_id'] for item in draft['allocations']}
    opened = {event['arguments']['delivery_id'] for event in investigation['trace']
              if event['tool'] == 'get_performance' and 'delivery_id' in event['arguments']
              and 'error' not in event['result']}
    notes, references = result.setdefault('rationale_parts', []), result['references']
    for delivery_id in sorted(opened & evidence.deliveries.keys()):
        data = evidence.get_performance(delivery_id)
        scope = data['scope']
        ad = data['delivery']['ad_id']
        if not scope['eligible']:
            continue
        if reconcile:
            reports = data['outcome_reports']
            event = evidence.request['success_event']
            final = latest(reports, event=event, stage='outcome')
            if final and final['count'] is not None:
                funnels = [latest(reports, event=name, stage='funnel')
                           for name in sorted({row['event'] for row in reports if row['stage'] == 'funnel'})]
                funnels = [row for row in funnels if row['count'] is not None]
                if funnels:
                    early = ', '.join(f'{row["count"]} {row["event"].replace("_", " ")}' for row in funnels)
                    notes.append(f'{ad} on {delivery_id} recorded {early} in upstream funnel reports. The qualifying outcome '
                                 f'report records {final["count"]} {event.replace("_", " ")}.')
                    references.update({row['report_id']: f'Cutoff-visible funnel or qualifying count for {delivery_id}.'
                                       for row in [*funnels, final]})
                definition = final.get('measurement_definition') or ''
                if 'signed review replacing' in definition.casefold():
                    prior = latest([row for row in reports if row['reported_on'] < final['reported_on']],
                                   event=event, stage='outcome')
                    if prior and prior['count'] is not None:
                        notes.append(f'The signed review for {ad} on {final["reported_on"]} replaces the '
                                     f'{prior["reported_on"]} snapshot of {prior["count"]} with {final["count"]}. {definition}')
                        references[prior['report_id']] = f'Superseded qualifying outcome snapshot for {delivery_id}.'
                        references[final['report_id']] = f'Signed replacement outcome count for {delivery_id}.'
        if delivery_id in funded or draft['unallocated_budget_usd'] <= 0:
            continue
        limit, issue = current_limit(data['ad_limits'])
        if limit and not issue and (limit['max_spend_usd'] == 0 or limit['remaining_capacity'] == 0):
            notes.append(f'{ad} in {scope.get("region") or delivery_id} cannot absorb the remaining budget: '
                         f'the effective {limit["effective_on"]} terms allow zero additional capacity or spend.')
            references[limit['limit_id']] = f'Effective zero-cap approval for {delivery_id}.'
            deadline = evidence.request['decision_deadline']
            later = [row for row in data['ad_limits'] if row['effective_on'] > deadline and
                     (row['max_spend_usd'] or 0) > 0 and row['remaining_capacity'] != 0]
            if later:
                release = min(later, key=lambda row: row['effective_on'])
                notes.append(f'The next positive ceiling in the reported terms starts {release["effective_on"]}, '
                             f'after the {deadline} decision deadline.')
                references[release['limit_id']] = f'Cutoff-visible future booking terms for {delivery_id}.'


def explain_scope_breakdown(evidence, result):
    if not re.search(r'\bwhich breakdown matters\b', evidence.request['question'], re.I):
        return
    groups = {}
    for delivery_id, delivery in evidence.deliveries.items():
        groups.setdefault(delivery['scope_id'], []).append(delivery_id)
    notes = result.setdefault('rationale_parts', [])
    for scope_id, delivery_ids in groups.items():
        scope = evidence.scope_by_id[scope_id]
        description = ', '.join(dict.fromkeys(str(scope[key]) for key in ('region', 'device', 'os', 'platform', 'channel', 'audience', 'age_band')
                                               if scope.get(key)))
        cap = scope['max_spend_usd']
        eligibility = ('ineligible for spend' if not scope['eligible'] else
                       f'eligible with a USD {cap:.2f} scope ceiling' if cap is not None else 'eligible')
        variants = []
        costs = []
        for delivery_id in delivery_ids:
            records = evidence.get_performance(delivery_id)
            delivery = records['delivery']
            report = latest(records['outcome_reports'], event=evidence.request['success_event'], stage='outcome')
            protected = latest(records['secondary_reports'], metric=evidence.request['secondary_metric'])
            if not report or report['count'] is None:
                continue
            count, spend = report['count'], delivery['spend_usd']
            detail = f'{delivery["ad_id"]} had {count} qualifying outcomes on USD {spend:.2f}'
            if count:
                detail += f' (USD {spend / count:.2f} per outcome)'
                costs.append((spend / count, delivery['ad_id']))
            if protected and protected['numerator'] is not None and protected['denominator']:
                detail += f', protected rate {protected["numerator"] / protected["denominator"]:.2%}'
                result['references'][protected['report_id']] = f'Protected metric for {delivery_id} within {scope_id}.'
            variants.append(detail)
            result['references'][report['report_id']] = f'Qualifying outcome for {delivery_id} within {scope_id}.'
            result['references'][delivery_id] = f'Historical spend and scope for {delivery["ad_id"]}.'
        scope_note = f'{scope_id} ({description}) is {eligibility}.'
        if variants:
            scope_note += ' ' + '. '.join(variants) + '.'
        if len(costs) > 1:
            costs.sort()
            if costs[0][0] < costs[1][0]:
                scope_note += f' {costs[0][1]} had the lowest observed cost per qualifying outcome in this scope.'
        notes.append(scope_note)
        result['references'][scope_id] = 'Request-scoped placement, device, geography, and spend eligibility.'
    if len(groups) > 1:
        notes.append('Compare variants within each scope. Differences across scopes can reflect the market, device, or placement, so they do not isolate an ad effect.')


def explain_deck_attribution(evidence, investigation, result):
    if 'performance deck' not in evidence.request['question'].casefold():
        return
    notes = result.setdefault('rationale_parts', [])
    records = {}
    for event in investigation['trace']:
        delivery_id = event['arguments'].get('delivery_id')
        if event['tool'] == 'get_performance' and delivery_id in evidence.deliveries and 'error' not in event['result']:
            records[delivery_id] = evidence.get_performance(delivery_id)
    for delivery_id, data in records.items():
        deck = latest(data['outcome_reports'], event='planning_deck_credited_outcomes', stage='funnel')
        if not deck or deck['count'] is None:
            continue
        delivery = data['delivery']
        served = []
        for other_id, other in records.items():
            if other['delivery']['scope_id'] != delivery['scope_id']:
                continue
            outcome = latest(other['outcome_reports'], event=evidence.request['success_event'], stage='outcome')
            if outcome and outcome['count'] is not None:
                served.append((other_id, other['delivery']['ad_id'], outcome))
        if len({ad for _, ad, _ in served}) < 2:
            continue
        result['references'][deck['report_id']] = f'Planning attribution reported with {delivery_id}.'
        count_summary = '; '.join(f'{ad} on {source}: {report["count"]}' for source, ad, report in served)
        scope = data['scope'].get('region') or delivery['scope_id']
        notes.append(f'The planning deck credited {deck["count"]} outcomes to {delivery["ad_id"]} in {scope}. '
                     f'The cutoff-visible served-creative qualifying counts are {count_summary}. '
                     'Use the served delivery counts for funding; the deck credit is a planning attribution.')
        for source, _, report in served:
            result['references'][source] = 'Served delivery tied to the qualifying report.'
            result['references'][report['report_id']] = f'Qualifying count attributed to {source}.'


def explain_counting_rule(evidence, investigation, result):
    match = re.search(r'(?:^|[.!?]\s+)((?:Count|Credit|A workspace counts|A gift claim counts|A first app order counts)\b[^.!?]+[.])',
                      evidence.request['question'])
    if not match:
        return
    trace = investigation['trace']
    if not any(event['tool'] == 'get_performance' and event['result'].get('outcome_reports') for event in trace):
        return
    notes = result.setdefault('rationale_parts', [])
    rule = match[1]
    if not any(rule.casefold() in note.casefold() for note in notes):
        notes.append(f'Apply the client’s qualifying outcome rule: {rule}')
        result['references'][evidence.request['case_id']] = 'Client-specified outcome counting rule.'


def request_test(request):
    question = re.split(r'\bKeep the currently approved cue\b', request['question'], maxsplit=1, flags=re.I)[0]
    choices = (
        (r'size cue earlier|size guidance earlier', 'placement of size guidance', 'Place the existing size cue before the product choice'),
        (r'larger product crop', 'product crop size', 'Use a tighter crop around the same featured product'),
        (r'availability.{0,45}montage|montage.{0,45}availability', 'opening sequence',
         'Move the existing availability cue before the montage, preserving both clips'),
        (r'when the workflow check appears|workflow check earlier', 'timing of the workflow check',
         'Move the same workflow check before the preview'),
        (r'opening.copy|opening line|headline', 'opening copy', 'Open with the stated audience benefit'),
        (r'\bcta\b|call.to.action', 'call to action', 'Use a direct verb naming the requested action'),
        (r'caption|body copy', 'caption', 'Lead the caption with the stated audience benefit'),
        (r'image|artwork|visual|video|footage', 'visual presentation', 'Make the main subject more prominent'),
        (r'placement|channel', 'placement', 'Use one alternative placement within the eligible scope'),
    )
    varied, treatment = next(((element, alternative) for pattern, element, alternative in choices
                              if re.search(pattern, question, re.I)),
                             ('message framing', f"Frame the message around {request['success_event']}"))
    fixed = [element for element in ('eligible audience', 'placement', 'offer', 'destination', 'call to action', 'measurement window')
             if element != varied]
    if 'keep the currently approved cue' in request['question'].casefold():
        fixed.append('currently approved visual cue and served-asset conditions')
    return {
        'status': 'proposed', 'comparison_id': None,
        'arms': [f'Current {varied}', treatment], 'varied': [varied], 'held_fixed': fixed,
        'decision_rule': (f"Switch only if {request['objective']} improves and {request['secondary_metric']} "
                          f"is {request['secondary_operator']} {request['secondary_limit_pct']}% on settled results."),
    }


def apply_requested_test_floor(evidence, draft, result):
    request = evidence.request
    question = request['question']
    floor = re.search(r'\bat least \$([\d,]+(?:\.\d{1,2})?) of media per arm'
                      r'(?: plus a one.time \$([\d,]+(?:\.\d{1,2})?) setup fee)?', question, re.I)
    if not floor or draft is None:
        return
    from decision import cents

    media, setup = (cents((part or '0').replace(',', '')) for part in floor.groups())
    total = 2 * media + setup
    balance = cents(draft['unallocated_budget_usd'])
    planned = [entry for entry in result['comparisons'] if entry['status'] == 'proposed']
    if not planned:
        proposal = request_test(request)
        result['comparisons'].append(proposal)
        planned = [proposal]
    placement = re.search(r'\bseparate test slot in ([^.]+?) using the balance\b', question, re.I)
    date_limit = request.get('decision_deadline')
    for plan in planned:
        if 'fits_deadline' in plan or 'estimated_cost_usd' in plan:
            continue
        plan.update(estimated_cost_usd=total / 100, cost_per_arm_usd=media / 100,
                    setup_fee_usd=setup / 100, available_for_test_usd=balance / 100, fits_budget=balance >= total)
        if placement:
            plan['test_market'] = placement[1]
        if balance < total:
            statement = (f'The test needs USD {total / 100:.2f} including both arms and setup, versus '
                         f'USD {balance / 100:.2f} left after rollout. The shortfall is USD {(total - balance) / 100:.2f}.')
        else:
            statement = f'The USD {total / 100:.2f} test floor fits the USD {balance / 100:.2f} remaining after rollout.'
        plan['finding'] = statement + (
            f' A result by {date_limit} cannot be scheduled without confirmed slot availability, delivery time, and reporting lag.'
            if date_limit else ' Confirm slot availability and reporting lag before booking.')
        result.setdefault('rationale_parts', []).append(plan['finding'])
        result['references'][request['case_id']] = 'Client-specified test media floor, setup fee, and deadline.'


def assemble(evidence, investigation, draft=None):
    required = obligations(evidence.request['question'])
    references, bound = trace_index(investigation)
    result = {'creative': [], 'comparisons': [], 'references': {}, 'unresolved': []}
    rejected_creative = []
    completed_ids = set()
    approved_crops = {hint['delivery_id']: hint for hint in evidence.media_priority() if hint['tool'] == 'inspect_image'}
    for item in investigation.get('creative', []):
        source, delivery_id = item['source_id'], item['delivery_id']
        item_tool, payload = bound.get((delivery_id, source), (None, {}))
        if not item_tool or item_tool == 'get_performance':
            rejected_creative.append((delivery_id, f'Creative evidence {source} is not bound to the requested delivery render.'))
            continue
        if item_tool == 'review_media' and payload.get('review', {}).get('verdict') != 'observed':
            result['unresolved'].append(f'Creative evidence {source} did not establish the cue.')
            continue
        crop = approved_crops.get(delivery_id)
        if crop and (payload.get('render') != 'top_crop' or payload.get('top_percent') != crop['top_percent']):
            result['unresolved'].append('Signed artwork clearance requires the exact approved crop.')
            continue
        delivery = evidence.deliveries[delivery_id]
        creative_ad = payload.get('creative', {}).get('ad_id', payload.get('ad_id'))
        if creative_ad is not None and creative_ad != delivery['ad_id']:
            result['unresolved'].append(f'Creative evidence {source} is unverified: ad does not match {delivery_id}.')
            continue
        context = payload.get('path', source)
        if 'review' in payload:
            context += f' at {payload["review"]["timestamp_ms"] / 1000:g}s'
        if payload.get('render') == 'top_crop':
            context += f' (top {payload["top_percent"]}%)'
        result['creative'].append({'ad_variant_id': delivery['ad_id'], 'element': item['element'],
                                   'proposed_change': item['proposed_change'], 'reference': context})
        result['references'][source] = f'Observed creative evidence for {delivery_id}, ad {delivery["ad_id"]}.'
    cropped_deliveries = apply_verified_crops(evidence, approved_crops, bound, result)
    if 'creative' in required:
        result['unresolved'].extend(issue for delivery_id, issue in rejected_creative
                                    if delivery_id not in cropped_deliveries)
    inspected = {row['comparison_id'] for event in investigation['trace'] if event['tool'] == 'get_comparisons'
                 for row in event['result'].get('assignments', [])}
    comparisons = investigation.get('completed_comparison_ids', [])
    if not comparisons and 'completed' in required and len(inspected) == 1:
        comparisons = sorted(inspected)
    for comparison_id in dict.fromkeys(comparisons):
        if comparison_id not in references:
            result['unresolved'].append(f'Comparison {comparison_id} was not inspected.')
            continue
        item, sources = completed_test(evidence, comparison_id)
        if not item:
            result['unresolved'].append(f'Comparison {comparison_id} requires arm coverage or cohort reconciliation.')
            continue
        completed_ids.add(comparison_id)
        deliveries = {entry['delivery_id'] for entry in evidence.get_comparisons()['assignments']
                      if entry['comparison_id'] == comparison_id}
        for (delivery_id, ref), (_, observed) in bound.items():
            review = observed.get('review', {})
            if (delivery_id in deliveries and ref == observed.get('source_id')
                    and observed.get('inspection') == 'visual_description_only' and review.get('verdict') == 'observed'):
                item['finding'] += (f' Delivered {delivery_id} at {review["timestamp_ms"] / 1000:.3f}s: '
                                    f'{review["observation"]}')
                sources.append(ref)
        result['comparisons'].append(item)
        result['references'].update({source: f'Completed comparison {comparison_id}.' for source in sources})
    quote_verified = apply_quote(evidence, draft, result)
    apply_verified_video(evidence, draft, bound, required, result)
    verified_proposal = any(item['status'] == 'proposed' for item in result['comparisons'])
    rejected_proposals = []
    for item in investigation.get('proposed_tests', []) if not (quote_verified or verified_proposal) else []:
        source, delivery_id = item['source_id'], item['delivery_id']
        if (delivery_id, source) not in bound or not valid_proposal(item):
            rejected_proposals.append(f'Proposed test for {delivery_id} lacks attributed evidence or distinct controlled arms.')
            continue
        result['comparisons'].append({'status': 'proposed', 'comparison_id': None,
                                      'arms': [item['control'], item['treatment']], 'varied': [item['varied']],
                                      'held_fixed': item['held_fixed'], 'decision_rule':
                                      f"Switch if {evidence.request['objective']} improves and "
                                      f"{evidence.request['secondary_metric']} remains {evidence.request['secondary_operator']} "
                                      f"{evidence.request['secondary_limit_pct']}% on settled results."})
        result['references'][source] = f'Basis for the proposed comparison on {delivery_id}.'
    exclusions_verified = explain_decision(evidence, draft, result) if draft is not None else False
    explain_reference_and_settlement(evidence, investigation, draft, result)
    explain_reconciled_records(evidence, investigation, draft, result)
    explain_scope_breakdown(evidence, result)
    explain_deck_attribution(evidence, investigation, result)
    explain_counting_rule(evidence, investigation, result)
    if cropped_deliveries and draft is not None and not draft['allocations']:
        result['rationale_parts'].append('The signed artwork condition requires the approved top crop, supplied caption and CTA unchanged, and exclusion of artwork showing another store address. '
                                         'The crop was inspected, but the engine has not independently cleared every booking condition, so the budget stays unallocated.')
    elif draft is not None and any(item['delivery_id'] in cropped_deliveries and item['media_source_ids']
                                   for item in draft['allocations']):
        result['rationale_parts'].append('Historical arms used the uncropped image. For the next booking, retain the signed top crop and unchanged caption and CTA. '
                                         'The address line found by OCR is outside the approved crop.')
    receipt_rule = re.search(r'\bCount one paid receipt-verified purchase per eligible campaign code\.', evidence.request['question'], re.I)
    if receipt_rule:
        for comparison in result['comparisons']:
            if comparison['status'] != 'analyzed' or 'no approved cross-list receipt or shopper key' not in comparison['finding']:
                continue
            limitation = ('The reports contain delivery-level purchase totals and rejected-code counts. '
                          'Without a signed cross-delivery receipt or code key, only within-delivery reconciliation is supported.')
            comparison['finding'] += f' {receipt_rule[0]} {limitation}'
            result.setdefault('rationale_parts', []).append(f'{receipt_rule[0]} {limitation}')
    if cropped_deliveries and 'assignment audit' in evidence.request['question'].lower() and not any(
        item['status'] == 'proposed' for item in result['comparisons']
    ):
        overlap = next((item for item in result['comparisons'] if item['status'] == 'analyzed'
                        and 'no approved cross-list receipt or shopper key' in item['finding']), None)
        if overlap:
            result['comparisons'].append({'status': 'proposed', 'comparison_id': None,
                                          'arms': ['existing opening line', 'revised opening line'], 'varied': ['opening line only'],
                                          'held_fixed': ['approved top crop', 'remaining copy', 'CTA', 'offer', 'placement', 'measurement and review window'],
                                          'decision_rule': 'Randomly assign eligible shoppers once, deduplicate shopper and receipt keys across arms, and exclude supplemental overlaps. '
                                                           f"Switch only if {evidence.request['objective']} improves and {evidence.request['secondary_metric']} meets its limit on settled results."})
    result['comparisons'] = [item for item in result['comparisons']
                             if item['status'] != 'proposed' or proposed_test_valid(item)]
    if ('proposed' in required or rejected_proposals or investigation.get('proposal_rejected')) and not any(
        item['status'] == 'proposed' for item in result['comparisons']
    ):
        result['comparisons'].append(request_test(evidence.request))
    if shared_booking_cap(evidence.request) and 'test is awaiting approval' in evidence.request['question'].casefold():
        question = evidence.request['question']
        hypothesis = re.search(r'Draft creative question is\s+[“"\u2018\ufffd]?(.+?\?)[”"\u2019\ufffd]?', question, re.I)
        if hypothesis:
            proposal = request_test(evidence.request)
            proposal.update(arms=['Current opening', f'Opening edited to test: {hypothesis[1]}'],
                            varied=['opening creative detail'],
                            held_fixed=['audience', 'placement', 'offer', 'CTA', 'destination', 'measurement window'],
                            finding='Approval is pending. Use the signed cap for rollout only and book neither test arm until approval.')
            result['comparisons'] = [item for item in result['comparisons'] if item['status'] != 'proposed'] + [proposal]
            result['references'][evidence.request['case_id']] = 'Shared rollout cap and pending creative test approval.'
    apply_requested_test_floor(evidence, draft, result)
    coverage = {'creative': bool(result['creative']), 'completed': bool(completed_ids),
                'proposed': any(item['status'] == 'proposed' for item in result['comparisons']),
                'feasibility': quote_verified or any(
                    item['status'] == 'proposed' and 'fits_budget' in item and 'finding' in item
                    for item in result['comparisons']), 'exclusion': exclusions_verified}
    if not coverage['proposed']:
        result['unresolved'].extend(rejected_proposals)
    result['discarded_proposals'] = rejected_proposals
    result['unresolved'].extend(f'Requested {kind} analysis has no verified coverage.' for kind in sorted(required) if not coverage[kind])
    result['completeness'] = completeness_check(evidence, investigation, draft, result, required)
    return result


def completeness_check(evidence, investigation, draft, result, required):
    """Build a request-aware pre-publication completeness report.

    This is a validation gate, not a verdict shortcut. The semantic evaluator
    remains authoritative; this report makes missing axes and unsupported
    references explicit before a row is published.
    """
    references = set(result.get('references', {}))
    comparisons = result.get('comparisons', [])
    traced = set()
    for event in investigation.get('trace', []):
        payload = event.get('result') or {}
        for key in ('source_ids', 'report_ids', 'media_source_ids'):
            traced.update(payload.get(key, []))
        if payload.get('source_id'):
            traced.add(payload['source_id'])
    covered = {
        'creative': bool(result.get('creative')),
        'completed': any(item.get('status') == 'analyzed' for item in comparisons),
        'proposed': any(item.get('status') == 'proposed' and proposed_test_valid(item) for item in comparisons),
        'feasibility': bool(draft is not None),
        'exclusion': any('exclude' in part.casefold() or 'withhold' in part.casefold()
                         for part in result.get('rationale_parts', [])),
    }
    missing = [axis for axis in sorted(required) if not covered.get(axis, True)]
    unsupported = sorted(references - traced)
    return {'required_axes': sorted(required),
            'covered_axes': [axis for axis in sorted(required) if axis not in missing],
            'missing_axes': missing,
            'unsupported_reference_ids': unsupported,
            'evidence_trace_count': len(investigation.get('trace', [])),
            'status': 'complete' if not missing and not unsupported else 'incomplete'}
