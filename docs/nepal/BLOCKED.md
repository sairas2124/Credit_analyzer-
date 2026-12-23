# KistaSathi: blocked or partial items

Each entry says what is missing, what was tried and what was done instead.

| # | Item | Status | What is missing / tried | Done instead |
|---|---|---|---|---|
| 1 | Neon database | blocked | `.env` has no `DATABASE_URL` (checked 2026-12-23: the only key is `API_KEYS`) | All work runs on the local Postgres 15 (`postgresql:///kistasathi_dev`, tests on `kistasathi_test`). The code reads `DATABASE_URL`, so adding the Neon URL to `.env` switches it with no code change. Not run against Neon |
| 2 | Neon Auth | blocked | Neon Auth is enabled in the Neon console (Auth URL under Settings > Better Auth); there is no Neon project configured here | API verifies Better Auth JWTs (EdDSA, JWKS) from either Neon Auth or the self-hosted Better Auth server in `auth-server/`. Only the self-hosted path is tested |
| 3 | NRB values | unverified | No NRB directive text was read in this session; every value comes from the KistaSathi brief | Each value has `source: KistaSathi brief`, `verified: false` and shows "unverified" on screen |
