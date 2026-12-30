# Security backports on legacy

Review baseline: 2026-12-28, fork `17bf2019a`, upstream
[2026-12a](https://github.com/mailcow/mailcow-dockerized/releases/tag/2026-12a).
The table covers the 15 [vendor advisories](https://github.com/mailcow/mailcow-dockerized/security/advisories)
published from 2026-11-01 through this review, including disclosures fixed in
earlier releases. It is not an inventory of all historical or dependency CVEs.

## Revision B

Reviewed 2026-12-29 against [2026-12b](https://github.com/mailcow/mailcow-dockerized/releases/tag/2026-12b)
(`ef59675eb`). Track these separately from the earlier advisory inventory.

| Vendor change | Fork | What to verify |
| --- | --- | --- |
| [SOGo and Dovecot #7866](https://github.com/mailcow/mailcow-dockerized/pull/7866) | `0c7432c17`, `d8e88654c` | SOGo 5.12.14-2, Dovecot 2.3.21.1-7 with the matching Python adapter. Check the running digests, copied browser assets, generated master restricted to loopback and SOGo, and fresh login. |
| [Web and Rspamd #7863](https://github.com/mailcow/mailcow-dockerized/pull/7863) | `88b9c667a` | API authentication cannot grant a browser session. Require CSRF on session writes, mask sensitive API fields and honor delegated permissions and selected mailbox templates. This fork lacks the affected internal alias block and group service; keep recipient arrays JSON encoded. |
| [Read-only quarantine #7864](https://github.com/mailcow/mailcow-dockerized/pull/7864) | `88b9c667a` | The legacy API uses queue IDs rather than stored qhashes. Verify list and detail responses omit action identifiers for read-only keys. Check authenticated UI details separately. |
| [Port 588 #7865](https://github.com/mailcow/mailcow-dockerized/pull/7865) | `644b37cf2` | Exact internal SASL domain match, tested with the pinned Postfix image and regexp map. |

Keep [the vendor Nginx guard](site.sogo-workaround.custom) under
`data/conf/nginx/site.sogo-workaround.custom` during recovery. It is site-local;
verify inclusion with Nginx configuration testing. Do not revert to an exposed
service or restore an old master credential. Follow the [vendor guidance](https://mailcow.email/posts/2026/release-2026-12/)
for any configured master password. Preserve prior logs privately before
recreating services. Use a private umask for evidence and backups, but run
checkout operations in a subshell with umask 022. Verify worker readability,
nonempty login pages and expected redirects; HTTP status alone is insufficient.

Additional pins: PHP extensions (`88b9c667a`), Netfilter 1.68 (`bdc6fc02b`)
and Watchdog 2.15 (`447d88881`). Compare the existing host hooks, isolation,
Redis rules and denylist before and after. The adapter still supports 2.14.
Backup helper `105b7f270` stops on failed archives before retention.
Run `test_12b_security`, `test_backup_credentials`, and the opt-in Docker
fixtures in `test_php_web_handoff`, `test_sogo_legacy_update`,
`test_december_final` and `test_watchdog_legacy_update` before deployment.

## Account-specific browser revocation

Mailcow checks the authenticated role, active account and current password
verifier on the next request. The session contains a keyed fingerprint, not
the verifier. A self-service change, administrator update or password reset
invalidates all browser logins for that identity, including the initiating
browser. Requests already in flight are not interrupted. A verifier rehash
also counts as a change. Restoring the exact old verifier can make an
unvisited session valid again; do not restore old credentials for rollback.

The same check covers pending password-based MFA, open reset forms, both
identities in a delegated login and Mailcow-issued SOGo grants. A changed
target mailbox loses its grant without removing the administrator's other
grants. The browser check alone does not terminate native connections,
rotate app passwords or API keys, or revoke OAuth tokens.

Before first deployment, arrange a one-time Mailcow sign-in for existing
users: old browser sessions have no trusted fingerprint. Rotating DBPASS
also changes the key. Never enroll an unmarked session from the current
password on first access. No Redis scan, flush or schema change is needed.
Deploy all PHP files together. Reverting to pre-check code would stop
enforcement, including for stale sessions that have not yet returned.
Coordinate session invalidation separately before such a rollback.

From `helper-scripts/tests`, run `python3 -B -m unittest test_admin_ip_access`
and the isolated `MAILCOW_TEST_PHP_HANDOFF=1 python3 -B -m unittest test_php_web_handoff`
with cached fixture images. Test the new and old PHP versions against the
same disposable Redis and MariaDB. Never use a production password for this.

## Native mail sessions after a mailbox password change

Self-service changes, password resets and administrator mailbox edits use
`mailcow_revoke_mail_clients` after the password write. Administrator-only
password changes and edits without a password do not run the disconnect.
This is not a background watcher for direct SQL writes or past rotations.

* Direct SOGo login: refresh the SQL login view and evict the account's
  cached attributes. On SOGo 5.12.14 a protected request with the old
  credentials returns the login page (which can be HTTP 200). This is
  credential revalidation, not deletion of opaque session rows. Use a
  different password and do not revert to the previous one. Mailbox
  metadata edits retain their existing view/cache refresh.
* Dovecot: PHP resolves the project's Dovecot container and creates a
  15-second Redis ticket. The internal Docker API consumes it once with
  GETDEL, verifies the exact running service, and runs doveadm kick with
  a literal address as a separate argument. No force option, IP masks or
  wildcard selectors. The pinned version disconnects **both IMAP and POP3**
  for the mailbox, including connections using app passwords. Valid app
  passwords can reconnect; revoke them separately when necessary.
* Each step is attempted independently. A warning means the password was
  saved, but revocation was not confirmed. Check PHP logs, the SQL view,
  Memcached, Redis and Docker API availability, then verify connections
  for that account. No queued retries or global session purge.

From `helper-scripts/tests`, with cached images, run
`MAILCOW_TEST_NATIVE_SESSIONS=1 MAILCOW_TEST_DOCKERAPI_RUNTIME=1 python3 -B -m unittest test_native_revocation test_dockerapi_legacy_update`.
Fixtures use disposable accounts, isolated networks and a mocked Docker
client. No host Docker socket is mounted in a test container.

For rollout, notify operators before restarts. Use the legacy-main.py
adapter and recreate only dockerapi-mailcow to refresh its single-file
mount, then refresh PHP workers. Check the Redis subscription, container
stats, and both an affected and an unaffected test mailbox. For rollback
restore the previous PHP and adapter revision together and refresh the
same services. No schema change. Closed connections cannot be restored
by reverting the code; clients must reconnect.

## Present in the reviewed source

The upstream column is the vendor's first fixed release, not an installed
version. Commits refer to this fork. Test files are under `helper-scripts/tests/`
and web paths are relative to `data/web/`. A source match does not prove a
deployment, runtime enforcement or absence of past exploitation.

| Vendor advisory | Upstream | Severity | Fork fix | Control to recheck |
| --- | --- | --- | --- | --- |
| [GHSA-jgr3-fv33-x43c](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-jgr3-fv33-x43c) | 2026-11 | Critical | `bb84906be` | CVE-2026-125757: Rspamd substitutes literal placeholders in HTML and plain domain footers. See `test_rspamd_legacy_update.py`. |
| [GHSA-rpvp-3pw9-3vcw](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-rpvp-3pw9-3vcw) | 2026-11 | High | `b83589793`, `6950f7cb0` | Private SOGo auth restores the validated client IP for failed-login events; preserve Netfilter matching. The separate XML Autodiscover handler requires authentication before returning a mailbox name. See `test_sogo_auth_ip.py` and `data/web/autodiscover.php`. |
| [GHSA-xvvm-8287-x8f9](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-xvvm-8287-x8f9) | 2026-11 | Medium | `e918d79a1` | Throttle failed web second factors per account, including TOTP. See `test_tfa_rate_limit.py`. |
| [GHSA-6v9c-2j28-pfhv](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-6v9c-2j28-pfhv) | 2026-11 | Medium | `3981ec38c` | Enforce app-password permissions on the server, including Apple profiles. See `test_app_password_acl.py`. |
| [GHSA-vv9q-w88c-j8h7](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-vv9q-w88c-j8h7) | 2026-11 | Low | `68c06a5ad` | Scope quarantine metadata to exact recipient domains. See `test_quarantine_scope.py`. |
| [GHSA-84cv-59h8-6554](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-84cv-59h8-6554) | 2026-12 | High | `6013a7236` | Check account status before granting a FIDO2 session. See `test_fido2_login.py`. |
| [GHSA-73v2-g9fm-rj8j](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-73v2-g9fm-rj8j) | 2026-12 | High | `8cb7b2429` | Validate mailbox names and escape the address in `templates/user/Pushover.twig`. |
| [GHSA-w97q-3mhw-6pjm](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-w97q-3mhw-6pjm) | 2026-12 | Medium | `38d02a852` | Normalize SOGo paths before DAV/EAS access checks. See `test_sogo_auth_ip.py`. |
| [GHSA-58v9-r28q-5cvm](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-58v9-r28q-5cvm) | 2026-12 | Medium | `1d8f8d604` | Check external sender grants against all hosted and alias domains. See `test_sender_acl.py`. |
| [GHSA-wgf9-r8mw-jxp6](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-wgf9-r8mw-jxp6) | 2026-12 | Low | `529e9a298` | Match exact SOGo alias membership at startup and on mailbox edits. See `test_sender_acl.py`. |
| [GHSA-9x37-r659-wxq8](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-9x37-r659-wxq8) | 2026-07b | Low | `be4417db8` | Require an authenticated identity for OAuth authorization. See `oauth/authorize.php`. |
| [GHSA-xrq6-h4qm-x38v](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-xrq6-h4qm-x38v) | 2026-07a | High | `34f82e8ec` | Escape Rspamd history and rate-limit fields in `js/site/debug.js`. |
| [GHSA-5928-v56c-g8x5](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-5928-v56c-g8x5) | 2026-07a | High | `105094aba` | Dot-stuff raw quarantine releases in `inc/functions.quarantine.inc.php`. |
| [GHSA-76cm-26jx-jmhr](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-76cm-26jx-jmhr) | 2026-07a | High | `42a4f62e1` | Escape mailbox display names in `js/site/mailbox.js`. |
| [GHSA-5r27-4qj3-354f](https://github.com/mailcow/mailcow-dockerized/security/advisories/GHSA-5r27-4qj3-354f) | 2026-07a | Medium | `6e7724ee6` | Consume domain admin SSO tokens after use in `inc/functions.domain_admin.inc.php`. |

## Verification on each review

1. Compare new and revised vendor advisories and release notes with this
   inventory. Match by vendor GHSA and CVE, not just publication date or tag.
   Report missing fixes, partial coverage and uncertain evidence separately.
2. Check `git merge-base --is-ancestor <fix> <reviewed-commit>`, then inspect
   the current code and tests for reversions, replacements or changed call
   paths. Record the new baseline and evidence with any approved table update.
3. Keep deployment evidence separate. At an authorized deployment check,
   compare the actual checkout, effective Compose mounts and running files
   with the reviewed source. Never include secrets, footer content or user
   data in a report.

For the domain footer, check both MIME paths in
`data/conf/rspamd/lua/rspamd.local.lua` and the loaded Rspamd configuration.
The admin dashboard build stamp and the empty-footer response fix are unrelated
to template execution.

For login failures, check the active Nginx internal listener and client IP
override, the PHP handler, the separate XML Autodiscover route, and the
Netfilter rule and event subscription. A subscriber alone does not prove that
a ban is enforced. Test enforcement only in an isolated environment.

Do not run the stock updater to clear a version-only alert. For a missing
control, follow the [staged process](../../README.md#maintenance-process).
Before a schema change, verify a restorable database backup, all-disk VM
backup and fresh snapshot, and document the database rollback separately.
