/**
 * The main v2 journey against the MSW mock build (see playwright.config.ts):
 * sample resume -> jobs -> save -> detail -> shortlist -> CSV export -> profile -> insights -> theme.
 *
 * Selectors use only the accessible names agreed with the page tracks (docs/V2_PLAN.md §4),
 * so markup can change freely as long as those names stay.
 */
import { expect, test, type Page } from '@playwright/test'

test.use({ colorScheme: 'light' })

/** Header nav links by href: on phones the link text is visually hidden, only the icon shows. */
const navLink = (page: Page, href: string) => page.locator(`header a[href="${href}"]`).first()

const themeToggle = (page: Page) => page.getByRole('button', { name: /Switch to (dark|light) theme/ })

const isDark = (page: Page) => page.evaluate(() => document.documentElement.classList.contains('dark'))

async function expectThemeToggles(page: Page) {
  const before = await isDark(page)
  await themeToggle(page).click()
  await expect.poll(() => isDark(page)).toBe(!before)
  await expect(themeToggle(page)).toHaveAccessibleName(`Switch to ${before ? 'dark' : 'light'} theme`)
}

test('main flow: sample resume to shortlisted job, export, profile, insights', async ({ page }) => {
  // Landing -> sample resume -> jobs
  await page.goto('/')
  await page.getByRole('button', { name: 'Try a sample resume' }).click()
  await expect(page).toHaveURL(/\/jobs$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Jobs for you' })).toBeVisible()

  const first = page.getByRole('article').first()
  await expect(first).toBeVisible()
  expect(await page.getByRole('article').count()).toBeGreaterThanOrEqual(1)
  const title = (await first.getByRole('heading', { level: 3 }).innerText()).trim()
  expect(title.length).toBeGreaterThan(0)

  // Save the first job: toggle state + header badge
  const save = first.getByRole('button', { name: 'Save' })
  await expect(save).toHaveAttribute('aria-pressed', 'false')
  await save.click()
  await expect(save).toHaveAttribute('aria-pressed', 'true')
  await expect(navLink(page, '/shortlist')).toContainText('1')

  // Job detail
  await first.getByRole('link', { name: 'View details' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
  await expect(page.getByRole('button', { name: 'Save' }).first()).toBeVisible()

  // Shortlist lists it, and exports a CSV
  await navLink(page, '/shortlist').click()
  await expect(page.getByRole('heading', { level: 1, name: 'Shortlist' })).toBeVisible()
  await expect(page.getByRole('main').getByText(title).first()).toBeVisible()
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export CSV' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toMatch(/\.csv$/i)

  // Profile: add a skill
  await page.goto('/profile')
  await expect(page.getByRole('heading', { level: 1, name: 'Your profile' })).toBeVisible()
  const addSkill = page.getByRole('textbox', { name: 'Add a skill' })
  await addSkill.fill('Kubernetes')
  await addSkill.press('Enter')
  await expect(page.getByRole('main').getByText('Kubernetes', { exact: true }).first()).toBeVisible()
  // 'Find jobs' navigates, so it is a link styled as a button.
  await expect(page.getByRole('link', { name: 'Find jobs' })).toBeVisible()

  // Insights
  await navLink(page, '/insights').click()
  await expect(page.getByRole('heading', { level: 1, name: 'Insights' })).toBeVisible()

  // Theme toggle in the header flips the `dark` class on <html>
  await expectThemeToggles(page)
})

test('admin page renders', async ({ page }) => {
  await page.goto('/admin')
  await expect(page.getByRole('heading', { level: 1, name: 'Admin' })).toBeVisible()
})

test('settings page and theme toggle', async ({ page }) => {
  await page.goto('/settings')
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible()
  expect(await isDark(page)).toBe(false)

  await expectThemeToggles(page)
  expect(await isDark(page)).toBe(true)

  // The choice is saved and applied before first paint on the next load.
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible()
  expect(await isDark(page)).toBe(true)

  await expectThemeToggles(page)
  expect(await isDark(page)).toBe(false)
})
