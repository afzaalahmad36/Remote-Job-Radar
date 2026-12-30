import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

// The privacy rules are errors, not conventions: a CV or a token must never end up in browser
// storage or in a log, and text from a job post must never be rendered as HTML.
const STORAGE = "Browser storage is not used: CV text and tokens must never be kept there.";
const STORES = ["localStorage", "sessionStorage", "indexedDB"];

const bannedGlobals = (stores) => [
  "error",
  ...stores.map((name) => ({ name, message: STORAGE })),
];

const privacyRules = {
  "no-console": "error",
  "no-restricted-globals": bannedGlobals(STORES),
  "no-restricted-properties": [
    "error",
    ...["window", "globalThis"].flatMap((object) =>
      STORES.map((property) => ({ object, property, message: STORAGE })),
    ),
  ],
  "react/no-danger": "error",
};

export default defineConfig([
  ...nextVitals,
  ...nextTypescript,
  { rules: privacyRules },
  {
    // The one exception: which apply links were opened (a job's id, title and the time).
    files: ["src/lib/apply-clicks.ts", "src/lib/apply-clicks.test.ts", "e2e/did-you-apply.spec.ts"],
    rules: {
      "no-restricted-globals": bannedGlobals(STORES.filter((name) => name !== "localStorage")),
    },
  },
  {
    // Components run in the browser: server code (tokens, cookies) must not be pulled into them.
    files: ["src/components/**"],
    rules: {
      "no-restricted-imports": ["error", { patterns: ["**/lib/server/*"] }],
    },
  },
  globalIgnores([
    ".next/**",
    "next-env.d.ts",
    "src/lib/api/schema.d.ts",
    "test-results/**",
    "playwright-report/**",
  ]),
]);
