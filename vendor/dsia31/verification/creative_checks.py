"""Independent semantic contract for source-bound signed clearance and explicit copy hypotheses."""
import re
def check(request,data,row,prior_same_booking,family):
    issues=[]
    def need(ok,msg):
        if not ok:issues.append(msg)
    recs=data["creative_recommendations_json"];comparisons=data["comparisons_json"]
    if len(recs)!=1:return ["exactly one source-bound creative instruction needed"]
    rec=recs[0];change=rec.get("proposed_change","");reference=rec.get("reference","")
    metrics=[m for m in data["decision_metrics_json"] if m["ad_variant_id"]==rec["ad_variant_id"]]
    if len(metrics)!=1:return ["creative and metric source mismatch"]
    approval=metrics[0].get("creative_clearance",{})
    need(approval.get("approved",approval.get("approved_visual")) is True and approval.get("observation")==reference and reference in change,"actual approved cue explicitly retained")
    need(prior_same_booking,"booking differs from prior whole-case audit")
    need(all(word in change for word in ["opening message","asset","offer","CTA","audience","measurement"]),"single copy change and retained controls")
    q=request["question"];sentences=re.split(r"(?<=[.!?])\s+",q)
    explicit=next((s for s in sentences if re.match(r"(Would|Should|Does|Could)\b",s,re.I) and s.endswith("?")),None)
    source=next((s for s in sentences if re.match(r"(Count|Credit|Use the first|A workspace counts|A gift claim counts|A first app order counts|A claim counts)\b",s,re.I)),None)
    if explicit:need(explicit in change and "hypothesis" in change,"exact requested hypothesis")
    elif "video segment report" in q.lower():
        need("working pickup-time choice" in change and "strongest observed click rate" in row["rationale"],"segment-driven proposed cue")
    elif "report both completed arms" in q.lower():
        need(bool(source and source in change),"new opening anchored to request qualifying action")
    # A pure clearance request needs the exact approved cue; no novel claim is required.
    if "report both completed arms" in q.lower() or family=="request_visual_approval":
        proposed=[x for x in comparisons if x["status"]=="proposed"]
        need(len(proposed)==1,"one proposed comparison")
        if proposed:
            c=proposed[0]
            need(len(c["varied"])==1 and len(c["arms"])==2 and c["arms"][0]!=c["arms"][1],"isolated comparison")
            held=" ".join(c["held_fixed"]).lower()
            need(all(k in held for k in ["offer","cta","audience","placement"]),"controlled comparison settings")
            need(request["success_event"] in c["decision_rule"] and request["secondary_metric"] in c["decision_rule"],"settled decision rule")
    return issues
