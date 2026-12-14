// A small stand-in for the API, only for the tests in `session.spec.ts` and `account.spec.ts`. It
// copies the rules that matter there: a refresh token works once, and using it again ends that
// whole session; changing the password or deleting the account ends every session of the user,
// a wrong password is a 403 (never a 401) and an unchanged one a 422.
// It listens on this machine only and holds invented data.
import http from "node:http";
import { setTimeout as sleep } from "node:timers/promises";

const PORT = 8765;
const REFRESH_DELAY_MS = 500; // long enough for parallel requests to arrive during one refresh

let sessions; // session id -> { email, refresh, used: Set, ended }
let users; // email -> password
let refreshCalls;
let down;
let counter = 0;

function reset() {
  sessions = new Map();
  users = new Map();
  refreshCalls = 0;
  down = false;
}
reset();

function issue(id) {
  counter += 1;
  const session = sessions.get(id);
  session.refresh = `refresh-${id}-${counter}`;
  return {
    access_token: `access-${id}-${counter}`,
    refresh_token: session.refresh,
    token_type: "bearer",
    expires_in: 1800,
  };
}

function newSession(email) {
  counter += 1;
  const id = `s${counter}`;
  sessions.set(id, { email, used: new Set(), ended: false });
  return issue(id);
}

function endEverySessionOf(email) {
  for (const session of sessions.values()) if (session.email === email) session.ended = true;
}

const sessionOf = (token) => sessions.get(token?.split("-")[1]);
const token = (authorization) => authorization?.replace("Bearer ", "");

async function refresh(token) {
  refreshCalls += 1;
  await sleep(REFRESH_DELAY_MS);
  const session = sessionOf(token);
  if (!session || session.ended) return [401, {}];
  if (session.used.has(token) || token !== session.refresh) {
    session.ended = true; // reuse: the whole session ends
    return [401, {}];
  }
  session.used.add(token);
  return [200, issue(token.split("-")[1])];
}

async function answer(method, path, body, authorization) {
  if (path === "/__reset") return reset(), [204];
  if (path === "/__down") return (down = body.down), [204];
  if (path === "/__state") {
    return [200, { refreshCalls, ended: [...sessions.values()].map((s) => s.ended) }];
  }
  if (down) return [503, {}];
  if (path === "/api/v1/auth/register") {
    return users.set(body.email, body.password), [201, { email: body.email }];
  }
  if (path === "/api/v1/auth/login") {
    return users.has(body.email) && users.get(body.email) === body.password
      ? [200, newSession(body.email)]
      : [401, {}];
  }
  if (path === "/api/v1/auth/refresh") return refresh(body.refresh_token);
  if (path === "/api/v1/auth/logout") {
    const session = sessionOf(body.refresh_token);
    if (session) session.ended = true;
    return [204];
  }
  if (path === "/api/v1/users/me" && method === "GET") {
    // As in the real API, an access token keeps working after sign-out.
    const session = sessionOf(token(authorization));
    return session ? [200, { email: session.email }] : [401, {}];
  }
  if (path === "/api/v1/users/me/password" && method === "POST") {
    const session = sessionOf(token(authorization));
    if (!session || session.ended) return [401, {}];
    if (users.get(session.email) !== body.current_password) {
      return [403, { detail: "The password is not correct.", code: "wrong_password" }];
    }
    if (body.new_password === body.current_password) {
      return [422, { detail: "Choose a different password.", code: "password_unchanged" }];
    }
    users.set(session.email, body.new_password);
    endEverySessionOf(session.email);
    return [204];
  }
  if (path === "/api/v1/users/me" && method === "DELETE") {
    const session = sessionOf(token(authorization));
    if (!session || session.ended) return [401, {}];
    if (users.get(session.email) !== body.password) {
      return [403, { detail: "The password is not correct.", code: "wrong_password" }];
    }
    users.delete(session.email);
    endEverySessionOf(session.email);
    return [204];
  }
  if (path.startsWith("/api/v1/matches") && method === "GET" && sessionOf(token(authorization))) {
    // The list of a user without a CV: enough for the session tests.
    const scoring = { state: "no_cv", failure_count: 0, max_attempts: 3 };
    return [200, { items: [], total: 0, limit: 20, offset: 0, scoring }];
  }
  return [404, {}];
}

http
  .createServer(async (request, response) => {
    let text = "";
    for await (const chunk of request) text += chunk;
    const [status, value] = await answer(
      request.method,
      request.url,
      text ? JSON.parse(text) : {},
      request.headers.authorization,
    );
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(value === undefined ? undefined : JSON.stringify(value));
  })
  .listen(PORT, "127.0.0.1");
