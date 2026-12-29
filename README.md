# mailcow: dockerized - 🐮 + 🐋 = 💕

[![Translation status](https://translate.mailcow.email/widgets/mailcow-dockerized/-/translation/svg-badge.svg)](https://translate.mailcow.email/engage/mailcow-dockerized/)
[![Twitter URL](https://img.shields.io/twitter/url/https/twitter.com/mailcow_email.svg?style=social&label=Follow%20%40mailcow_email)](https://twitter.com/mailcow_email)
![Mastodon Follow](https://img.shields.io/mastodon/follow/109388212176073348?domain=https%3A%2F%2Fmailcow.social&label=Follow%20%40doncow%40mailcow.social&link=https%3A%2F%2Fmailcow.social%2F%40doncow)

## About this fork

This fork maintains a tested Mailcow deployment line that preserves the New Outlook interoperability required by the current installation while continuing to incorporate applicable upstream security fixes and component updates.

The `legacy` branch is the production integration branch. The `master` branch is retained for comparison with upstream Mailcow and is not deployed directly because it includes architectural changes that have not passed this fork's New Outlook compatibility testing.

### Maintenance process

Updates are handled as a staged monthly process:

1. Review new upstream commits, releases, and security advisories.
2. Backport compatible source and configuration fixes to a feature branch created from `legacy`.
3. Update container images individually and verify each change before continuing.
4. Test the Mailcow UI, SOGo, inbound and outbound mail flow, authentication, and existing New Outlook connections.
5. Merge the fully tested feature branch back into `legacy` with a merge commit.
6. Verify the merge tree against the tested checkout before switching production.
   Keep the release branches for at least a week and confirm a post-update
   backup before retiring them. Start the next cycle from `legacy`, not an old
   deployment branch. Retire only fully merged, inactive branches; do not
   squash or rewrite published history.

Postfix, database schema, proxy, routing, and autodiscover changes are treated as high risk. They are tested last, with a current server snapshot and a documented rollback path, because a container rollback does not necessarily reverse a database migration.

This process does not imply that `legacy` automatically contains every upstream change or fixes every published CVE. Security changes are reviewed and tracked individually, and compatibility-sensitive changes remain pending until they can be validated without breaking the production mail workflow.

Use the [security backport tracker](helper-scripts/maintenance/security-backports.md)
to match upstream advisories to fork commits and verification steps. An upstream
tag alone cannot establish the patch status of this installation.

[Administrator IP access](helper-scripts/admin-ip-access.md) limits management
accounts to trusted networks while keeping mailbox self-service and SOGo public.

### Administration console

The December console on `legacy` keeps the existing sign-in flow. Administrators
land at `/debug` for the overview, service health and logs. The sidebar and
management tabs reflect the signed-in account's permissions.

The three-way appearance control on sign-in, password reset and the console
offers **Light**, **Dark** and **Nordic Blue**. Use the arrow keys to switch
when the control has focus. The browser remembers an explicit choice in a
site-only `mc_theme` cookie. Existing Light and Dark preferences carry over;
otherwise the console follows the system on page load. Nordic Blue uses the
dark logo.

SOGo reads the same choice when opened on the same hostname in the same
browser. Reload an already-open SOGo tab after saving drafts to apply a new
choice. The message preview starts light in Light and dark in Dark or Nordic
Blue. Its own toggle changes only the preview, not the Mailcow preference or
the contents of outgoing messages.

The header and sign-in page share the site's logo settings. Set the normal
logo, dark logo and browser icon under **System settings > Options > Customize**.
These are saved in Redis, not supplied by a Git checkout. Back them up separately
before replacing them. See the [UI checks and rollback notes](helper-scripts/maintenance/admin-ui-audit.md).

### December 29, 2026 security backports

This branch backports the applicable [2026-12b security changes](helper-scripts/maintenance/security-backports.md#revision-b).
Use SOGo `5.12.14-2` and the matching Dovecot overlay, not just the base file.
PHP-FPM is pinned to `8.5.14-2`, Watchdog to `2.15`. The port 588 exception
is now an exact match. API keys are request-scoped, and authenticated browser
writes require a CSRF token. JSON clients must send `Content-Type: application/json`.
Backup retention runs only after successful archives. No schema upgrade or
certificate management change is required. The December 17 acceptance results
below describe that earlier release, not client acceptance of this update.

### December 17, 2026 release

Production switched to `legacy` at [42a5dd46b](https://github.com/metalcated/mailcow-dockerized/commit/42a5dd46ba107973cf094d0cb28a3249bdcfe3d1).
The merge matched the tested tree exactly. The branch switch did not restart
any services. **Production uses three Compose overlays in addition to the
base and site configuration.** A checkout of `legacy` alone does not select
the deployed mail and firewall images.

| Area | Accepted changes |
| --- | --- |
| Web and authentication | Administrator IP policy, mailbox app-password permissions and Apple profiles, per-account second-factor limits, FIDO2 account checks, retirement of the U2F login option, and mailbox/alias input and output handling. |
| Mail policy and privacy | Domain-scoped DKIM access and import redaction, external sender checks across hosted domains and aliases, writable API access for transport tests, exact quarantine domain matching, and credential handling in backup and Dovecot log-trim jobs. |
| SOGo | Dark compose, login and status contrast, message context actions, DAV/ActiveSync path checks, client address attribution, alias and disabled-account refresh, and folder cleanup before Disconnect. Disconnect signs out of SOGo without ending the Mailcow session. |
| Filtering and monitoring | Literal footer placeholders and empty-footer handling, quarantine storage when the Redis exclusion list is missing, internal Postfix delivery for hosted-domain Watchdog alerts, and no monitor for the absent TLS policy companion. |
| DNS and database | Unbound uses IPv4 upstream while retaining IPv6 clients and AAAA responses. Six clients mount the MariaDB socket directory read-only; application SQL writes still work. Schema version `20112024_1105` is retained with two additive alias columns. |

**Tested image tags** (see [base Compose](docker-compose.yml) and the overlays
below for the digest pins):

| Services | Versions |
| --- | --- |
| Nginx / PHP-FPM / SOGo | `1.30.9-1` / `8.5.14-1` / `5.12.14-1` |
| Rspamd / ClamAV / Olefy | `4.3.2-1` / `1.4.7-1` / `1.16` |
| Unbound / Redis | `1.26.3-1` / `7.4.12-alpine` |
| Docker API / Watchdog | `2.17` / `2.14` |

The operator confirmed Outlook, SOGo, admin, Rspamd, quarantine and mail in
both directions with attachments. All 18 containers were running and all 17
Watchdog checks were at 100% after the switch. Existing Outlook operation
does not certify a fresh New Outlook profile. Quarantine viewing does not
certify release. ACME remains disabled at `1.92`; no new TLS policy service
was enabled.

### Compatibility overlays

| Overlay (in load order) | Base tag | Overlay tag | What must travel with the image |
| --- | --- | --- | --- |
| [Netfilter](helper-scripts/maintenance/legacy-compat/netfilter.yml) | `1.64` | `1.68` | Legacy login detection and firewall isolation adapters. Preserve Redis rules and bans. |
| [Dovecot](helper-scripts/maintenance/legacy-compat/dovecot.yml) | `2.3.21.1-2` | `2.3.21.1-7` | Hash-checked entrypoint, restricted internal master login, local SQL authentication, socket-only worker settings, and the Ofelia Python sync job. |
| [Postfix](helper-scripts/maintenance/legacy-compat/postfix.yml) | `1.80` | `3.10.13-2` | Guarded startup, PHP cleanup event, `spamalias.permanent` and `alias.sender_allowed`. Update last. |

**Before any pull, recreate or rollback**, follow the
[overlay runbook](helper-scripts/maintenance/2026-12-final.md#production-compose-configuration).
It records the exact `COMPOSE_FILE` order, read-only preflight, per-image
checks and downgrade limits. Do not run with only `-f docker-compose.yml`,
swap image tags alone or rerun the migration as a routine update.

Docker API 2.17 also uses a [Redis listener adapter](helper-scripts/maintenance/2026-12-final.md#docker-api-reconnection)
in **base Compose**, not a fourth overlay. Check its script against the
packaged API and verify `MC_CHANNEL` after Docker API or Redis maintenance.

Release history: [initial integration](helper-scripts/maintenance/2026-12-legacy.md)
(`6f16baccd`), [PHP 8.5](helper-scripts/maintenance/2026-12-php85.md) and
[MariaDB socket mounts](helper-scripts/maintenance/2026-12-mariadb-socket.md)
(`1588f44f9`), then [final rollout and recovery](helper-scripts/maintenance/2026-12-final.md)
(`42a5dd46b`). Refresh the [build stamp](helper-scripts/maintenance/2026-12-final.md#refresh-the-legacy-build-stamp)
from the deployed commit after each switch or rollback.

Keep backups private (`umask 077`), but run Git working-tree updates in a
subshell with `umask 022`. Check changed web files as the PHP worker before
restarting services. A successful root-only syntax check can miss unreadable
files and leave the UI returning empty HTTP 200 responses.

The [October 29 staged maintenance handoff](helper-scripts/maintenance/2026-10-morning.md) records the accepted October 28 checkpoint, individually prepared follow-on branches, local test boundaries, live acceptance checks, recovery commands, and incompatible updates that remain on hold. Preparation branches are not production acceptance or permission to deploy every stage together.


## Want to support mailcow?

Please [consider a support contract with Servercow](https://www.servercow.de/mailcow?lang=en#support) to support further development. _We_ support _you_ while _you_ support _us_. :)

You can also [get a SAL](https://www.servercow.de/mailcow?lang=en#sal) which is a one-time payment with no liabilities or returning fees.

Or just spread the word: moo.

## Info, documentation and support

Please see [the official documentation](https://docs.mailcow.email/) for installation and support instructions. 🐄

🐛 **If you found a critical security issue, please mail us to [info at servercow.de](mailto:info@servercow.de).**

## Cowmunity

[mailcow community](https://community.mailcow.email)

[Telegram mailcow channel](https://telegram.me/mailcow)

[Telegram mailcow Off-Topic channel](https://t.me/mailcowOfftopic)

[Official 𝕏 (Twitter) Account](https://twitter.com/mailcow_email)

[Official Mastodon Account](https://mailcow.social/@doncow)

Telegram desktop clients are available for [multiple platforms](https://desktop.telegram.org). You can search the groups history for keywords.

## Misc

**Important**: mailcow makes use of various open-source software. Please assure you agree with their license before using mailcow.
Any part of mailcow itself is released under **GNU General Public License, Version 3**.

mailcow is a registered word mark of The Infrastructure Company GmbH, Parkstr. 42, 47877 Willich, Germany.

The project is managed and maintained by The Infrastructure Company GmbH.

Originated from @andryyy (André)
