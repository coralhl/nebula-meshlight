export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface PolicyPreviewPeer {
  id: number
  name: string
  ip: string
}

export interface PolicyPreviewResource {
  id: number
  name: string
  value: string
}

export interface PolicyPreviewLink {
  source_peer_id: number
  source_peer_name: string
  target_type: 'peer' | 'resource'
  target_id: number
  target_name: string
  via_peer_id?: number | null
  proto: string
  ports: string[]
}

export interface PolicyPreview {
  mode: 'create' | 'update' | 'delete'
  source_label: string
  destination_label: string
  affected_peers: PolicyPreviewPeer[]
  resources: PolicyPreviewResource[]
  added_links: PolicyPreviewLink[]
  removed_links: PolicyPreviewLink[]
  total_links_after: number
}

export interface PolicyInput {
  name: string
  description?: string | null
  enabled?: boolean
  source_group_id?: number | null
  destination_type: PolicyDestinationType
  dest_group_id?: number | null
  resource_id?: number | null
  resource_group_id?: number | null
  proto: PolicyProto
  ports: string[]
}

export interface PolicyPreviewRequest {
  mode: 'create' | 'update' | 'delete'
  policy_id?: number | null
  policy?: PolicyInput | null
}

export type UserRole = 'system_admin' | 'network_admin' | 'viewer'

export interface User {
  id: number
  username: string
  is_admin: boolean
  role: UserRole
  network_ids: number[]
  totp_enabled: boolean
}

export interface Invitation {
  id: number
  role: UserRole
  network_ids: number[]
  created_at: string
  expires_at: string
  used_at: string | null
  revoked_at: string | null
}

export interface InvitationSecret extends Invitation {
  token: string
}

export interface BackupStatus {
  format_version: number
  instance_empty: boolean
  can_import: boolean
  counts: Record<string, number>
}

export interface BackupImportResponse {
  imported: Record<string, number>
  message: string
}

export interface ApiToken {
  id: number
  name: string
  created_at: string
  expires_at: string
  revoked_at: string | null
  last_used_at: string | null
}

export interface ApiTokenSecret extends ApiToken {
  token: string
}

export interface InvitationPublicInfo {
  role: UserRole
  networks: { id: number; name: string }[]
  expires_at: string
}

export interface CA {
  id: number
  name: string
  crt: string
  fingerprint: string
  valid_until: string | null
  created_at: string
}

export interface Network {
  id: number
  name: string
  cidr: string
  ca_id: number
  dns_domain: string | null
  state_version: number
  created_at: string
  updated_at: string
}

export interface Group {
  id: number
  network_id: number
  name: string
  description: string | null
  peer_count: number
  created_at: string
  updated_at: string
}

export type PeerStatus = 'pending' | 'active' | 'disabled' | 'revoked'

export interface Peer {
  id: number
  network_id: number
  name: string
  ip: string
  dns_name: string
  public_key: string
  group_ids: number[]
  is_lighthouse: boolean
  is_relay: boolean
  lighthouse_endpoint: string | null
  status: PeerStatus
  last_seen: string | null
  online: boolean
  presence: 'active' | 'idle' | 'offline' | 're-enroll' | 'unknown'
  agent_state:
    | 'active'
    | 'idle'
    | 'offline'
    | 're-enroll'
    | 'unknown'
    | 'error'
    | 'degraded'
  host_state: 'reachable' | 'unreachable' | 'unknown'
  checkin_interval_seconds: number | null
  lighthouse_reachable: boolean | null
  lighthouse_checked_at: string | null
  agent_status: string | null
  last_error: string | null
  drift_detected: boolean
  drift_files: string[] | null
  last_drift_at: string | null
  agent_version: string | null
  hostname: string | null
  os: string | null
  arch: string | null
  os_version: string | null
  kernel_version: string | null
  cert_fingerprint: string | null
  valid_until: string | null
  cert_renew_at: string | null
  applied_state_version: number | null
  applied_state_hash: string | null
  created_at: string
  updated_at: string
}

export interface PeerLogs {
  peer_id: number
  lines: string[]
}

export interface SetupKey {
  id: number
  network_id: number
  name: string
  default_group_id: number | null
  reusable: boolean
  max_uses: number | null
  uses: number
  expires_at: string
  revoked_at: string | null
  created_at: string
}

export interface SetupKeySecret extends SetupKey {
  key: string
}

export type PolicyProto = 'any' | 'tcp' | 'udp' | 'icmp'
export type PolicyDestinationType = 'peer_group' | 'resource' | 'resource_group'

export interface Policy {
  id: number
  network_id: number
  name: string
  description: string | null
  enabled: boolean
  source_group_id: number | null
  destination_type: PolicyDestinationType
  dest_group_id: number | null
  resource_id: number | null
  resource_group_id: number | null
  proto: PolicyProto
  ports: string[]
  created_at: string
  updated_at: string
}

export type ResourceKind = 'cidr' | 'ip'

