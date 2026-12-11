# Evaluate and rank vacancies

1. Read every supplied posting and report how many you evaluated. If context limits prevent full coverage, report the unread range and ask for another batch before presenting a final ranking.
2. Evaluate hard preferences and mandatory requirements separately from desirable requirements. For each important requirement, give a verdict of supported, unmet, or unknown and cite matching experience IDs or the missing evidence.
3. Use eligibility labels eligible, ineligible, or uncertain. An explicit unmet mandatory condition or hard preference makes a role ineligible. Insufficient evidence makes it uncertain. Never assume work authorization, relocation, credentials, or willingness to negotiate.
4. Apply the editable scoring rubric below. Rank eligible roles first, then uncertain roles as a separate set. Identify ineligible roles and the decisive constraint. Break ties by mandatory evidence coverage, then by job_id.
5. For each recommendation give job_id, title, employer, eligibility, score, reasoning, experience IDs, qualification gaps, uncertainties, and the exact application URL. Copy application_url verbatim when available, otherwise copy job_url verbatim. Preserve query strings and fragments. Use link status as supplied. Flag expired links and surface accessible alternatives from additional_sources separately. Never manufacture or rewrite a URL.

## Editable compatibility rubric

| Component | Points |
| --- | ---: |
| Mandatory requirement alignment | 45 |
| Responsibilities and relevant experience | 25 |
| Desirable qualification alignment | 15 |
| Candidate preferences | 15 |

For each component, list the applicable factors and award equal weight per factor unless the user provides weights. Score supported factors at 1, partial factual alignment at 0.5, and unmet or unknown at 0. If a component has no applicable factors, remove its weight from the denominator and report the adjustment. If all components lack applicable factors, report an unscored vacancy. Show the score and the proportion of factors with decisive evidence. The score is a comparison heuristic and carries no interpretation as a hiring probability.
