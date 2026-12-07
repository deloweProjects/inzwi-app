# safety

Every rule that protects the user, in one place. Other modules ask; none keeps its own copy.

| File | Public API |
|---|---|
| `Safety.kt` | `Risk.needsConfirmation(plan, element)`, `Risk.isHighRiskText`, `Privacy.isSensitiveField / redactedName / typingRefusal`, `Lock.holdMessage / describe` |

**Tests:** `SafetyTest`.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
