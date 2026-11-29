"""Choose wording using a random stream independent of the telemetry."""
from .config import config


def make_note(family, definition, variant, split, rng):
    settings = config("simulator")
    note_type = definition["note_type"]
    extra = settings["extra_misleading"]
    deliberately_misleading = family in {"alarmed_note_clean_telemetry", "calm_note_with_fault"}
    if family == extra["family"] and variant < extra["count"]:
        note_type = "calm"
        deliberately_misleading = True
    templates = config("templates_held_out" if split == "held_out" else "templates_lexicon")
    text = rng.choice(templates[note_type])
    noise = settings["noisy_note"]
    if not deliberately_misleading and rng.random() < noise["empty_chance"]:
        return "", False
    if rng.random() < noise["typo_chance"]:
        for term, replacement in noise["replacements"].items():
            if term in text.lower():
                text = text.lower().replace(term, replacement, 1)
                break
    if rng.random() < noise["upper_chance"]:
        text = text.upper()
    return text, deliberately_misleading

