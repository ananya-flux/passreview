"""Replay every saved pass; report both performance and failure mechanisms."""
import sys
from collections import Counter
from pathlib import Path
from statistics import mean
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

from passreview.config import ROOT, config, read_json, write_json
from passreview.drift import analyze_sequence
from passreview.engine import assess
from passreview.scenarios import scenario_definitions

LEVELS = ("ROUTINE","WATCH","REVIEW","URGENT")
POLICIES = ("P1","P2","P3")


def ordinal(level):
    return LEVELS.index(level)


def score_policy(rows,policy):
    n = len(rows)
    aligned = [(r["expected"],r[policy]) for r in rows]
    errors = [abs(ordinal(expected)-ordinal(actual)) for expected,actual in aligned]
    urgent = [actual for expected,actual in aligned if expected=="URGENT"]
    routine = [actual for expected,actual in aligned if expected=="ROUTINE"]
    escalated = sum(a!="ROUTINE" for a in routine)
    return {"n":n,"matched":errors.count(0),"urgent_caught":urgent.count("URGENT"),"urgent_total":len(urgent),
            "routine_escalated":escalated,"routine_total":len(routine),"mean_ordinal_error":round(mean(errors),4),
            "false_per_100":round(escalated * 100 / len(routine),2) if routine else None}


def policy_table(rows):
    return {p:score_policy(rows,p) for p in POLICIES}


def note_change(core):
    counts = dict(changed=0,toward=0,away=0,tied=0)
    for r in core:
        before,after,target = map(ordinal,[r["no_note"],r["P3"],r["expected"]])
        if before==after:
            continue
        counts["changed"]+=1
        earlier,later=abs(before-target),abs(after-target)
        direction = "toward" if later<earlier else "away" if later>earlier else "tied"
        counts[direction]+=1
    return counts


def summarize_uncertainty(core):
    widths = [ordinal(r["high"])-ordinal(r["low"]) for r in core]
    covered = sum(ordinal(r["low"])<=ordinal(r["expected"])<=ordinal(r["high"]) for r in core)
    count = sum(r["uncertain"] for r in core)
    return {"n":len(core),"count":count,"rate":round(count/len(core),4),
            "width_counts":{str(w):widths.count(w) for w in range(len(LEVELS))},"contains_expected":covered}


def explain_failure(pass_record,result):
    # Keep the actual findings adjacent to the independent, predeclared target.
    if pass_record.get("reason"):
        intent = pass_record["reason"]
    else:
        intent = scenario_definitions()[pass_record["family"]]["reason"]
    details = list(result.get("uncertainty_reasons",[]))
    if not details:
        details = [x["text"] for x in result["findings"] if x["kind"]!="advisory"]
    if not details:
        details = [result["action"]]
    return f"Design judgment: {intent} Engine: {details[0]}"


def replay(passes):
    records, failures = [],[]
    for item in passes:
        prediction = {p:assess(item["rows"],item["note"],policy=p) for p in POLICIES}
        full = prediction["P3"]
        no_note = assess(item["rows"],item["note"],policy="P3_NO_NOTE")
        record={key:item[key] for key in ("id","family","split","cohort","expected","misleading")}
        record.update({p:prediction[p]["severity"] for p in POLICIES})
        record.update(no_note=no_note["severity"],low=full["low"],high=full["high"],uncertain=full["uncertain"])
        records.append(record)
        if item["expected"]!=full["severity"]:
            failures.append({**record,"actual":full["severity"],"explanation":explain_failure(item,full)})
    return records,failures


def challenge():
    source = read_json(ROOT/"tests"/"challenge_cases.json")
    rename={"voltage":"bus_voltage","temperature":"battery_temp","link":"link_margin","power":"solar_power","t":"t"}
    results = []
    for item in source["original"]:
        rows = [{rename[k]:v for k,v in row.items()} for row in item["rows"]]
        outcome = assess(rows,item["note"])
        actual,expected=outcome["severity"],item["expected"].upper()
        explanation = explain_failure(item,outcome) if actual!=expected else "Agrees with the frozen desk judgment."
        results.append({"id":item["id"],"reason":item["reason"],"expected":expected,"actual":actual,
                        "explanation":explanation,"range":[outcome["low"],outcome["high"]]})
    return {"n":len(results),"matched":sum(x["expected"]==x["actual"] for x in results),"cases":results}


