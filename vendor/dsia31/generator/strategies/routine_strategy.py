"""Routine requirements derived from explicit request text."""
import re

def family(request):
    q=request["question"].lower()
    if "all audited qr sessions" in q:return "unresolved_audit_population"
    if q.startswith("can we commit the last") and re.search(r"require at least \d+ confirmed outcomes",q):return "minimum_confirmed_rollout"
    if q.startswith("where would the next spend") and "which breakdown matters" in q:return "scope_breakdown"
    if q.startswith("the client asks why") and "final result" in q:return "funnel_reconciliation"
    if q.startswith("which additional spend can we actually use"):return "capacity_rollout"
    if q.startswith("which creative earns the next") and "caps the" in q:return "direct_objective"
    if q.startswith("the latest performance deck credits") and "use the available room" in q:return "planning_objective"
    if "latest signed seven-day reconciliation" in q:return "signed_reconciliation"
    if q.startswith("a past campaign report looks stronger") and "reference extract" in q:return "reference_comparability"
    return "production_source_only"
