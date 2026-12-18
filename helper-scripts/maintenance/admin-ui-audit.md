# Mailcow administration UI: rollout and review

Baseline: `legacy` at `0219176dd`, 17 December 2026.
The Docker API reconnect merge changed no files under `data/web`.
Source references below are relative to that directory at the baseline.

## Implementation and checks

The findings below describe the **original** interface. The UI branch fixes the
shared restart dialog, retries failed stats requests, and uses a common brand
template for login, recovery and the signed-in header. The new overview stays at
`/debug`. Service state, queue, Rspamd totals and recent Watchdog checks are
snapshots at page load. CPU, memory and expanded service charts poll separately.
Refresh the overview for new snapshot data. Log tables remain on demand.

Under **System settings > Options > Customize**, Normal and Inverted for dark
mode are still independent. Without a dark variant a custom normal logo is
shown on a white backing. Reset affects only the selected slot. The optional
browser icon is a square PNG (up to 256 px and 128 KiB) stored as `SITE_ICON`
alongside the existing Redis logo keys. No site-specific artwork is bundled.
No change to the sign-in endpoints, mail services or SQL schema is required.

The three-way appearance control replaces the old dark switch. Nordic Blue
shares the dark stylesheet and logo but has separate console colors. Check
keyboard selection, reload, both OS defaults, existing Light/Dark preference
migration and all three choices at sign-in, recovery and on the dashboard.
The host-only `mc_theme` cookie stores only the appearance choice, not an
identity. The previous UI at `1c8da169e` ignores it on rollback.

### SOGo theme handoff

On each full page load `data/conf/sogo/custom-theme.js` reads the same three
`mc_theme` values as `base.twig`. No cookie means the system preference.
Keep the cookie host-only. Opening a different hostname or browser does not
share it. Do not force a refresh on a tab that may contain an unsaved draft.

- Keep `js/theme.js` before `js/custom-sogo.js`. The latter takes the initial
  preview mode from the page, and switching previews never changes the cookie.
- SOGo 5.12.14 loads the precompiled Dark `css/theme-default.css` before
  `css/styles.css`. Light and Nordic Blue use the packaged Angular Material
  generator and disable only that precompiled sheet after generation. Keep
  the Dark CSS in sync; do not compile a browser-specific palette into it.
- On image updates, run `node helper-scripts/tests/sogo_mail_ui.cjs` with the
  pinned image already local, Chrome and Playwright. Check the rendered login
  form and each preference on desktop and mobile, then authenticated inbox,
  flagged messages, composer, both preview directions and Disconnect.
- The two scripts are single-file mounts copied to the shared web volume at
  startup. After notice, recreate only SOGo with the existing Compose overlays.
  Confirm Nginx serves the checkout hashes for both scripts and the compiled
  CSS. Roll back this change by restoring the previous revision (`a5fb2eef3`)
  on a recovery branch and repeating the SOGo-only recreation and checks.
  No mailbox data or Mailcow preference needs to be restored.

### Management and security checks

- The existing PHP routes, ACLs and CSRF-protected actions remain authoritative.
  Test all three roles. The editor distinguishes immediate actions from saved
  fields. Check invalid inputs, password visibility, closing and reopening,
  and returning to the list. Retry a delete after cancelling on a different
  row; verify the selection before confirming. Use disposable data only.
- Drafts now retain only selects, checkboxes and radio buttons. The change
  does not erase previous browser data. A failed add can remember a modal
  ID only in the current tab. Notifications and decoded logs display text.
- Check DKIM, API settings, spam maps and routing via keyboard. The added
  filters apply to the loaded rows. Check global search, refresh and reset.
  Quarantine actions are hidden until the current detail request succeeds.
  Test successive rows, failed loading, and attachment ACLs.
- Use a separate Twig cache under `templates/cache/console-v1`. Verify the
  web worker can write the parent directory. Keep legacy cached templates,
  live mail configuration and Redis branding in place. Verify that anonymous
  requests to management pages still redirect and that login, JS, CSS and
  SOGo load. After promotion, `legacy` includes the console. For an immediate
  rollback of this release, verify the previous revision (`0219176dd`) and
  checkout state before switching to a recovery branch at that revision.
  Recheck the same routes. Do not revert the VM or mailbox data for a UI issue.
- Artwork is independent of the code release. Record the previous values and
  absence of each of `MAIN_LOGO`, `MAIN_LOGO_DARK` and `SITE_ICON` privately
  before replacement. To revert, restore only these slots. Reset previously
  absent slots to use their defaults. Check all three themes and the browser icon
  in a fresh window. A branch switch alone will not change the saved artwork.

