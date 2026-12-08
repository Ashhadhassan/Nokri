import { PageHeader } from '../components/layout/PageHeader'
import { ExperienceEditor } from '../features/profile/ExperienceEditor'
import { ResumeHealth } from '../features/profile/ResumeHealth'
import { ResumeSource } from '../features/profile/ResumeSource'
import { SkillsEditor } from '../features/profile/SkillsEditor'
import { useProfile } from '../state/profile'

export default function ProfilePage() {
  const { profile } = useProfile()
  if (!profile) return null // RequireProfile guards the route

  return (
    <>
      <PageHeader title="Your profile" subtitle="Check what we found in your resume. Your edits are used for every match." />
      {/* Mobile order: edit, next steps, health check. Desktop: edits and health on the left, next steps pinned right. */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          <SkillsEditor />
          <ExperienceEditor />
        </div>
        <aside className="lg:sticky lg:top-20 lg:row-span-2 lg:self-start" aria-label="Resume source and next steps">
          <ResumeSource />
        </aside>
        <ResumeHealth resumeText={profile.resumeText} />
      </div>
    </>
  )
}
