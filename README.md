# Pass Review

Pass Review helps a ground-station operator decide what to check after a spacecraft contact. It charts telemetry against fictional mission limits, reads the handover note, and recommends a priority of **Routine**, **Watch**, **Review** or **Urgent**. Each recommendation links to a measurement, a quoted observation or a gap in the data. An operator can confirm it or record a different decision.

## Open the app on Windows

1. Install **64-bit Python 3.12** if it is not already on the computer.
2. On the GitHub repository page, click **Code → Download ZIP**. In File Explorer, right-click the ZIP, choose **Extract All**, then open the extracted folder containing `Open Pass Review.cmd`.
3. Double-click **Open Pass Review.cmd**. The first time, press **Y** if the launcher asks to install packages. This step needs an internet connection.
4. The console opens in your browser on **Eclipse exit**. Keep the launcher window open while you use it. Press **Ctrl+C** in that window to stop the server.

The app runs on your own computer at [127.0.0.1:8765](http://127.0.0.1:8765/). To import a contact, choose **Import pass** and select the [example JSON file](data/example_pass.json).

## Try three contacts

| Contact | What to look for |
| --- | --- |
| **GS-101 · Eclipse exit** | The bus voltage dips as solar power falls. Both recover. The evidence panel explains why routine monitoring is appropriate. |
| **GS-102 · Bus undervoltage** | Voltage reaches 22.1 V against a 22.5 V hard floor. The recommendation is Urgent even though the note says “All nominal.” |
| **GS-104 · Quiet channels** | Open **Compare notes**, then **Use reset report**. The same readings produce a Watch recommendation when the operator reports repeated resets. |

Use the **☰ menu** beside **Import pass** to open the fault injector, cross-pass drift, evidence checks, policy evaluation or shift handover. The injector changes a copy of the selected trace. **Review decision** saves the original system recommendation alongside the operator’s initials, disposition and reason. Saved reviews stay under `data/audit/` on the machine running the console.

## Data and method

Ten bundled synthetic contacts cover routine operation, hard crossings, gaps and competing explanations. The simulator generates correlated signals on a 20-second grid. The engine aligns samples, detects limit crossings and sustained trends, then interprets phrases in the note for negation, timing and uncertainty. Warning thresholds and interpretations of ambiguous text are varied to show the range of plausible actions. A measured hard-limit crossing always sets the minimum system priority.

The full policy matched **290 of 340** intended priorities in the primary synthetic evaluation and caught **40 of 40** expected Urgent cases. It also escalated **50 of 100** expected Routine cases. The same simulator supplied the traces and the design expectations. These measurements describe performance on the synthetic cases and do not establish flight performance.

## Source map

| Folder | Contents |
| --- | --- |
| [app](app) | Local HTTP service and browser console |
| [src/passreview](src/passreview) | Telemetry rules, handover language, simulation, drift and decision records |
| [config](config) | Mission assumptions, limits, fault scenarios and note vocabulary |
| [data](data) | Bundled contacts and an importable example |
| [results](results) | Evaluation data used by the console |
| [tests](tests) | Engine, simulator, advisory, service and audit regression tests |

## Run the checks

After the launcher finishes setup, open PowerShell in the project folder. Run the first command to test the app. Run the second to regenerate the synthetic evaluation shown under **Policy evaluation**.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\evaluate.py
```

The evaluation uses recorded seeds. Restart the console after rebuilding its evaluation files.

