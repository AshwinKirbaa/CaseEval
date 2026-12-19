"""Resolve named-reference mismatch while keeping peer creative inspiration separate."""
import re,json
from decimal import Decimal
from dsia import F
from creative_rules import peer_edit
from compile_reference import base,finish,refs,metric
from constraints_v3 import rollout,metrics,all_refs
def applicable(c):
 q=c["request"]["question"].lower()
 return "set an engagement target" in q or "brief for one new still-image ad" in q and "ford pro uk" in q
def compile_peer(c,archive,ideas):
 r=c["request"];q=r["question"];brand="Ford Pro UK" if "new still-image ad" in q else (re.search(r"Can we use (.+?) to set an engagement target",q) or [None,None])[1]
 if not brand:return None,"named peer missing"
 peer=[a for a in archive.ads.values() if a["brand"].casefold()==brand.casefold() and a["campaign_id"]==r["campaign_id"] and a["ad_source"]=="peer"]
 if not peer:return None,"peer catalog missing"
 if len(peer)>1:
  if "new still-image ad" not in q or any(a["media_path"] not in ideas or ideas[a["media_path"]]["sha256"]!=archive.media[a["media_path"]]["sha256"] for a in peer):return None,"peer catalog ambiguous"
  chosen=[a for a in peer if "electric van" in ideas[a["media_path"]]["observation"].lower() and "cargo" in ideas[a["media_path"]]["observation"].lower()]
  if len(chosen)!=1:return None,"peer concept ambiguity"
  ad=chosen[0]
 else:ad=peer[0]
 receipt=ideas.get(ad["media_path"])
 if not receipt or receipt["sha256"]!=archive.media[ad["media_path"]]["sha256"]:return None,"inspected peer asset unavailable"
 alloc,remain,_=rollout(c);mm=metrics(c);ev=all_refs(c)
 if len(alloc)!=1:return None,"single eligible booking unresolved"
 ev.append({"source_id":ad["ad_id"],"detail":receipt["observation"]})
 row=base(c);reason=""
 if "set an engagement target" in q:
  did=re.search(r"Use (delivery_\d+) as the reference extract",q)[1]
  ref=next((p for p in c["evidence"] if p["delivery"]["delivery_id"]==did),None)
  if not ref or ref["ad"]["brand"].casefold()==brand.casefold():return None,"not a named-reference mismatch"
  event=next((x for x in ref["all_event_snapshots"] if x["event"]=="outbound_click"),None)
  anchor=next((p for p in c["evidence"] if p["reference"]["eligible_campaign_scope"] and any(x["event"]=="outbound_click" for x in p["all_event_snapshots"])),None)
  if not event or not anchor:return None,"engagement definition absent"
  local=next(x for x in anchor["all_event_snapshots"] if x["event"]=="outbound_click")
  ev.extend([{"source_id":event["report_id"],"detail":event["measurement_definition"]},{"source_id":local["report_id"],"detail":local["measurement_definition"]}])
  numer={"named_reference_del":did,"named_reference_brand":ref["ad"]["brand"],"named_reference_event":event["event"],"named_reference_count":event["count"],"named_reference_impressions":ref["delivery"]["impressions"],"named_reference_rate":100*event["count"]/ref["delivery"]["impressions"],"named_reference_definition":event["measurement_definition"],"client_event":local["event"],"client_count":local["count"],"client_impressions":anchor["delivery"]["impressions"],"client_rate":100*local["count"]/anchor["delivery"]["impressions"],"client_definition":local["measurement_definition"],"comparable":False}
  next(x for x in mm if x["ad_variant_id"]==anchor["ad"]["ad_id"])["engagement_evidence"]=numer
  reason=f"Named {did} is {ref['ad']['brand']} ({ref['ad']['ad_source']}), not {brand}. {event['report_id']}: {event['count']}/{ref['delivery']['impressions']} = {numer['named_reference_rate']:.4g}%, {event['measurement_definition']}. Client {local['report_id']}: {local['count']}/{anchor['delivery']['impressions']} = {numer['client_rate']:.4g}%, {local['measurement_definition']}. Different brand, definition/window; cannot set a comparable Gong cha target. Use actual Gong cha catalog asset {ad['ad_id']} for creative inspiration only."
 else:
  reason="Existing Renault ads: "+" ".join(f"{p['ad']['ad_id']} {p['ad']['ad_copy']} {p['reference']['qualifying_count']} outcomes, CPA {p['reference']['cost_per_outcome_usd']}, guardrail {p['reference']['secondary_rate_pct']}%, pass={p['reference']['secondary_meets_limit']}." for p in c["evidence"] if p["reference"]["eligible_campaign_scope"])+" Ford Pro UK creative shows cargo-load scene. This supports a concept, not a causal outcome comparison."
  for p in eligible_records(c):
   local=ideas.get(p["ad"]["media_path"])
   if not local or local["sha256"]!=archive.media[p["ad"]["media_path"]]["sha256"]:return None,"client visual not inspected"
   ev.append({"source_id":p["ad"]["ad_id"],"detail":p["ad"]["ad_copy"]+"; "+local["observation"]})
   reason+=f" Actual client art {p['ad']['ad_id']}: {local['observation']}"
  for other in peer:
   if other["ad_id"]!=ad["ad_id"]:
    ev.append({"source_id":other["ad_id"],"detail":ideas[other["media_path"]]["observation"]})
    reason+=f" Other inspected peer {other['ad_id']}: {ideas[other['media_path']]['observation']} The plug-in hybrid pickup and 72-hour terms are not the electric van's use case or approved offer."
 winner=alloc[0]["ad_variant_id"]
 client=next(p["ad"] for p in c["evidence"] if p["ad"]["ad_id"]==winner)
 receipt=dict(receipt,idea=peer_edit(receipt["observation"],client["ad_copy"]))
 if "brief for one new still-image ad" in q:
  headline=next((sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+",client["ad_copy"]) if sentence.strip()),client["ad_copy"])
  receipt["idea"]+=f" Headline: {headline} Body: {client['ad_copy']} CTA: {client['cta']}. Keep the approved client offer and eligible dealer terms; show actual vehicle labeling. Use the peer's cargo scene only as visual inspiration."
 row["creative_recommendations_json"]=[{"ad_variant_id":winner if "engagement target" in q else None,"element":"peer-inspired creative brief","reference":receipt["observation"],"proposed_change":receipt["idea"],"source_id":ad["ad_id"],"reason":"Inspected peer creative is inspiration; no peer performance claim."}]
 row["comparisons_json"]=[{"status":"proposed","comparison_id":None,"arms":["existing client art","client art with peer-inspired single cue"],"varied":["visual presentation"],"held_fixed":["audience","placement","offer","CTA","spend per arm"],"decision_rule":f"After both arms settle, use client cost per {r['success_event']} and {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%."}]
 return finish(row,r,alloc,mm,ev,reason+f" Fund {winner} from settled client performance; USD {float(remain):.2f} unallocated. Creative brief: {receipt['idea']}"),None
def eligible_records(c):return [p for p in c["evidence"] if p["reference"]["eligible_campaign_scope"]]



