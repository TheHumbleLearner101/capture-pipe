// POST /api/override  {"file": "20261215-101500-ai.jpg", "decision": "keep" | "bin"}
// Records the decision in index/overrides.json in the data repo. The next ingest run
// moves the image between archive/ and delete/ and marks the row.
// Needs Pages env vars: GH_TOKEN (fine-grained PAT, contents read/write on the data repo only)
// and GH_REPO ("owner/data-repo"). The key check happens in ../_middleware.js first.

const NAME = /^(s-)?\d{8}-\d{6}(-[^/\\]{0,60})?\.(png|jpe?g)$/i;

export async function onRequestPost({ request, env }) {
  if (!env.GH_TOKEN || !env.GH_REPO) {
    return new Response("Override saving is not configured (GH_TOKEN / GH_REPO missing on Pages).", { status: 503 });
  }
  let body;
  try {
    body = await request.json();
  } catch {
    return new Response("Bad JSON", { status: 400 });
  }
  const { file, decision } = body || {};
  if (typeof file !== "string" || !NAME.test(file) || !["keep", "bin"].includes(decision)) {
    return new Response("Expected a capture file name and keep/bin.", { status: 400 });
  }
  const api = `https://api.github.com/repos/${env.GH_REPO}/contents/index/overrides.json`;
  const headers = {
    Authorization: `Bearer ${env.GH_TOKEN}`,
    Accept: "application/vnd.github+json",
    "User-Agent": "capture-pipe",
    "X-GitHub-Api-Version": "2022-11-28",
  };
  for (let attempt = 0; attempt < 3; attempt++) {
    let current = {}, sha;
    const got = await fetch(api, { headers });
    if (got.ok) {
      const j = await got.json();
      sha = j.sha;
      try { current = JSON.parse(atob(j.content.replace(/\n/g, ""))); } catch { current = {}; }
    } else if (got.status !== 404) {
      return new Response(`GitHub read failed: ${got.status}`, { status: 502 });
    }
    current[file] = decision;
    const content = btoa(JSON.stringify(current, null, 2) + "\n");
    const put = await fetch(api, {
      method: "PUT",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ message: `review: ${decision} ${file}`, content, ...(sha ? { sha } : {}) }),
    });
    if (put.ok) return new Response("ok");
    if (put.status !== 409 && put.status !== 422) return new Response(`GitHub write failed: ${put.status}`, { status: 502 });
  }
  return new Response("GitHub write conflicted three times; try again.", { status: 409 });
}
