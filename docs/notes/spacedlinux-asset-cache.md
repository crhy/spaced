---
name: spacedlinux-asset-cache
description: "spacedlinux.com serves /assets/* as immutable for a year; a changed asset needs a new file name, CSS/JS links carry ?v=."
metadata:
  node_type: memory
  type: project
  originSessionId: 2793c84b-4492-596a-b0fa-086bd3706c02
  modified: 2026-12-31T21:05:59.865Z
---

spacedlinux.com (Cloudflare Pages, deploys on push to crhy/spaced main) sends
`Cache-Control: public, max-age=31536000, immutable` for `/assets/*` (website/_headers;
only assets/screenshots and assets/themes are short-lived). Replacing a file under the same
name keeps serving the old one to Cloudflare's edge and to every browser that saw it
(2026-12-31: rhY kept seeing the first boot video and older sketches). styles.css/script.js
are cached 4 h.

**Why:** a deploy purge cannot reach already-cached immutable responses.
**How to apply:** any changed asset gets a new file name (e.g. spaced-boot-127-take2.mp4,
spaced-acronym-sketch-signed.webp); bump the `?v=` on the styles.css/script.js/benchmarks.js
links in index/themes/help.html when layout changes. Check live with plain curl (no cache-buster).
Related: [[spaced-12264-prep]]
