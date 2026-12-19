"""Explicit deterministic CSV aggregation strategies and independent reference verification."""
import csv, json, sqlite3, re
from collections import defaultdict
from contextlib import closing
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from .datasets import asset,sha_file,quote,fingerprint
from . import tabular, media

OPS={"count","sum","mean","min","max","ratio","join_capacity","latest_cutoff_sum","rank_utilization","anti_join"}
def requirements(problem):
    lines=[re.sub(r"^\s*(?:[-*]|\d+[.)])\s+","",line.strip()) for line in problem.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return [{"id":f"R{i+1}","text":line,"fingerprint":fingerprint(line)} for i,line in enumerate(lines)] or [{"id":"R1","text":problem,"fingerprint":fingerprint(problem)}]

def validate_rule(rule):
    if rule.get("operation") in tabular.OPS:return tabular.validate(rule)
    if rule.get("operation") in media.OPS:return rule
    allowed={"id","requirement_id","file","operation","column","numerator","denominator","overall","join_file","join_on","capacity_column","cutoff_column","cutoff","dedup_by","group_by","filters","expected"}
    if set(rule)-allowed:raise ValueError("Unknown rule fields: "+", ".join(sorted(set(rule)-allowed)))
    if not all(isinstance(rule.get(k),str) and rule[k].strip() for k in ("id","requirement_id","file","operation")):raise ValueError("Rule requires id, requirement_id, file and operation")
    if rule["operation"] not in OPS:raise ValueError("Unsupported operation: "+rule["operation"])
    if rule["operation"] in {"sum","mean","min","max","join_capacity","latest_cutoff_sum","rank_utilization"} and not isinstance(rule.get("column"),str):raise ValueError("Numeric operation requires column")
    if rule["operation"]=="ratio" and not (isinstance(rule.get("numerator"),str) and isinstance(rule.get("denominator"),str)):raise ValueError("ratio requires numerator and denominator")
    if not isinstance(rule.get("group_by",[]),list) or not all(isinstance(x,str) for x in rule.get("group_by",[])):raise ValueError("group_by must be a list of column names")
    if len(set(rule.get("group_by",[])))!=len(rule.get("group_by",[])):raise ValueError("Duplicate group column")
    if not isinstance(rule.get("filters",{}),dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in rule.get("filters",{}).items()):raise ValueError("filters must map column names to exact string values")
    return rule

def format_number(value):
    with localcontext() as ctx:
        ctx.prec=40
        if isinstance(value,Fraction):value=Decimal(value.numerator)/Decimal(value.denominator)
        if isinstance(value,int):return str(value)
        if not value.is_finite():raise ValueError("Nonfinite numeric value")
        return format(value.normalize(),"f") if value else "0"

def format_fraction(f):
    return f"{f.numerator}/{f.denominator}" if f.denominator!=1 else str(f.numerator)

def required_columns(rule):
    op=rule["operation"]
    cols=set(rule.get("group_by",[]))|set(rule.get("filters",{}))
    if op in {"sum","mean","min","max","join_capacity","latest_cutoff_sum","rank_utilization"}:cols.add(rule["column"])
    if op=="ratio":cols.update([rule["numerator"],rule["denominator"]])
    if op in {"join_capacity","rank_utilization","anti_join"}:cols.add(rule["join_on"])
    if op=="latest_cutoff_sum":cols.update([rule["cutoff_column"],rule["dedup_by"]])
    return cols

def execute(root,rule):
    if rule.get("operation") in tabular.OPS:return tabular.execute(root,rule)
    if rule.get("operation") in media.OPS:return media.execute(root,rule)
    validate_rule(rule);path=asset(root,rule["file"])
    if path.suffix.lower()!=".csv":raise ValueError("CSV aggregate requires CSV source")
    op=rule["operation"]
    if op in {"ratio","join_capacity","latest_cutoff_sum","rank_utilization","anti_join"}:
        return _execute_advanced(root,rule,path)
    groups=defaultdict(list);refs=[];matched=0
    with path.open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream)
        if not required_columns(rule)<=set(reader.fieldnames or []):raise ValueError("Required CSV columns absent")
        for row in reader:
            if None in row or any(v is None for v in row.values()):raise ValueError("Malformed CSV row")
            if not all(row[k]==v for k,v in rule.get("filters",{}).items()):continue
            matched+=1
            key=tuple(row[k] for k in rule.get("group_by",[]))
            value=1 if op=="count" else Decimal(row[rule["column"]])
            if isinstance(value,Decimal) and not value.is_finite():raise ValueError("Nonfinite numeric value")
            groups[key].append(value)
            if len(refs)<20:refs.append({"source":rule["file"],"line":reader.line_num,"fields":{k:row[k] for k in required_columns(rule)}})
    if not groups and not rule.get("group_by"):groups[()]=[]
    results=[]
    for key,values in sorted(groups.items()):
        with localcontext() as ctx:
            ctx.prec=40
            value=len(values) if op=="count" else sum(values,Decimal(0)) if op=="sum" else None if not values else format_fraction(sum(Fraction(v) for v in values)/len(values)) if op=="mean" else min(values) if op=="min" else max(values)
        results.append({"group":list(key),"value":None if value is None else (value if isinstance(value,str) else format_number(value))})
    return {"values":results,"matched_rows":matched,"evidence":refs,"file":rule["file"],"sha256":sha_file(path)}

