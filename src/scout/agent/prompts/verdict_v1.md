---
name: verdict
version: v1
inputs: [raw_verdict]
---
Your previous response appeared to be a VERDICT but was malformed or missing required fields.

Your raw response was:
{{raw_verdict}}

Please re-emit the VERDICT as a properly structured JSON object with all required fields:

{
  "action": "VERDICT",
  "label": "vulnerable" or "not_vulnerable",
  "confidence": "very_low" | "low" | "medium" | "high" | "very_high",
  "rationale": "1-3 sentences explaining your conclusion"
}

Respond with the JSON object only.
