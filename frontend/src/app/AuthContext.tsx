import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { ApiClientError, setApiAuthHandlers } from '../lib/apiClient'
import {
  changePassword as changePasswordApi,
  getCurrentUserProfile,
  login as loginApi,
  logoutAllSessions as logoutAllApi,
  logoutSession as logoutApi,
  refreshSession as refreshSessionApi,
} from '../lib/authApi'
import type {
  AuthStatus,
  AuthTokenResponse,
  AuthenticatedUserSummary,
  MembershipSummary,
} from '../types/auth'

const ACTIVE_WORKSPACE_STORAGE_KEY = 'rootcause_active_workspace_id'

let sharedRefreshPromise: Promise<AuthTokenResponse> | null = null
let sharedRefreshAbortController: AbortController | null = null
let authEpoch = 0

function getSingleFlightRefresh(): Promise<AuthTokenResponse> {
  if (!sharedRefreshPromise) {
    const controller = new AbortController()
    sharedRefreshAbortController = controller
    sharedRefreshPromise = refreshSessionApi(controller.signal).finally(() => {
      if (sharedRefreshAbortController === controller) {
        sharedRefreshAbortController = null
        sharedRefreshPromise = null
      }
    })
  }
  return sharedRefreshPromise
}

async function abortAndSettlePendingRefresh(): Promise<void> {
  const pending = sharedRefreshPromise
  const controller = sharedRefreshAbortController
  sharedRefreshPromise = null
  sharedRefreshAbortController = null
  controller?.abort()
  if (!pending) {
    return
  }
  try {
    await pending
  } catch {
    // Ignore errors from aborted/superseded refresh.
  }
}

export function resetAuthSingleFlightForTests(): void {
  sharedRefreshAbortController?.abort()
  sharedRefreshAbortController = null
  sharedRefreshPromise = null
  authEpoch += 1
}

function readStoredWorkspaceId(): string | null {
  try {
    return window.localStorage.getItem(ACTIVE_WORKSPACE_STORAGE_KEY)
  } catch {
    return null
  }
}

function writeStoredWorkspaceId(workspaceId: string | null): void {
  try {
    if (workspaceId) {
      window.localStorage.setItem(ACTIVE_WORKSPACE_STORAGE_KEY, workspaceId)
    } else {
      window.localStorage.removeItem(ACTIVE_WORKSPACE_STORAGE_KEY)
    }
  } catch {
    // Ignore storage access errors in restricted environments.
  }
}

function resolveActiveWorkspaceId(
  memberships: MembershipSummary[],
  preferredId: string | null,
): string | null {
  if (memberships.length === 0) {
    return null
  }
  if (
    preferredId &&
    memberships.some((membership) => membership.workspace_id === preferredId)
  ) {
    return preferredId
  }
  return memberships[0].workspace_id
}

function isDefinitiveAuthFailure(error: unknown): boolean {
  return (
    error instanceof ApiClientError &&
    (error.status === 401 || error.status === 403)
  )
}

export interface AuthContextValue {
  status: AuthStatus
  user: AuthenticatedUserSummary | null
  mustChangePassword: boolean
  memberships: MembershipSummary[]
  activeWorkspaceId: string | null
  activeMembership: MembershipSummary | null
  unavailableMessage: string | null
  authNotice: string | null
  clearAuthNotice: () => void
  login: (identifier: string, password: string) => Promise<void>
  logout: () => Promise<void>
  logoutAll: () => Promise<void>
  completePasswordChange: (
    currentPassword: string,
    newPassword: string,
  ) => Promise<string>
  selectWorkspace: (workspaceId: string) => void
  retryInitialization: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('initializing')
  const [user, setUser] = useState<AuthenticatedUserSummary | null>(null)
  const [mustChangePassword, setMustChangePassword] = useState(false)
  const [memberships, setMemberships] = useState<MembershipSummary[]>([])
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(
    null,
  )
  const [unavailableMessage, setUnavailableMessage] = useState<string | null>(
    null,
  )
  const [authNotice, setAuthNotice] = useState<string | null>(null)

  const clearAuthNotice = useCallback(() => {
    setAuthNotice(null)
  }, [])

  const accessTokenRef = useRef<string | null>(null)
  const activeWorkspaceIdRef = useRef<string | null>(null)
  const isMountedRef = useRef(true)

  const clearAuthState = useCallback(
    (nextStatus: 'unauthenticated' | 'unavailable', errorMsg?: string) => {
      accessTokenRef.current = null
      activeWorkspaceIdRef.current = null
      if (!isMountedRef.current) {
        return
      }
      setUser(null)
      setMustChangePassword(false)
      setMemberships([])
      setActiveWorkspaceId(null)
      setUnavailableMessage(errorMsg ?? null)
      setStatus(nextStatus)
    },
    [],
  )

  const applyAuthenticatedSession = useCallback(
    (
      tokenResponse: AuthTokenResponse,
      nextMemberships: MembershipSummary[],
      resolvedMustChangePassword: boolean,
    ) => {
      const nextWorkspaceId = resolveActiveWorkspaceId(
        nextMemberships,
        activeWorkspaceIdRef.current ?? readStoredWorkspaceId(),
      )
      accessTokenRef.current = tokenResponse.access_token
      activeWorkspaceIdRef.current = nextWorkspaceId
      writeStoredWorkspaceId(nextWorkspaceId)
      if (!isMountedRef.current) {
        return
      }
      setUser(tokenResponse.user)
      setMustChangePassword(resolvedMustChangePassword)
      setMemberships(nextMemberships)
      setActiveWorkspaceId(nextWorkspaceId)
      setUnavailableMessage(null)
      setAuthNotice(null)
      setStatus('authenticated')
    },
    [],
  )

