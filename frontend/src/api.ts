import type {
  AuditEvent,
  CA,
  DnsRecord,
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
  options: { method?: string; body?: unknown } = {},
): Promise<T> {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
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
    if (resp.status === 401 && !path.startsWith('/auth/login')) {
      clearToken()
      window.dispatchEvent(new Event('auth-expired'))
    }
    throw parseEnvelope(resp.status, text)
  }
  return (text ? JSON.parse(text) : undefined) as T
}

async function login(username: string, password: string): Promise<{ access_token: string }> {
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

export const api = {
  login,

  setupStatus: () => request<SetupStatus>('/setup/status'),
  createFirstAdmin: (data: { username: string; password: string }) =>
    request<User>('/setup/admin', { method: 'POST', body: data }),

  me: () => request<User>('/v1/auth/me'),

  listCas: (limit = 200, offset = 0) =>
    request<Page<CA>>(`/v1/cas?limit=${limit}&offset=${offset}`),
  createCa: (data: { name: string; valid_days?: number }) =>
    request<CA>('/v1/cas', { method: 'POST', body: data }),
  deleteCa: (id: number) => request<void>(`/v1/cas/${id}`, { method: 'DELETE' }),

  listNetworks: (limit = 200, offset = 0) =>
    request<Page<Network>>(`/v1/networks?limit=${limit}&offset=${offset}`),
  createNetwork: (data: { name: string; cidr: string; ca_id: number; dns_domain?: string | null }) =>
    request<Network>('/v1/networks', { method: 'POST', body: data }),
  updateNetwork: (id: number, data: { name?: string; dns_domain?: string | null }) =>
    request<Network>(`/v1/networks/${id}`, { method: 'PATCH', body: data }),
  deleteNetwork: (id: number) => request<void>(`/v1/networks/${id}`, { method: 'DELETE' }),
  networkStatus: (id: number) => request<NetworkStatus>(`/v1/networks/${id}/status`),

  listGroups: (networkId: number) =>
    request<Page<Group>>(`/v1/networks/${networkId}/groups?limit=200`),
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
    request<Page<SetupKey>>(`/v1/networks/${networkId}/setup-keys?limit=200`),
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
    request<Page<Peer>>(`/v1/networks/${networkId}/peers?limit=200&include_revoked=true${params}`),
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
  revokePeer: (networkId: number, peerId: number) =>
    request<void>(`/v1/networks/${networkId}/peers/${peerId}`, { method: 'DELETE' }),
  rotatePeerToken: (networkId: number, peerId: number) =>
    request<{ agent_token: string }>(`/v1/networks/${networkId}/peers/${peerId}/rotate-token`, {
      method: 'POST',
    }),
  reissuePeerCert: (networkId: number, peerId: number) =>
    request<Peer>(`/v1/networks/${networkId}/peers/${peerId}/reissue-cert`, { method: 'POST' }),
  peerConfig: (networkId: number, peerId: number) =>
    request<PeerConfig>(`/v1/networks/${networkId}/peers/${peerId}/config`),
  getPeerLogs: (networkId: number, peerId: number) =>
    request<PeerLogs>(`/v1/networks/${networkId}/peers/${peerId}/logs`),

  listPolicies: (networkId: number) =>
    request<Page<Policy>>(`/v1/networks/${networkId}/policies?limit=200`),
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

  listResources: (networkId: number) =>
    request<Page<Resource>>(`/v1/networks/${networkId}/resources?limit=200`),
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
    request<Page<ResourceGroup>>(`/v1/networks/${networkId}/resource-groups?limit=200`),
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
    request<Page<Route>>(`/v1/networks/${networkId}/routes?limit=200`),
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
    request<Page<DnsRecord>>(`/v1/networks/${networkId}/dns-records?limit=200`),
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
  listAuditEvents: (params: { networkId?: number | null; action?: string; limit?: number } = {}) => {
    const query = new URLSearchParams()
    query.set('limit', String(params.limit ?? 200))
    if (params.networkId) query.set('network_id', String(params.networkId))
    if (params.action) query.set('action', params.action)
    return request<Page<AuditEvent>>(`/v1/audit-events?${query.toString()}`)
  },
  getUpdates: (networkId?: number | null) => {
    const query = networkId ? `?network_id=${networkId}` : ''
    return request<UpdatesInfo>(`/v1/updates${query}`)
  },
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
  ) => request<SystemSettings>('/v1/settings', { method: 'PATCH', body: data }),
}
