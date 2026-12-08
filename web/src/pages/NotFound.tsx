import { Link } from 'react-router'
import { Button, EmptyState } from '../components/ui'

export default function NotFoundPage() {
  return (
    <EmptyState title="Page not found" action={<Link to="/"><Button variant="secondary">Go home</Button></Link>}>
      The page you were looking for doesn't exist.
    </EmptyState>
  )
}
