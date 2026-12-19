"""The initial supported signed media conditions and review schema."""

VISUAL_RULES = {
    'Signed trafficking handoff for both trial variants in this placement. Publisher clearance now requires a visible working pickup-time selector. The full-length presentation is approved for this slot. The approved package uses the delivered ad and its associated asset, caption, and CTA. Apply the limit to the footage that actually played in this placement.': (
        'A working pickup-time selector is visibly shown in the supplied delivered footage.', None,
    ),
    'Signed trafficking handoff for both trial variants in this placement. The work-session slot needs the opening shot with the presenter visibly at an open laptop. The discussion-only framing is outside its clearance. The approved package uses the delivered ad and its associated asset, caption, and CTA. Apply the limit to the footage that actually played in this placement.': (
        'The presenter is visibly at an open laptop in the opening shot.', 0,
    ),
}


def current_limit(limits):
    active = [row for row in limits if row['effective_at_cutoff']]
    if not active:
        return None, None
    newest = max((row['effective_on'], row['reported_on']) for row in active)
    selected = [row for row in active if (row['effective_on'], row['reported_on']) == newest]
    return (selected[0], None) if len(selected) == 1 else (None, 'conflicting effective booking limits')


def approved_storefront_crop(reason):
    match = re.fullmatch(
        r'For the next [^\.]+ placement, the only cleared render of the common storefront photo is the top (\d+)% '
        r'of its height, with the supplied [^\.]+ caption and CTA unchanged\. Artwork showing another store '
        r'address is excluded\. Both historical arms used the full uncropped image\.', reason,
    )
    return int(match[1]) if match and 0 < int(match[1]) < 100 else None


def signed_media_rule(reason):
    """Recognize signed handoffs with a testable condition on the served asset."""
    if reason in VISUAL_RULES:
        criterion, opening = VISUAL_RULES[reason]
        return {'modality': 'video', 'criterion': criterion, 'opening': opening is not None}
    local = reason.removeprefix('Cross-check this unit against the same placement sign-off. ')
    still_prefixes = (
        'This awareness placement is for cost ownership. Artwork must show ',
        'The participating shops can safely show the Da Hong Pao with Cap only. ',
        'The paid unit accepts exactly one image. ',
        'The current pickup card must show both matcha presentations together, ',
        'This direct-booking flight uses Book Now and must show ',
    )
    if local.startswith(still_prefixes):
        return {'modality': 'image', 'criterion': local, 'opening': False}
    if local.startswith('Talent window for the live postal booth is cleared. Keep both the physical Postal Service sign'):
        return {'modality': 'video', 'criterion': local, 'opening': False}
    prefix = 'Signed trafficking handoff for both trial variants in this placement. '
    package = ' The approved package uses the delivered ad and its associated asset, caption, and CTA. '
    if not reason.startswith(prefix) or package not in reason:
        return None
    criterion, tail = reason[len(prefix):].split(package, 1)
    # External renewals and destination eligibility are not established by pixels.
    if re.search(r'pending|destination|test-mode only', criterion, re.I):
        return None
    if tail == 'Check the media as served. A preview master is available for production reference.':
        return {'modality': 'image', 'criterion': criterion, 'opening': False}
    if tail == 'Apply the limit to the footage that actually played in this placement.':
        duration = re.search(r'maximum (\d+)-second video slot', criterion, re.I)
        return {'modality': 'video', 'criterion': criterion,
                'opening': bool(re.search(r'opening second|first second', criterion, re.I)),
                'max_ms': 1000 * int(duration[1]) if duration else None}
    return None


def caption_only_rule(reason):
    return reason.removeprefix('Cross-check this unit against the same placement sign-off. ') == (
        'Inventory confirmed a caption-only placement. Show the pickup-time promise in copy with Install Now '
        'and send no attached image or video.'
    )


def valid_review(review, timestamps):
    if not isinstance(review, dict) or set(review) != {'verdict', 'observation', 'timestamp_ms'}:
        return False
    if review['verdict'] not in ('observed', 'unclear') or not isinstance(review['observation'], str) or not review['observation'].strip():
        return False
    stamp = review['timestamp_ms']
    return (review['verdict'] == 'unclear' and stamp is None) or (
        review['verdict'] == 'observed' and type(stamp) in (float, int) and stamp in timestamps
    )
import re

