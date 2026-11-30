# Deployment authorization and privacy review

Reviewed 2026-11-30. This records prerequisites, not legal approval or a claim that
the operator's compliance has been verified.

## Provider authorization remains unresolved

The [Gemini API age requirements](https://ai.google.dev/gemini-api/terms#age-requirements)
require adult users and exclude clients directed at or likely to be accessed by
under-18s. A paid tier or parent approval does not remove that age restriction.

No customer-specific agreement, written permission or account verification was
provided. Child deployment remains blocked. Do not set declarations merely to
silence a gate. Obtain and review evidence covering this application, audience,
model, Developer API endpoint, region, authentication and processing. If the
agreement covers another Google service, corresponding integration work and
renewed validation are needed. The
[Cloud service-specific terms](https://cloud.google.com/terms/service-terms)
are not proof that this Developer API client is authorized under a Cloud contract.

Adult technical testing must itself be permitted and restricted to adults.
Standard terms also restrict regions and require paid services when API clients
are made available in the EEA, UK or Switzerland. This implementation
conservatively requires a paid-service declaration for every live test.

## Data processing and retention

The [paid-service processing terms](https://ai.google.dev/gemini-api/terms#data-use-paid)
describe limits on training use and continued retention for safety/abuse and other
purposes. A paid account is not a zero-retention guarantee. Review the actual
agreement, retention periods, human access, subprocessors, international transfers
and deletion rights. No zero-retention claim is implemented.

Local audio is transient RAM only. Standby transmits no audio to Google. Active
sessions send microphone PCM, instructions, internal tool declarations and a
greeting request. Input transcription is enabled only in RAM for stopping and
inactivity; no transcript is persisted. The ledger contains day totals, token
categories, reserve and unknown-usage status; no child identifiers or content.
Logs contain operational codes and aggregate estimates. Service stop closes the
microphone; software mute blocks analysis/transmission but leaves capture open.

## German and European review remains required

Assess the actual deployment against the
[GDPR](https://eur-lex.europa.eu/eli/reg/2016/679/oj), the
[German BDSG](https://www.gesetze-im-internet.de/bdsg_2018/), and applicable
[TDDDG terminal privacy requirements](https://www.gesetze-im-internet.de/ttdsg/__25.html).
Applicability depends on the operator and use, not configuration. Review lawful
basis and child consent rules where relevant, age-appropriate notices, data
minimization, access control, processor agreement, deletion/retention, international
transfers and whether a data protection impact assessment is required. Household
and commercial/organizational deployments need separate assessment. No production
legal review was performed.

Set `legal_review_verified` only after a qualified review of the actual deployment.
Retain authorization evidence outside conversation logs; the config reference is
only an administrator's record. Set `parental_approval_verified` only when verified
for that deployment. Revoke `control.json.enabled` or stop the service if any
required condition ceases to be satisfied.

## Technical release prerequisites

Complete hardware acceptance, authorized adult Live API tests, model availability
and billing reconciliation. Verify real AEC at room volume, German wake/stop
accuracy, output level, network handling and safe shutdown. Prompt instructions
and provider filters do not guarantee age-appropriate answers; test representative
safe/adverse scenarios with adults before reviewing an authorized child deployment.
All authorization/privacy flags intentionally remain false in the default config.
