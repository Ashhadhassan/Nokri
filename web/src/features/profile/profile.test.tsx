import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { server } from '../../mocks/server'
import ProfilePage from '../../pages/Profile'
import { renderWithApp, seedProfile } from '../../test/render'

const stored = () => JSON.parse(sessionStorage.getItem('nokri.profile.v1')!) as { skills: string[]; experienceYears: number | null }
const chipNames = () => within(screen.getByRole('list', { name: 'Your skills' })).getAllByRole('listitem').map((li) => li.textContent)

describe('Profile', () => {
  it('shows the profile with skills, experience and source', () => {
    seedProfile(['Python', 'Docker', 'SQL'], 6)
    renderWithApp(<ProfilePage />)
    expect(screen.getByRole('heading', { level: 1, name: 'Your profile' })).toBeInTheDocument()
    expect(chipNames()).toEqual(['Python', 'Docker', 'SQL'])
    expect(screen.getByText(/3 skills · 3 skills detected/)).toBeInTheDocument()
    expect(screen.getByLabelText('Years of experience')).toHaveValue(6)
    expect(screen.getByText('Detected in your resume: 6 years.')).toBeInTheDocument()
    expect(screen.getByText('Pasted text')).toBeInTheDocument()
    expect(screen.getByText('7 words')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Find jobs' })).toHaveAttribute('href', '/jobs')
    expect(screen.getByRole('link', { name: 'Replace resume' })).toHaveAttribute('href', '/')
    expect(screen.queryByRole('button', { name: /Reset to detected/ })).not.toBeInTheDocument()
  })

  it('adds, removes and resets skills, persisting each edit', async () => {
    seedProfile(['Python', 'Docker', 'SQL'], 6)
    renderWithApp(<ProfilePage />)

    await userEvent.click(screen.getByRole('button', { name: 'Remove Docker' }))
    expect(chipNames()).toEqual(['Python', 'SQL'])
    expect(stored().skills).toEqual(['Python', 'SQL'])

    await userEvent.type(screen.getByLabelText('Add a skill'), 'Kubernetes{Enter}')
    expect(chipNames()).toEqual(['Python', 'SQL', 'Kubernetes'])
    expect(stored().skills).toEqual(['Python', 'SQL', 'Kubernetes'])
    expect(screen.getByLabelText('Add a skill')).toHaveValue('')

    // Duplicates are ignored, case-insensitively.
    await userEvent.type(screen.getByLabelText('Add a skill'), 'python{Enter}')
    expect(screen.getByText('python is already in your skills.')).toBeInTheDocument()
    expect(chipNames()).toHaveLength(3)

    expect(screen.getByText('Edited')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Reset to detected/ }))
    expect(chipNames()).toEqual(['Python', 'Docker', 'SQL'])
    expect(stored().skills).toEqual(['Python', 'Docker', 'SQL'])
    expect(screen.queryByRole('button', { name: /Reset to detected/ })).not.toBeInTheDocument()
  })

  it('edits years of experience', async () => {
    seedProfile(['Python'], 6)
    renderWithApp(<ProfilePage />)
    const input = screen.getByLabelText('Years of experience')
    await userEvent.clear(input)
    await userEvent.type(input, '9')
    expect(stored().experienceYears).toBe(9)
    await userEvent.clear(input)
    expect(stored().experienceYears).toBeNull()
  })

  it('renders the resume health check with labelled statuses', async () => {
    seedProfile()
    renderWithApp(<ProfilePage />)
    const meter = await screen.findByRole('meter', { name: 'Resume health score' })
    expect(meter).toHaveAttribute('aria-valuenow', '78')
    expect(meter).toHaveAttribute('aria-valuetext', '78 out of 100, Good')
    const checks = within(screen.getByRole('list', { name: 'Checks' })).getAllByRole('listitem')
    expect(checks).toHaveLength(6)
    expect(checks[0]).toHaveTextContent('Contact details')
    expect(checks[0]).toHaveTextContent('Pass')
    expect(checks[2]).toHaveTextContent('Quantified achievements')
    expect(checks[2]).toHaveTextContent('Could improve')
    expect(checks[5]).toHaveTextContent('Fix this')
    expect(screen.getByText('4 passed · 2 to improve')).toBeInTheDocument()
  })

  it('shows an error with retry when the health check fails', async () => {
    server.use(http.post('*/api/resume/review', () => HttpResponse.json({ detail: 'boom' }, { status: 500 }), { once: true }))
    seedProfile()
    renderWithApp(<ProfilePage />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not run the health check. The server had a problem.')
    await userEvent.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('meter', { name: 'Resume health score' })).toBeInTheDocument()
  })
})
