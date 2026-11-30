"""Local deployment gates. Administrator declarations are not legal proof."""
from __future__ import annotations

import json
from config_loader import Config


class GateClosed(RuntimeError):
    pass


class SafetyManager:
    def __init__(self, config: Config):
        self.config = config

    def check(self) -> None:
        c, p = self.config, self.config.privacy
        try:
            control = json.loads(c.path(c.administration.control_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise GateClosed("administration_unavailable") from None
        if not isinstance(control, dict) or set(control) != {"enabled", "microphone_muted"}:
            raise GateClosed("administration_invalid")
        if control["enabled"] is not True or control["microphone_muted"] is not False:
            raise GateClosed("administrative_stop")
        if not p.data_retention_verified or not p.paid_service_verified:
            raise GateClosed("privacy_unverified")
        if p.child_mode_enabled:
            if not (p.provider_authorization_verified and p.provider_authorization_reference.strip()
                    and p.parental_approval_verified and p.legal_review_verified):
                raise GateClosed("child_deployment_unauthorized")
            if not (c.budget.enabled and c.budget.enforce_usage_limits):
                raise GateClosed("child_usage_controls_required")
            if not (c.audio.echo_cancellation == "hardware" and c.audio.hardware_aec_verified):
                raise GateClosed("child_echo_control_unverified")
        elif not (p.adult_testing_enabled and p.adult_terms_verified):
            raise GateClosed("live_testing_disabled")
        if c.conversation.allow_interruptions and not (
                c.audio.echo_cancellation == "hardware" and c.audio.hardware_aec_verified):
            raise GateClosed("full_duplex_requires_verified_hardware_aec")