The December rehearsal used isolated PHP-FPM 8.5.14, Nginx 1.30.9, MariaDB
10.11 and Redis 7.4 with generated identities and no production mounts. It
covered sign-in/sign-out in all roles, editing and reverting a test mailbox,
input validation, settings and a PNG icon upload. The legacy UI was then
loaded against the same test database and Redis. Docker service responses
were simulated, so this does not validate live service charts, SMTP, IMAP,
webmail delivery, real quarantined messages or live sign-in.

From the repo root, using PHP CLI with the bundled web dependencies, Imagick for
the branding test, and Node with Playwright and Chrome already available:

```sh
php helper-scripts/tests/admin_ui_branding.php
node helper-scripts/tests/admin_ui_browser.cjs
UI_MINIFIED=1 node helper-scripts/tests/admin_ui_browser.cjs
```

The browser suite renders Twig with sample accounts and intercepts HTTP. It
checks role-specific navigation, responsive layouts, logo fallback and reset,
key removal review, restart targeting, poll recovery, mailbox edit and return,
and quarantine detail selection. The branding test uses an in-memory Redis
stand-in. These checks do not sign in, persist changes or restart services.
Before rollout, validate real logins, permissions, sign-out, uploads and
mail workflows with approved test accounts on an isolated deployment. Retain
the previous revision and branding values for rollback; the prior code ignores
the optional icon. Keep the live checkout on its approved release until review.

## Fix before reskinning

### 1. Canceling a restart does not discard the old target

**Observed in an isolated Chrome fixture, not on a live service.** The shared
dialog in `templates/modals/footer.twig:293` is used by both the SOGo shortcut
in `templates/base.twig` and container rows in `templates/debug.twig:217`.
In `js/build/013-mailcow.js:274`, each show event adds a click handler capturing
that opening's service. Closing the dialog does not remove it.

Using the shipped jQuery, Bootstrap, shared script and modal markup with all
requests intercepted: open SOGo, cancel (zero requests), open Rspamd, confirm
once. The label showed Rspamd but the browser requested **both** services.
After a simulated failure the button stayed disabled on reopen. No restart
was performed. Until fixed, reload the page after dismissing a restart dialog.

Bind the confirmation once, set the current target on show and clear it on
close. Keep one request in flight, prevent changes of target during submission
and restore controls on failure. Preserve the admin gate and existing response
contract in `inc/ajax/container_ctrl.php`. Test cancel, same/different reopen,
double click, failure, timeout, retry and success with mocked requests only.
Each deliberate confirmation should address exactly the service shown.

### 2. Statistics can stop refreshing after an error

`js/site/debug.js:1295` schedules the next host poll only after success.
At lines 1338-1427 the per-container poll sets its state to running before
fetching, but only clears it on success. In a local browser test returning
a non-JSON 503, no host retry was scheduled; the next container tick skipped
the still-running entry. This is separate from the Docker API Redis listener.

Show the last successful sample time and stale status. Schedule a bounded
retry on failure, release only the matching pending request, and stop work
for collapsed panels. Test slow responses, closing/reopening during a request,
switching tabs and recovery without duplicating timers or chart samples.

### 3. Missing dark branding silently switches to the stock image

**Live read-only check:** the normal PNG matched the operator's original.
The separate dark setting was empty. On the public login and password reset
pages, Chrome showed the normal logo at 250 x 49 and the stock dark logo at
250 x 217. Checked 1366 x 900 with light preference and 375 x 790 with dark
preference, toggling and restoring on login. Neither viewport overflowed.
No forms were submitted. Signed-in surfaces were inspected in source only.

- Current control: System > Configuration > Options > Customize > Change logo.
  Upload just **Inverted for dark mode** to keep **Normal**. **Reset to
  default** clears both (`inc/triggers.inc.php:171`). No redesign is required.
- `inc/header.inc.php:42` reads two separate values. In `templates/base.twig`,
  `index.twig`, `reset-password.twig` and `debug.twig`, an empty dark source
  goes straight to the stock asset. `js/build/013-mailcow.js:325` toggles
  which image is visible; it does not choose the fallback.
- Prefer a shared rendering rule: explicit dark asset, otherwise normal on
  a light backing, otherwise stock. Keep the normal choice unchanged. Never
  write a derived dark value into storage or show it as a second upload.
  Keep the settings preview and independent Rspamd artwork distinct.
