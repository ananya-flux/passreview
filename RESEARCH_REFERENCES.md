# Research references

The supplied *Spacecraft Telemetry Health Assessment* brief asks for a tool that helps a ground operator review one contact using telemetry and a written handover. The project defines its own synthetic spacecraft, thresholds, and expected review actions. The sources below explain the reasoning behind specific choices. [Pass Review mission limits](https://github.com/ananya-flux/passreview/blob/main/config/limits.yaml)

## Interpreting a contact

- **Check both ends of a weak link.** NASA describes how the spacecraft sends telemetry and the ground receiver acquires the downlink. In Pass Review, a sustained fade prompts a station-log check. If high pointing error coincides with the fade, the next check turns to spacecraft attitude and antenna pointing. [NASA, *Basics of Space Flight*, chapter 10, “Telecom”](https://science.nasa.gov/learn/basics-of-space-flight/chapter10-1/)
- **Explain why one voltage reading can be urgent.** JPL discusses undervoltage protection and the ground team's responsibility for diagnosing failures. In the synthetic GS-102 contact, a reading of 22.1 V crosses the project's 22.5 V floor. The console shows the reading and asks the operator to seek an independent voltage check. [JPL, *Fault Protection*, PD-EC-1243, 1995, p. 3](https://extapps.ksc.nasa.gov/reliability/Documents/Preferred_Practices/1243.pdf#page=3)
- **Require persistence for a warning.** ECSS describes a configurable count of consecutive checks before an on-board parameter changes monitoring status. Pass Review uses three consecutive readings at or beyond a soft threshold to establish a trend in ground review. One measured hard-limit crossing can independently trigger Urgent. [ECSS, *Telemetry and telecommand packet utilization*, 2016, §6.12.3.6.3](https://ecss.nl/wp-content/uploads/2016/06/ECSS-E-ST-70-41C15April2016.pdf#page=207)
- **Keep the operator's decision visible.** NASA's software handbook describes escalating responses to persistent faults, reporting fault conditions, and operator control over responses. Pass Review's role ends with a recommended check. The review log records the system recommendation alongside the operator's confirmation or override. [NASA, *Software Engineering Handbook*, version C, §9.07 “Fault Detection and Response”](https://swehb.nasa.gov/spaces/SWEHBVC/pages/85426326/9.07+Fault+Detection+and+Response)

## Reading the handover note

Chapman and colleagues developed NegEx for clinical text. It uses trigger phrases and limits how far a negation applies. Pass Review borrows that idea for spacecraft handovers. Its parser splits notes into clauses and looks for negation near a recognized observation. On **GS-104 · Quiet channels**, “No resets observed” and “Repeated resets observed” give different recommendations on the same trace. [Chapman et al., *A simple algorithm for identifying negated findings and diseases in discharge summaries*, 2001](https://pubmed.ncbi.nlm.nih.gov/12123149/)

## Measuring alert quality

- **Count extra reviews.** Hundman and colleagues evaluated a recurrent neural network and dynamic thresholds on expert-labeled spacecraft telemetry and examined ways to reduce false positives. Pass Review uses explicit rules for priority. The full policy escalated 50 of 100 synthetic contacts labeled Routine. The operator can see that cost in extra reviews under **Policy evaluation**. [Hundman et al., *Detecting Spacecraft Anomalies Using LSTMs and Nonparametric Dynamic Thresholding*, 2018](https://arxiv.org/abs/1802.04431)
- **Score the decision an operator makes.** Kotowski and colleagues built ESA-ADB with spacecraft operators using annotated mission telemetry. Their emphasis on operationally meaningful evaluation informed the choice to score one priority per contact and examine failures by scenario family. Pass Review's results come entirely from the project's synthetic cases. [Kotowski et al., *European Space Agency Benchmark for Anomaly Detection in Satellite Telemetry*, 2024 preprint](https://arxiv.org/abs/2406.17826v1)

## Implementation reference

**Evidence checks → Check novelty** uses scikit-learn's Isolation Forest. The app fits the model on 160 simulated nominal contacts using six channel minima or maxima. A negative decision score flags an unusual combination relative to that reference. The operator can inspect the score alongside the rule-based priority. [scikit-learn 1.6, IsolationForest decision function](https://scikit-learn.org/1.6/modules/generated/sklearn.ensemble.IsolationForest.html#sklearn.ensemble.IsolationForest.decision_function)
