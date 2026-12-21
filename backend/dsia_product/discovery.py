"""Conservative schema-bound compilation of supported natural-language data operations."""
import re
from pathlib import Path
from . import rules, schema_intel, tabular, media
from .semantic import verify_semantics

class Ambiguous(ValueError):
    pass

def words(name):
    return re.findall(r"[a-z0-9]+", name.lower().replace("_"," "))

def singular(word):
    if word.endswith("ies"):return word[:-3]+"y"
    if word.endswith("s") and not word.endswith("ss"):return word[:-1]
    return word

def named(text,name):
    return bool(re.search(r"(?<![\w])"+re.escape(name.lower())+r"(?![\w])",text.lower()))

def mention(text,name):
    if named(text,name):return True
    aliases=words(name)
    if len(aliases)==1:return any(singular(w)==singular(aliases[0]) for w in words(text))
    return bool(re.search(r"\b"+r"[ _-]+".join(re.escape(w) for w in aliases)+r"\b",text.lower()))

def excluded(text,name):
    return bool(re.search(r"(?:ignore|exclude|omit|without|do not (?:use|count))\s+(?:the\s+)?"+re.escape(name.lower())+r"(?![\w])",text.lower()))

def table_mentions(text,tables):
    return [name for name in tables if mention(text,Path(name).stem) and not excluded(text,Path(name).stem)]

def choose_table(text,tables,needed=()):
    options=[n for n,p in tables.items() if set(needed)<=set(p["columns"])]
    explicit=[n for n in options if mention(text,Path(n).stem) and not excluded(text,Path(n).stem)]
    if len(explicit)==1:return explicit[0]
    if explicit:raise Ambiguous("Multiple source tables match the requirement")
    if len(options)==1 and not table_mentions(text,tables):return options[0]
    raise Ambiguous("Unique source table is not established")

def filters(text,profile):
    result={}
    for col,info in profile["profiles"].items():
        if info["numeric"] or info["temporal"]:continue
        exact=re.search(r"(?<![\w])"+re.escape(col.lower())+r"\s*(?:=|equal to\s+|equals?\s+|is\s+)\s*['\"]?([\w-]+)",text.lower())
        if exact:
            matches=[v for v in info["distinct"] if v.lower()==exact[1]]
            # Explicit predicate may legitimately match no current records.
            result[col]=matches[0] if len(matches)==1 else exact[1]
            continue
        matches=[v for v in info["distinct"] if len(v)>=2 and named(text,v) and not excluded(text,v) and not re.search(r"\b"+re.escape(v.lower())+r"\s+(?:utilization|the ratio|results?)\b",text)]
        if len(matches)>1:raise Ambiguous("Multiple values mentioned for "+col)
        if matches:result[col]=matches[0]
    return result

def group_columns(text,profile):
    cols=profile["columns"]
    clauses=re.findall(r"(?:grouped by|broken down by)\s+(?:both\s+)?([\w]+)(?:\s+(?:and|,)\s+([\w]+))?",text.lower())
    if clauses:
        names=[x for pair in clauses for x in pair if x]
        if not all(x in cols for x in names):raise Ambiguous("Grouping column not found")
        return list(dict.fromkeys(names))
    per=re.findall(r"\bper[- ]([\w]+)",text.lower())
    return list(dict.fromkeys(x for x in per if x in cols))

def numeric(text,profile,exclude=(),prefer=""):
    cols=[c for c,p in profile["profiles"].items() if p["numeric"] and c not in exclude]
    explicit=[c for c in cols if named(prefer,c)] if prefer else []
    if len(explicit)==1:return explicit[0]
    explicit=[c for c in cols if named(text,c)]
    if len(explicit)==1:return explicit[0]
    pool=explicit or cols
    tokens={singular(w) for w in words(prefer or text)}
    scores={c:len(tokens&{singular(w) for w in words(c)}) for c in pool}
    best=max(scores.values(),default=0)
    winners=[c for c,v in scores.items() if v==best and v>0]
    if len(winners)!=1:raise Ambiguous("Numeric measure not uniquely bound")
    return winners[0]

def column_after(text,pattern,profile,condition):
    match=re.search(pattern,text.lower())
    if match and match[1] in profile["profiles"] and condition(profile["profiles"][match[1]]):return match[1]
    candidates=[c for c,p in profile["profiles"].items() if condition(p) and named(text,c)]
    if len(candidates)==1:return candidates[0]
    raise Ambiguous("Required source column is not uniquely established")

def block_reason(text):
    if re.search(r"\b(contractual|contracts?|sla|tariffs?|compensation|reimbursements?|penalt(?:y|ies)|scholarships?)\b",text.lower()):
        return "Contractual rates or source evidence require a separately verified methodology."
    if re.search(r"\b(best|optimal)\b",text.lower()) and re.search(r"\b(clarification|not specified|ambiguous)\b",text.lower()):
        return "Objective or tie-break criteria are unspecified."
    return None

