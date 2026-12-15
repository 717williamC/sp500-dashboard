import { createRemoteJWKSet, jwtVerify } from "jose";

const policies = new Map();
function keys(issuer) {
  if (!policies.has(issuer)) {
    policies.set(issuer, createRemoteJWKSet(new URL("/cdn-cgi/access/certs", issuer)));
  }
  return policies.get(issuer);
}

const headers = {
  "Cache-Control": "private, no-store",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "X-Robots-Tag": "noindex, nofollow, noarchive",
  "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
};

export async function handle(request, env, resolve = keys) {
  const url = new URL(request.url);
  const deny = () => new Response(null, {status: 403, headers});
  const token = request.headers.get("Cf-Access-Jwt-Assertion");
  if (!token || url.protocol !== "https:" || url.host !== env.OWNER_HOST ||
      !/^https:\/\/[a-z0-9-]+\.cloudflareaccess\.com$/.test(env.ACCESS_ISSUER) ||
      !env.ACCESS_AUD || !env.OWNER_EMAIL ||
      !["GET","HEAD"].includes(request.method)) return deny();
  try {
    const {payload} = await jwtVerify(token, resolve(env.ACCESS_ISSUER), {
      algorithms: ["RS256"], issuer: env.ACCESS_ISSUER, audience: env.ACCESS_AUD,
      requiredClaims: ["exp", "iat", "email", "sub"], maxTokenAge: "8h",
    });
    if (payload.type !== "app" || payload.email !== env.OWNER_EMAIL) return deny();
  } catch {
    return deny();
  }
  const path = url.pathname === "/" ? "/index.html" : url.pathname;
  if (!/^\/(versions\/[a-f0-9]{64}\/)?index\.html$/.test(path)) return deny();
  // No cookies, assertion, query parameters or caller headers enter the asset binding.
  const asset = await env.ASSETS.fetch(new Request(url.origin + path));
  if (asset.status !== 200) return new Response(null, {status: 404, headers});
  return new Response(request.method === "HEAD" ? null : asset.body, {
    headers: {...headers, "Content-Type": "text/html; charset=utf-8"},
  });
}

export default {fetch(request, env) { return handle(request, env); }};
