// Self-hosted Better Auth for KistaSathi. Same token shape as Neon Auth: EdDSA JWTs, JWKS at
// /auth/.well-known/jwks.json, issuer = audience = the origin of BETTER_AUTH_URL.
// Users live in the Postgres schema kista_auth (same DATABASE_URL as the app). Secrets come from env only.
import { betterAuth } from "better-auth";
import { jwt } from "better-auth/plugins";
import pg from "pg";

for (const k of ["DATABASE_URL", "BETTER_AUTH_SECRET", "BETTER_AUTH_URL"]) {
  if (!process.env[k]) throw new Error(`${k} is not set (see .env.example); refusing to start`);
}
const origin = new URL(process.env.BETTER_AUTH_URL).origin;

export const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL, options: "-c search_path=kista_auth" });

export const auth = betterAuth({
  database: pool,
  basePath: "/auth",
  baseURL: process.env.BETTER_AUTH_URL,
  secret: process.env.BETTER_AUTH_SECRET,
  trustedOrigins: (process.env.KISTA_WEB_ORIGINS ?? "http://localhost:5173,http://127.0.0.1:5173").split(","),
  emailAndPassword: { enabled: true, minPasswordLength: 10 },
  plugins: [
    jwt({
      jwks: { jwksPath: "/.well-known/jwks.json" },
      jwt: { issuer: origin, audience: origin, expirationTime: "15m",
             definePayload: ({ user }) => ({ email: user.email, name: user.name }) },
    }),
  ],
});
