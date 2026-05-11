---
name: forced_verdict
version: v1
inputs: [reason, target_file, target_function, observations]
---
## Forced verdict required

Reason: {{reason}}

You must now emit a VERDICT based on everything you have observed so far.

Target: {{target_file}} :: {{target_function}}

Accumulated observations:
{{observations}}

Emit a VERDICT JSON object now. You must choose a label even if uncertain. Use a low confidence
level to express uncertainty.

Required format:
{
  "action": "VERDICT",
  "label": "vulnerable" or "not_vulnerable",
  "confidence": "very_low" | "low" | "medium" | "high" | "very_high",
  "rationale": "1-3 sentences summarizing your analysis given the observations above"
}

Respond with the JSON object only.
