"""Validate a single contact and normalize missing timestamps to empty grid slots."""
import math
from .config import config

def load_pass(item):
    if not isinstance(item,dict):
        raise ValueError("Supply one JSON object.")
    for key in ("id","title","note"):
        if not isinstance(item.get(key),str) or (key != "note" and not item[key].strip()):
            raise ValueError(f"Provide a text {key}.")
    if not isinstance(item.get("rows"),list):
        raise ValueError("Provide a rows array.")
    cfg=config("settings")
    timeline={i*cfg["cadence"]:{k:None for k in cfg["channels"]} for i in range(cfg["slots"])}
    seen=set()
    for row in item["rows"]:
        t=row.get("t") if isinstance(row,dict) else None
        if type(t) is not int or t not in timeline or t in seen:
            raise ValueError("Every sample needs a unique time on the configured grid.")
        seen.add(t)
        for key in cfg["channels"]:
            value=row.get(key)
            if value is not None and (type(value) not in (float,int) or not math.isfinite(value)):
                raise ValueError(f"{key} must be numeric or null.")
            if key=="reset_counter" and value is not None and (value<0 or int(value)!=value):
                raise ValueError("A reset counter must be a nonnegative integer.")
            timeline[t][key]=value
    return {**{k:item[k] for k in ("id","title","note")}, "rows":[{"t":t,**r} for t,r in timeline.items()]}
