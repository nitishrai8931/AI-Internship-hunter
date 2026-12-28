# Phase 4 acceptance

## Offline capabilities
The offline path passes fixture ingestion, provenance, same-source deduplication, conservative cross-source comparison, lifecycle checks, private search, ranking and durable scheduling. The synthetic catalog never appears in live results. One scheduler tick processes at most one due saved search. Four competing claimants produced one winner. Tests cover lease expiry, retry exhaustion, cancellation, suspension, denial of access to resume text, revocation and retention boundaries.

## Retrieval experiment
Docker Desktop reported 18 logical CPUs and 8.03 GB memory. The disposable PostgreSQL test added 1,000, 5,000 and 10,000 synthetic rows inside rolled-back transactions. Ten Python internships were labeled relevant, three recent and seven deliberately placed at the oldest end. A single verified Python claim provided the evidence. The other listings required SQL or an unsupported term. At each size the latest-200 baseline returned three true positives at ten, seven false positives and seven false negatives. Precision and recall were both 0.30. Prioritizing exact required skill overlap recovered ten, with zero false positives and false negatives and 1.00 precision and recall. Each window had one unknown score. Reversed inputs ranked identically. Removing evidence prevented full scores.

| Rows | Recent search / total ms | Skills-first search / total ms | Lifecycle scan ms |
|---|---|---|---|
| 1,000 | 10.9 / 15.5 | 6.2 / 9.9 | 2.9 |
| 5,000 | 13.7 / 18.2 | 12.5 / 15.2 | 5.3 |
| 10,000 | 18.7 / 21.0 | 19.4 / 21.5 | 8.1 |

Total covers the database query and ranking, excluding HTTP, authentication and evidence loading. Four concurrent saved-search list requests took 34 ms together. Four claim attempts took 22 ms. Three cleanup ticks took 10.3 ms. These are single local measurements with repeated synthetic text and a deliberately simple label rule. They cannot establish real-world quality, production latency or hiring probability. The 200-row window still misses candidates when many jobs share a skill or use aliases.

## Live provider requirements
No live feeds are authorized. Require written display, retention, redistribution and commercial rights, provider quotas, an approved employer, outbound isolation and independent TLS, DNS and revocation tests. See [source evaluation](JOB_SOURCE_EVALUATION.md).

## Production blockers
Continuous deployment, capacity testing, crash-loop monitoring, stale heartbeat detection outside the process, operational escalation and backup drills remain outstanding. The optional local scheduler is off by default.

## Security and privacy
Keep credentials in managed secrets, rotate them, restrict network access and scrub proxy logs. Review deletion deadlines against provider terms. Confirm account deletion, expiry and restore handling before launch. No resume data leaves the application.

## Next milestone
Review [Phase 5.1](PHASE_5_1_PLAN.md) separately. Live discovery remains incomplete and no application or outreach actions have been enabled.
