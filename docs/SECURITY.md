# Security & Privacy Policy

## 1. Resume File Upload Constraints
- **Storage Path:** `/data/resumes` (Docker volume / bind mount). Never served directly by Nginx or FastAPI static routes.
- **File Naming:** Files on disk must be named using a server-generated UUID (e.g., `<application_id>.pdf`). The original client-provided filename must only be stored in the Postgres database and sanitized before display.
- **File Type Enforcement:** PDF only. The application must verify the "magic bytes" (the first 4 bytes must be `b"%PDF"`) before writing the full file to disk. Relying solely on `Content-Type` headers or file extensions is prohibited.
- **Max File Size:** 5MB per resume. The API must stream the upload to disk and abort the transaction (deleting any partial file and returning 413) if the 5MB limit is breached, preventing memory exhaustion.
- **File Permissions:** Created files must have `0600` permissions. The directory must be `0700` (owned by the app's user).

## 2. Authentication & Admin Access
- **Mechanism:** HttpOnly, SameSite=Lax session cookies for the Admin panel. No raw JWTs in `localStorage`. **Secure flag ON (2026-12-23):** the app is served over public HTTPS, so both session cookies are Secure. Password login over plain HTTP (`http://10.0.10.37:8000`) no longer keeps a session. Admin cookie confirmed in the browser; portal cookie NOT yet verified.
- **Credentials:** Passwords hashed using bcrypt (via `passlib`).
- **Forced password change (DECIDED 2026-11-06, user, option B, strict):** a user whose `users.must_change_password` is true (newly added, or reset by an admin) never gets a session while on the temporary password. Login verifies the password, then returns 403 `{"detail": "Password change required."}` with no cookie and no `sessions` row. The user sets a new password through a stateless `POST /api/v1/admin/change-password` (email, temporary password, new password in one request, no token, no new table or column); only after that does a normal login issue a session. Wrong credentials on that endpoint use the same generic 401, the same dummy-hash timing parity and the same failure limiter as login (5 failed attempts per minute per IP), so it is not a side door for guessing temporary passwords. New password rules (DECIDED 2026-11-06, user): 8 to 72 bytes (bcrypt reads only the first 72 bytes, longer is rejected with 422, never truncated), at least 1 uppercase letter, 1 lowercase letter, 1 number and 1 special character, and it must differ from the temporary password. ASSUMPTION, UNCONFIRMED: "special character" means any character that is not a letter, number or whitespace. Status: CONTRACTED in docs only, NOT IMPLEMENTED, NOT tested.
- **Rate Limiting (Admin):** Max 5 failed login attempts per minute per IP to prevent brute force. In-memory sliding window, same pattern as the public apply endpoint's `RATE_LIMIT_CACHE`; counts failed attempts only (a correct login does not count against it).
- **Session timing (DECIDED 2026-10-30, user):** a session has a fixed 8-hour hard cap from login (`sessions.expires_at`, never extended) and a separate 10-minute idle timeout tracked via `sessions.last_active_at`, updated on every authenticated request. A session is valid only while both hold. The idle-timeout check itself is enforced by the `/admin/*` auth dependency, not yet built (see Status gap below).
- **Remember me (DECIDED 2026-10-30, user, Security option A):** the login page's "Remember me" checkbox remembers only the email address, in the browser's `localStorage`, to pre-fill it on the next visit. The password is NEVER stored by our code (no `localStorage`, no cookie); password saving is left to the browser's own password manager via the `autocomplete="username"` and `autocomplete="current-password"` attributes on the login form. Remember me does not change session lifetime: the 8-hour hard cap and the 10-minute idle timeout above still apply. Status: IMPLEMENTED 2026-10-30 in `app/templates/login.html` (key `bte_remember_email`, every `localStorage` call in try/catch). A successful login with the box ticked saves the trimmed email; with the box unticked it removes it; a failed login saves nothing; the saved email pre-fills the field and ticks the box on page load. Confirmed in the browser by the user: the email is saved and the password is not. NOT tested: unticking clears the saved email, a wrong password saves nothing, blocked storage.
- **Logout (2026-10-30):** `POST /api/v1/admin/logout` deletes only the current `sessions` row (by the `session_id` cookie) and always clears the cookie with login's attributes; it needs no authentication so an expired session can still log out, and always returns 204. Other sessions of the same user are not ended. Needs no `last_active_at` handling.
- **Current-user check (2026-10-30):** `get_current_user` in `app/routers/auth.py` reads the `session_id` cookie, looks up the `sessions` row and the user, and returns 401 `Not authenticated.` when the cookie is missing, the session is unknown or past `expires_at`, or the user is deactivated. It does NOT enforce the 10-minute idle timeout and does NOT update `last_active_at`. It is also attached to the whole admin API router include and, through `require_page_session` in `app/main.py`, to every `/admin` page route (IMPLEMENTED 2026-10-30, user-approved, see API_CONTRACT.md `/admin/*` auth enforcement for the verified and untested cases): API 401, pages 302 to `/login`, `no-store`. The idle timeout is still NOT enforced (separate next step, open question: whether the dashboard's 10 s polling counts as activity). `GET /api/v1/admin/me` returns only `full_name`, `email` and `role` (never the password hash, user id or session id) with `Cache-Control: no-store`.

## 3. Public API Hardening (`POST /apply`)
- **Rate Limiting:** Max 3 submissions per IP per hour to prevent spam. (Implementation: lightweight in-memory sliding window or LRU cache to avoid adding Redis infrastructure).
- **Input Validation:** All strings (names, answers) must be stripped of leading/trailing whitespace.
- **Output Sanitization:** Answers rendered in the admin dashboard must be strictly escaped by the Jinja2 template engine to prevent stored XSS.

## 4. PII & Retention Policy
- **Access:** Only signed-in staff (SUPERADMIN, MANAGER, RECRUITER) may view applicant names, emails, phones, answers, and resumes.
- **Role rules (decided 2026-12-23):** RECRUITER may create and edit jobs and forms. Brand and business unit changes, and archiving jobs or forms, are SUPERADMIN and MANAGER only (see API_CONTRACT.md, ATS Role Rules).
- **Static files:** `app/static` is served without login, so backup copies must never be kept there.
- **Consent Logging:** Submissions must record the timestamp of application and the `terms_version` accepted. 
- **IP Logging:** Strictly no IP logging. IP addresses will not be stored in the database to minimize PII footprint.
- **Retention / Deletion:** Governed by the Philippine Data Privacy Act of 2012 (RA 10173). Personal data (resumes, answers, applicant details) will be permanently purged after 1 year, as they are no longer necessary for the purpose of the specific hiring cycle. Applicants may exercise their right to erasure under RA 10173 to request earlier deletion.

## 5. Secrets, Configuration & Network Exposure
- **No fallback credentials:** `docker-compose.yml` and application code must never define a default value for a password, key, token or database URL. Compose requires the value (`${DB_PASSWORD:?DB_PASSWORD must be set in .env}`) and the app raises an error if `DATABASE_URL` is missing, so a missing secret stops the start instead of silently using a guessable default. Non-secret defaults (such as database and user names) are allowed but must be listed as hardcodes in the audit.
- **Where secrets live:** only in `.env` on the host (git-ignored, permissions `0600`). `.env.example` contains placeholders only and lists every required variable, including `DB_PASSWORD`. Secrets are never written into code, docs, commit messages or `PROJECT_STATE.md`.
- **Before every commit:** `git status` must show no `.env`, key or credential files, and no tracked file may contain a live secret value.
- **Database exposure:** Postgres is published on `127.0.0.1` only (`"127.0.0.1:5432:5432"`). The web container reaches it over the compose network (`db:5432`). No service may publish a database port on all interfaces.
- **If a credential was ever committed or exposed:** rotate it. Change it inside Postgres first, then update `.env`, then restart the containers. Removing it from the file is not enough, because it stays in git history. A history rewrite is not needed once the value is dead.
- **Testing database passwords:** the official Postgres image trusts loopback connections inside its own container, so a check run over `127.0.0.1` passes for any password. Test password authentication over the network (`-h db`).

## 6. Rich Text (Job Description and Requirements) Cleaning (DECIDED 2026-10-15; server cleaning on create IMPLEMENTED and verified live; editor wired into the Create job modal and verified in the browser; saved jobs render in the detail modal and on the careers site)
- The job description and the requirements are formatted text saved by an admin and shown to every visitor of the careers site, so they are untrusted input (stored XSS risk). Both fields get the same cleaning (decided 2026-10-15, user).
- The server cleans it on every write, in Python, with an allowlist (tags `p`, `br`, `ul`, `ol`, `li`, `strong`, `em`, `u`, `span`; attribute `class` only, allowed on `p`, `li`, `span`, `strong`, `em` and `u`, limited to the editor's indent and size values). The cleaned value is the only thing stored and returned. Cleaning in the browser is never relied on.
- No inline styles, links, images, scripts or event handlers are allowed. Disallowed markup is stripped, not rejected.
- The public website renders only the stored, cleaned value. The allowlist was CONFIRMED by the user (2026-10-15) and extended once with the user's approval (2026-10-15): the editor's real output showed Quill puts the size class on `strong`, `em` or `u` when bold, italic or underline is combined with a size, so `class` is now allowed on those three tags too, with the same indent and size values only. Verified on the cleaning helper in the running container (5 cases) and through the endpoint with real editor saves (bold, bullets, numbered list, indent on a numbered list, Small, Large and Huge sizes); a bold-plus-size line was checked on the helper only.
- The editor is Quill 1.3.7, self-hosted under `app/static/vendor/quill/` (no CDN, local-only scope). SHA-256 recorded 2026-10-15 from the files on disk, to spot a later swap or edit (not compared to the upstream release; the download source is not recorded): `quill.min.js` c675f57388d3598637c4e0f9fe154bd61dfb1c2086271f944a0bb2b9b059b074; `quill.snow.css` 8f222e44c583fabcfb2dda567f26cef14e8303ae4909592382bb77d4516c9c01; `LICENSE` 0213df747bcdd0aba14b8cc4d9b57d1db2fee16fa74539a73a11b11570767e76. Re-run `sha256sum app/static/vendor/quill/*` after any change to these files and update this line.
- Existing gap, unchanged: the admin endpoints have no HR-auth check yet (see section 2).

## 7. MRF Portal Sign-up (`POST /api/v1/mrf/signup`) (IMPLEMENTED and VERIFIED LIVE by curl 2026-11-10; page wired and confirmed in the browser)
**SUPERSEDED 2026-12-23 by section 12 (portal is Google sign-in only).**
- **Pending accounts only:** sign-up creates an `mrf_users` row with status `pending` and no session. The account cannot do anything until an admin approves it (approval and portal login are built; a pending account that logs in with the correct password gets 403, no cookie and no session row, seen by curl in part 38, status and headers only).
- **Server-side enforcement:** the allowed email domains, the Department and Position lists (app/mrf_lists.py), the password rules and the length limits are checked on the server. The page's own checks are for convenience only. Seen live: wrong domain, bad department, bad position, weak password, empty field and a 101-character name were all rejected with 422.
- **Duplicate email (409):** the endpoint answers `Email already registered`, which reveals which emails are registered. Accepted trade-off, decided by the user 2026-11-10. The email is trimmed and lowercased before the check (seen live with a padded, uppercase copy).
- **Rate limiting:** 5 attempts per IP in a 60 second window (5 decided by the user; the window and counting every attempt are PROPOSED). In-memory cache of its own, separate from the login limiter, per process, so it resets on restart. Every attempt counts, success or failure. The 6th attempt returns 429, checked before validation (seen live). NOT known: whether rejected 429 attempts extend the window, and how the client IP is read if the app is ever put behind a proxy (UNVERIFIED, out of scope under the local-only lock).
- **Passwords:** hashed with bcrypt before the insert (from the code description; the hash column was deliberately never read during testing). The page clears the password field after every response and never logs or displays it.
- **Page behaviour:** server messages are shown with `textContent`, never `innerHTML`. The submit button is disabled while a request is in flight. The fixed success text is shown only on a 201.
- **Transport:** HTTPS on the public domain (2026-12-23). Port 8000 still answers plain HTTP on the LAN.
- **NOT verified:** portal and admin sessions being non-interchangeable (the portal guard and the me endpoint are not built, so the cross-cookie tests wait for them), the 254-character email limit, and the 429 message in the browser.

## 8. MRF Admin Summary (`GET /api/v1/admin/mrf/summary`) (IMPLEMENTED and VERIFIED LIVE 2026-11-10)
- **2026-12-26:** also returns the For review count and allows RECRUITER, who gets 0 pending accounts. Counts only.
- **Access:** admin session required (`get_current_user` at router level) and role SUPERADMIN or MANAGER (`require_roles`, same guard as the users endpoints). Seen live: signed out 401, SUPERADMIN and MANAGER 200, RECRUITER 403.
- **Data exposed:** one integer, the count of pending MRF accounts. No names, emails or password data.
- **Caching:** `Cache-Control: no-store` is set in code; the header was NOT seen in a live response.
- **NOT verified:** that an MRF portal session can never satisfy this endpoint and an admin session can never satisfy a portal endpoint (portal login and sessions are built, but the guard that reads the portal cookie is not, so the cross-cookie tests wait for it), and a non-zero count.

## 9. MRF Portal Login (`POST /api/v1/mrf/login`) (IMPLEMENTED 2026-11-11, code commit 04d2ef5; TESTED by curl, status and headers only)
**SUPERSEDED 2026-12-23 by section 12 (portal is Google sign-in only).**
- **Session:** a successful login writes one `mrf_sessions` row with a random id (`secrets.token_urlsafe(32)`) and sets the cookie `mrf_session_id`: HttpOnly, SameSite=Lax, Path `/`, Max-Age 28800 (8 hours), Secure on since 2026-12-23 (not yet verified for this cookie). Seen by curl before that change: the cookie attributes, content-length 0, `Cache-Control: no-store`, and one session row with a lifetime of 08:00:00 and `last_active_at` equal to `created_at`.
- **Lifetime:** a fixed 8-hour hard cap (`expires_at`, never extended). There is NO idle timeout by decision. Expired rows are never deleted yet (cleanup is NOT decided).
- **Generic failure:** a wrong password and an unknown email return the same 401 with the same message. Seen by curl: both gave 401 with content-length 39 and no cookie. The response body text was NOT seen. The code runs a dummy bcrypt verify for an unknown email to keep the timing close; that timing was NOT measured.
- **Pending accounts:** a pending account with the correct password gets 403, no cookie and no session row. Seen by curl: 403, content-length 46, no cookie, no session row. The body text was NOT seen. A pending account with a wrong password gets 401, not 403: NOT tested.
- **Rate limit:** 5 failed attempts per 60 seconds per IP, kept in memory (per process, cleared by a restart). Seen by curl: 5 x 401, then 429 on the 6th and 7th attempt. The 429 headers and body were NOT seen. That a pending 403 is not counted as a failure is inferred from the run, not proven.
- **Cookie separation:** the portal cookie `mrf_session_id` and the admin cookie `session_id` are separate by decision. NOT verified: the cross-cookie tests (they need the portal guard and the me endpoint, which are NOT built).
- **NOT built:** logout, the me endpoint, the portal session guard, and the login page script.
- **NOT verified:** that no response body echoes a password, the behaviour in a browser, and the effect of a server restart on the limiter.

## 10. MRF Attachments (FILE_UPLOAD answers) (IMPLEMENTED and VERIFIED LIVE 2026-11-23; retention NOT decided)
- **Storage Path:** `MRF_ATTACHMENT_STORAGE_PATH`, deployed as `/app/data/mrf_attachments` (bind mount `./data/mrf_attachments`, gitignored via `data/`). Separate from the resume storage. The code default `/data/mrf_attachments` is outside the repo mount.
- **File Naming:** `{request_id}_{question_id}.pdf` on disk, server-generated. The client file name is stored only in `mrf_request_answers.answer_file_name` (capped at 200 characters) and sanitized again for the download header. The stored path is never returned by any endpoint.
- **File Type Enforcement:** PDF only: `Content-Type` must be `application/pdf` AND the first 4 bytes must be `%PDF`, checked before the file is kept. Failure is 422 `Attachment must be a PDF.`
- **Max File Size:** 10 MB, a named constant. Over it is 422 `Attachment must be 10 MB or smaller.` Differs from resumes (5 MB, 413). The cap is checked while streaming to disk, but Starlette spools the whole upload first, so it is enforced after receipt (acceptable on the LAN; revisit before any public exposure).
- **Write order:** every file is validated and streamed to a temporary name before any database write, renamed only after the request row is flushed, and all temporary and final files are deleted on any failure.
- **File Permissions:** files are `0600` (seen, owned by root because the container runs as root). The code creates the directory with `0700` only if it does not exist; the deployed directory was created on the host as `drwxrwxr-x` (775), which does NOT meet the section 1 rule. OPEN ITEM for Security.
- **Access:** only SUPERADMIN and MANAGER, through `GET /api/v1/admin/mrf/requests/{request_id}/answers/{question_id}/attachment` (`no-store`, `nosniff`, path must resolve under the storage root). The requestor cannot re-download their own upload.
- **Retention / Deletion:** NOT decided. Attachments are not removed when a request is deleted or a question is deleted. Security Gem owns this decision.

## 11. Public Exposure and Data Purge (2026-12-23)
- **Scope:** the local-only lock is lifted for HTTPS and the public domains. `mrf.bigtimeempire.com` and `ats.bigtimeempire.com` are live over HTTPS (certificates expire 2027-03-23). `staging.bigtimeempire.com` is NOT confirmed and has no password in front of it.
- **Firewall:** FortiGate policy 12 allows HTTP for certificates.
- **Purge:** applicants, jobs, forms, MRF requests, portal accounts, 10 staff accounts, uploads and the old MRF backup table were removed. Kept: brands, business units, MRF forms and questions, recruiter points.
- **Purge backups:** in `~/backups` on the host; they hold applicant data. Removal date NOT decided (suggested: 30 days).
- **Not reviewed:** proxy headers (so per-IP rate limits may not see the real client IP), `uvicorn --reload`, password strength, the port 80 trade-off.

## 12. MRF Google Sign-in (DECIDED and IMPLEMENTED 2026-12-23)
- Portal is Google only. Admin approval stays. Admin logins unchanged.
- OAuth client is Internal. The server still checks the email domain, because the Workspace has more domains than the five allowed.
- Server env: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `SECRET_KEY` (signs the pending cookie). Values in `.env` only, no fallback defaults.
- Google tokens are not stored or logged.

## Proxy Headers (2026-12-23)
- The web container trusts `X-Forwarded-For` only from the nginx proxy at `10.0.10.250` (`--forwarded-allow-ips` in `docker-compose.yml`), so per-IP rate limits see the visitor's address. `--reload` was removed; code changes need `docker compose restart web`.
- Verified: an outside (mobile data) request logged its public address; a fake `X-Forwarded-For` was ignored.
- Open: LAN users opening the domain appear as `10.0.10.5` and share one limit. Port 8000 is still published on all interfaces.
- This supersedes the earlier "Not reviewed" entry for proxy headers and `--reload`.

## Idle Timeout Deferred (2026-12-23, user)
- The 10-minute admin idle timeout is NOT built and is skipped for now. An admin session ends at sign-out or the 8-hour hard cap. Every mention of a 10-minute idle timeout above is not in force.

## Port 8000 access (2026-12-26)

- Only nginx (10.0.10.250) may reach the ATS on 10.0.10.37:8000. Other sources are dropped by a rule in Docker's DOCKER-USER chain.
- The rule is applied by the systemd unit /etc/systemd/system/ats-lock.service on ansible-srv.
- Verified: direct access from a VPN-connected PC does not load; the sites work through nginx.
- Not tested: reboot, Docker restart, IPv6 access.
- Undo: sudo systemctl disable --now ats-lock

## Public apply form (2026-12-26)

- Resume: the server checks content type, %PDF header and a 5 MB limit. The form warns early. There is no malware scan.
- A public submission never changes an existing applicant's saved details.
- Applicants must be at least 18 (app/routers/public.py and app/templates/apply.html).

## Candidate note history (2026-12-26)

- Edited and deleted note text is kept in candidate_events and is visible in Activity to signed-in admin users.
- Deleting a note does not erase sensitive text. Removing it needs a manual database change with explicit confirmation.
- Retention period: not decided. Deleting the application removes notes and events.

## MRF request access for recruiters (DECIDED and IMPLEMENTED 2026-12-26)
- RECRUITER may view MRF requests, including requester names, answers and attachments, and may move For review to On Going.
- RECRUITER may not close, cancel, reopen or choose the credited recruiter, because closing awards points.
