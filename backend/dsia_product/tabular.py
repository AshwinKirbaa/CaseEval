"""Schema-bound tabular sources and composable exact arithmetic strategies."""
import csv
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from fractions import Fraction
from .datasets import asset, quote, sha_file

OPS = {"distinct_count", "median", "weighted_mean", "sum_product", "sum_difference", "filtered_count", "filtered_sum", "filtered_mean", "filtered_min", "filtered_max"}
METRICS = {"distinct_count": 1, "median": 1, "weighted_mean": 2, "sum_product": 2, "sum_difference": 2, "filtered_count": 0, "filtered_sum": 1, "filtered_mean": 1, "filtered_min": 1, "filtered_max": 1}
COMPARATORS = {"=": lambda a,b:a==b, "!=":lambda a,b:a!=b, ">":lambda a,b:a>b, ">=":lambda a,b:a>=b, "<":lambda a,b:a<b, "<=":lambda a,b:a<=b}

def source_rows(root, name, table=None):
    path = asset(root, name)
    if path.suffix.lower()==".csv":
        with path.open(encoding="utf-8-sig",newline="") as handle:
            reader=csv.DictReader(handle)
            columns=reader.fieldnames or []
            rows=list(reader)
    elif path.suffix.lower()==".json":
        rows=json.loads(path.read_text(encoding="utf-8-sig"),parse_float=str)
        if not isinstance(rows,list) or not rows or not all(isinstance(r,dict) for r in rows):
            raise ValueError("JSON must contain a nonempty array of flat records")
        columns=list(rows[0])
    elif path.suffix.lower() in {".db",".sqlite",".sqlite3"} and table:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            cursor=db.execute("SELECT * FROM "+quote(table))
            columns=[x[0] for x in cursor.description]
            rows=[dict(zip(columns,r)) for r in cursor]
    else:
        raise ValueError("Unsupported tabular source")
    if not columns or len(set(columns))!=len(columns):
        raise ValueError("Missing or duplicate source columns")
    if any(set(row)!=set(columns) or any(v is None or isinstance(v,(dict,list,bytes,bool)) for v in row.values()) for row in rows):
        raise ValueError("Missing or non-scalar tabular value")
    return columns,[{c:str(r[c]) for c in columns} for r in rows]

def sources(inventory):
    for f in inventory["files"]:
        if f["kind"] in {"csv","json"} and f.get("columns"):
            yield f["path"],None,f["columns"]
        for t in f.get("tables",[]):
            yield f["path"],t["name"],t["columns"]

def compile_requirement(req, inventory):
    """Recognize explicit compositional calculations; reject unmatched clauses."""
    text=req["text"].strip().rstrip(".")
    ident=r"([A-Za-z_]\w*)"
    # Explicit source and metric grammar keeps uncertain free-text out of this path.
    source=re.match(r"(?i)^from\s+([\w./-]+)(?:::(\w+))?\s*,?\s*(?:calculate|compute|report|count|find)\s+(.+)$",text)
    if not source:return None
    name,table,tail=source.groups()
    matches=[(file,t,cols) for file,t,cols in sources(inventory) if file.lower()==name.lower() and (t or "").lower()==(table or "").lower()]
    if len(matches)!=1:return None
    file,table,columns=matches[0]
    operands=[];predicates=[];groups=[]
    split=re.split(r"\s+where\s+",tail,flags=re.I,maxsplit=1)
    metric=split[0]; predicate_text=split[1] if len(split)==2 else ""
    for part in ("metric","predicate"):
        value=metric if part=="metric" else predicate_text
        group=re.search(r"\s+grouped by\s+([\w]+(?:\s*(?:,|and)\s*[\w]+)*)$",value,re.I)
        if group:
            if groups:return None
            groups=re.split(r"\s*(?:,|\band\b)\s*",group[1],flags=re.I)
            if part=="metric":metric=value[:group.start()]
            else:predicate_text=value[:group.start()]
    if predicate_text:
        for clause in re.split(r"\s+and\s+",predicate_text,flags=re.I):
            match=re.fullmatch(ident+r'\s*(>=|<=|!=|=|>|<)\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s]+))',clause)
            if not match:return None
            col,op,*values=match.groups()
            val=next(v for v in values if v is not None)
            numeric=op not in {"=","!="} or bool(re.fullmatch(r"-?\d+(?:\.\d+)?",val))
            predicates.append({"column":col,"operator":op,"value":val,"numeric":numeric})
    patterns=[
        ("distinct_count",r"(?:the\s+)?(?:distinct count of|distinct)\s+"+ident),
        ("median",r"(?:the\s+)?median(?: of)?\s+"+ident),
        ("weighted_mean",r"(?:the\s+)?weighted (?:mean|average)(?: of)?\s+"+ident+r"\s+weighted by\s+"+ident),
        ("sum_product",r"(?:the\s+)?sum of\s+"+ident+r"\s*\*\s*"+ident),
        ("sum_difference",r"(?:the\s+)?sum of\s+"+ident+r"\s*-\s*"+ident),
        ("filtered_count",r"(?:the\s+)?(?:count of\s+)?(?:records|rows)"),
        ("filtered_sum",r"(?:the\s+)?sum(?: of)?\s+"+ident),
        ("filtered_mean",r"(?:the\s+)?(?:mean|average)(?: of)?\s+"+ident),
        ("filtered_min",r"(?:the\s+)?(?:min|minimum)(?: of)?\s+"+ident),
        ("filtered_max",r"(?:the\s+)?(?:max|maximum)(?: of)?\s+"+ident),
    ]
    for op,pattern in patterns:
        match=re.fullmatch(pattern,metric.strip(),re.I)
        if match:
            operands=list(match.groups());break
    else:return None
    if not set(operands+groups+[p["column"] for p in predicates])<=set(columns):return None
    return {"id":"auto-"+req["id"].lower(),"requirement_id":req["id"],"file":file,"table":table,"operation":op,"operands":operands,"predicates":predicates,"group_by":groups}

