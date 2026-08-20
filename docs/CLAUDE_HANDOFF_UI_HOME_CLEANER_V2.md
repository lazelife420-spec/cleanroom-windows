# Claude Handoff — Home/Cleaner v2 UI Lane

## Lane

- Repo: `C:\Users\DevUser\smart_clean_tool`
- Branch: `ui/home-cleaner-v2-foundation`
- Baseline requested for this lane: `8c7b989b9bb6459d697590015908313b97d2bfb5`
- This is a separate Cleanroom UI/product lane.
- This is not `v1.0.7` hygiene release work.
- Do not tag.
- Do not cut a release.
- Do not touch installer metadata, release download links, or legacy archive work.

## Branch state

Latest branch commits:

1. `8a1335a` `fix: keep Home and Cleaner shared foundations widget-compatible`
2. `f88c18e` `ui: add Home/Cleaner v2 shared UI foundations`
3. `df00ea5` `docs: plan Home and Cleaner v2 redesign`

These commits are already pushed on `origin/ui/home-cleaner-v2-foundation`.

Current uncommitted work in tree:

- `brand.py`
- `startup_manager_gui.py`
- `ui/proof_dashboard.py`
- `assets/brand/cleanroom-proof-hero.png`

That uncommitted work is a visual-only experiment that threads a derived hero art asset into the shared Home/Cleaner hero shell. It has passed verification locally but has not been committed yet.

## What is already done

Planning / foundation work already landed:

- Added implementation plan doc:
  - [docs/HOME_CLEANER_V2_IMPLEMENTATION_PLAN.md](C:/Users/DevUser/smart_clean_tool/docs/HOME_CLEANER_V2_IMPLEMENTATION_PLAN.md)
- Added shared spacing / radius tokens in:
  - [ui/ctk_theme.py](C:/Users/DevUser/smart_clean_tool/ui/ctk_theme.py)
- Added reusable UI helpers in:
  - [ui/proof_dashboard.py](C:/Users/DevUser/smart_clean_tool/ui/proof_dashboard.py)
- Rewired Home and Cleaner to use shared helpers in:
  - [startup_manager_gui.py](C:/Users/DevUser/smart_clean_tool/startup_manager_gui.py)

Shared helper targets now present:

- `hero_state_panel(...)`
- `trust_stat_tile(...)`
- `guided_action_card(...)`
- `cleaner_summary_tile(...)`
- `candidate_detail_panel(...)`

Important compatibility fix already landed:

- Home/Cleaner shared widget sync paths were normalized to `.configure(...)` instead of `.config(...)` where needed, so the mixed Tk/CTk helper outputs remain compatible.

## Current Home and Cleaner seams

Primary build points:

- Home builder:
  - [startup_manager_gui.py](C:/Users/DevUser/smart_clean_tool/startup_manager_gui.py:2022)
- Cleaner builder:
  - [startup_manager_gui.py](C:/Users/DevUser/smart_clean_tool/startup_manager_gui.py:3075)

Shared state sync points:

- Home state sync:
  - [startup_manager_gui.py](C:/Users/DevUser/smart_clean_tool/startup_manager_gui.py:780)
- Cleaner state sync:
  - [startup_manager_gui.py](C:/Users/DevUser/smart_clean_tool/startup_manager_gui.py:670)

Shared helper definitions:

- [ui/proof_dashboard.py](C:/Users/DevUser/smart_clean_tool/ui/proof_dashboard.py:42)

Brand / asset paths:

- [brand.py](C:/Users/DevUser/smart_clean_tool/brand.py)

## Visual asset experiment in working tree

User asked to use this external reference image in the UI:

- `C:\Users\DevUser\Downloads\Gemini_Generated_Image_f7f4plf7f4plf7f4.png`

Approach taken in working tree:

- Created a derived crop:
  - [assets/brand/cleanroom-proof-hero.png](C:/Users/DevUser/smart_clean_tool/assets/brand/cleanroom-proof-hero.png)
- Did not drop the full external "The Proof Foundry" wordmark into Cleanroom unchanged.
- Cropped the central emblem/slate area only, so the art reads as industrial proof/trust texture instead of conflicting product naming.
- Added a new brand asset path:
  - `brand.PROOF_HERO_ART_PATH`
- Added shared hero support for optional decorative art:
  - `hero_state_panel(..., art_photo=...)`
- Added a local image loader in the GUI:
  - `_load_photo_art(...)`
- Wired the art into both Home and Cleaner hero shells.

Files touched by this uncommitted visual work:

- [brand.py](C:/Users/DevUser/smart_clean_tool/brand.py)
- [ui/proof_dashboard.py](C:/Users/DevUser/smart_clean_tool/ui/proof_dashboard.py)
- [startup_manager_gui.py](C:/Users/DevUser/smart_clean_tool/startup_manager_gui.py)
- [assets/brand/cleanroom-proof-hero.png](C:/Users/DevUser/smart_clean_tool/assets/brand/cleanroom-proof-hero.png)

## Verification for current working tree

These passed after the uncommitted visual changes:

- `python -m ruff check .`
- `python -m pytest -p no:xonsh tests/`
- `python scripts/verify_release_surface.py`

Observed result:

- `366 passed`

## Recommended next move

Best next action depends on whether this visual experiment should be kept.

Option A: keep the derived hero art

- Review the crop and placement in the actual app.
- If it looks right, commit it as a small visual-only follow-up on this same branch.
- Keep scope limited to shared hero art and brand asset wiring only.

Suggested commit:

- `ui: add proof hero art to Home and Cleaner shells`

Option B: revert the visual experiment and stay strictly on foundation

- Remove the uncommitted hero-art changes.
- Leave the branch at the already-pushed foundation commits only.
- Continue with the original PR 2 scope below.

## Recommended PR sequence

1. `docs: plan Home and Cleaner v2 redesign`
2. `ui: add Home/Cleaner v2 shared UI foundations`
3. `ui: Home v2`
4. `ui: Cleaner v2`
5. `copy/empty-state cleanup + screenshots`

User explicitly does not want a monster PR that rewrites both Home and Cleaner at once.

## Guardrails

Do not:

- rewrite both Home and Cleaner in one PR
- change cleanup behavior
- change archive behavior
- change receipt behavior
- remove existing actions
- touch installer metadata
- prepare a release
- cut a release

Prefer:

- reusable helpers over one-off panel code inside `startup_manager_gui.py`
- low-risk shell and component extraction first
- visual improvements that preserve current workflows and tests

## Good files to open first

1. [docs/HOME_CLEANER_V2_IMPLEMENTATION_PLAN.md](C:/Users/DevUser/smart_clean_tool/docs/HOME_CLEANER_V2_IMPLEMENTATION_PLAN.md)
2. [ui/proof_dashboard.py](C:/Users/DevUser/smart_clean_tool/ui/proof_dashboard.py)
3. [startup_manager_gui.py](C:/Users/DevUser/smart_clean_tool/startup_manager_gui.py)
4. [brand.py](C:/Users/DevUser/smart_clean_tool/brand.py)
