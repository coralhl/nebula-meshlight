import type {
  AgentRelease,
  AgentReleaseScanResult,
  AgentRollout,
  ApiToken,
  RolloutPreview,
  ApiTokenSecret,
  AuditEvent,
  BackupImportResponse,
  BackupStatus,
  CA,
  DnsRecord,
  GithubRelease,
  Group,
  Invitation,
  InvitationPublicInfo,
  InvitationSecret,
  Network,
  NetworkStatus,
  Page,
  Peer,
  PeerConfig,
  PeerLogs,
  Policy,
  PolicyPreview,
  PolicyPreviewRequest,
  Resource,
  ResourceGroup,
  Route,
  SetupKey,
  SetupKeySecret,
  SetupStatus,
  SystemSettings,
  UpdatesInfo,
  User,
  UserRole,
} from './types'

const TOKEN_KEY = 'nebula_meshlight_token'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  status: number
  code: string
  fields?: Record<string, string>

  constructor(status: number, code: string, message: string, fields?: Record<string, string>) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields
  }
}

function parseEnvelope(status: number, text: string): ApiError {
  try {
    const data = JSON.parse(text)
    const detail = typeof data.detail === 'string' ? data.detail : 'Request failed'
    return new ApiError(status, data.code || 'error', detail, data.fields)
  } catch {
    return new ApiError(status, 'error', text || `HTTP ${status}`)
  }
}

async function request<T>(
  path: string,
  options: { method?: string; body?: unknown; stepUpToken?: string } = {},
): Promise<T> {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (options.stepUpToken) headers.set('X-Step-Up-Token', options.stepUpToken)
  let body: BodyInit | undefined
  if (options.body !== undefined) {
    headers.set('Content-Type', 'application/json')
    body = JSON.stringify(options.body)
  }
  const resp = await fetch('/api' + path, {
    method: options.method || 'GET',
    headers,
    body,
  })
  if (resp.status === 204) return undefined as T
  const text = await resp.text()
  if (!resp.ok) {
    const isAuthProbe =
      path.startsWith('/auth/login') ||
      path.startsWith('/auth/2fa/verify') ||
      path.startsWith('/v1/auth/step-up')
    if (resp.status === 401 && !isAuthProbe) {
      clearToken()
      window.dispatchEvent(new Event('auth-expired'))
    }
    throw parseEnvelope(resp.status, text)
  }
  return (text ? JSON.parse(text) : undefined) as T
}

type LoginResult =
  | { access_token: string; token_type: string }
  | { mfa_required: true; pending_token: string; token_type: string }

async function login(username: string, password: string): Promise<LoginResult> {
  const body = new URLSearchParams({ username, password })
  const resp = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  })
  const text = await resp.text()
  if (!resp.ok) throw parseEnvelope(resp.status, text)
  return JSON.parse(text)
}

async function exportBackup(passphrase: string, stepUpToken: string): Promise<Blob> {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (stepUpToken) headers.set('X-Step-Up-Token', stepUpToken)
  headers.set('Content-Type', 'application/json')
  const resp = await fetch('/api/v1/backup/export', {
    method: 'POST',
    headers,
    body: JSON.stringify({ passphrase }),
  })
  if (!resp.ok) {
    const text = await resp.text()
    throw parseEnvelope(resp.status, text)
  }
  return resp.blob()
}

async function importBackup(
  file: File,
  passphrase: string,
  stepUpToken: string,
): Promise<BackupImportResponse> {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (stepUpToken) headers.set('X-Step-Up-Token', stepUpToken)
  const form = new FormData()
  form.append('file', file)
  form.append('passphrase', passphrase)
  const resp = await fetch('/api/v1/backup/import', {
    method: 'POST',
    headers,
    body: form,
  })
  const text = await resp.text()
  if (!resp.ok) throw parseEnvelope(resp.status, text)
  return JSON.parse(text) as BackupImportResponse
}

