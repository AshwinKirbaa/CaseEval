"""Fresh verification of an independently generated peer-inspired presentation."""
def check(sql,request,row,receipt):
    import json
    data={k:json.loads(v) for k,v in row.items() if k.endswith("_json")}
    creative=data["creative_recommendations_json"];comp=data["comparisons_json"]
    if len(creative)!=1 or len(comp)!=1:return ["one peer idea and one controlled comparison required"]
    creative=creative[0];comp=comp[0]
    if receipt is None or receipt["observation"]!=creative.get("reference"):return ["actual peer observation missing"]
    obs=receipt["observation"].lower();idea=creative["proposed_change"];lower=idea.lower()
    # Independently specify what makes each evidence-derived idea a concrete visual transfer.
    required=next((words for cue,words in (
      ("shopping bags",["headline","product"]),
      ("white background",["one","product","white background"]),
      ("dark open-ear clip",["close-up","fit"]),
      ("yellow gift-tag",["centered","gift-tag"]),
      ("wrapped gifts",["wrapped gifts","festive"]),
      ("merchant counter",["merchant-counter","setup headline"]),
      ("message bubble",["close-up","message bubble"]),
      ("three drinks",["featured client drink","topping"]),
      ("cargo space",["vehicle","cargo area","boxes"]),
      ("breakfast sandwich",["pickup customer","food and drink"])) if cue in obs),None)
    if required is None or not all(x in lower for x in required):return ["specific observed visual cue not transferred"]
    winner=next(iter(data["allocations_json"]),None)
    if not winner:return ["client booking absent"]
    ad=sql.first("SELECT * FROM ads.ads WHERE ad_id=?",winner["ad_variant_id"])
    if not ad or ad["ad_source"]!="campaign" or ad["ad_copy"] not in idea:return ["real client product claim not retained"]
    held=" ".join(comp["held_fixed"]).lower()
    if len(comp["varied"])!=1 or not all(x in held for x in ["offer","cta","audience","placement"]) or "change only visual presentation" not in lower:return ["isolated visual variation not established"]
    if request["secondary_metric"] not in comp["decision_rule"]:return ["client guardrail absent"]
    return []