def validate(rule):
    if rule["operation"] not in OPS or len(rule.get("operands",[]))!=METRICS[rule["operation"]]:
        raise ValueError("Invalid compositional operation")
    if any(p.get("operator") not in COMPARATORS or type(p.get("numeric")) is not bool for p in rule.get("predicates",[])):
        raise ValueError("Invalid predicate")
    if len(set(rule.get("group_by",[])))!=len(rule.get("group_by",[])):
        raise ValueError("Duplicate grouping column")
    return rule

def select(row,predicates):
    for p in predicates:
        a,b=row[p["column"]],p["value"]
        if p["numeric"]:a,b=Fraction(a),Fraction(b)
        if not COMPARATORS[p["operator"]](a,b):return False
    return True

def render(value):
    return None if value is None else str(value)

def aggregate(op,rows,cols):
    if op=="filtered_count":return len(rows)
    if op=="distinct_count":return len({r[cols[0]] for r in rows})
    values=[Fraction(r[cols[0]]) for r in rows]
    if op=="filtered_sum":return sum(values)
    if op=="filtered_mean":return sum(values)/len(values) if values else None
    if op=="filtered_min":return min(values) if values else None
    if op=="filtered_max":return max(values) if values else None
    if op=="median":
        if not values:return None
        values.sort();n=len(values)
        return (values[(n-1)//2]+values[n//2])/2
    weights=[Fraction(r[cols[1]]) for r in rows]
    if op=="weighted_mean":
        if any(w<0 for w in weights):raise ValueError("Negative weights")
        return sum(a*b for a,b in zip(values,weights))/sum(weights)
    if op=="sum_product":return sum(a*b for a,b in zip(values,weights))
    return sum(a-b for a,b in zip(values,weights))

def execute(root,rule):
    validate(rule)
    columns,rows=source_rows(root,rule["file"],rule.get("table"))
    needed=set(rule["operands"]+rule["group_by"]+[p["column"] for p in rule["predicates"]])
    if not needed<=set(columns):raise ValueError("Source schema mismatch")
    relevant=defaultdict(list);refs=[]
    for index,row in enumerate(rows,1):
        if select(row,rule["predicates"]):
            relevant[tuple(row[c] for c in rule["group_by"])].append(row)
            if len(refs)<20:refs.append({"source":rule["file"],"table":rule.get("table"),"record":index,"fields":{c:row[c] for c in sorted(needed)}})
    if not relevant and not rule["group_by"]:relevant[()]=[]
    values=[{"group":list(group),"value":render(aggregate(rule["operation"],records,rule["operands"]))} for group,records in sorted(relevant.items())]
    return {"values":values,"evidence":refs,"matched_rows":sum(map(len,relevant.values())),"sha256":sha_file(asset(root,rule["file"]))}

def reference(root,rule):
    """Independent SQL filter/group evaluation with separate exact aggregates."""
    columns,rows=source_rows(root,rule["file"],rule.get("table"))
    op=rule["operation"];keys=rule["group_by"];args=rule["operands"]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE input ("+",".join(quote(c)+" TEXT" for c in columns)+")")
        db.executemany("INSERT INTO input VALUES ("+",".join("?" for _ in columns)+")",[[r[c] for c in columns] for r in rows])
        def compare(a,b):
            x,y=Fraction(a),Fraction(b);return (x>y)-(x<y)
        db.create_function("rational_compare",2,compare)
        class Exact:
            def __init__(self):self.n=0;self.total=Fraction(0);self.den=Fraction(0);self.sorted_values=[]
            def step(self,*values):
                a=Fraction(values[0]);self.n+=1
                if op in {"median","filtered_min","filtered_max"}:self.sorted_values.append(a)
                elif len(values)==1:self.total+=a
                else:
                    b=Fraction(values[1])
                    if op=="weighted_mean" and b<0:raise ValueError("Negative weight")
                    self.den+=b;self.total+=a-b if op=="sum_difference" else a*b
            def finalize(self):
                if op=="filtered_min":return str(min(self.sorted_values))
                if op=="filtered_max":return str(max(self.sorted_values))
                if op=="filtered_mean":return str(self.total/self.n)
                if op=="median":
                    ordered=sorted(self.sorted_values);n=len(ordered)
                    return str(ordered[n//2]) if n%2 else str((ordered[n//2-1]+ordered[n//2])/2)
                return str(self.total/self.den if op=="weighted_mean" else self.total)
        if op=="filtered_count":expr="COUNT(*)"
        elif op=="distinct_count":expr="COUNT(DISTINCT "+quote(args[0])+")"
        else:
            db.create_aggregate("exact_value",len(args),Exact)
            expr="exact_value("+",".join(map(quote,args))+")"
        conditions=[];params=[]
        for p in rule["predicates"]:
            col=quote(p["column"]);operator=p["operator"];params.append(p["value"])
            conditions.append("rational_compare("+col+",?)"+operator+"0" if p["numeric"] else col+operator+"?")
        grouping=",".join(map(quote,keys))
        sql="SELECT "+(grouping+"," if grouping else "")+expr+" FROM input"+(" WHERE "+" AND ".join(conditions) if conditions else "")+(" GROUP BY "+grouping+" ORDER BY "+grouping if grouping else "")
        output=[]
        for row in db.execute(sql,params):
            value=row[-1]
            if value is None and op in {"filtered_sum","sum_product","sum_difference"}:value="0"
            if value is None and op=="weighted_mean":raise ValueError("No positive weight")
            output.append({"group":list(row[:-1]),"value":render(value)})
        return output