  const initializeSession = useCallback(async () => {
    const startEpoch = authEpoch
    if (isMountedRef.current) {
      setStatus('initializing')
      setUnavailableMessage(null)
    }

    try {
      const tokenResponse = await getSingleFlightRefresh()
      if (startEpoch !== authEpoch || !isMountedRef.current) {
        return
      }

      const profile = await getCurrentUserProfile(tokenResponse.access_token)
      if (startEpoch !== authEpoch || !isMountedRef.current) {
        return
      }

      applyAuthenticatedSession(
        tokenResponse,
        profile.memberships,
        profile.must_change_password,
      )
    } catch (error) {
      if (startEpoch !== authEpoch || !isMountedRef.current) {
        return
      }

      if (isDefinitiveAuthFailure(error)) {
        clearAuthState('unauthenticated')
        return
      }

      const message =
        error instanceof ApiClientError
          ? error.message
          : 'Unable to verify your session right now. Please try again.'
      clearAuthState('unavailable', message)
    }
  }, [applyAuthenticatedSession, clearAuthState])

  useEffect(() => {
    isMountedRef.current = true
    void initializeSession()
    return () => {
      isMountedRef.current = false
    }
  }, [initializeSession])

  const refreshAccessTokenForClient = useCallback(async (): Promise<
    string | null
  > => {
    const startEpoch = authEpoch
    try {
      const tokenResponse = await getSingleFlightRefresh()
      if (startEpoch !== authEpoch) {
        return null
      }
      accessTokenRef.current = tokenResponse.access_token
      if (isMountedRef.current) {
        setUser(tokenResponse.user)
        setMustChangePassword(tokenResponse.must_change_password)
      }
      return tokenResponse.access_token
    } catch (error) {
      if (startEpoch !== authEpoch) {
        return null
      }
      if (isDefinitiveAuthFailure(error)) {
        clearAuthState('unauthenticated')
        return null
      }
      throw error
    }
  }, [clearAuthState])

  useEffect(() => {
    setApiAuthHandlers({
      getAccessToken: () => accessTokenRef.current,
      getActiveWorkspaceId: () => activeWorkspaceIdRef.current,
      refreshAccessToken: refreshAccessTokenForClient,
      onAuthFailure: () => {
        authEpoch += 1
        clearAuthState('unauthenticated')
      },
    })
    return () => {
      setApiAuthHandlers(null)
    }
  }, [clearAuthState, refreshAccessTokenForClient])

  const login = useCallback(
    async (identifier: string, password: string) => {
      authEpoch += 1
      const currentEpoch = authEpoch
      accessTokenRef.current = null
      // Abort and settle any older in-flight refresh before login sets a new HttpOnly cookie.
      await abortAndSettlePendingRefresh()
      if (currentEpoch !== authEpoch) {
        return
      }

      const tokenResponse = await loginApi({ identifier, password })
      if (currentEpoch !== authEpoch) {
        return
      }

      const profile = await getCurrentUserProfile(tokenResponse.access_token)
      if (currentEpoch !== authEpoch) {
        return
      }

      applyAuthenticatedSession(
        tokenResponse,
        profile.memberships,
        profile.must_change_password,
      )
    },
    [applyAuthenticatedSession],
  )

  const logout = useCallback(async () => {
    authEpoch += 1
    const token = accessTokenRef.current
    clearAuthState('unauthenticated')
    await abortAndSettlePendingRefresh()
    try {
      await logoutApi(token)
    } catch {
      // Client-side session is already cleared; ignore network/401 errors on logout.
    }
  }, [clearAuthState])

  const logoutAll = useCallback(async () => {
    authEpoch += 1
    const token = accessTokenRef.current
    clearAuthState('unauthenticated')
    await abortAndSettlePendingRefresh()
    try {
      await logoutAllApi(token)
    } catch {
      // Client-side session is already cleared; ignore network/401 errors on logout-all.
    }
  }, [clearAuthState])

  const completePasswordChange = useCallback(
    async (currentPassword: string, newPassword: string): Promise<string> => {
      const token = accessTokenRef.current
      const response = await changePasswordApi(
        {
          current_password: currentPassword,
          new_password: newPassword,
        },
        token,
      )
      authEpoch += 1
      setAuthNotice(response.message)
      clearAuthState('unauthenticated')
      return response.message
    },
    [clearAuthState],
  )

  const selectWorkspace = useCallback(
    (workspaceId: string) => {
      const target = memberships.find(
        (membership) => membership.workspace_id === workspaceId,
      )
      if (!target) {
        return
      }
      activeWorkspaceIdRef.current = target.workspace_id
      writeStoredWorkspaceId(target.workspace_id)
      setActiveWorkspaceId(target.workspace_id)
    },
    [memberships],
  )

  const activeMembership = useMemo(
    () =>
      memberships.find(
        (membership) => membership.workspace_id === activeWorkspaceId,
      ) ?? null,
    [memberships, activeWorkspaceId],
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      mustChangePassword,
      memberships,
      activeWorkspaceId,
      activeMembership,
      unavailableMessage,
      authNotice,
      clearAuthNotice,
      login,
      logout,
      logoutAll,
      completePasswordChange,
      selectWorkspace,
      retryInitialization: initializeSession,
    }),
    [
      status,
      user,
      mustChangePassword,
      memberships,
      activeWorkspaceId,
      activeMembership,
      unavailableMessage,
      authNotice,
      clearAuthNotice,
      login,
      logout,
      logoutAll,
      completePasswordChange,
      selectWorkspace,
      initializeSession,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
