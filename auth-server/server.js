// Serves Better Auth on 127.0.0.1:${AUTH_PORT:-3100} under /auth. The web app reaches it through its proxy.
import http from "node:http";
import { toNodeHandler } from "better-auth/node";
import { auth } from "./auth.js";

const handler = toNodeHandler(auth);
const port = Number(process.env.AUTH_PORT ?? 3100);
http.createServer((req, res) => {
  if (req.url === "/health") { res.writeHead(200, { "content-type": "application/json" }); return res.end('{"status":"ok"}'); }
  if (req.url?.startsWith("/auth")) return handler(req, res);
  res.writeHead(404); res.end();
}).listen(port, "127.0.0.1", () => console.log(`auth server on 127.0.0.1:${port}/auth`));
