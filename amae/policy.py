"""Human approval boundary for consequential actions."""
from dataclasses import dataclass

SENSITIVE_ACTIONS = {"send_email","publish_content","purchase","transfer_money","change_account","delete_data","invite_user","deploy_production"}

@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str

def evaluate_action(action: str) -> PolicyDecision:
    value = action.strip().lower()
    if value in SENSITIVE_ACTIONS:
        return PolicyDecision(False, True, "Explicit human approval is required.")
    if not value or value.startswith(("shell:","exec:","raw_network:")):
        return PolicyDecision(False, False, "Unregistered or unrestricted tool actions are blocked.")
    return PolicyDecision(True, False, "Allowed by the local safe-action policy.")
