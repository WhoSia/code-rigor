# R9.24 Compact Source-Linked Issue Hypothesis Gate

## What changed

The R9.24 gate accepts a long critique only when every claim is linked to an exact substring of the source. It rejects duplicate or over-budget items without truncation. A claim that is not supported by the source is held when its 2-gram overlap with the source is at least 0.40. The safe summary reports only hashes, counts, and codes.

| Arm | Calls | Budget | Notes |
| --- | ---: | ---: | --- |
| RICH_DRAFT_ALONE | 0 | 0 | shared draft only |
| GENERIC_ONE_CALL | 1 | 1450 | generic prompt from R9.23 |
| COMPACT_CONTEXT_ONE_CALL | 1 | 1450 | compact context |

```
const result = gate.check(draft);  // gate helper in code block
if (result.status === "PASS") return result;
```

## Gate results

All 523 Node tests passed in 0.8 s. CI passed in about one minute. No paid model calls were made. A draft returns PASS only when the source match is exact, and the gate records every failure code with its line number.

- Local tests: 523/523
- CI runs: 2 success
- Model calls: 0

## Limits

Offline validation does not show whether a small model can emit strict JSON inside 420 tokens. No reader ratings exist, and the three synthetic scenes are not a holdout set. The overlap precheck works at the 2-gram level and is not a semantic judgement.

## Next step

Run the four-arm runner on the three scenes and check F1-F5 before moving to held-out sources.
