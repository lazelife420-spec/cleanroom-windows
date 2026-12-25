"""RECEIPT Core proof pack export — local HTML only, self-contained."""
from __future__ import annotations

import html
from datetime import datetime

import brand
from receipt_core.schema import Receipt
from receipt_core.validate import CustodyStatus, ValidationResult


def build_proof_pack_html(
    receipt: Receipt,
    result: ValidationResult | None = None,
) -> str:
    """Build a self-contained, local-only HTML proof pack from a receipt.

    Includes parsed summary, custody result, warnings/gaps, and the raw
    receipt text.  No external assets, no CDN, no tracking.
    """
    escaped_raw = html.escape(receipt.raw_text or '(empty receipt)')

    # --- trust ---
    trust = result.trust_display if result else 'Unknown'
    status = result.custody_status if result else None
    verified = result.verified_count if result else 0
    missing = result.missing_count if result else 0
    total = result.total_count if result else 0

    # --- custody block ---
    custody_html = _custody_section(status, trust, verified, missing, total)

    # --- warnings ---
    warnings_html = ''
    all_warnings = list(receipt.warnings)
    if result:
        all_warnings.extend(result.warnings)
    if all_warnings:
        items = '\n'.join(
            f'      <li>{html.escape(w)}</li>' for w in all_warnings)
        warnings_html = f'''    <section>
      <h2>Warnings / Gaps</h2>
      <ul>
{items}
      </ul>
    </section>'''

    # --- errors ---
    errors_html = ''
    if result and result.errors:
        err_items = '\n'.join(
            f'      <li>{html.escape(e)}</li>' for e in result.errors)
        errors_html = f'''    <section>
      <h2>Custody Gaps</h2>
      <ul>
{err_items}
      </ul>
    </section>'''

    # --- summary stats ---
    artefact_count = receipt.artifact_count
    bytes_claimed = _human(receipt.total_bytes_claimed)
    rtype = receipt.receipt_type.value.replace('_', ' ').title()
    seal_uri = brand.data_uri(brand.VERIFIED_SEAL_PNG_PATH)

    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Final Zero Proof Receipt — {rtype}</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif;
         background: linear-gradient(180deg, #07111f 0%%, #0b0f14 100%%);
         color: #f4f7f8; margin: 0; padding: 2rem; }}
  .hero {{ display: flex; gap: 1.25rem; align-items: center; }}
  .hero-copy {{ flex: 1; min-width: 0; }}
  .seal {{ width: 90px; height: 90px; object-fit: contain; }}
  .card {{ background: #101923; border-radius: 14px; padding: 1.5rem;
           margin-bottom: 1.25rem; border: 1px solid #263746;
           box-shadow: 0 16px 40px rgba(0, 0, 0, 0.22); }}
  h1 {{ color: #00d1b2; font-size: 1.45rem; margin: 0 0 .25rem; }}
  h2 {{ color: #91a0af; font-size: 1rem; margin: 0 0 .75rem;
        text-transform: uppercase; letter-spacing: .05em; }}
  .eyebrow {{ color: #d6a84f; font-size: .72rem; font-weight: 700;
              letter-spacing: .14em; text-transform: uppercase; }}
  .sub {{ color: #91a0af; font-size: .78rem; margin-bottom: 1rem; }}
  table {{ width: 100%%; border-collapse: collapse; }}
  td {{ padding: .45rem .75rem; border-bottom: 1px solid #263746; }}
  td:first-child {{ color: #91a0af; width: 140px; }}
  td:last-child {{ font-weight: 600; }}
  .trust {{ font-size: 2rem; font-weight: 700; }}
  .trust-ok {{ color: #00d1b2; }}
  .trust-gap {{ color: #e5484d; }}
  .trust-na {{ color: #91a0af; }}
  pre {{ background: #0b0f14; padding: 1rem; border-radius: 8px;
         overflow-x: auto; font-size: .8rem; line-height: 1.5; }}
  li {{ margin-bottom: .25rem; }}
  .local-only {{ text-align: center; color: #91a0af; font-size: .72rem;
                 margin-top: 2rem; }}
  .badge {{ display: inline-block; padding: .2rem .6rem; border-radius: 4px;
            font-size: .7rem; font-weight: 600; }}
  .badge-verified {{ background: rgba(0, 209, 178, .14); color: #00d1b2; }}
  .badge-gap {{ background: rgba(229, 72, 77, .14); color: #e5484d; }}
  .badge-partial {{ background: rgba(145, 160, 175, .12); color: #91a0af; }}
</style>
</head>
<body>

  <div class="card">
    <div class="hero">
      <div class="hero-copy">
        <div class="eyebrow">The Proof Foundry</div>
        <h1>Final Zero Proof Receipt</h1>
        <p class="sub">{rtype} Receipt &middot; Generated {now}</p>
      </div>
      {_seal_markup(seal_uri)}
    </div>
    <table>
      <tr><td>Receipt type</td><td>{rtype}</td></tr>
      <tr><td>Date</td><td>{receipt.created_at or 'Unknown'}</td></tr>
      <tr><td>Producer</td><td>{receipt.producer_app} {receipt.producer_version}</td></tr>
      <tr><td>Items</td><td>{artefact_count}</td></tr>
      <tr><td>Space</td><td>{bytes_claimed}</td></tr>
    </table>
  </div>

{custody_html}

{warnings_html}

{errors_html}

  <div class="card">
    <h2>Raw Receipt</h2>
    <pre>{escaped_raw}</pre>
  </div>

  <p class="local-only">
    Final Zero Proof Receipt &mdash; forged locally. No account, no cloud, no telemetry.<br>
    {html.escape(brand.PROOF_FOUNDRY_BYLINE)} &middot; {html.escape(brand.PROOF_FOUNDRY_TAGLINE)}<br>
    This file was generated on your machine and never left it.
  </p>

</body>
</html>'''


def _custody_section(
    status: CustodyStatus | None,
    trust: str,
    verified: int,
    missing: int,
    total: int,
) -> str:
    if status is None:
        return '''  <div class="card">
    <h2>Custody</h2>
    <p>No custody data available.</p>
  </div>'''

    if status == CustodyStatus.VERIFIED:
        badge = '<span class="badge badge-verified">Verified</span>'
        trust_class = 'trust-ok'
        detail = 'All referenced archive artifacts are present.'
    elif status == CustodyStatus.GAPS_DETECTED:
        badge = '<span class="badge badge-gap">Gaps detected</span>'
        trust_class = 'trust-gap'
        detail = (
            f'{missing}/{total} artifact(s) missing from the archive. '
            f'This usually means they were pruned, moved, or deleted '
            f'outside the producer app.'
        )
    elif status == CustodyStatus.PARTIAL_RECEIPT:
        badge = '<span class="badge badge-partial">Partial receipt</span>'
        trust_class = 'trust-na'
        detail = (
            'This receipt does not include enough structured artifact data '
            'for a full custody check.'
        )
    elif status == CustodyStatus.NO_ARTIFACT_PATHS:
        badge = '<span class="badge badge-partial">Partial receipt</span>'
        trust_class = 'trust-na'
        detail = 'No individual artifact paths available for custody check.'
    else:
        badge = '<span class="badge badge-partial">Unknown</span>'
        trust_class = 'trust-na'
        detail = 'Unable to determine custody status.'

    counts = ''
    if total > 0:
        counts = (
            f'    <p>Verified: {verified} / Missing: {missing} / Total: {total}</p>'
        )

    return f'''  <div class="card">
    <h2>Custody</h2>
    {badge}
    <p class="trust {trust_class}">{trust}</p>
    <p>{detail}</p>
{counts}
  </div>'''


def _human(n: int) -> str:
    sign = '-' if n < 0 else ''
    n = abs(n)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024:
            return f'{sign}{n:.1f}{unit}'
        n /= 1024
    return f'{sign}{n:.1f}PB'


def _seal_markup(uri: str) -> str:
    if not uri:
        return ''
    return f'<img class="seal" src="{uri}" alt="Verified proof receipt seal">'