async function verifyTwoFactor(
  pendingToken: string,
  code: string,
): Promise<{ access_token: string }> {
  return request<{ access_token: string }>('/auth/2fa/verify', {
    method: 'POST',
    body: { pending_token: pendingToken, code },
  })
}

const ALL_PAGES_MAX_ITEMS = 200_000

export async function fetchAllPages<T>(
  fetchPage: (limit: number, offset: number) => Promise<Page<T>>,
  pageSize = 200,
): Promise<Page<T>> {
  const first = await fetchPage(pageSize, 0)
  const items = [...first.items]
  let offset = first.items.length
  while (offset < first.total && items.length < ALL_PAGES_MAX_ITEMS) {
    const page = await fetchPage(pageSize, offset)
    if (page.items.length === 0) break
    items.push(...page.items)
    offset += page.items.length
  }
  return {
    items,
    total: Math.max(first.total, items.length),
    limit: items.length,
    offset: 0,
  }
}

export interface AuditListParams {
  networkId?: number | null
  action?: string
  objectType?: string
  username?: string
  q?: string
  changesOnly?: boolean
  dateFrom?: string
  dateTo?: string
  limit?: number
  offset?: number
}

export interface AuditFilterOptions {
  actions: string[]
  object_types: string[]
  usernames: string[]
}

