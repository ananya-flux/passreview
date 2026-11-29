"""Detect a persistent change across contacts using only measurements available by that contact."""
from statistics import mean
from scipy.stats import theilslopes
from .config import config


def summarize(row_list):
    reducers = {"bus_voltage":min,"battery_temp":max,"link_margin":mean}
    values = {}
    for channel,reducer in reducers.items():
        observed = [r[channel] for r in row_list if r.get(channel) is not None]
        values[channel] = round(reducer(observed), 3) if observed else None
    return values


def first_drift(observations, channel, threshold, rules):
    """Scan in chronological order. A later pass never changes an earlier verdict."""
    for index in range(rules["minimum_prefix"],len(observations)+1):
        usable = [(x["pass_no"],x[channel]) for x in observations[:index] if x[channel] is not None]
        if len(usable) < rules["minimum_prefix"]:
            continue
        times, values = zip(*usable)
        slope = float(theilslopes(values,times).slope)
        change = slope * (times[-1]-times[0])
        sign = 1 if threshold>0 else -1
        consistent = sum(sign*(b-a)>0 for a,b in zip(values,values[1:]))/(len(values)-1)
        if sign*change >= abs(threshold) and consistent>=rules["minimum_direction_agreement"]:
            return {"channel":channel,"pass_no":times[-1],"slope":round(slope,4),
                    "estimated_change":round(change,4),"direction_agreement":round(consistent,3)}
    return None


def analyze_sequence(sequence):
    rules = config("simulator")["sequence"]
    observations = [dict(pass_no=i,**summarize(p["rows"])) for i,p in enumerate(sequence["passes"],1)]
    flags = []
    for channel,threshold in rules["minimum_change"].items():
        flag = first_drift(observations,channel,threshold,rules)
        if flag:
            flags.append(flag)
    # Simulation truth is used only AFTER all flags have been generated.
    target, onset = sequence["channel"],sequence["onset"]
    first_flag = min((f["pass_no"] for f in flags),default=None)
    target_flag = next((f["pass_no"] for f in flags if f["channel"]==target),None)
    delay = target_flag-onset if target_flag is not None and onset is not None else None
    return {"id":sequence["id"],"channel":target,"onset":onset,"first_flag":first_flag,
            "target_flag":target_flag,"delay":delay,"flags":flags,"observations":observations}
