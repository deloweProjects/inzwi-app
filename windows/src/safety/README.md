# safety: the rules that protect the user

Inzwi acts for someone who can't see what it's about to do, so every protective rule lives here,
in one small module anyone can read and audit. **Other modules ask safety; none keeps its own copy
of a safety rule.** May import: **core**. Used by: screen, actions, control, brain.

| File | What it decides |
|---|---|
| `risk.py` | `needs_confirmation(plan, element, tool_is_read_only)`: the Safety Lock decision. `is_high_risk_text(*texts)` (English, Shona, Ndebele risk words), `element_is_risky(element)`, `risk_is_high(risk)`, `EXTRA_RISK_PHRASES`. |
| `privacy.py` | `is_sensitive_field(name, automation_id, is_password)`, `redacted_name(...)`, `typing_refusal(element)`: never type into or read out passwords, PINs, card numbers, one-time codes. |
| `tools.py` | `tool_is_read_only(name, configured, read_only_hint, destructive_hint)`: an MCP tool that isn't known to only read always asks first. |
| `lock.py` | `hold_message(what)`: what the Safety Lock says when it holds an action. |

**The rules, in plain words**

1. Anything irreversible, financial or data-sharing (send, delete, pay, submit, sign out...) waits
   for the user to say **Confirm**. The model can raise the risk; these checks can only raise it
   further, never lower it.
2. Inzwi never types into a private field, even after Confirm, and never reads one out.
3. A tool that might change something counts as "changes something" until proven otherwise.

**Where they're enforced:** `actions/executor.py` (holds the plan, refuses private typing),
`brain/online/client.py` (raises risk on risky words), `actions/mcp_hub.py` (tool read-only
flags), `screen/screen_reader.py` (redacts private fields before anything leaves the PC).

**Changing a rule** affects every user: say so in the PR title (`safety: ...`), add a test, and
never weaken a rule to make a feature work.

**Tests:** `tests/test_safety.py`.