export const api = {
  login,
  verifyTwoFactor,

  setupStatus: () => request<SetupStatus>('/setup/status'),
  createFirstAdmin: (data: { username: string; password: string }) =>
    request<User>('/setup/admin', { method: 'POST', body: data }),

  me: () => request<User>('/v1/auth/me'),

  listApiTokens: () => request<ApiToken[]>('/v1/api-tokens'),
  createApiToken: (data: { name: string; expires_in_days?: number }, stepUpToken?: string) =>
    request<ApiTokenSecret>('/v1/api-tokens', {
      method: 'POST',
      body: data,
      stepUpToken,
    }),
  revokeApiToken: (id: number, stepUpToken?: string) =>
    request<void>(`/v1/api-tokens/${id}`, { method: 'DELETE', stepUpToken }),
  deleteApiToken: (id: number, stepUpToken?: string) =>
    request<void>(`/v1/api-tokens/${id}/permanent`, {
      method: 'DELETE',
      stepUpToken,
    }),

  backupStatus: () => request<BackupStatus>('/v1/backup/status'),
  exportBackup,
  importBackup,

  listCas: () =>
    fetchAllPages<CA>((limit, offset) =>
      request<Page<CA>>(`/v1/cas?limit=${limit}&offset=${offset}`),
    ),
  createCa: (data: { name: string; valid_days?: number }) =>
    request<CA>('/v1/cas', { method: 'POST', body: data }),
  deleteCa: (id: number, stepUpToken?: string) =>
    request<void>(`/v1/cas/${id}`, { method: 'DELETE', stepUpToken }),

  listNetworks: () =>
    fetchAllPages<Network>((limit, offset) =>
      request<Page<Network>>(`/v1/networks?limit=${limit}&offset=${offset}`),
    ),
  createNetwork: (data: { name: string; cidr: string; ca_id: number; dns_domain?: string | null }) =>
    request<Network>('/v1/networks', { method: 'POST', body: data }),
  updateNetwork: (id: number, data: { name?: string; dns_domain?: string | null }) =>
    request<Network>(`/v1/networks/${id}`, { method: 'PATCH', body: data }),
  deleteNetwork: (id: number, stepUpToken?: string) =>
    request<void>(`/v1/networks/${id}`, { method: 'DELETE', stepUpToken }),
  networkStatus: (id: number) => request<NetworkStatus>(`/v1/networks/${id}/status`),

  listGroups: (networkId: number) =>
    fetchAllPages<Group>((limit, offset) =>
      request<Page<Group>>(`/v1/networks/${networkId}/groups?limit=${limit}&offset=${offset}`),
    ),
  createGroup: (networkId: number, data: { name: string; description?: string | null }) =>
    request<Group>(`/v1/networks/${networkId}/groups`, { method: 'POST', body: data }),
  updateGroup: (
    networkId: number,
    groupId: number,
    data: { name?: string; description?: string | null },
  ) =>
    request<Group>(`/v1/networks/${networkId}/groups/${groupId}`, {
      method: 'PATCH',
      body: data,
    }),
  deleteGroup: (networkId: number, groupId: number) =>
    request<void>(`/v1/networks/${networkId}/groups/${groupId}`, { method: 'DELETE' }),

  listSetupKeys: (networkId: number) =>
    fetchAllPages<SetupKey>((limit, offset) =>
      request<Page<SetupKey>>(
        `/v1/networks/${networkId}/setup-keys?limit=${limit}&offset=${offset}`,
      ),
    ),
  createSetupKey: (
    networkId: number,
    data: {
      name: string
      default_group_id?: number | null
      reusable?: boolean
      max_uses?: number | null
      expires_at?: string | null
    },
  ) =>
    request<SetupKeySecret>(`/v1/networks/${networkId}/setup-keys`, {
      method: 'POST',
      body: data,
    }),
  revokeSetupKey: (networkId: number, keyId: number) =>
    request<void>(`/v1/networks/${networkId}/setup-keys/${keyId}`, { method: 'DELETE' }),
  purgeSetupKey: (networkId: number, keyId: number) =>
    request<void>(`/v1/networks/${networkId}/setup-keys/${keyId}?permanent=true`, {
      method: 'DELETE',
    }),
  purgeRevokedSetupKeys: (networkId: number) =>
    request<{ deleted: number }>(`/v1/networks/${networkId}/setup-keys/purge-revoked`, {
      method: 'POST',
    }),

  listPeers: (networkId: number, params = '') =>
    fetchAllPages<Peer>((limit, offset) =>
      request<Page<Peer>>(
        `/v1/networks/${networkId}/peers?limit=${limit}&offset=${offset}&include_revoked=true${params}`,
      ),
    ),
  updatePeer: (
    networkId: number,
    peerId: number,
    data: {
      name?: string
      dns_name?: string
      group_ids?: number[]
      is_lighthouse?: boolean
      is_relay?: boolean
      lighthouse_endpoint?: string | null
    },
  ) =>
    request<Peer>(`/v1/networks/${networkId}/peers/${peerId}`, {
      method: 'PATCH',
      body: data,
    }),
  disablePeer: (networkId: number, peerId: number) =>
    request<Peer>(`/v1/networks/${networkId}/peers/${peerId}/disable`, { method: 'POST' }),
  enablePeer: (networkId: number, peerId: number) =>
    request<Peer>(`/v1/networks/${networkId}/peers/${peerId}/enable`, { method: 'POST' }),
  revokePeer: (networkId: number, peerId: number, stepUpToken?: string) =>
    request<void>(`/v1/networks/${networkId}/peers/${peerId}`, {
      method: 'DELETE',
      stepUpToken,
    }),
  purgePeer: (networkId: number, peerId: number, stepUpToken?: string) =>
    request<void>(`/v1/networks/${networkId}/peers/${peerId}?permanent=true`, {
      method: 'DELETE',
      stepUpToken,
    }),
  rotatePeerToken: (networkId: number, peerId: number, stepUpToken?: string) =>
    request<{ agent_token: string }>(`/v1/networks/${networkId}/peers/${peerId}/rotate-token`, {
      method: 'POST',
      stepUpToken,
    }),
  reissuePeerCert: (networkId: number, peerId: number) =>
    request<Peer>(`/v1/networks/${networkId}/peers/${peerId}/reissue-cert`, { method: 'POST' }),
  peerConfig: (networkId: number, peerId: number) =>
    request<PeerConfig>(`/v1/networks/${networkId}/peers/${peerId}/config`),
  getPeerLogs: (networkId: number, peerId: number) =>
    request<PeerLogs>(`/v1/networks/${networkId}/peers/${peerId}/logs`),

  listPolicies: (networkId: number) =>
    fetchAllPages<Policy>((limit, offset) =>
      request<Page<Policy>>(`/v1/networks/${networkId}/policies?limit=${limit}&offset=${offset}`),
    ),
  createPolicy: (
    networkId: number,
    data: {
      name: string
      description?: string | null
      enabled?: boolean
      source_group_id?: number | null
      destination_type?: string
      dest_group_id?: number | null
      resource_id?: number | null
      resource_group_id?: number | null
      proto: string
      ports: string[]
    },
  ) =>
    request<Policy>(`/v1/networks/${networkId}/policies`, { method: 'POST', body: data }),
  updatePolicy: (
    networkId: number,
    policyId: number,
    data: Partial<{
      name: string
      description: string | null
      enabled: boolean
      source_group_id: number | null
      destination_type: string
      dest_group_id: number | null
      resource_id: number | null
      resource_group_id: number | null
      proto: string
      ports: string[]
    }>,
  ) =>
    request<Policy>(`/v1/networks/${networkId}/policies/${policyId}`, {
      method: 'PATCH',
      body: data,
    }),
  deletePolicy: (networkId: number, policyId: number) =>
    request<void>(`/v1/networks/${networkId}/policies/${policyId}`, { method: 'DELETE' }),
  previewPolicy: (networkId: number, data: PolicyPreviewRequest) =>
    request<PolicyPreview>(`/v1/networks/${networkId}/policies/preview`, {
      method: 'POST',
      body: data,
    }),

  listResources: (networkId: number) =>
    fetchAllPages<Resource>((limit, offset) =>
      request<Page<Resource>>(`/v1/networks/${networkId}/resources?limit=${limit}&offset=${offset}`),
    ),
  createResource: (
    networkId: number,
    data: {
      name: string
      description?: string | null
      kind: string
      value: string
      via_peer_id: number
      resource_group_ids?: number[]
      enabled?: boolean
    },
  ) => request<Resource>(`/v1/networks/${networkId}/resources`, { method: 'POST', body: data }),
  updateResource: (
    networkId: number,
    resourceId: number,
    data: Partial<{
      name: string
      description: string | null
      value: string
      via_peer_id: number
      resource_group_ids: number[]
      enabled: boolean
    }>,
  ) =>
    request<Resource>(`/v1/networks/${networkId}/resources/${resourceId}`, {
      method: 'PATCH',
      body: data,
    }),
  deleteResource: (networkId: number, resourceId: number) =>
    request<void>(`/v1/networks/${networkId}/resources/${resourceId}`, { method: 'DELETE' }),

  listResourceGroups: (networkId: number) =>
    fetchAllPages<ResourceGroup>((limit, offset) =>
      request<Page<ResourceGroup>>(
        `/v1/networks/${networkId}/resource-groups?limit=${limit}&offset=${offset}`,
      ),
    ),
  createResourceGroup: (
    networkId: number,
    data: { name: string; description?: string | null },
  ) =>
    request<ResourceGroup>(`/v1/networks/${networkId}/resource-groups`, {
      method: 'POST',
      body: data,
    }),
  updateResourceGroup: (
    networkId: number,
    groupId: number,
    data: { name?: string; description?: string | null },
  ) =>
    request<ResourceGroup>(`/v1/networks/${networkId}/resource-groups/${groupId}`, {
      method: 'PATCH',
      body: data,
    }),
  deleteResourceGroup: (networkId: number, groupId: number) =>
    request<void>(`/v1/networks/${networkId}/resource-groups/${groupId}`, {
      method: 'DELETE',
    }),

  listRoutes: (networkId: number) =>
    fetchAllPages<Route>((limit, offset) =>
      request<Page<Route>>(`/v1/networks/${networkId}/routes?limit=${limit}&offset=${offset}`),
    ),
  createRoute: (
    networkId: number,
    data: {
      name: string
      description?: string | null
      kind: string
      cidr?: string | null
      via_peer_id: number
      group_ids?: number[]
      enabled?: boolean
    },
  ) => request<Route>(`/v1/networks/${networkId}/routes`, { method: 'POST', body: data }),
  updateRoute: (
    networkId: number,
    routeId: number,
    data: Partial<{
      name: string
      description: string | null
      cidr: string | null
      via_peer_id: number
      group_ids: number[]
      enabled: boolean
    }>,
  ) =>
    request<Route>(`/v1/networks/${networkId}/routes/${routeId}`, {
      method: 'PATCH',
      body: data,
    }),
  deleteRoute: (networkId: number, routeId: number) =>
    request<void>(`/v1/networks/${networkId}/routes/${routeId}`, { method: 'DELETE' }),

  listDnsRecords: (networkId: number) =>
    fetchAllPages<DnsRecord>((limit, offset) =>
      request<Page<DnsRecord>>(
        `/v1/networks/${networkId}/dns-records?limit=${limit}&offset=${offset}`,
      ),
    ),
  createDnsRecord: (
    networkId: number,
    data: { name: string; peer_id?: number | null; value?: string | null; description?: string | null },
  ) =>
    request<DnsRecord>(`/v1/networks/${networkId}/dns-records`, { method: 'POST', body: data }),
  updateDnsRecord: (
    networkId: number,
    recordId: number,
    data: Partial<{
      name: string
      peer_id: number | null
      value: string | null
      description: string | null
    }>,
  ) =>
    request<DnsRecord>(`/v1/networks/${networkId}/dns-records/${recordId}`, {
      method: 'PATCH',
      body: data,
    }),
  deleteDnsRecord: (networkId: number, recordId: number) =>
    request<void>(`/v1/networks/${networkId}/dns-records/${recordId}`, { method: 'DELETE' }),

  getSettings: () => request<SystemSettings>('/v1/settings'),
  listAuditEvents: (params: AuditListParams = {}) => {
    const query = new URLSearchParams()
    query.set('limit', String(params.limit ?? 200))
    query.set('offset', String(params.offset ?? 0))
    if (params.networkId) query.set('network_id', String(params.networkId))
    if (params.action) query.set('action', params.action)
    if (params.objectType) query.set('object_type', params.objectType)
    if (params.username) query.set('username', params.username)
    if (params.q?.trim()) query.set('q', params.q.trim())
    if (params.changesOnly) query.set('changes_only', 'true')
    if (params.dateFrom) query.set('date_from', params.dateFrom)
    if (params.dateTo) query.set('date_to', params.dateTo)
    return request<Page<AuditEvent>>(`/v1/audit-events?${query.toString()}`)
  },
  getAuditFilters: () => request<AuditFilterOptions>('/v1/audit-events/filters'),
  getUpdates: (networkId?: number | null) => {
    const query = networkId ? `?network_id=${networkId}` : ''
    return request<UpdatesInfo>(`/v1/updates${query}`)
  },
  getAgentReleases: () => request<AgentRelease[]>('/v1/updates/releases'),
  getGithubReleases: () => request<GithubRelease[]>('/v1/updates/github/releases'),
  downloadGithubRelease: (tag: string, stepUpToken: string) =>
    request<AgentRelease>(`/v1/updates/github/releases/${encodeURIComponent(tag)}/download`, {
      method: 'POST',
      stepUpToken,
    }),
  deleteAgentRelease: (id: number, stepUpToken: string) =>
    request<void>(`/v1/updates/releases/${id}`, { method: 'DELETE', stepUpToken }),
  scanAgentReleases: (stepUpToken: string) =>
    request<AgentReleaseScanResult>('/v1/updates/releases/scan', {
      method: 'POST',
      stepUpToken,
    }),
  getRollouts: () => request<AgentRollout[]>('/v1/updates/rollouts'),
  previewRollout: (data: {
    release_id: number
    network_id?: number | null
    group_id?: number | null
    canary_percent: number
    previous_release_id?: number | null
  }) =>
    request<RolloutPreview>('/v1/updates/rollouts/preview', {
      method: 'POST',
      body: data,
    }),
  createRollout: (
    data: {
      release_id: number
      network_id?: number | null
      group_id?: number | null
      canary_percent: number
    },
    stepUpToken: string,
  ) =>
    request<AgentRollout>('/v1/updates/rollouts', {
      method: 'POST',
      body: data,
      stepUpToken,
    }),
  pauseRollout: (id: number, stepUpToken: string) =>
    request<AgentRollout>(`/v1/updates/rollouts/${id}/pause`, {
      method: 'POST',
      stepUpToken,
    }),
  resumeRollout: (id: number, stepUpToken: string) =>
    request<AgentRollout>(`/v1/updates/rollouts/${id}/resume`, {
      method: 'POST',
      stepUpToken,
    }),
  rollbackRollout: (id: number, stepUpToken: string) =>
    request<AgentRollout>(`/v1/updates/rollouts/${id}/rollback`, {
      method: 'POST',
      stepUpToken,
    }),
  listUsers: () => request<User[]>('/v1/users'),
  updateUser: (id: number, data: { role?: UserRole; network_ids?: number[] }) =>
    request<User>(`/v1/users/${id}`, { method: 'PATCH', body: data }),
  deleteUser: (id: number) => request<void>(`/v1/users/${id}`, { method: 'DELETE' }),

  listInvitations: () => request<Invitation[]>('/v1/invitations'),
  createInvitation: (data: {
    role: UserRole
    network_ids: number[]
    expires_in_hours?: number
  }) => request<InvitationSecret>('/v1/invitations', { method: 'POST', body: data }),
  revokeInvitation: (id: number) =>
    request<void>(`/v1/invitations/${id}`, { method: 'DELETE' }),
  invitationInfo: (token: string) =>
    request<InvitationPublicInfo>(`/invitations/${encodeURIComponent(token)}`),
  acceptInvitation: (token: string, data: { username: string; password: string }) =>
    request<User>(`/invitations/${encodeURIComponent(token)}/accept`, {
      method: 'POST',
      body: data,
    }),

  stepUp: (password: string, code?: string) =>
    request<{ step_up_token: string; expires_in_seconds: number }>('/v1/auth/step-up', {
      method: 'POST',
      body: { password, ...(code ? { code } : {}) },
    }),
  twoFactorStatus: () =>
    request<{ totp_enabled: boolean; recovery_codes_remaining: number }>('/v1/auth/2fa/status'),
  setupTwoFactor: () =>
    request<{ secret: string; otpauth_uri: string }>('/v1/auth/2fa/setup', {
      method: 'POST',
    }),
  enableTwoFactor: (code: string) =>
    request<{ totp_enabled: boolean; recovery_codes: string[] }>('/v1/auth/2fa/enable', {
      method: 'POST',
      body: { code },
    }),
  disableTwoFactor: (stepUpToken: string) =>
    request<{ totp_enabled: boolean; recovery_codes_remaining: number }>(
      '/v1/auth/2fa/disable',
      { method: 'POST', stepUpToken },
    ),
  updateSettings: (
    data: Partial<{
      external_url: string | null
      default_setup_key_ttl_hours: number
      agent_poll_interval_seconds: number
      peer_cert_valid_days: number
      secret_key: string | null
      access_token_expire_minutes: number | null
      nebula_bin: string | null
      nebula_cert_bin: string | null
    }>,
    stepUpToken?: string,
  ) =>
    request<SystemSettings>('/v1/settings', {
      method: 'PATCH',
      body: data,
      stepUpToken,
    }),
}