def compile_requirement(req,schema):
    text=req["text"].lower();tables=schema["tables"]
    if not tables or block_reason(text) or any(k in text for k in ("threshold", "exceeding", "authorized payment", "shortest path", "minimum distance path", "spanning tree", "knapsack", "within budget", "non-overlapping", "z-score", "outlier", "anomalies", "deduplicate", "unique entities")):return None
    base={"id":"auto-"+req["id"].lower(),"requirement_id":req["id"]}
    try:
        cutoff=re.search(r"\d{4}-\d{2}-\d{2}t\d{2}:\d{2}:\d{2}",text)
        if cutoff and re.search(r"latest|most recent",text):
            sources={n:p for n,p in tables.items() if any(x["temporal"] for x in p["profiles"].values())}
            name=choose_table(text,sources);p=sources[name]
            timestamp=column_after(text,r"(?:ordered by|using)\s+(\w+)",p,lambda x:x["temporal"]) if any(named(text,c) and v["temporal"] for c,v in p["profiles"].items()) else next((c for c,v in p["profiles"].items() if v["temporal"]),None)
            if not timestamp:raise Ambiguous("Timestamp source missing")
            key=column_after(text,r"\b(?:by|per)\s+(\w+)",p,lambda x:not x["temporal"])
            measure=numeric(text,p,prefer=(re.search(r"\bsum\s+([\w ]+?)(?:\s+once|\s+and|\s+return|\.|;|$)",text) or [None,text])[1])
            plan={**base,"file":name,"operation":"latest_cutoff_sum","column":measure,"dedup_by":key,"cutoff_column":timestamp,"cutoff":cutoff[0].upper(),"filters":filters(text,p)}
        elif re.search(r"\bjoin\b|\brank\b.*\butilization\b|\b(?:no|without)\b.*\brecord",text) and ("roster" in text or "capacity" in text or "utilization" in text or "join" in text or "list each" in text):
            op="anti_join" if re.search(r"\blist\b.*\b(?:no|without)\b",text) else "rank_utilization" if "rank" in text else "join_capacity"
            candidates=[]
            for rel in schema["joins"]:
                fact,dim,key=rel["fact"],rel["dim"],rel["on"]
                if not (mention(text,Path(dim).stem) and (mention(text,Path(fact).stem) or op=="rank_utilization")) or any(excluded(text,Path(n).stem) for n in (fact,dim)):continue
                if any(named(text,c) for c in tables[fact]["columns"] if c==key) or not re.search(r"\b(?:on|via)\s+\w+",text):
                    d=tables[dim];p=tables[fact]
                    try:
                        if op=="anti_join": extra={}
                        else:
                            caps=[c for c,v in d["profiles"].items() if v["numeric"] and c!=key]
                            named_caps=[c for c in caps if named(text,c)]
                            if len(named_caps)==1:capacity=named_caps[0]
                            elif len(caps)==1:capacity=caps[0]
                            else:continue
                            measure=numeric(text,p,exclude=(key,),prefer=(re.search(r"(?:\bsum\s*\(?|\bused\s+|\btotal\s+)([\w]+)",text) or [None,text])[1])
                            extra={"column":measure,"capacity_column":capacity}
                        candidates.append({**base,"file":fact,"join_file":dim,"join_on":key,"operation":op,"filters":filters(text,p),**extra})
                    except Ambiguous:continue
            if len(candidates)!=1:raise Ambiguous("Join relationship not uniquely established")
            plan=candidates[0]
        elif re.search(r"\bratio\b|\bdivided by\b",text):
            expr=re.search(r"sum\s*\(\s*(\w+)\s*\)\s*/\s*sum\s*\(\s*(\w+)\s*\)",text) or re.search(r"(\w+)\s+divided by\s+(\w+)",text)
            if not expr:raise Ambiguous("Ratio operands not established")
            n,d=expr.groups();name=choose_table(text,tables,(n,d));p=tables[name]
            if not all(p["profiles"][c]["numeric"] for c in (n,d)):raise Ambiguous("Ratio operands must be numeric")
            plan={**base,"file":name,"operation":"ratio","numerator":n,"denominator":d,"overall":"overall" in text,"group_by":group_columns(text,p),"filters":filters(text,p)}
        else:
            name=choose_table(text,tables);p=tables[name];groups=group_columns(text,p);f=filters(text,p)
            count=bool(re.search(r"\bcount\b|how many",text))
            op="count" if count else "mean" if re.search(r"\b(mean|average)\b",text) else "max" if re.search(r"\b(max|maximum)\b",text) else "min" if re.search(r"\b(min|minimum)\b",text) else "sum" if re.search(r"\b(sum|total)\b",text) else None
            if not op and re.search(r"\bcalculate\b",text) and groups and len([c for c,v in p["profiles"].items() if v["numeric"] and named(text,c)])==1:op="sum"
            if not op:raise Ambiguous("Unsupported operation")
            plan={**base,"file":name,"operation":op,"group_by":groups,"filters":f}
            if op!="count":plan["column"]=numeric(text,p,exclude=groups+list(f))
        return rules.validate_rule(plan)
    except (Ambiguous,ValueError,KeyError,TypeError):return None

def discover_rules(problem,inventory,dataset_root=None):
    if dataset_root is None:return []
    schema=schema_intel.profile_dataset(dataset_root,inventory)
    compiled=[]
    for req in rules.requirements(problem):
        plan=tabular.compile_requirement(req,inventory) or media.compile_requirement(req,inventory)
        if plan is not None:
            compiled.append(plan)
            continue
        text=req["text"].lower()
        if re.search(r"\b[\w.-]+\.(?:json|sqlite3?|db|png|wav)\b",text):continue
        # Never fall through to a simpler aggregate when a complex obligation was not compiled.
        if re.search(r"\b(distinct|median|weighted|percentile|variance|standard deviation)\b|(?:>=|<=|!=|\s>\s|\s<\s)|\w+\s+\*\s+\w+|\w+\s+-\s+\w+",text):
            continue
        plan=compile_requirement(req,schema)
        if plan is not None and verify_semantics(req,plan,schema)[0]=="PASS":
            compiled.append(plan)
    return compiled
