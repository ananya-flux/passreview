"""Deterministic contact traces for a fictional spacecraft."""
import hashlib
import math
import random

from .config import config
from .notes_gen import make_note
from .scenarios import scenario_definitions


def stream(*parts):
    """Derive a stable substream from the one project seed and readable identifiers."""
    name = "|".join(map(str, [config("settings")["seed"], *parts]))
    return random.Random(hashlib.sha256(name.encode("utf-8")).digest())


def nominal_rows(rng):
    model = config("simulator")
    settings = config("settings")
    slots = settings["slots"]
    nominal = model["nominal"]
    offsets = {key: rng.uniform(-values[1], values[1]) for key, values in nominal.items()}
    counter = rng.randint(*model["reset_initial"])
    rows = []
    for i in range(slots):
        jitter = rng.uniform(-model["elevation_jitter_slots"], model["elevation_jitter_slots"])
        elevation = math.sin(math.pi * (i + jitter) / (slots - 1))
        row = {"t": i * settings["cadence"], "reset_counter": counter}
        for key, (base, _, amplitude, noise) in nominal.items():
            row[key] = base + offsets[key] + elevation * amplitude + rng.uniform(-noise, noise)
        # The station sees less margin as pointing error increases.
        row["link_margin"] -= row["pointing_error"] * model["event"]["link_loss_per_degree"]
        rows.append(row)
    return rows


def modify(rows, family, rng, shift):
    """Insert the chosen event in physical units before telemetry quantisation."""
    e = config("simulator")["event"]
    n = len(rows)
    for i, row in enumerate(rows):
        slot = i - shift
        active = e["start"] <= slot <= e["end"]
        if family in {"eclipse_dip_benign", "eclipse_dip_with_note"} and active:
            previous_solar = row["solar_power"]
            row["solar_power"] = rng.uniform(*e["eclipse_watts"])
            row["bus_voltage"] = e["eclipse_bus"] - (slot-e["start"]) * e["eclipse_gradient"]
            row["bus_current"] += (previous_solar-row["solar_power"]) * e["shadow_current_gain"]
        if family == "slow_drift_within_gate":
            row["bus_voltage"] -= e["drift_single_drop"] * i / (n-1)
        if family in {"bus_sag_trend","multi_channel_trend"} and active:
            row["bus_voltage"] = e["sag"] + rng.uniform(-e["noise_scale"], e["noise_scale"])
        if family in {"battery_heating_trend","multi_channel_trend","battery_overtemp_hard"}:
            target = e["hot_plateau"] if family == "battery_overtemp_hard" else e["warm_plateau"]
            distance = max(0, e["start"]-slot, slot-e["end"])
            ramp = max(0, 1-distance/e["thermal_ramp_slots"])
            row["battery_temp"] += (target-e["thermal_base"]) * ramp
        if family in {"link_fade_pointing","link_fade_station"} and e["start"] <= slot < e["start"]+e["fade_slots"]:
            if family == "link_fade_pointing":
                row["pointing_error"] += e["pointing_fault"]
                loss = e["pointing_fault"] * e["link_loss_per_degree"]
                row["link_margin"] = max(e["pointing_fade_floor"], row["link_margin"]-loss)
            else:
                row["link_margin"] = e["low_margin"] + rng.uniform(-e["noise_scale"],e["noise_scale"])
        if family == "resets_text_only":
            row["reset_counter"] = None
        if family == "resets_numeric_burst" and slot >= e["start"]:
            row["reset_counter"] += e["reset_step"]
        if family == "packet_gaps" and e["gap_start"] <= slot < e["gap_start"]+e["gap_slots"]:
            for key in row:
                if key != "t":
                    row[key] = None
        if family == "projected_breach" and i >= n-e["projection_last_slots"]:
            row["bus_voltage"] = e["projection_start"] - (i-n+e["projection_last_slots"]) * e["projection_step"]
        if family in {"bus_undervoltage_hard","calm_note_with_fault"} and abs(slot-e["hard_slot"]) <= 1:
            row["bus_voltage"] = e["hard_bus"] if slot == e["hard_slot"] else e["hard_shoulder"]
        if family == "single_sample_spike_hard" and slot == e["hard_slot"]:
            row["battery_temp"] = e["spike"]


def quantize(rows):
    digits = config("simulator")["digits"]
    for row in rows:
        for key, value in row.items():
            if isinstance(value, float):
                row[key] = round(value, digits)
    return rows


def contact(family, identity, *, split="lexicon", variant=0, demo=False):
    spec = scenario_definitions()[family]
    rng = stream("samples", identity)
    rows = nominal_rows(rng)
    jitter = config("simulator")["event_jitter_slots"]
    modify(rows, family, rng, 0 if demo else rng.randint(-jitter,jitter))
    note, misleading = make_note(family,spec,variant,split,stream("wording",identity))
    return dict(id=identity,title=family.replace("_"," ").capitalize(),family=family,rows=quantize(rows),
                note=note,split=split,misleading=misleading,expected=spec["expected"],cohort=spec["cohort"])


def generate_passes():
    model = config("simulator")
    total = model["variants_per_family"]
    held_out = model["held_out_per_family"]
    return [contact(family, f"{family}-{v+1:02d}", split="held_out" if v >= total-held_out else "lexicon", variant=v)
            for family in scenario_definitions() for v in range(total)]


def demo_passes():
    model = config("simulator")
    result = []
    for identity,title,family,note in model["demo"]:
        item = contact(family,identity,demo=True)
        item.update(title=title,note=note,split="demo",misleading=identity=="DEMO-2")
        if identity == "DEMO-3":
            item["expected"] = "ROUTINE"
        if identity == "DEMO-4":
            item["expected"] = "REVIEW"
            sag = model["demo_uncertain"]
            for row, voltage in zip(item["rows"][-len(sag["tail"]):],sag["tail"]):
                row["bus_voltage"] = voltage
            for index in sag["gaps"]:
                item["rows"][index]["bus_voltage"] = None
        if identity == "DEMO-6":
            rows = nominal_rows(stream("demo6-base",identity))
            shape = model["demo_link"]
            for row in rows[shape["start"]:shape["start"]+shape["slots"]]:
                row.update(link_margin=shape["weak"],pointing_error=shape["station_pointing"])
            item["rows"] = quantize(rows)
        result.append(item)
    return result


def drift_sequences():
    """Ground truth is separate from the observed rows consumed by the detector."""
    settings = config("simulator")["sequence"]
    sequences = []
    for spacecraft,target in settings["spacecraft"].items():
        passes = []
        for number in range(1, settings["length"]+1):
            item = contact("nominal_clean",f"{spacecraft}-{number:02d}")
            if target != "healthy" and number >= settings["onset"]:
                offset = (number-settings["onset"]+1) * settings["change_per_pass"][target]
                for row in item["rows"]:
                    row[target] += offset
            quantize(item["rows"])
            passes.append(item)
        sequences.append(dict(id=spacecraft,channel=target,onset=None if target=="healthy" else settings["onset"],passes=passes))
    return sequences

