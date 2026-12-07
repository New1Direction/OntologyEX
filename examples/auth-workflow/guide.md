# Authentication token lifecycle

## Scope and provenance

One existing workflow: form login, access-token creation and use, current-user dependency, browser cleanup, and password recovery token distinction.

AI-reviewed source curation; no domain-expert certification. Authored without hidden task specifications, hidden tests, or solver outputs.

Application commit: `f4bcfaba7c85be3c6332cc74a20819f586dcdbc6`. OntologyEX commit: `abcefa78a16648afc9b6c9bb20af75b2ca12f772`. Evidence uses inclusive, one-based source lines. Full-file and exact-span SHA-256 digests are in facts.json. Each Fxx below is queryable as `auth:fact:Fxx`; the complete guide is exposed through `auth:workflow:token-lifecycle`.

## Source key

| Key | Repository-relative source |
| --- | --- |
| cfg | `backend/app/core/config.py` |
| api | `backend/app/api/main.py` |
| app | `backend/app/main.py` |
| login | `backend/app/api/routes/login.py` |
| crud | `backend/app/crud.py` |
| security | `backend/app/core/security.py` |
| models | `backend/app/models.py` |
| deps | `backend/app/api/deps.py` |
| users | `backend/app/api/routes/users.py` |
| utils | `backend/app/utils.py` |
| auth | `frontend/src/hooks/useAuth.ts` |
| main | `frontend/src/main.tsx` |
| layout | `frontend/src/routes/_layout.tsx` |
| loginUI | `frontend/src/routes/login.tsx` |
| recoverUI | `frontend/src/routes/recover-password.tsx` |
| resetUI | `frontend/src/routes/reset-password.tsx` |
| sdk | `frontend/src/client/sdk.gen.ts` |
| client | `frontend/src/client/client/client.gen.ts` |
| authParams | `frontend/src/client/client/utils.gen.ts` |
| bearer | `frontend/src/client/core/auth.gen.ts` |

## Backend login and token contract

**F01 — Routing and lifetime defaults.** The app mounts api_router under API_V1_STR, whose default is /api/v1; api_router includes login and users. ACCESS_TOKEN_EXPIRE_MINUTES defaults to 60*24*8 (8 days), while EMAIL_RESET_TOKEN_EXPIRE_HOURS defaults to 48. These are source defaults, not observed deployment settings. [cfg:22–25; cfg:57; api:6–10; app:35–36]

**F02 — Login endpoint.** POST /login/access-token accepts OAuth2PasswordRequestForm. It passes form username as email and password to crud.authenticate; failed credential verification and inactive users each produce HTTP 400 with different details. Success passes user.id and the configured access lifetime to create_access_token and returns Token. [login:23–42]

**F03 — Credential verification and hash update.** authenticate looks up the email, verifies a dummy hash when no user exists, rejects failed verification, and persists an upgraded hash when verification returns one. security configures PasswordHash with Argon2 then Bcrypt; verify_password delegates to verify_and_update, while get_password_hash delegates to hash. [crud:34–37; crud:45–60; security:11–16; security:29–36]

**F04 — Access JWT creation.** create_access_token sets exp to datetime.now(UTC)+expires_delta and sub to str(subject), then signs with settings.SECRET_KEY and ALGORITHM='HS256'. Its payload contains exp and sub. Login supplies the user's database ID as subject. [security:19–26; login:37–42]

**F05 — User identity and token schemas.** User has a UUID primary key and hashed_password, separate from its unique indexed email and active/superuser flags. Token returns access_token plus token_type='bearer'. TokenPayload declares only optional string sub. NewPassword requires token and a new_password of 8–128 characters. [models:13–17; models:50–61; models:113–126]

**F06 — Bearer dependency.** reusable_oauth2 is OAuth2PasswordBearer with tokenUrl built from API_V1_STR plus /login/access-token. TokenDep injects that bearer dependency, and SessionDep injects get_db, which yields a SQLModel Session over the engine. [deps:16–27]

**F07 — Current-user decoding.** get_current_user decodes with SECRET_KEY and the allowed security.ALGORITHM, constructs TokenPayload, and maps InvalidTokenError or ValidationError to HTTP 403 ('Could not validate credentials'). It looks up User by sub, returns 404 if absent and 400 if inactive, then returns the User. CurrentUser aliases this dependency. [deps:30–49]

**F08 — Protected route consumers.** GET /users/me and POST /login/test-token receive CurrentUser and return that user through UserPublic response models. get_current_active_superuser also receives CurrentUser and raises HTTP 403 if is_superuser is false; authentication and that privilege check are distinct steps. [users:29; users:124–129; login:45–50; deps:52–57]

## Browser storage, requests and cleanup

**F09 — Login form and generated request.** The login form validates username as email and password length at least 8, then invokes loginMutation. The generated LoginService.loginAccessToken sends POST /api/v1/login/access-token using URL-search-parameter body serialization and application/x-www-form-urlencoded. [loginUI:25–31; loginUI:65–68; sdk:27–38]

