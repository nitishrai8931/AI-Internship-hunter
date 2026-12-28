# Job source evaluation

Indexed documentation review, December 2026. No job API calls, provider onboarding or credentials. All six candidates are blocked. Technical read access alone does not establish redistribution rights.

| Candidate and evidence | Authentication and documented scope | Terms and authorization decision |
|---|---|---|
| [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) | Public board GET using an employer board identifier. Application submission is outside scope. | First candidate for a single consenting employer. Require written confirmation of employer and platform terms covering aggregation, caching and display before activation. |
| [Lever Postings API](https://github.com/lever/postings-api) | Public published postings by employer site. No application calls. | Employer careers integration documentation does not establish general syndication rights. Require written clearance. |
| [LinkedIn Job Posting API](https://learn.microsoft.com/en-us/linkedin/talent/job-postings/api/overview) | Approved partner credentials and agreement. Posting integration, no general discovery grant identified. | Reject for discovery. Partner agreement and data restrictions apply. |
| [Indeed Job Sync](https://docs.indeed.com/job-sync-api) and [authentication](https://docs.indeed.com/job-sync-api/faq) | Onboarded OAuth client for managing postings. | Additional API terms apply. No discovery rights established. Reject. |
| [Wellfound talent terms](https://wellfound.com/terms) | No approved discovery feed or credential path verified. | Reject. Account access cannot authorize aggregation. Require an explicit feed agreement. |
| [Internshala terms](https://internshala.com/terms/) | No approved API or authentication path identified. Only a staging copy of terms surfaced in indexed research. | Production terms unverified. Reject all automation pending written authorization. |

For **each row**, the permitted discovery request quota is zero under project policy. Applicable provider read limits, attribution wording, retention deadlines, commercial license and costs for this use remain unverified. No storage, redistribution or commercial use is authorized. Do not interpret unknown pricing as free. Record dated terms and written approval for each field, including deletion obligations and revocation procedures, before enabling any source. No paid arrangements are approved.

## Greenhouse offline contract
The fictional board uses stable numeric IDs, a fixed test employer, location.name, content, absolute_url and optional first_published. Type and mode come from fixture metadata only. No publication date is inferred from updates. Missing expiry means unknown availability. This fixture contract requires validation against a separately authorized employer schema. Employer selection, attribution, commercial rights, redistribution, retention, quotas, revocation and written platform permission remain unresolved. No board is enabled.
