import { BrowserRouter } from 'react-router-dom'
import { ErrorBoundary } from '../components/ui/ErrorBoundary'
import { AppRouter } from './router'
import { ThemeProvider } from './ThemeContext'

export function App() {
  return (
    <ThemeProvider>
      <ErrorBoundary>
        <BrowserRouter>
          <AppRouter />
        </BrowserRouter>
      </ErrorBoundary>
    </ThemeProvider>
  )
}

export default App
