import { ButtonLink, EmptyState } from '../components/ui'

export default function NotFoundPage() {
  return (
    <EmptyState title="Page not found" action={<ButtonLink to="/" variant="secondary">Go home</ButtonLink>}>
      The page you were looking for doesn't exist.
    </EmptyState>
  )
}
