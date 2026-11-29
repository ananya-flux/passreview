# How Pass Review assesses a spacecraft contact

At the end of a contact, a ground operator has a short series of instrument readings and a note from the previous shift. Pass Review helps the operator decide what to check first. It assigns one of four priorities, from **Routine** to **Urgent**, and shows the evidence behind the recommended action. The operator can confirm the recommendation or record a different decision.

## How the data was built

The project uses a fictional spacecraft so each case can be replayed with a known event. The simulator produces 30 sample slots spaced 20 seconds apart. It varies signals such as bus voltage, battery temperature and solar power together. For example, an eclipse can briefly reduce generation and bus voltage. Other cases introduce missing packets, heating or a reported reset. A fixed random seed makes the timing and noise reproducible.

Each scenario has an intended review priority assigned before evaluation. The engine receives only the readings and the operator note. The evaluation script later compares its answer with that intended priority. The ten contacts in the app give an operator a manageable set of examples to inspect. The primary evaluation uses 340 generated contacts across 17 scenario families. [Scenario definitions](https://github.com/ananya-flux/passreview/blob/main/config/scenarios.yaml) · [Simulator](https://github.com/ananya-flux/passreview/blob/main/src/passreview/simulator.py)

## How a decision is made

The project uses explicit rules for the operational priority because the simulator also supplies the expected answers. A classifier could learn the simulator’s habits. Rules let an operator trace an escalation to a particular reading or phrase and challenge the underlying assumption. The cost is a limited vocabulary and warning thresholds that need independent validation.

1. **Check the instruments.** Align readings to the expected sample times and leave gaps visible. A single observed hard-limit crossing calls for immediate verification. Softer warnings require a pattern, such as consecutive low-voltage readings.
2. **Read the handover in context.** The parser quotes the relevant phrase and checks whether the operator described a current, historical, negated or uncertain event. A reported reset can justify checking the event log. A claim of power recovery can be checked against the final voltage and solar readings.
3. **Show what could change the action.** The engine repeats the soft checks with slightly different thresholds and, where appropriate, different interpretations of ambiguous wording. When the priorities differ, the console shows the range and recommends the higher-priority action. The operator’s recorded judgment sits alongside the original assessment. [Assessment engine](https://github.com/ananya-flux/passreview/blob/main/src/passreview/engine.py) · [Decision rules](https://github.com/ananya-flux/passreview/blob/main/config/policy.yaml)

## Try two decisions in the app

Select **Bus undervoltage · GS-102**. The handover says “All nominal.” In **Decision evidence**, a bus reading of **22.1 V** at **5:40 elapsed** (340 seconds) crosses the fictional **22.5 V** floor. One reading meets the hard-limit rule. The console recommends **Urgent**, flags the disagreement with the note, and asks the operator to escalate to the power lead for an independent voltage check.

Then select **Quiet channels · GS-104** and open **Compare notes → Use reset report**. “No resets observed.” gives **Routine**. “Repeated resets observed.” gives **Watch** on exactly the same readings. This pass has no reset-counter measurements to corroborate the report, so the next check is the reset counter or command log. [Bundled contacts](https://github.com/ananya-flux/passreview/blob/main/data/original_passes.json)

## What the evaluation showed

On the same 340 contacts, hard limits alone matched **140** intended priorities. Adding trends and coverage checks raised that to **260**. The full policy, including context and notes, matched **290** and identified all **40** expected Urgent cases. It also escalated **50 of the 100** expected Routine cases. Wording mattered especially on the reserved set of handover phrases, where **42 of 50** expected Routine contacts were escalated. A reviewer can inspect examples under **☰ → Policy evaluation**. [Evaluation results](https://github.com/ananya-flux/passreview/blob/main/results/metrics.json) · [Replay script](https://github.com/ananya-flux/passreview/blob/main/scripts/evaluate.py)

The simulator and its expected priorities share mission assumptions. The figures measure agreement with those assumptions. A field evaluation would need independently labelled contacts and real handovers to measure missed faults, unnecessary escalations and the time operators spend investigating them.