**F10 — Successful browser login.** useAuth.login calls LoginService.loginAccessToken, stores response.data.access_token in localStorage under 'access_token', and its mutation's success handler navigates to '/'. [auth:41–54]

**F11 — Presence-based browser gating.** isLoggedIn only checks that localStorage.getItem('access_token') is not null. It enables the ['currentUser'] query, which calls UsersService.readUserMe. The protected layout redirects to /login when it is false; the login route redirects to / when true. These checks do not decode or validate the token. [auth:14–27; layout:12–21; loginUI:35–43]

**F12 — Client token supplier.** main.tsx configures the shared generated client with baseURL VITE_API_URL or empty string and an auth callback that reads the current localStorage access_token or returns empty string. The SDK imports that same generated client; the token value is read through a callback, not captured once at initialization. [main:11–20; sdk:3–4]

**F13 — Generated bearer header plumbing.** The generated request path calls setAuthParams when opts.security exists. That helper iterates the security schemes and obtains a token with getAuthToken; bearer auth prefixes a nonempty token with 'Bearer '. With no explicit name or location, setAuthParams writes the Authorization header; empty token results are skipped. [client:38–54; authParams:86–125; bearer:22–34]

**F14 — Current-user request contract.** UsersService.readUserMe declares bearer HTTP security and GET /api/v1/users/me. useAuth's currentUser query invokes it. The server endpoint resolves CurrentUser before returning the user, so local token presence is followed by server-side decoding and database checks on this request. [sdk:151–158; auth:23–27; users:124–129]

**F15 — Global authentication-error cleanup.** Both QueryCache and MutationCache use handleApiError. For AxiosError responses with status 401 or 403, it removes localStorage access_token and assigns window.location.href='/login'. This branch does not include 400 or 404, which get_current_user can return for inactive or missing users. [main:22–38; deps:37–45]

**F16 — Explicit browser logout.** useAuth.logout removes localStorage access_token and navigates to /login. This helper contains no server request or query-cache clear. Its local cleanup alone does not establish server-side revocation of an already issued JWT. [auth:56–59]

## Password recovery and token distinction

**F17 — Recovery request.** POST /password-recovery/{email} looks up the email and, only if a user exists, creates a reset token, renders the recovery email and sends it. The normal return message is identical for either lookup result. The browser recovery action supplies the email path parameter and displays a success toast after a successful request. [login:53–74; recoverUI:60–73; sdk:59–65]

**F18 — Recovery link and route entry.** generate_reset_password_email embeds the token in FRONTEND_HOST/reset-password?token=... and includes EMAIL_RESET_TOKEN_EXPIRE_HOURS in template context. The reset route parses token as a string (fallback empty), redirects locally logged-in users to /, and redirects an absent token to /login. [utils:70–84; resetUI:28–30; resetUI:49–59]

**F19 — Password-reset JWT creation.** generate_password_reset_token uses EMAIL_RESET_TOKEN_EXPIRE_HOURS, UTC now, exp as a timestamp, nbf as now, and the email string as sub. It signs with the same settings.SECRET_KEY and security.ALGORITHM used for access tokens; the subject meaning and claims differ from the access-token constructor. [utils:105–115; security:19–26]

**F20 — Password-reset token decoder.** verify_password_reset_token decodes with SECRET_KEY and security.ALGORITHM and returns str(decoded_token['sub']); it catches InvalidTokenError and returns None. The shown access and reset decoders do not explicitly check a token-purpose claim. This source reading is not a claim that tokens are interchangeable through all downstream checks. [utils:118–125; deps:30–45]

**F21 — Reset password endpoint and persistence.** POST /reset-password/ takes NewPassword, verifies the supplied token, treats the returned subject as an email, and looks up that email. A falsey verifier result or missing user yields 400 'Invalid token'; an inactive user yields 400 'Inactive user'. It calls crud.update_user with the new password, which hashes it and commits the update. [login:77–97; crud:20–31; models:124–126]

**F22 — Reset form submission.** The reset form checks a minimum 8-character new password and matching confirmation. It submits only new_password and the URL token to LoginService.resetPassword; the generated SDK posts JSON to /api/v1/reset-password/. Success resets the form and navigates to /login; this path does not store an access token. [resetUI:32–45; resetUI:69–97; sdk:72–82]

**F23 — Authenticated password change.** PATCH /users/me/password receives CurrentUser, verifies current_password against its hash, rejects an incorrect current password or an unchanged new password with 400, hashes the new password and commits. This authenticated path differs from the recovery endpoint, which resolves the user from the reset token's email subject. [users:103–121; login:77–96]

**F24 — Session lifecycle boundaries.** The cited token constructors produce signed strings. The cited reset/logout paths show no refresh token, revocation record, or token-consumption write. Reset writes the user's password hash, while logout removes browser storage. These bounded observations do not prove deployment-wide session invalidation or single-use recovery guarantees. [security:22–26; utils:105–125; login:77–97; auth:56–59]

