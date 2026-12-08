import { useHealth } from '../api/queries'
import type { EngineName } from '../api/client'
import { PageHeader } from '../components/layout/PageHeader'
import { Button, Card, CardHeader, Input, Select } from '../components/ui'
import { useApiKeySetting, useEngine, useTheme } from '../state/settings'
import { useProfile } from '../state/profile'

const ENGINE_LABEL: Record<string, string> = {
  tfidf: 'TF-IDF (lexical)',
  faiss: 'Semantic (MiniLM embeddings)',
  lgbm: 'Two-stage re-ranker (LightGBM)',
}

export default function SettingsPage() {
  const [theme, toggleTheme] = useTheme()
  const [engine, setEngine] = useEngine()
  const [key, setKey] = useApiKeySetting()
  const { hasProfile, clear } = useProfile()
  const health = useHealth()

  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid max-w-3xl gap-6">
        <Card>
          <CardHeader title="Appearance" />
          <div className="flex items-center justify-between p-5">
            <span className="text-sm">Theme: {theme}</span>
            <Button variant="secondary" onClick={toggleTheme}>Switch to {theme === 'dark' ? 'light' : 'dark'}</Button>
          </div>
        </Card>
        <Card>
          <CardHeader title="Privacy" subtitle="Your resume is kept only in this browser tab." />
          <div className="flex items-center justify-between p-5">
            <span className="text-sm text-muted">{hasProfile ? 'A resume is loaded.' : 'No resume loaded.'}</span>
            <Button variant="danger" disabled={!hasProfile} onClick={clear}>Forget my resume</Button>
          </div>
        </Card>
        <Card>
          <CardHeader title="Advanced" subtitle="Most people never need to change these." />
          <div className="grid gap-5 p-5">
            <Select label="Matching engine" value={engine} onChange={(e) => setEngine((e.target.value || null) as EngineName | null)}>
              <option value="">Server default{health.data?.default_engine ? ` (${ENGINE_LABEL[health.data.default_engine] ?? health.data.default_engine})` : ''}</option>
              {(health.data?.engines ?? []).map((e) => (
                <option key={e} value={e}>{ENGINE_LABEL[e] ?? e}</option>
              ))}
            </Select>
            <Input
              label="API key"
              hint="(only if the server requires one)"
              type="password"
              autoComplete="off"
              value={key}
              onChange={(e) => setKey(e.target.value || null)}
            />
            {health.data && (
              <p className="text-xs text-muted">
                Server v{health.data.version} · {health.data.total_jobs_indexed} distinct jobs indexed · engines: {health.data.engines.join(', ')}
              </p>
            )}
          </div>
        </Card>
      </div>
    </>
  )
}
