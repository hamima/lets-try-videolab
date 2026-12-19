# Mobile Web UI: Wizard-Only View on Small Screens

When the frontend is used from a mobile browser (viewport narrower than
Tailwind's `md` breakpoint, 768px), the "classic" all-steps run view
(`RunDetailPage`, `/tasks/:domain/:runId`) does not fit well and is replaced
by the already-mobile-friendlier **wizard view**
(`RunWizardPage`, `/tasks/:domain/:runId/wizard/:stepId`).

This is detection-based routing only, scoped strictly to viewport width for
now — not a native-app wrapper. A later phase may add detection for an
actual native/wrapped mobile app (e.g. a Capacitor WebView or injected
user-agent string); the `useIsMobile` hook introduced here should stay a
single, isolated source of truth so that a future detection strategy can be
swapped in or combined without touching call sites.

## Key decisions from design review

- **Scope is narrow**: only `RunDetailPage` is blocked/redirected on mobile.
  `GeneratePage` (`/`), `TasksListPage` (`/tasks`), and `SettingsPage`
  (`/settings`) are unaffected — mobile users still need them to start and
  find runs.
- **Breakpoint**: 768px (Tailwind `md`), matching default conventions and
  needing no new Tailwind config.
- **Reactivity**: the check is live, via a `matchMedia` listener, not a
  one-time `window.innerWidth` read — so resizing a browser window or
  rotating a device re-evaluates immediately, even mid-view on
  `RunDetailPage`.
- **Redirect target**: reuse the existing `firstReachableStepId(run.steps)`
  helper from `@/lib/wizard` (already used by the manual "🧭 Wizard View"
  button on `RunDetailPage`), so the auto-redirect lands on the same step a
  user would reach by clicking that button themselves.
- **Redirect is silent**: no toast/banner explaining the switch. Standard
  responsive-UI pattern; no data is lost since the wizard reads the same
  `RunStatus`/`StepDetail` data as the classic view.
- **Guard logic lives inside `RunDetailPage`**, not a generic route wrapper
  (unlike `RequireAuth`/`RequireAdmin` in `App.tsx`). A generic wrapper would
  need the run's step list to compute the redirect target and would have to
  fetch it independently, duplicating `RunDetailPage`'s own fetch. Since
  `RunDetailPage` already has `run` loaded, it renders `<Navigate>` itself
  once `isMobile` is true.
- **Wizard's "Back" navigation is mobile-aware**: on mobile, the existing
  "← View in classic" button on `RunWizardPage` is **relabeled to "← Back to
  runs" and repointed to `/tasks`** instead of the (blocked) classic
  `RunDetailPage`, avoiding a redirect loop and giving mobile users a
  meaningful way out of a run. On desktop, it keeps its current label and
  target.
- **Out of scope**: any general responsive/CSS polish of the wizard's
  internals (`WizardStepper`, `StepContentPanel`, step-content viewers like
  `ScenePlanEditor`/`AssetPlanEditor`). This task only changes which view
  loads; visual fit on small screens is a separate follow-up once there's
  real device/devtools testing to verify specific fixes against.
- **No automated test coverage**: the frontend has no test tooling configured
  (`package.json` has no test runner). Verification is manual, via browser
  devtools responsive mode / device emulation.

## Add a reusable `useIsMobile` hook

Create a small hook that is the single source of truth for "is this session
mobile," so later native-app detection (phase B) can extend or replace its
internals without touching call sites.

### Implement `useIsMobile` in `frontend/src/lib/`

Add `frontend/src/lib/useIsMobile.ts` exporting a `useIsMobile()` hook that:

- Uses `window.matchMedia('(max-width: 767px)')` (767px, since the cutoff is
  "narrower than 768px").
- Initializes state from `matchMedia(...).matches` on mount.
- Subscribes to the media query's `change` event and updates state live,
  cleaning up the listener on unmount.
- Returns a plain `boolean`.

This follows the same "small, isolated `lib/` utility" convention already
used by `@/lib/wizard` and `@/lib/auth`.

#### Acceptance criteria

- Shrinking a desktop browser window below 768px and back above it toggles
  the hook's return value live, without a page reload.
- No console errors/warnings from the media query listener setup or cleanup.

## Guard the classic run view on mobile

### Redirect `RunDetailPage` to the wizard when `useIsMobile()` is true

In `frontend/src/pages/RunDetailPage.tsx`, once `run` has loaded, call
`useIsMobile()` and — if `true` — render
`<Navigate to="/tasks/${domain}/${runId}/wizard/${firstReachableStepId(run.steps)}${ownerSuffix}" replace />`
instead of the classic step-list/content-panel layout, matching the pattern
`RunWizardPage` already uses for its own step-reachability guard
(`RunWizardPage.tsx:79-82`).

- Do not redirect before `run` has finished loading (avoid flashing classic
  content, and avoid computing `firstReachableStepId` on an empty/undefined
  step list).
- Preserve the `owner` query param in the redirect target, consistent with
  every other in-app wizard navigation.
- This must re-evaluate on live resize, not just on initial mount/route
  entry — if a desktop user shrinks the window below 768px while already
  viewing `RunDetailPage`, they should be redirected into the wizard
  immediately, not only on next navigation.

#### Acceptance criteria

- Loading `/tasks/:domain/:runId` directly in a mobile-width browser lands
  on the wizard at the same step the manual "🧭 Wizard View" button would
  have picked.
- Viewing `RunDetailPage` at desktop width, then shrinking the window below
  768px, triggers the redirect without needing a manual navigation/refresh.
- Widening the window back above 768px while on the wizard does **not**
  force a redirect back to classic — mobile→desktop is not a forced
  transition, only desktop/wide→mobile/narrow blocks the classic view.
- `GeneratePage`, `TasksListPage`, and `SettingsPage` continue to render
  normally at any width — confirm no regression here since the guard is
  scoped to `RunDetailPage` only.

## Make the wizard's back-navigation mobile-aware

### Relabel and repoint `RunWizardPage`'s back button on mobile

In `frontend/src/pages/RunWizardPage.tsx`, the sub-header button currently
reads "← View in classic" and navigates to
`/tasks/${domain}/${runId}${ownerSuffix}` (the now-blocked classic view on
mobile) — see `RunWizardPage.tsx:94-96`.

Using the same `useIsMobile()` hook:

- On mobile: label the button "← Back to runs" and navigate to `/tasks`
  instead.
- On desktop: keep the existing label ("← View in classic") and target
  (the classic `RunDetailPage`) unchanged.

#### Acceptance criteria

- On a mobile-width viewport, clicking this button lands on `/tasks`
  (`TasksListPage`), not a redirect loop back into the wizard.
- On a desktop-width viewport, behavior is unchanged from today.
- Resizing while the wizard is open updates the button's label/target live,
  consistent with the rest of the mobile detection being reactive.

## Manual verification pass

Since there's no frontend test runner configured, verify the full flow by
hand before considering this done.

### Verify end-to-end in browser devtools responsive mode

- Set viewport to a common mobile width (e.g. 375px or 390px) and confirm:
  - `/` (Generate), `/tasks` (list), and `/settings` (as an admin) all load
    and work normally.
  - Opening any run via `/tasks/:domain/:runId` redirects straight into the
    wizard at the correct step.
  - The wizard's back button reads "← Back to runs" and goes to `/tasks`.
- Resize the window across the 768px boundary while sitting on the classic
  view and confirm the live redirect fires without a manual refresh.
- Resize back to desktop width on the wizard and confirm no forced redirect
  back to classic occurs, and the back button reverts to "← View in
  classic" targeting the classic page.