def _read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream)
        return list(reader.fieldnames or []),list(reader)

def _execute_advanced(root,rule,path):
    op=rule["operation"];filters=rule.get("filters",{});refs=[];matched=0
    cols,rows=_read_csv(path)
    if not required_columns(rule)<=set(cols):raise ValueError("Required CSV columns absent")
    filtered=[r for r in rows if all(r[k]==v for k,v in filters.items())]
    matched=len(filtered)
    for i,r in [(i,r) for i,r in enumerate(rows) if all(r[k]==v for k,v in filters.items())][:20]:refs.append({"source":rule["file"],"line":i+2,"fields":{k:r[k] for k in required_columns(rule)}})
    if op=="ratio":
        num_c,den_c=rule["numerator"],rule["denominator"];keys=rule.get("group_by",[])
        results=[]
        if rule.get("overall"):
            f=sum(Fraction(r[num_c]) for r in filtered)/sum(Fraction(r[den_c]) for r in filtered)
            results.append({"group":["overall"],"value":format_fraction(f)})
        groups=defaultdict(list)
        for r in filtered:groups[tuple(r[k] for k in keys)].append(r)
        for key,grows in sorted(groups.items()) if keys or not rule.get("overall") else []:
            f=sum(Fraction(r[num_c]) for r in grows)/sum(Fraction(r[den_c]) for r in grows)
            results.append({"group":list(key),"value":format_fraction(f)})
        return {"values":results,"matched_rows":matched,"evidence":refs,"file":rule["file"],"sha256":sha_file(path)}
    if op=="latest_cutoff_sum":
        dedup,c_col,cutoff,val_col=rule["dedup_by"],rule["cutoff_column"],rule["cutoff"],rule["column"]
        latest={}
        for r in filtered:
            if r[c_col]<=cutoff:
                k=r[dedup]
                if k in latest and r[c_col]==latest[k][c_col] and r[val_col]!=latest[k][val_col]:raise ValueError("Conflicting selected timestamps")
                if k not in latest or r[c_col]>latest[k][c_col]:latest[k]=r
        total=sum(int(r[val_col]) for r in latest.values())
        included=sorted(latest.keys())
        timestamps={k:latest[k][c_col] for k in included}
        return {"values":[{"group":[],"value":str(total),"included_ids":included,"timestamps":timestamps}],"matched_rows":len(latest),"evidence":refs,"file":rule["file"],"sha256":sha_file(path)}
    jpath=asset(root,rule["join_file"])
    jcols,jrows=_read_csv(jpath)
    jk=rule["join_on"]
    roster=[r[jk] for r in jrows]
    if len(set(roster))!=len(roster) or any(not k for k in roster):raise ValueError("Roster key must be unique and nonempty")
    if any(r[jk] not in roster for r in filtered):raise ValueError("Selected source contains unmatched roster key")
    if op=="anti_join":
        present={r[jk] for r in filtered}
        return {"values":[{"group":[k],"value":"0"} for k in sorted({r[jk] for r in jrows}-present)],"matched_rows":matched,"evidence":refs,"file":rule["file"],"sha256":sha_file(path)}
    cap_col,val_col=rule["capacity_column"],rule["column"]
    used_by=defaultdict(int)
    for r in filtered:used_by[r[jk]]+=int(r[val_col])
    if op=="join_capacity":
        results=[]
        for jr in sorted(jrows,key=lambda x:x[jk]):
            k=jr[jk];cap=int(jr[cap_col]);used=used_by.get(k,0)
            results.append({"group":[k],"used":used,"capacity":cap,"remaining":cap-used,"overcapacity":used>cap})
        return {"values":results,"matched_rows":matched,"evidence":refs,"file":rule["file"],"sha256":sha_file(path)}
    if op=="rank_utilization":
        ranked=[]
        for jr in jrows:
            k=jr[jk];cap=int(jr[cap_col]);used=used_by.get(k,0)
            util=Fraction(used,cap)
            ranked.append((util,k,format_fraction(util)))
        ranked.sort(key=lambda x:(-x[0],x[1]))
        results=[{"group":[k],"value":u} for _,k,u in ranked]
        return {"values":results,"matched_rows":matched,"evidence":refs,"file":rule["file"],"sha256":sha_file(path)}

