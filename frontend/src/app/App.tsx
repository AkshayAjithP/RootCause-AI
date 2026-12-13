import { BrowserRouter } from 'react-router-dom'
import { ErrorBoundary } from '../components/ui/ErrorBoundary'
import { AuthProvider } from './AuthContext'
import { AppRouter } from './router'
import { ThemeProvider } from './ThemeContext'

export function App() {
  return (
    <ThemeProvider>
      <ErrorBoundary>
        <BrowserRouter>
          <AuthProvider>
            <AppRouter />
          </AuthProvider>
        </BrowserRouter>
      </ErrorBoundary>
    </ThemeProvider>
  )
}

export default App
