---
name: action_select
version: v1
inputs: [target_file, target_function, target_source, subgraph_summary, file_index, observations]
---
## Target

File: {{target_file}}
Function: {{target_function}}

Source:
```c
{{target_source}}
```

## Current subgraph

{{subgraph_summary}}

## Function index for target file

{{file_index}}

## Accumulated observations

{{observations}}

## Instructions

Based on the above context, choose your next action. Respond with a single JSON object only.
