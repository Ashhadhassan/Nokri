import { fireEvent, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'
import parse from '../../mocks/fixtures/parse.json'
import { server } from '../../mocks/server'
import LandingPage from '../../pages/Landing'
import { useProfile } from '../../state/profile'
import { renderWithApp, seedProfile } from '../../test/render'
import { validateResumeFile } from './validate'

function ProfileProbe() {
  const { profile } = useProfile()
  return <output data-testid="probe">{profile ? `${profile.skills.length} skills from ${profile.fileName ?? 'pasted text'}` : 'no profile'}</output>
}

function App() {
  return (
    <>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/jobs" element={<h1>Jobs page</h1>} />
      </Routes>
      <ProfileProbe />
    </>
  )
}

const SAMPLE_TEXT = 'Jordan Example\nBackend engineer with 7 years of Python, Docker and PostgreSQL.'

describe('Landing', () => {
  it('loads a sample resume through /parse, fills the profile and opens jobs', async () => {
    let fetchedSample = ''
    server.use(
      http.get('*/samples/:file', ({ params }) => {
        fetchedSample = String(params.file)
        return HttpResponse.text(SAMPLE_TEXT)
      }),
    )
    renderWithApp(<App />)
    expect(screen.getByTestId('probe')).toHaveTextContent('no profile')

    await userEvent.click(screen.getByRole('button', { name: 'Try a sample resume' }))

    expect(await screen.findByRole('heading', { name: 'Jobs page' })).toBeInTheDocument()
    expect(fetchedSample).toBe('resume_backend_engineer.txt')
    expect(screen.getByTestId('probe')).toHaveTextContent(`${parse.skills.length} skills from resume_backend_engineer.txt`)
    expect(JSON.parse(sessionStorage.getItem('nokri.profile.v1')!).resumeText).toBe(parse.raw_text)
  })

  it('lets the user pick which sample to load', async () => {
    let fetchedSample = ''
    server.use(
      http.get('*/samples/:file', ({ params }) => {
        fetchedSample = String(params.file)
        return HttpResponse.text(SAMPLE_TEXT)
      }),
    )
    renderWithApp(<App />)
    await userEvent.click(screen.getByRole('radio', { name: 'Registered nurse' }))
    await userEvent.click(screen.getByRole('button', { name: 'Try a sample resume' }))
    await screen.findByRole('heading', { name: 'Jobs page' })
    expect(fetchedSample).toBe('resume_registered_nurse.txt')
  })

  it('parses pasted text after validating it', async () => {
    renderWithApp(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Paste text instead' }))
    const box = screen.getByLabelText(/Resume text/)
    await userEvent.type(box, 'too short')
    await userEvent.click(screen.getByRole('button', { name: 'Analyse resume' }))
    expect(screen.getByRole('alert')).toHaveTextContent('too short to be a resume')

    await userEvent.clear(box)
    await userEvent.type(box, SAMPLE_TEXT)
    await userEvent.click(screen.getByRole('button', { name: 'Analyse resume' }))
    expect(await screen.findByRole('heading', { name: 'Jobs page' })).toBeInTheDocument()
    expect(screen.getByTestId('probe')).toHaveTextContent('from pasted text')
  })

  it('rejects unsupported and oversized files before uploading', async () => {
    let parseCalls = 0
    server.use(
      http.post('*/api/parse', () => {
        parseCalls++
        return HttpResponse.json(parse)
      }),
    )
    renderWithApp(<App />)
    const input = screen.getByLabelText('Upload resume')

    fireEvent.change(input, { target: { files: [new File(['img'], 'photo.png', { type: 'image/png' })] } })
    expect(await screen.findByRole('alert')).toHaveTextContent('"photo.png" is not a supported file. Upload a PDF, DOCX or TXT file.')

    const big = new File([new Uint8Array(3 * 1024 * 1024)], 'big.pdf', { type: 'application/pdf' })
    fireEvent.change(input, { target: { files: [big] } })
    expect(await screen.findByRole('alert')).toHaveTextContent('The limit is 2 MB')

    fireEvent.change(input, { target: { files: [new File([], 'empty.txt', { type: 'text/plain' })] } })
    expect(await screen.findByRole('alert')).toHaveTextContent('is empty')

    expect(parseCalls).toBe(0)
    expect(screen.getByTestId('probe')).toHaveTextContent('no profile')
  })

  it('uploads a valid file and keeps its name', async () => {
    let contentType = ''
    server.use(
      // Respond without reading the body: jsdom's File does not stream through Node's
      // fetch reliably, which is a test-environment limit, not an app one.
      http.post('*/api/parse', ({ request }) => {
        contentType = request.headers.get('content-type') ?? ''
        return HttpResponse.json(parse)
      }),
    )
    renderWithApp(<App />)
    const file = new File(['Backend engineer resume text'], 'my_cv.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    })
    await userEvent.upload(screen.getByLabelText('Upload resume'), file)
    expect(await screen.findByRole('heading', { name: 'Jobs page' })).toBeInTheDocument()
    expect(contentType).toMatch(/^multipart\/form-data; boundary=/)
    expect(screen.getByTestId('probe')).toHaveTextContent('from my_cv.docx')
  })

  it('explains what to do with a scanned PDF', async () => {
    server.use(
      http.post('*/api/parse', () =>
        HttpResponse.json(
          { detail: 'This PDF (1 page) contains no selectable text, so no resume text could be read.' },
          { status: 422 },
        ),
      ),
    )
    renderWithApp(<App />)
    await userEvent.upload(screen.getByLabelText('Upload resume'), new File(['%PDF-1.7'], 'scan.pdf', { type: 'application/pdf' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('looks like a scan')
    await userEvent.click(screen.getByRole('button', { name: 'paste it instead' }))
    expect(screen.getByLabelText(/Resume text/)).toHaveFocus()
  })

  it('shows other parse errors with the API message', async () => {
    server.use(http.post('*/api/parse', () => HttpResponse.json({ detail: 'Could not read this document.' }, { status: 422 })))
    renderWithApp(<App />)
    await userEvent.upload(screen.getByLabelText('Upload resume'), new File(['x'], 'broken.pdf', { type: 'application/pdf' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not read this document.')
  })

  it('welcomes back a returning user', async () => {
    seedProfile()
    renderWithApp(<App />)
    expect(screen.getByRole('heading', { name: 'Welcome back' })).toBeInTheDocument()
    expect(screen.getByText(/loaded with 3 skills/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Replace resume' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: 'Continue to jobs' }))
    expect(await screen.findByRole('heading', { name: 'Jobs page' })).toBeInTheDocument()
  })

  it('shows the privacy note and how it works', () => {
    renderWithApp(<App />)
    expect(screen.getByText('Your resume stays in this tab.')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem').length).toBeGreaterThanOrEqual(3)
    expect(screen.getByRole('heading', { name: 'How it works' })).toBeInTheDocument()
  })
})

describe('validateResumeFile', () => {
  it('accepts PDF, DOCX and TXT up to 2 MB', () => {
    expect(validateResumeFile(new File(['a'], 'cv.PDF'))).toBeNull()
    expect(validateResumeFile(new File(['a'], 'cv.docx'))).toBeNull()
    expect(validateResumeFile(new File(['a'], 'cv.txt'))).toBeNull()
    expect(validateResumeFile(new File(['a'], 'cv.doc'))).toMatch(/\.docx or PDF/)
    expect(validateResumeFile(new File(['a'], 'cv'))).toMatch(/not a supported file/)
  })
})