def demo_results(demos):
    assessments = {p["id"]:{**p,**assess(p["rows"],p["note"])} for p in demos}
    quiet,fade = assessments["DEMO-3"],assessments["DEMO-6"]
    alt_note="Repeated resets observed."
    variant_note = dict(note=alt_note,**assess(quiet["rows"],alt_note))
    pointing = config("simulator")["event"]["pointing_fault"]
    link_shape = config("simulator")["demo_link"]
    indices = range(link_shape["start"], link_shape["start"]+link_shape["slots"])
    alt_rows = [{**r,"pointing_error":pointing} if index in indices else dict(r) for index,r in enumerate(fade["rows"])]
    variant_fade = dict(rows=alt_rows,note=fade["note"],**assess(alt_rows,fade["note"]))
    return assessments,{"reset_note":variant_note,"pointing_fade":variant_fade}


def compute_metrics():
    passes,demos,sequences=[read_json(ROOT/"data"/f"{name}.json") for name in ["passes","demos","sequences"]]
    records,failures=replay(passes)
    core=[r for r in records if r["cohort"]=="core"]
    extension=[r for r in records if r["cohort"]=="extension"]
    model=config("simulator")
    settings=config("settings")
    design=dict(seed=settings["seed"],slots=settings["slots"],cadence_s=settings["cadence"],channels=list(settings["channels"]),
                primary_n=len(core),all_n=len(records),primary_families=len(set(r["family"] for r in core)),
                all_families=len(scenario_definitions()),variants=model["variants_per_family"],
                holdout_n=sum(r["split"]=="held_out" for r in records),misleading_count=sum(r["misleading"] for r in records),
                sequence_length=model["sequence"]["length"],demo_count=len(demos))
    drifts=[analyze_sequence(seq) for seq in sequences]
    delays=[r["delay"] for r in drifts if r["delay"] is not None]
    demo,variants=demo_results(demos)
    example=demo["DEMO-2"]
    sample=min((s for s in example["rows"] if s["bus_voltage"] is not None),key=lambda r:r["bus_voltage"])
    families={name: policy_table([r for r in records if r["family"]==name]) for name in scenario_definitions()}
    splits={s:policy_table([r for r in core if r["split"]==s]) for s in ("lexicon","held_out")}
    return {"design":design,"thresholds":config("limits"),"policies":policy_table(core),"all_policies":policy_table(records),
            "extension_policies":policy_table(extension),"families":families,"splits":splits,
            "note_effect":note_change(core),"uncertainty":summarize_uncertainty(core),"challenge":challenge(),
            "drift":{"sequences":drifts,"mean_delay":round(mean(delays),2) if delays else None},
            "demos":demo,"demo_variants":variants,"failures":failures,"predictions":records,
            "worked_example":{"id":example["id"],"channel":"bus_voltage","t":sample["t"],"value":sample["bus_voltage"],
                              "limit":config("limits")["bus_voltage"]["value"],"note":example["note"]}}


def main():
    from passreview.challenger import evaluate_notes
    from passreview.simulator import demo_passes, drift_sequences, generate_passes

    passes = generate_passes()
    for name, records in (("passes", passes), ("demos", demo_passes()), ("sequences", drift_sequences())):
        write_json(ROOT / "data" / (name + ".json"), records)
    metrics = compute_metrics()
    write_json(ROOT / "results/metrics.json", metrics)
    write_json(ROOT / "results/challenger.json", evaluate_notes(passes))
    for policy, result in metrics["policies"].items():
        print(f"{policy} matched {result['matched']} of {result['n']} synthetic priorities.")


if __name__ == "__main__":
    main()