export interface Resource {
  id: number
  network_id: number
  name: string
  description: string | null
  kind: ResourceKind
  value: string
  via_peer_id: number
  resource_group_ids: number[]
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface ResourceGroup {
  id: number
  network_id: number
  name: string
  description: string | null
  resource_count: number
  created_at: string
  updated_at: string
}

export type RouteKind = 'subnet' | 'exit'

export interface Route {
  id: number
  network_id: number
  name: string
  description: string | null
  kind: RouteKind
  cidr: string | null
  via_peer_id: number
  group_ids: number[]
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface DnsRecord {
  id: number
  network_id: number
  name: string
  fqdn: string
  peer_id: number | null
  value: string | null
  description: string | null
  created_at: string
  updated_at: string
}

export interface NetworkStatus {
  network_id: number
  state_version: number
  peers: {
    total: number
    online: number
    offline: number
    by_presence: Record<string, number>
    by_os: Record<string, number>
  }
  lighthouses: {
    peer_id: number
    name: string
    online: boolean
    presence: 'active' | 'idle' | 'offline' | 're-enroll' | 'unknown'
    endpoint: string
  }[]
  relays: {
    peer_id: number
    name: string
    online: boolean
    presence: 'active' | 'idle' | 'offline' | 're-enroll' | 'unknown'
  }[]
  dns: { domain: string | null; servers: string[] }
}

export interface SystemSettings {
  external_url: string | null
  default_setup_key_ttl_hours: number
  agent_poll_interval_seconds: number
  peer_cert_valid_days: number
  updated_at: string
  secret_key_source: 'env' | 'settings'
  access_token_expire_minutes: number
  access_token_expire_minutes_source: 'env' | 'settings'
  nebula_bin: string
  nebula_bin_source: 'env' | 'settings'
  nebula_cert_bin: string
  nebula_cert_bin_source: 'env' | 'settings'
}

export interface AuditEvent {
  id: number
  created_at: string
  user_id: number | null
  username: string | null
  action: string
  object_type: string
  object_id: number | null
  network_id: number | null
  details: Record<string, unknown> | null
}

export interface BinaryUpdateInfo {
  name: string
  installed: string | null
  latest: string | null
  update_available: boolean
  sha256: string | null
  size: number | null
  path?: string
  download_url?: string
  release_url?: string | null
}

export interface UpdatePeer {
  peer_id: number
  name: string
  ip: string
  network_id: number
  agent_version: string | null
  os: string | null
  arch: string | null
  os_version: string | null
  kernel_version: string | null
  status: 'up_to_date' | 'outdated' | 'unknown'
}

export interface UpdatesInfo {
  nebula: BinaryUpdateInfo
  nebula_cert: BinaryUpdateInfo
  nebula_agent: BinaryUpdateInfo
  peers: {
    total: number
    up_to_date: number
    outdated: number
    unknown: number
    items: UpdatePeer[]
  }
  github_error: string | null
}

export interface AgentReleaseArtifact {
  os: string
  arch: string
  filename: string
  sha256: string
  size: number
}

export interface AgentRelease {
  id: number
  version: string
  manifest_sha256: string
  published_at: string | null
  created_at: string
  created_by: string | null
  artifacts: AgentReleaseArtifact[]
}

export interface AgentReleaseScanResult {
  releases: AgentRelease[]
  errors: string[]
}

export interface GithubRelease {
  tag: string
  version: string
  name: string | null
  published_at: string | null
  prerelease: boolean
  downloadable: boolean
  downloaded: boolean
  registered: boolean
  assets: string[]
}

export type AgentRolloutStatus = 'active' | 'paused' | 'completed' | 'rolled_back'
export type AgentRolloutTargetState = 'pending' | 'updated' | 'failed'

export interface RolloutPreviewCandidate {
  peer_id: number
  peer_name: string
  network_id: number
  network_name: string | null
  os: string | null
  arch: string | null
  agent_version: string | null
  already_on_release: boolean
}

export interface RolloutPreview {
  release_id: number
  release_version: string
  network_id: number | null
  network_name: string | null
  group_id: number | null
  group_name: string | null
  canary_percent: number
  candidate_count: number
  canary_count: number
  unsupported_count: number
  previous_release_id: number | null
  previous_release_version: string | null
  active_rollout_id: number | null
  candidates: RolloutPreviewCandidate[]
}

export interface AgentRolloutTarget {
  peer_id: number
  peer_name: string | null
  network_id: number
  state: AgentRolloutTargetState
  last_error: string | null
}

export interface AgentRollout {
  id: number
  status: AgentRolloutStatus
  release_id: number
  release_version: string
  previous_release_id: number | null
  previous_release_version: string | null
  network_id: number | null
  network_name: string | null
  group_id: number | null
  group_name: string | null
  canary_percent: number
  pause_reason: string | null
  created_at: string
  updated_at: string
  paused_at: string | null
  completed_at: string | null
  progress: { total: number; pending: number; updated: number; failed: number }
  targets: AgentRolloutTarget[]
}

export interface SetupStatus {
  has_admin: boolean
  has_ca: boolean
  has_network: boolean
  has_lighthouse: boolean
  needs_setup: boolean
  setup_complete: boolean
  users: number
  cas: number
  networks: number
  peers: number
  lighthouses: number
}

export interface PeerConfig {
  state_version: number
  state_hash: string
  peer: { id: number; network_id: number; name: string; ip: string }
  nebula_config: string
  cert: string
  ca_crt: string
  dns: {
    role: string
    domain: string | null
    servers: string[]
    listen: string | null
    records: { fqdn: string; type: string; value: string }[]
  }
  os: {
    resolver: { mechanism: string; domain: string; servers: string[] } | null
    gateway: { enabled: boolean; routes: string[]; overlay_cidr: string | null }
    exit_node: { enabled: boolean; via: string | null; exclude: string[] }
  }
}
