import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { api, unwrap } from '../../api/client'
import { FitBadge, ScoreBreakdown, SkillChip } from '.'

describe('design system', () => {
  it('FitBadge shows a text label, not just colour', () => {
    render(<FitBadge band="strong" score={81.2} />)
    expect(screen.getByText('Strong fit')).toHaveAttribute('title', 'Raw score 81.2/100')
  })

  it('SkillChip exposes its state to screen readers', () => {
    render(<SkillChip skill="Docker" kind="missing" />)
    expect(screen.getByLabelText('missing')).toBeInTheDocument()
  })

  it('ScoreBreakdown renders n/a for unavailable components', () => {
    render(<ScoreBreakdown components={{ skill_coverage: 0.5, text_similarity: 0.7, experience_fit: null, title_similarity: 0.4 }} />)
    expect(screen.getByText('50%')).toBeInTheDocument()
    expect(screen.getByText('n/a')).toBeInTheDocument()
  })
})

describe('mock API', () => {
  it('serves the contract from fixtures', async () => {
    const health = unwrap(await api.GET('/health/ready'))
    expect(health.total_jobs_indexed).toBeGreaterThan(0)
    const rank = unwrap(await api.POST('/rank', { body: { resume_text: 'python', top_k: 5 } }))
    expect(rank.jobs).toHaveLength(5)
    expect(rank.jobs[0].fit?.fit_band).toBeDefined()
  })
})
