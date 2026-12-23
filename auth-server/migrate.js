// Creates the Better Auth tables in schema kista_auth. Run once: npm run migrate
import { getMigrations } from "better-auth/db/migration";
import { auth, pool } from "./auth.js";

await pool.query("CREATE SCHEMA IF NOT EXISTS kista_auth");
const { toBeCreated, toBeAdded, runMigrations } = await getMigrations(auth.options);
console.log("tables to create:", toBeCreated.map((t) => t.table).join(", ") || "none", "| columns to add:", toBeAdded.length);
await runMigrations();
await pool.end();
