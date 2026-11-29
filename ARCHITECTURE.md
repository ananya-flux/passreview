# How Pass Review works

Pass Review runs on one Windows computer. The browser draws the telemetry and collects the operator’s decision. A local Python service validates each contact, assesses its readings and handover note, and writes completed reviews to disk.

## From contact to screen

| Stage | What happens |
| --- | --- |
| Open the console | `Open Pass Review.cmd` starts the Python service on `127.0.0.1:8765`. The browser requests `GET /api/bootstrap` and receives ten assessed sample contacts, channel units and configured limits. It selects **Eclipse exit** first. |
| Import a contact | **Import pass** sends a JSON contact to `POST /api/import`. The service maps earlier field names such as `voltage` to `bus_voltage`, rejects duplicate or off-grid timestamps, and checks that readings are finite numbers or null. It puts the rows in time order across 30 slots, 20 seconds apart. Missing readings stay missing. |
| Display the result | The service returns the normalized rows and an assessment. The browser uses the rows for the four main charts and the sample table. It uses the assessment for the priority, next check, quoted note evidence, conflicts and uncertainty. An imported contact stays in the current page’s pass picker until the page reloads. |

The server implements the API, the importer validates the clock and channel values, and the browser renders the response. [Local service](https://github.com/ananya-flux/passreview/blob/main/app/console_server.py) · [Import validation](https://github.com/ananya-flux/passreview/blob/main/src/passreview/importer.py) · [Browser console](https://github.com/ananya-flux/passreview/blob/main/app/classic/app.js)

## How the engine chooses the next check

The engine takes two inputs, the readings and the note. It records each observed hard-limit crossing with its channel, timestamp, value and configured limit. For example, a bus reading at or below **22.5 V** sets the system priority to **Urgent**. That finding carries through every interpretation of the note. [Assessment engine](https://github.com/ananya-flux/passreview/blob/main/src/passreview/engine.py) · [Hard-limit rules](https://github.com/ananya-flux/passreview/blob/main/src/passreview/limits.py) · [Configured limits](https://github.com/ananya-flux/passreview/blob/main/config/limits.yaml)

For softer warnings the engine checks persistence, coverage and agreement between channels. A sustained low-voltage warning can clear when every low reading coincides with low solar output and the final three slots show recovery in both voltage and power. The note parser preserves the words behind each claim and identifies negation, timing and hedging. The engine reruns the soft checks at varied thresholds and, where appropriate, with alternative readings of ambiguous language. It returns the lowest and highest priorities seen and recommends the action associated with the highest. [Trend checks](https://github.com/ananya-flux/passreview/blob/main/src/passreview/trends.py) · [Eclipse recovery](https://github.com/ananya-flux/passreview/blob/main/src/passreview/context.py) · [Note parser](https://github.com/ananya-flux/passreview/blob/main/src/passreview/note_parser.py) · [Policy settings](https://github.com/ananya-flux/passreview/blob/main/config/policy.yaml)

## What gets saved

**Compare notes** sends the same rows and an alternative note to `POST /api/compare`. **Fault injector** calls `POST /api/inject` with a selected change and displays the result on a copy of the contact. Both are experiments. Closing either returns the operator to the original assessment. [Note comparison](https://github.com/ananya-flux/passreview/blob/main/src/passreview/explain.py) · [Fault injection](https://github.com/ananya-flux/passreview/blob/main/src/passreview/inject.py)

**Review decision** sends the source contact, initials and chosen disposition to `POST /api/review`. The service assesses the source again before recording the system recommendation alongside the human decision. An override requires a reason of at least ten characters. A limit-driven override also requires acknowledgement of the measured crossing. The service appends the contact and decision to `data/audit/review_log.jsonl` and links each entry to its predecessor with a SHA-256 hash. Checking that chain can detect an edited entry. Someone able to replace the whole log could also recompute its hashes. [Review storage and verification](https://github.com/ananya-flux/passreview/blob/main/src/passreview/audit.py)

**Export review** downloads the selected contact’s matching history as JSON. **Shift handover** combines the current contacts, recorded decisions and saved drift results into a text summary. Its separate candidate export collects overrides and leaves a blank label for an independent reviewer. [Handover logic](https://github.com/ananya-flux/passreview/blob/main/src/passreview/handover.py) · [Operator tools](https://github.com/ananya-flux/passreview/blob/main/app/classic/tools.js)

## Checks in the repository

The regression tests cover readings exactly on the hard limits, gaps at the end of a pass and alternative note interpretations. The HTTP tests exercise import, comparison and review through the service. The audit tests use temporary files to check simultaneous writes and altered records. [Engine tests](https://github.com/ananya-flux/passreview/blob/main/tests/test_engine.py) · [Service tests](https://github.com/ananya-flux/passreview/blob/main/tests/test_light_server.py) · [Audit tests](https://github.com/ananya-flux/passreview/blob/main/tests/test_audit.py)
