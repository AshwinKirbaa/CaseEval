"""Evidence-bound semantic validation for compiled plans."""
import re
from pathlib import Path

def has(text, token):
    return bool(re.search(r"(?<!\w)" + re.escape(token.lower()) + r"(?!\w)", text))

def verify_semantics(req, rule, schema):
    text = req["text"].lower()
    profile = schema["tables"].get(rule["file"])
    if profile is None:
        return "REVIEW", ["Source table absent."]
    issues = []
    op = rule["operation"]
    for match in re.finditer(r"(\w+)\s*(?:=|equal to\s+|equals?\s+|is\s+)\s*['\"]?([\w-]+)", text):
        col, value = match.groups()
        if col in profile["columns"] and rule.get("filters", {}).get(col, "").lower() != value:
            issues.append("Explicit predicate not preserved: " + col)
    for match in re.finditer(r"(?:grouped by|broken down by)\s+(?:both\s+)?(\w+)(?:\s+and\s+(\w+))?", text):
        expected = [c for c in match.groups() if c]
        if expected != rule.get("group_by", []):
            issues.append("Grouping differs from requirement.")
    for name in re.findall(r"\bper[- ](\w+)", text):
        if name in profile["columns"] and name not in rule.get("group_by", []) and not (op=="latest_cutoff_sum" and name==rule.get("dedup_by")):
            issues.append("Required per-group result omitted.")
    for name in re.findall(r"\b([\w]+)\.csv\b", text):
        if name not in (Path(rule["file"]).stem, Path(rule.get("join_file", "")).stem) and not re.search(r"(?:ignore|exclude|omit)\s+" + re.escape(name), text):
            issues.append("Explicit source differs from plan.")
    if re.search(r"\blatest\b|\bmost recent\b", text) and op != "latest_cutoff_sum":
        issues.append("Temporal selection omitted.")
    if re.search(r"\bjoin\b", text) and op not in {"join_capacity", "rank_utilization", "anti_join"}:
        issues.append("Required join omitted.")
    if re.search(r"\bratio\b|\bdivided by\b",text) and op not in {"ratio", "rank_utilization"}:
        issues.append("Ratio arithmetic omitted.")
    if op == "ratio" and ("overall" in text) != bool(rule.get("overall")):
        issues.append("Overall ratio scope differs.")
    # Verify the requested aggregate and explicit operands separately from the compiler.
    if op in {"count","sum","mean","min","max"}:
        command = re.search(r"\b(count|how many|mean|average|min|minimum|max|maximum|sum|total)\b", text)
        if command:
            aliases = {"how many":"count","average":"mean","minimum":"min","maximum":"max","total":"sum"}
            expected_op = aliases.get(command[1], command[1])
            if expected_op != op:
                issues.append("Requested aggregate differs from plan.")
        if op != "count":
            explicit = [c for c,p in profile["profiles"].items()
                        if p["numeric"] and has(text,c) and c not in rule.get("group_by",[])]
            if len(explicit)==1 and explicit[0]!=rule.get("column"):
                issues.append("Explicit measure differs from plan.")
    if op=="ratio":
        operands = re.search(r"sum\s*\(\s*(\w+)\s*\)\s*/\s*sum\s*\(\s*(\w+)\s*\)",text)
        operands = operands or re.search(r"(\w+)\s+divided by\s+(\w+)",text)
        if operands and tuple(operands.groups())!=(rule.get("numerator"),rule.get("denominator")):
            issues.append("Ratio numerator or denominator differs.")
    if op=="latest_cutoff_sum":
        cutoff = re.search(r"\d{4}-\d{2}-\d{2}t\d{2}:\d{2}:\d{2}",text)
        if cutoff and cutoff[0].upper()!=rule.get("cutoff"):
            issues.append("Temporal cutoff differs.")
    if op in {"join_capacity","rank_utilization","anti_join"}:
        if not any(rel["fact"]==rule["file"] and rel["dim"]==rule.get("join_file")
                   and rel["on"]==rule.get("join_on") for rel in schema["joins"]):
            issues.append("Join relationship not established by source.")
    return ("REVIEW" if issues else "PASS"), issues




