---
name: retry
version: v1
inputs: [malformed_output, attempt_number]
---
Your previous response (attempt {{attempt_number}}) could not be parsed as a valid action JSON.

Your output was:
{{malformed_output}}

Please respond with a single valid JSON object matching one of the four action schemas:
- {"action": "VIEW_INDEX", "file": "<path>"}
- {"action": "VIEW_FUNCTION", "file": "<path>", "symbol": "<name>"}
- {"action": "EXPAND_SUBGRAPH"}
- {"action": "VERDICT", "label": "vulnerable"|"not_vulnerable", "confidence": "very_low"|"low"|"medium"|"high"|"very_high", "rationale": "<text>"}

Do not include any prose, markdown fences, or explanation. Output the JSON object only.