def reference(root,rule):
    if rule.get("operation") in tabular.OPS:return tabular.reference(root,rule)
    if rule.get("operation") in media.OPS:return media.reference(root,rule)
    """Read source separately, filter and group in SQLite, aggregate numeric values as exact fractions."""
    op=rule["operation"]
    if op in {"ratio","join_capacity","latest_cutoff_sum","rank_utilization","anti_join"}:
        return _reference_advanced(root,rule)
    path=asset(root,rule["file"]);keys=rule.get("group_by",[]);filters=rule.get("filters",{})
    class Exact:
        def __init__(self):self.values=[]
        def step(self,x):self.values.append(Fraction(x))
        def finalize(self):
            v=self.values
            result=sum(v,Fraction(0)) if op=="sum" else format_fraction(sum(v,Fraction(0))/len(v)) if op=="mean" else min(v) if op=="min" else max(v)
            return result if isinstance(result,str) else format_number(result)
    with path.open(encoding="utf-8-sig",newline="") as stream, closing(sqlite3.connect(":memory:")) as db:
        reader=csv.reader(stream);header=next(reader,[])
        if not header or len(set(header))!=len(header) or not required_columns(rule)<=set(header):raise ValueError("Invalid or missing CSV header")
        db.execute("CREATE TABLE rows("+",".join(quote(c)+" TEXT" for c in header)+")")
        db.executemany("INSERT INTO rows VALUES("+",".join("?" for _ in header)+")",reader)
        db.create_aggregate("exact_number",1,Exact)
        cols=",".join(quote(k) for k in keys);where=" AND ".join(quote(k)+"=?" for k in filters)
        select="SELECT "+(cols+"," if cols else "")+("count(*)" if op=="count" else "exact_number("+quote(rule["column"])+")")+" FROM rows"+(" WHERE "+where if where else "")+(" GROUP BY "+cols+" ORDER BY "+cols if cols else "")
        results=[]
        for row in db.execute(select,list(filters.values())):
            value=row[-1]
            if value is None and op=="sum":value="0"
            results.append({"group":list(row[:-1]),"value":None if value is None else str(value)})
    return results

class ExactSum:
    def __init__(self): self.total=Fraction(0)
    def step(self,value):
        if value is not None: self.total+=Fraction(value)
    def finalize(self): return format_fraction(self.total)

