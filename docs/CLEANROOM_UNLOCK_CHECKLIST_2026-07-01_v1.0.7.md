# Cleanroom Unlock Checklist — v1.0.7

**Date:** 2026-07-01  
**Audited by:** Kiro automated unlock checklist  
**Final Verdict: GREEN**

---

## Repo

| Field         | Value                                    |
|---------------|------------------------------------------|
| nameWithOwner | lazelife420-spec/cleanroom-windows       |
| Tag           | v1.0.7                                   |
| Release name  | Cleanroom v1.0.7 — Proof-first Windows cleanup with rollback |
| Tag commit    | b0b42c82a29e6cf87d73a7ff3f724e671fec820c |
| Release created by | GitHub Actions CI (release.yml)    |

---

## Checklist Steps

### 1. Authenticated gh release view — PASS
Release v1.0.7 found. Tag confirmed. ✓

### 2. Asset confirmation

| Asset                        | Present | Size            | Content-Type              |
|------------------------------|---------|-----------------|---------------------------|
| Cleanroom-Setup-1.0.7.exe    | ✓       | 16,439,764 bytes (15.7 MB) | application/x-msdownload |
| SHA256SUMS.txt               | ✓       | 231 bytes       | text/plain                |
| cleanroom-review.png         | ✓       | 160,945 bytes   | image/png                 |
| cleanroom-activity-ledger.png | ✓      | 176,034 bytes   | image/png                 |
| cleanroom-proof-pack-demo.png | ✓      | 44,179 bytes    | image/png                 |
| cleanroom-proof-pack-demo.html | ✓     | 4,599 bytes     | text/html                 |

Both required artifacts present. ✓

### 3. URLs
All downloads via authenticated `gh release download`. No URLs guessed. ✓

### 4. Installer download — PASS
Downloaded via `gh release download`. Size on disk: 16,439,764 bytes. ✓

### 5. SHA256SUMS.txt download and content — PASS

```
# Cleanroom v1.0.7 release checksums (SHA256)
2CD6953015CE0B8E429C869564BE11AD10504332ADED10B442A58EA2B990A76E  Cleanroom-Setup-1.0.7.exe
3C30A9B2AE3E03F37C80020741610351D2555E96D3E6B066FB3FEE879ACF443F  Cleanroom/Cleanroom.exe
```

64-character SHA256 entry for `Cleanroom-Setup-1.0.7.exe` present. ✓

### 6. Hash comparison

| | Value |
|---|---|
| Expected (SHA256SUMS.txt) | `2CD6953015CE0B8E429C869564BE11AD10504332ADED10B442A58EA2B990A76E` |
| Computed (downloaded file) | `2CD6953015CE0B8E429C869564BE11AD10504332ADED10B442A58EA2B990A76E` |
| Match | **YES ✓** |

### 7. CI workflow result
- Release workflow (release.yml): ✓ PASSED (2m 1s)
- CI workflow: ✓ PASSED
- Build Windows: ✓ PASSED
- Provenance attested via `actions/attest-build-provenance@v4` ✓

---

## Note on first download attempt

The first `gh release download` returned a truncated file (2,800,967 bytes vs expected 16,439,764 bytes). The download was retried and the full file was verified. The truncated download had a non-matching hash as expected — this was a network/download issue, not a release integrity issue. Second download matched exactly.

---

## Constraints observed

- ✓ v1.0.6 tag not touched
- ✓ v1.0.6 release assets not touched
- ✓ v1.0.7-rc1 tag not deleted (marked superseded in docs only)
- ✓ No URLs guessed — all via authenticated `gh release download`
- ✓ No Proof Foundry /proof updated yet
- ✓ No landing pages updated yet

---

## Final Verdict

**GREEN**

- ✓ GitHub Release v1.0.7 exists (CI-published, attested)
- ✓ Cleanroom-Setup-1.0.7.exe present (15.7 MB)
- ✓ SHA256SUMS.txt present with 64-char hash
- ✓ SHA256 computed from downloaded installer
- ✓ Hash matches SHA256SUMS.txt exactly
- ✓ All CI workflows passed

**Cleanroom v1.0.7 is eligible to move to GREEN.**

Next step (requires separate user approval): update Proof Foundry /proof to reflect Cleanroom v1.0.7.
