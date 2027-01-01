# Auth: how the login stays alive

## Lifetimes and tokens

- Access token: 5 minutes (`SIMPLE_JWT.ACCESS_TOKEN_LIFETIME`).
- Refresh token: 1 day (`SIMPLE_JWT.REFRESH_TOKEN_LIFETIME`).
- Each refresh returns a new refresh token, and the old one is blacklisted
  (`ROTATE_REFRESH_TOKENS`, `BLACKLIST_AFTER_ROTATION`).
- `POST /api/auth/logout/` with `{"refresh": "..."}` blacklists that refresh token.
  It always answers 204, even for an expired or unknown token.

## What the browser does

- On a 401 from an API call, the client refreshes once and repeats the call once.
  It never retries more than once, and auth endpoints never trigger a refresh.
- Concurrent 401s share one refresh request.
- If the refresh token is rejected, the client first checks whether another tab
  already stored a newer pair. If so, it uses that pair. Otherwise it clears the
  session and opens `/login?expired=1`.
- A network error or a 5xx/429 during refresh keeps the session. The request fails
  with an error, and the user can retry.
- Sign out calls `logout()` in `frontend/src/api/client.ts`, which blacklists the
  refresh token and clears local storage.

## Later: refresh token in an HttpOnly cookie

Today both tokens live in `localStorage`, so any script on the page can read them.
Moving the refresh token into an HttpOnly cookie would hide it from scripts.

- The cookie would be set by the API on `/api/auth/token/` and `/api/auth/token/refresh/`,
  with `Secure`, `HttpOnly` and `SameSite` set, and the path limited to the auth endpoints.
- The frontend and the API are on different domains, so the cookie needs
  `SameSite=None; Secure`, CORS with credentials, and an exact list of allowed origins.
- Because the browser then sends the cookie on its own, the refresh and logout
  endpoints need CSRF protection. The usual choice is a double-submit token: the API
  sets a readable CSRF cookie, and the client sends it back in a header that the API checks.
- Until that is done, the refresh token stays in `localStorage`.
