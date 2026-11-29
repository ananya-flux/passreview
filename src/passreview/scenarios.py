"""Scenario labels are simulation inputs. The decision engine never receives them."""
from .config import config


def scenario_definitions():
    definitions = {}
    for name, (expected, cohort, note_type, reason) in config("scenarios")["families"].items():
        definitions[name] = dict(expected=expected, cohort=cohort, note_type=note_type, reason=reason)
    return definitions

