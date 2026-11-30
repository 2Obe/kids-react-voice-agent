#!/usr/bin/env bash
set -euo pipefail
if [[ ${EUID} -ne 0 ]]; then echo 'Run with sudo bash scripts/uninstall.sh'; exit 1; fi
systemctl disable --now kids-voice-agent.service || true
rm -f -- /etc/systemd/system/kids-voice-agent.service
systemctl daemon-reload
# Preserve credentials, configuration, downloaded models, usage counters and code.
# No automatic purge can accidentally erase a financial audit trail.
echo 'Service removed. Application, credentials and usage retained in /opt/kids-voice-agent, /etc/kids-voice-agent and /var/lib/kids-voice-agent.'
echo 'The dedicated service account is retained to preserve file ownership.'

