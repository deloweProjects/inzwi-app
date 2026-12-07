"""Safety: every rule that protects the user, in one place to read and audit.

* ``risk``:    is this action or text high risk (the Safety Lock asks "Confirm?" first).
* ``privacy``: is this a private field (password, PIN, card); never type into or read one out.
* ``tools``:   does an MCP tool only read, or does it change something.
* ``lock``:    what the Safety Lock says when it holds an action.

May import: core. Other modules ask safety; none keeps its own copy of these rules.
See README.md in this folder and docs/MODULES.md."""
