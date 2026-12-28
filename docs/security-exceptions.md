# Security Vulnerability Exceptions

## Exception Policy

Known dependency vulnerabilities must be remediated wherever a compatible security fix is available.

Temporary exceptions may be accepted when:

- No compatible security fix is available.
- Application-specific exposure has been assessed.
- The residual risk is considered acceptable.
- The exception has a defined owner, review date and expiration date.
- The exception is limited to the affected vulnerability and service.

Exceptions must not disable security scanning for unrelated vulnerabilities.

## Active Exceptions

### CVE-2026-137940 — Pillow

| Field | Details |
|---|---|
| Vulnerability ID | CVE-2026-137940 |
| Package | Pillow |
| Affected version | 13.0.0 |
| Affected service | Streamlit Dashboard |
| Scan scope | Production and development dependencies |
| Impact | Denial of service |
| Status | Temporarily accepted |
| Date accepted | 2026-12-28 |
| Review date | 2027-01-04 |
| Expiration date | 2027-01-11 |
| Owner | Repository maintainer |

#### Justification

Pillow is a required dependency of Streamlit and cannot be removed without affecting the dashboard's dependency requirements.

No fixed release was available in the configured package index at the time of assessment.

#### Exposure Assessment

The vulnerability affects Pillow's ImageMath functionality.

Repository source inspection found no direct usage of ImageMath or Pillow APIs. No exploitable execution path has been identified in the application.

Indirect exposure through framework dependencies has not been conclusively ruled out.

#### Risk Acceptance

The residual denial-of-service risk is temporarily accepted while awaiting a compatible security fix.

Only this specific vulnerability is excluded from the dashboard's dependency audits. All other vulnerability findings remain blocking.

#### Remediation Plan

- Monitor upstream Pillow security advisories and releases.
- Upgrade Pillow when a compatible fixed version becomes available.
- Verify dependency compatibility.
- Run dashboard unit and integration tests.
- Rebuild and scan the dashboard container image.
- Remove the vulnerability exception.
- Re-run dependency audits without exclusions.

#### References

- https://nvd.nist.gov/vuln/detail/CVE-2026-137940
- https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9

## Resolved Exceptions

None.