/**
 * Accessibility smoke for every route, with no extra dependencies: no console errors or
 * uncaught exceptions, a <main> landmark, a document language, images with alt text,
 * and an accessible name on every button, link and form field.
 * (Lighthouse CI runs the full axe-based audit on "/" and "/jobs".)
 */
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'

const jobs = JSON.parse(readFileSync(new URL('../src/mocks/fixtures/jobs.json', import.meta.url), 'utf8')) as {
  items: { job_id: string }[]
}

const ROUTES = [
  '/',
  '/profile',
  '/match',
  '/jobs',
  `/jobs/${jobs.items[0].job_id}`,
  '/shortlist',
  '/compare',
  '/insights',
  '/admin',
  '/settings',
  '/no-such-page',
]

interface Problem {
  rule: string
  html: string
}

for (const route of ROUTES) {
  test(`a11y smoke ${route}`, async ({ page }) => {
    const errors: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(msg.text())
    })
    page.on('pageerror', (err) => errors.push(err.message))

    await page.goto(route)
    await expect(page.locator('main')).toBeVisible()
    await page.waitForLoadState('networkidle')
    await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0)

    const problems = await page.evaluate(() => {
      const out: Problem[] = []
      const snippet = (el: Element) => el.outerHTML.slice(0, 160)
      const visible = (el: Element) => {
        const r = (el as HTMLElement).getBoundingClientRect()
        const s = getComputedStyle(el)
        return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'
      }
      const textOf = (ids: string | null) =>
        (ids ?? '')
          .split(/\s+/)
          .map((id) => document.getElementById(id)?.textContent ?? '')
          .join(' ')
          .trim()
      // Approximation of the accessible name: aria-labelledby, aria-label, visible text, alt, title.
      const name = (el: Element): string => {
        const labelledBy = textOf(el.getAttribute('aria-labelledby'))
        if (labelledBy) return labelledBy
        const label = el.getAttribute('aria-label')?.trim()
        if (label) return label
        const parts: string[] = []
        const walk = (n: Node) => {
          if (n.nodeType === Node.TEXT_NODE) {
            parts.push(n.textContent ?? '')
            return
          }
          if (!(n instanceof Element)) return
          if (n.getAttribute('aria-hidden') === 'true') return
          if (n instanceof HTMLElement && n !== el && getComputedStyle(n).display === 'none') return
          const own = n !== el && n.getAttribute('aria-label')
          if (own) {
            parts.push(own)
            return
          }
          if (n instanceof HTMLImageElement) {
            parts.push(n.alt)
            return
          }
          n.childNodes.forEach(walk)
        }
        walk(el)
        const text = parts.join(' ').trim()
        return text || el.getAttribute('title')?.trim() || ''
      }

      if (!document.documentElement.lang) out.push({ rule: 'html-has-lang', html: '<html>' })
      for (const img of document.querySelectorAll('img')) {
        if (!img.hasAttribute('alt')) out.push({ rule: 'image-alt', html: snippet(img) })
      }
      for (const el of document.querySelectorAll('button, [role="button"], a[href]')) {
        if (visible(el) && !name(el)) out.push({ rule: 'control-name', html: snippet(el) })
      }
      const fields = document.querySelectorAll(
        'input:not([type="hidden"]):not([type="submit"]):not([type="button"]), select, textarea',
      )
      for (const f of fields) {
        if (!visible(f)) continue
        const labelled =
          (f as HTMLInputElement).labels?.length ||
          f.getAttribute('aria-label')?.trim() ||
          textOf(f.getAttribute('aria-labelledby')) ||
          f.getAttribute('title')?.trim()
        if (!labelled) out.push({ rule: 'field-label', html: snippet(f) })
      }
      return out
    })

    expect(errors, `console errors on ${route}`).toEqual([])
    expect(problems, `accessibility problems on ${route}`).toEqual([])
  })
}
