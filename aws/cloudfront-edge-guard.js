/**
 * Amazon CloudFront Function (viewer-request, runtime cloudfront-js-2.0)
 * Edge Security Guard ($0.00 — AWS Always Free: 2M invocations/month).
 *
 * Blocks automated scanners, disallowed routes (/.env, /wp-admin, /docs, etc.),
 * invalid HTTP methods, wrong Content-Type, and oversized POST /chat payloads
 * directly at the AWS Edge BEFORE invoking AWS Lambda or Groq.
 */

const STATIC_PATHS = {
  "/": true,
  "/index.html": true,
  "/style.css": true,
  "/app.js": true,
  "/favicon.svg": true,
  "/favicon.ico": true,
  "/robots.txt": true,
};

const SESSION_RE = /^\/sessions\/[A-Za-z0-9_-]{1,64}$/;
const SCANNER_UA_RE =
  /(sqlmap|nikto|nmap|masscan|zgrab|nuclei|acunetix|dirbuster|gobuster|wpscan|nessus|hydra|ffuf|metasploit|havij|openvas)/i;
const MAX_CHAT_BYTES = 16384;

function deny(statusCode, statusDescription, message) {
  return {
    statusCode: statusCode,
    statusDescription: statusDescription,
    headers: {
      "content-type": { value: "application/json; charset=utf-8" },
      "cache-control": { value: "no-store" },
      "x-content-type-options": { value: "nosniff" },
      "x-frame-options": { value: "DENY" },
      "referrer-policy": { value: "strict-origin-when-cross-origin" },
      "strict-transport-security": { value: "max-age=31536000; includeSubDomains" },
    },
    body: JSON.stringify({ detail: message }),
  };
}

function handler(event) {
  const request = event.request;
  const method = request.method;
  const uri = request.uri;
  const headers = request.headers || {};

  // 1. Block known automated vulnerability scanners at the AWS Edge
  const ua = headers["user-agent"] ? headers["user-agent"].value : "";
  if (ua && SCANNER_UA_RE.test(ua)) {
    return deny(403, "Forbidden", "Acceso bloqueado por política de seguridad.");
  }

  // 2. Static UI & metadata routes
  if (STATIC_PATHS[uri]) {
    if (method === "GET" || method === "HEAD" || method === "OPTIONS") {
      return request;
    }
    return deny(405, "Method Not Allowed", "Método HTTP no permitido.");
  }

  // 3. Health check
  if (uri === "/health") {
    if (method === "GET" || method === "HEAD") {
      return request;
    }
    return deny(405, "Method Not Allowed", "Método HTTP no permitido.");
  }

  // 4. Chat API
  if (uri === "/chat") {
    if (method === "OPTIONS") {
      return request;
    }
    if (method !== "POST") {
      return deny(405, "Method Not Allowed", "Método HTTP no permitido.");
    }
    const ct = headers["content-type"] ? headers["content-type"].value.toLowerCase() : "";
    if (!ct.includes("application/json")) {
      return deny(415, "Unsupported Media Type", "Content-Type debe ser application/json.");
    }
    if (headers["content-length"]) {
      const len = parseInt(headers["content-length"].value, 10);
      if (isNaN(len) || len < 0 || len > MAX_CHAT_BYTES) {
        return deny(413, "Payload Too Large", "Solicitud demasiado grande.");
      }
    }
    return request;
  }

  // 5. Session inspection & reset
  if (SESSION_RE.test(uri)) {
    if (method === "GET" || method === "DELETE" || method === "OPTIONS") {
      return request;
    }
    return deny(405, "Method Not Allowed", "Método HTTP no permitido.");
  }

  // 6. Drop any other path (/.env, /wp-admin, /docs, /.git, etc.) at Edge with zero Lambda cost
  return deny(404, "Not Found", "Recurso no encontrado.");
}
