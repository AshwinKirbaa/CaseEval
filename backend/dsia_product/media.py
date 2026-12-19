"""Bounded media measurements with independent container verification."""
import re,struct,wave,zlib
from fractions import Fraction
from .datasets import asset,sha_file
OPS={"image_dimensions","audio_duration","audio_sample_rate","audio_channels"}
def compile_requirement(req,inventory):
    match=re.fullmatch(r"From\s+([\w./-]+),?\s+(?:report|calculate|measure)\s+(?:the\s+)?(image dimensions|audio duration in seconds|audio sample rate|audio channels)\.?",req["text"].strip(),re.I)
    if not match:return None
    name,metric=match.groups()
    op={"image dimensions":"image_dimensions","audio duration in seconds":"audio_duration","audio sample rate":"audio_sample_rate","audio channels":"audio_channels"}[metric.lower()]
    files=[f for f in inventory["files"] if f["path"].lower()==name.lower() and f["kind"]==("png" if op=="image_dimensions" else "wav")]
    if len(files)!=1:return None
    return {"id":"auto-"+req["id"].lower(),"requirement_id":req["id"],"file":files[0]["path"],"operation":op}
def result(op,width=None,height=None,frames=None,rate=None,channels=None):
    if op=="image_dimensions":return [{"group":["width"],"value":str(width)},{"group":["height"],"value":str(height)}]
    value=Fraction(frames,rate) if op=="audio_duration" else rate if op=="audio_sample_rate" else channels
    return [{"group":[],"value":str(value)}]
def execute(root,rule):
    path=asset(root,rule["file"]);op=rule["operation"]
    if op=="image_dimensions":
        with path.open("rb") as f:header=f.read(24)
        if header[:8]!=b"\x89PNG\r\n\x1a\n" or header[12:16]!=b"IHDR":raise ValueError("Invalid PNG")
        w,h=struct.unpack(">II",header[16:24]);values=result(op,width=w,height=h)
    else:
        with wave.open(str(path),"rb") as f:values=result(op,frames=f.getnframes(),rate=f.getframerate(),channels=f.getnchannels())
    digest=sha_file(path)
    return {"values":values,"matched_rows":1,"sha256":digest,"evidence":[{"source":rule["file"],"sha256":digest,"measurement":op}]}
def reference(root,rule):
    data=asset(root,rule["file"]).read_bytes();op=rule["operation"]
    if op=="image_dimensions":
        if data[:8]!=b"\x89PNG\r\n\x1a\n":raise ValueError("Invalid PNG")
        offset=8;dimensions=None;end=False
        while offset+12<=len(data):
            size=int.from_bytes(data[offset:offset+4],"big");kind=data[offset+4:offset+8];stop=offset+8+size
            if stop+4>len(data) or zlib.crc32(data[offset+4:stop])!=int.from_bytes(data[stop:stop+4],"big"):raise ValueError("Corrupt PNG chunk")
            if kind==b"IHDR":
                if size!=13 or offset!=8:raise ValueError("Invalid PNG header")
                dimensions=struct.unpack(">II",data[offset+8:offset+16])
            if kind==b"IEND":end=True;break
            offset=stop+4
        if not dimensions or not end or not all(dimensions):raise ValueError("Incomplete PNG")
        return result(op,width=dimensions[0],height=dimensions[1])
    if data[:4]!=b"RIFF" or data[8:12]!=b"WAVE":raise ValueError("Invalid WAV")
    offset=12;fmt=None;size=None
    while offset+8<=len(data):
        kind=data[offset:offset+4];length=int.from_bytes(data[offset+4:offset+8],"little");start=offset+8
        if start+length>len(data):raise ValueError("Truncated WAV")
        if kind==b"fmt ":fmt=data[start:start+length]
        if kind==b"data":size=length
        offset=start+length+(length%2)
    if fmt is None or len(fmt)<16 or size is None:raise ValueError("Incomplete WAV")
    code,channels,rate,_,align,bits=struct.unpack("<HHIIHH",fmt[:16])
    if code!=1 or not rate or not align or not channels or align!=channels*((bits+7)//8) or size%align:raise ValueError("Unsupported WAV encoding")
    return result(op,frames=size//align,rate=rate,channels=channels)
