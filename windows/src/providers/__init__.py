"""providers: which AI model does each job, and the connection to it.

    from src.providers import Providers, Task
    providers = Providers.from_env()
    client, model = providers.client(Task.VISION), providers.model(Task.VISION)

CAIMEx is the default and chooses models itself (``auto``). ``custom`` lets the user pick a provider
and model per task in providers.json, online, and an engine per task offline. May import: core.
See README.md in this folder and docs/MODULES.md."""

from src.providers import account
from src.providers.account import AccountClient, AccountError, Balance, TopUp, TopUpStatus
from src.providers.credit import CreditCheck, says_no_credit
from src.providers.catalog import OFFLINE_ENGINES, PROVIDERS, EngineSpec, ProviderSpec
from src.providers.hub import Providers, Route
from src.providers.profile import Choice, Profile, load_profile
from src.providers.settings_view import apply_settings, settings_state
from src.providers.tasks import Task, parse_task

__all__ = ["AccountClient", "AccountError", "Balance", "TopUp", "TopUpStatus", "account", "Choice", "CreditCheck", "EngineSpec", "OFFLINE_ENGINES", "PROVIDERS", "Profile", "ProviderSpec", "Providers",
           "Route", "Task", "apply_settings", "load_profile", "parse_task", "says_no_credit",
           "settings_state"]