def _reference_advanced(root,rule):
    op=rule["operation"];path=asset(root,rule["file"]);filters=rule.get("filters",{})
    with path.open(encoding="utf-8-sig",newline="") as stream, closing(sqlite3.connect(":memory:")) as db:
        reader=csv.reader(stream);header=next(reader,[])
        db.execute("CREATE TABLE main("+",".join(quote(c)+" TEXT" for c in header)+")")
        db.executemany("INSERT INTO main VALUES("+",".join("?" for _ in header)+")",reader)
        db.create_aggregate("exact_sum",1,ExactSum)
        where=" AND ".join(quote(k)+"=?" for k in filters);params=list(filters.values())
        w_sql=(" WHERE "+where) if where else ""
        if op=="ratio":
            num_c,den_c,keys=rule["numerator"],rule["denominator"],rule.get("group_by",[])
            res=[]
            if rule.get("overall") or not keys:
                n,d=db.execute(f"SELECT exact_sum({quote(num_c)}), exact_sum({quote(den_c)}) FROM main{w_sql}",params).fetchone()
                res.append({"group":["overall"] if rule.get("overall") else [],"value":format_fraction(Fraction(n)/Fraction(d))})
            cols=",".join(quote(k) for k in keys)
            for row in db.execute(f"SELECT {cols}, exact_sum({quote(num_c)}), exact_sum({quote(den_c)}) FROM main{w_sql} GROUP BY {cols} ORDER BY {cols}",params) if keys else []:
                res.append({"group":list(row[:-2]),"value":format_fraction(Fraction(row[-2])/Fraction(row[-1]))})
            return res
        if op=="latest_cutoff_sum":
            dedup,c_col,cutoff,val_col=rule["dedup_by"],rule["cutoff_column"],rule["cutoff"],rule["column"]
            conds=([where] if where else [])+[f"{quote(c_col)}<=?"]
            sql=f"SELECT {quote(dedup)}, {quote(c_col)}, CAST({quote(val_col)} AS INTEGER) FROM main WHERE {' AND '.join(conds)} ORDER BY {quote(dedup)}, {quote(c_col)} ASC"
            latest={}
            for k,ts,v in db.execute(sql,params+[cutoff]):latest[k]=(ts,v)
            included=sorted(latest.keys())
            return [{"group":[],"value":str(sum(latest[k][1] for k in included)),"included_ids":included,"timestamps":{k:latest[k][0] for k in included}}]
        jpath=asset(root,rule["join_file"])
        with jpath.open(encoding="utf-8-sig",newline="") as jstream:
            jr=csv.reader(jstream);jh=next(jr,[])
            db.execute("CREATE TABLE jtab("+",".join(quote(c)+" TEXT" for c in jh)+")")
            db.executemany("INSERT INTO jtab VALUES("+",".join("?" for _ in jh)+")",jr)
        jk=rule["join_on"]
        if op=="anti_join":
            conditions=["m."+quote(jk)+"=j."+quote(jk)]+["m."+quote(k)+"=?" for k in filters]
            sql="SELECT j."+quote(jk)+" FROM jtab j WHERE NOT EXISTS (SELECT 1 FROM main m WHERE "+" AND ".join(conditions)+") ORDER BY j."+quote(jk)
            return [{"group":[k],"value":"0"} for (k,) in db.execute(sql,params)]
        cap_col,val_col=rule["capacity_column"],rule["column"]
        m_where=(" AND ".join("m."+quote(k)+"=?" for k in filters))
        join_sql=f"SELECT j.{quote(jk)}, CAST(j.{quote(cap_col)} AS INTEGER), COALESCE(SUM(CASE WHEN {m_where if m_where else '1=1'} THEN CAST(m.{quote(val_col)} AS INTEGER) ELSE 0 END),0) FROM jtab j LEFT JOIN main m ON j.{quote(jk)}=m.{quote(jk)} GROUP BY j.{quote(jk)} ORDER BY j.{quote(jk)}"
        rows=db.execute(join_sql,params).fetchall()
        if op=="join_capacity":
            return [{"group":[k],"used":used,"capacity":cap,"remaining":cap-used,"overcapacity":used>cap} for k,cap,used in rows]
        if op=="rank_utilization":
            ranked=sorted([(Fraction(used,cap),k) for k,cap,used in rows],key=lambda x:(-x[0],x[1]))
            return [{"group":[k],"value":format_fraction(u)} for u,k in ranked]

def check(root,rule,generated):
    expected=reference(root,rule)
    issues=[]
    if generated!=expected:issues.append("Generated values differ from independently executed SQL reference.")
    if "expected" in rule and rule["expected"]!=expected:issues.append("User-configured expected values differ from independent reference.")
    return expected,issues
