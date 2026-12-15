// Every request to the review site must carry the shared key:
//   https://<project>.pages.dev/?k=<PAGE_KEY>
// A valid ?k= also sets an HttpOnly cookie, so later requests work without it.
// Anything else gets a plain 404, so the site does not reveal it exists.
// PAGE_KEY is a secret environment variable on the Cloudflare Pages project.

function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function onRequest(context) {
  const { request, env } = context;
  const key = env.PAGE_KEY;
  if (!key || key.length < 24) {
    return new Response("PAGE_KEY is not configured (needs 24+ characters).", { status: 503 });
  }
  const url = new URL(request.url);
  const q = url.searchParams.get("k");
  const m = (request.headers.get("Cookie") || "").match(/(?:^|;\s*)cpk=([^;]+)/);
  const fromCookie = m ? decodeURIComponent(m[1]) : null;
  if (!safeEqual(q, key) && !safeEqual(fromCookie, key)) {
    return new Response("Not found", { status: 404, headers: { "X-Robots-Tag": "noindex" } });
  }
  const res = await context.next();
  const out = new Response(res.body, res);
  if (safeEqual(q, key)) {
    out.headers.append("Set-Cookie", `cpk=${encodeURIComponent(key)}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=31536000`);
  }
  out.headers.set("X-Robots-Tag", "noindex, nofollow");
  out.headers.set("Cache-Control", "private, no-store");
  out.headers.set("Referrer-Policy", "no-referrer");
  out.headers.set("X-Frame-Options", "DENY");
  return out;
}