- Test neither, normal only, dark only and both. Check initial OS theme,
  manual switch, refresh, login, reset, navigation, Information, logo preview,
  narrow screens and a wide wordmark. Keep personal artwork out of the fork.

## Navigation and workflow inventory

| Surface | Access and behavior to preserve |
| --- | --- |
| `/` and `/reset-password` | Login, recovery, language, announcements, MFA and FIDO2. In `index.php`, a pending OAuth request takes priority over role landing pages. |
| `/debug` (System > Information) | Admin landing page. Host/container stats, service actions, log tables and Rspamd history. Preserve lazy loading and chart visibility. |
| `/admin` (System > Configuration) | Admin only. 14 enabled panels in `templates/admin.twig` including access, DKIM, routing, quarantine settings and customization. LDAP is commented out. |
| `/mailbox` (Email > Configuration) | Admin and domain admin landing/workspace. 11 panel includes for a full admin. Respect delegated domains, template restrictions and per-action ACLs. |
| `/edit` paths | `edit.php` dispatches by object and role; users can also reach permitted filters, sync jobs and app passwords. Preserve row identity, validation and return to list. |
| `/quarantine` and `/queue` | Quarantine is signed-in and scoped; queue is admin only. Preserve message preview, selection counts, release vs deletion, retry and empty states. |
| `/user` | Domain admin and mailbox user have separate templates. Preserve role switching, return from delegated login, app passwords and sign-out. |

## First design increment

Start with **System > Information**, the actual admin landing page. Group
health, host metrics, container details and logs so an operator can find a
degraded service before opening a chart. Separate inspection from restart
controls. Distinguish **System settings** from **Domains and mailboxes**,
currently both labeled Configuration. Keep URLs and translated labels.

Keep the PHP/Twig controllers, Bootstrap 5.1.3 JS, jQuery, DataTables and
Chart.js for the first pass. Use shared light/dark surface, text, border and
focus styles with a restrained blue accent. Check responsive tab-to-accordion
behavior, long names, action overflow and keyboard focus. Restore zoom and
give the theme toggle an accessible label (`templates/base.twig:6`, login and
reset templates). Replace native confirmation prompts such as API key
regeneration and Fail2ban reset (`js/site/admin.js:24`) with in-page dialogs.

Keep shared API actions and CSRF behavior in `js/build/011-api.js`, server
role checks, and existing table sources such as `get/mailbox/datatables`,
`get/quarantine/all` and `get/mailq/all`. Keep the login script's local storage
cleanup (`js/site/index.js`). The appearance preference must also work before
sign-in. Use account settings for new per-account preferences.

Before rollout, test with separate admin, delegated admin and mailbox-user
fixtures: navigate, search, paginate, edit, cancel, reopen, retry, complete,
sign out and sign back in. Check restricted actions, failed responses,
light/dark contrast, mobile, keyboard, and rollback to the prior assets.
Authenticated walkthroughs and real state-changing operations were **not**
part of this audit.

## Private UI review

Use the existing PHP CLI, Twig dependencies and Node to produce a standalone
preview from the checkout. Run from the repository root:

```sh
node helper-scripts/tests/admin-preview/build.cjs /path/to/monogram.png
```

Copy **only the printed output directory** to a new release directory under
`/staging/mailcow-admin-ui` on Foreman. Do not copy a checkout, environment
file, database, Docker socket or production uploads. Run `node server.cjs`
there as an unprivileged user. It listens only on 127.0.0.1 (default 18763;
override with `PREVIEW_PORT`). From the reviewing computer:

```sh
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:18763:127.0.0.1:18763 foreman
```

Open `http://127.0.0.1:18763/`. The Preview selector switches between
synthetic administrator, delegated administrator, mailbox user and sign-in
views. A stopped service is intentional. The CLI fixture renders real Twig
screens with the same minifiers as the browser checks. Sample mailbox names
and quotas can be changed in the current tab; use the reset button beside
the role selector to discard that role's edits. All server writes are
rejected. Unsupported data sets can be empty. Do not enter real credentials.
This is a UI walkthrough, not a check of backend permissions, authentication,
mail delivery, or service control. Keep these files outside the web root.

Run `UI_MINIFIED=1 node helper-scripts/tests/admin_ui_browser.cjs` where
Playwright, Chrome and the PHP CLI are available. Use a separate origin
for the preview to keep the application's existing table filters and theme
preferences separate from production.
