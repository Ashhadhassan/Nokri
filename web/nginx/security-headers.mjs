// Writes the nginx security-header snippet for the built SPA.
//
//   node nginx/security-headers.mjs dist/index.html security-headers.conf
//
// index.html carries a small inline script (applies the saved theme before first paint).
// Rather than allow 'unsafe-inline' scripts, the CSP lists the SHA-256 of every inline
// <script> found in the *built* index.html, so the hash always matches what is served.
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'

const [, , htmlPath = 'dist/index.html', outPath = 'security-headers.conf'] = process.argv
// Browsers hash the script text after HTML input normalisation (CRLF/CR -> LF), so do the
// same: a Windows checkout with CRLF endings would otherwise produce a hash that never matches.
const html = readFileSync(htmlPath, 'utf8').replace(/\r\n?/g, '\n')

const hashes = []
for (const m of html.matchAll(/<script(?<attrs>[^>]*)>(?<body>[\s\S]*?)<\/script>/gi)) {
  if (/\bsrc\s*=/i.test(m.groups.attrs)) continue
  const digest = createHash('sha256').update(m.groups.body, 'utf8').digest('base64')
  hashes.push(`'sha256-${digest}'`)
}

const csp = [
  "default-src 'self'",
  `script-src 'self'${hashes.length ? ' ' + hashes.join(' ') : ''}`,
  // React style={{...}} attributes (score bars, charts) need inline styles; scripts do not.
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "worker-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ')

const conf = `# Generated at image build time by nginx/security-headers.mjs. Do not edit.
# add_header is not inherited by a location that sets its own, so every location includes this file.
add_header Content-Security-Policy "${csp}" always;
add_header X-Content-Type-Options "nosniff" always;
add_header X-Frame-Options "DENY" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
`
writeFileSync(outPath, conf)
console.log(`wrote ${outPath} (${hashes.length} inline script hash${hashes.length === 1 ? '' : 'es'})`)