## Declared dependencies and impact direction

The source side consumes, calls or depends on the target side. Evidence is the cited implementation behind the listed facts. Each fact also has a DEPENDS_ON edge to every file it cites, so file changes can be mapped.

| Source → target | Relation | Source-grounded connection | Evidence facts |
| --- | --- | --- | --- |
| F02 → F03 | CALLS | Login verifies credentials through crud.authenticate. | F02, F03 |
| F02 → F04 | CALLS | Login issues the UUID-subject access JWT. | F02, F04 |
| F02 → F01 | DEPENDS_ON | Login uses the configured access lifetime. | F01, F02 |
| F04 → F05 | DEPENDS_ON | Login's access subject is the User UUID. | F02, F04, F05 |
| F07 → F06 | DEPENDS_ON | CurrentUser receives the injected bearer token and session. | F06, F07 |
| F07 → F04 | CONSUMES | CurrentUser decodes the access-token representation using the shared signer settings. | F04, F07 |
| F07 → F05 | DEPENDS_ON | CurrentUser validates TokenPayload and resolves the User primary key. | F05, F07 |
| F08 → F07 | DEPENDS_ON | Protected server consumers resolve CurrentUser. | F07, F08 |
| F09 → F10 | CALLS | Login form submits through the useAuth login mutation. | F09, F10 |
| F10 → F02 | CALLS | Browser login uses the generated request for the server token endpoint. | F02, F09, F10 |
| F11 → F10 | DEPENDS_ON | Presence gating and currentUser-query enabling read the key written at login. | F10, F11 |
| F12 → F10 | DEPENDS_ON | The auth callback reads the same persisted access_token key. | F10, F12 |
| F13 → F12 | DEPENDS_ON | Generated auth processing resolves the configured auth callback. | F12, F13 |
| F14 → F13 | DEPENDS_ON | The profile SDK request declares the bearer security metadata. | F13, F14 |
| F14 → F08 | CALLS | The profile request targets the protected users/me endpoint. | F08, F14 |
| F11 → F14 | CALLS | The enabled currentUser query invokes readUserMe. | F11, F14 |
| F15 → F07 | DEPENDS_ON | Frontend cleanup handles 403 decoder errors; 400 and 404 are outside its branch. | F07, F15 |
| F16 → F10 | DEPENDS_ON | Logout removes the same access_token key login stores. | F10, F16 |
| F17 → F19 | CALLS | Recovery creates an email-subject reset token. | F17, F19 |
| F17 → F18 | CALLS | Recovery renders the reset-token email link. | F17, F18 |
| F18 → F19 | CONSUMES | The recovery link embeds the reset token. | F18, F19 |
| F19 → F01 | DEPENDS_ON | Reset generation uses the configured reset lifetime. | F01, F19 |
| F20 → F19 | CONSUMES | The reset verifier decodes the email-subject token representation. | F19, F20 |
| F21 → F20 | CALLS | Reset obtains the lookup email from its token verifier. | F20, F21 |
| F21 → F03 | DEPENDS_ON | Reset persistence uses the same get_password_hash helper. | F03, F21 |
| F21 → F05 | DEPENDS_ON | Reset accepts NewPassword and looks up the unique User email. | F05, F21 |
| F22 → F18 | DEPENDS_ON | Reset submission takes its token from the recovery URL. | F18, F22 |
| F22 → F21 | CALLS | The reset form invokes the reset-password server endpoint. | F21, F22 |
| F23 → F07 | DEPENDS_ON | Authenticated password change resolves CurrentUser first. | F07, F23 |
| F23 → F03 | DEPENDS_ON | Authenticated change uses verification and hashing helpers. | F03, F23 |

## Unknowns and limits

**U01.** Actual deployment settings, signing-key value/rotation, live token validity, database state and email delivery are unobserved; no application or external service was run. Relevant evidence: F01, F04, F07, F17.

**U02.** No human owner, production topology, measured impact, authenticated reviewer or domain-expert certification is supplied by this context.

**U03.** Single-use reset guarantees, revocation after password changes, refresh/session policy and operational logout guarantees beyond the cited paths remain unestablished. Relevant evidence: F16, F20, F21, F24.

**U04.** Missing/malformed bearer responses, malformed-subject database errors and library-specific validation behavior outside the explicit handlers were not executed or verified here. Relevant evidence: F05, F06, F07, F20.

## Reading the native tools

All edges run from consumer/dependent to provider/dependency; analyze_impact traverses reverse dependencies, up to four hops. The relations describe source reachability, not observed calls or a measured blast radius.

This is a hand-curated native context bundle, not a compiled/certified domain skill. There are no human-confirmed system links, decisions or runtime observations; native NO_CONFIRMED_LINK gaps are intentional.

Native check_answerable matches words and known gaps; ANSWERABLE is not semantic proof. Native analyze_change with --bundle accepts file paths, maps cited files, and does not execute or approve a change.
