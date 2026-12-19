"""Independent single-delivery metric assertions reused by domain verifiers."""
from decimal import Decimal

def verify_metrics(sql, request, row, positions):
    errors=[]
    d=lambda n:Decimal(str(n))
    for m in row["decision_metrics_json"]:
        matches=[p for p in positions if p["ad_id"]==m["ad_variant_id"] and p["scope_id"]==m["scope"]["scope_id"] and (not m.get("delivery_id") or p["delivery_id"]==m["delivery_id"])]
        if len(matches)!=1:
            errors.append("metric delivery attribution")
            continue
        p=matches[0];did=p["delivery_id"]
        o=sql.snapshot("outcome_reports",did,request["as_of"],"event",request["success_event"],"outcome")
        g=sql.snapshot("secondary_reports",did,request["as_of"],"metric",request["secondary_metric"])
        if not o or not g or not o["count"] or g["numerator"] is None or not g["denominator"]:
            errors.append("settled metric source")
            continue
        value=d(p["spend_usd"])/o["count"];rate=d(g["numerator"])*100/g["denominator"]
        if m["qualifying_outcomes"]!=o["count"] or abs(d(m["primary"]["value"])-value)>d(".00000001") or abs(d(m["secondary"]["value"])-rate)>d(".00000001"):
            errors.append("independent delivery metric")
    return errors
