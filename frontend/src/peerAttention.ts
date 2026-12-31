import type { Peer, Route } from './types'

export type PeerIssue = 'offline' | 'error' | 'drift' | 'cert_expiring'

export const CERT_WARNING_DAYS = 30
const CERT_WARNING_MS = CERT_WARNING_DAYS * 24 * 60 * 60 * 1000

export const PEER_ISSUES: PeerIssue[] = ['offline', 'error', 'drift', 'cert_expiring']

export function isPeerIssue(value: string | null | undefined): value is PeerIssue {
  return value === 'offline' || value === 'error' || value === 'drift' || value === 'cert_expiring'
}

export function peerHasError(peer: Peer): boolean {
  return (
    Boolean(peer.last_error && peer.last_error.trim()) ||
    peer.agent_status === 'error' ||
    peer.agent_status === 'degraded'
  )
}

export function certExpiryState(
  peer: Peer,
  now = Date.now(),
): 'expired' | 'soon' | 'ok' | 'unknown' {
  if (!peer.valid_until) return 'unknown'
  const ts = Date.parse(peer.valid_until)
  if (Number.isNaN(ts)) return 'unknown'
  if (ts <= now) return 'expired'
  if (ts - now <= CERT_WARNING_MS) return 'soon'
  return 'ok'
}

export function peerMatchesIssue(peer: Peer, issue: PeerIssue, now = Date.now()): boolean {
  switch (issue) {
    case 'offline':
      return peer.status === 'active' && peer.presence === 'offline'
    case 'error':
      return peer.status === 'active' && peerHasError(peer)
    case 'drift':
      return peer.status !== 'revoked' && Boolean(peer.drift_detected)
    case 'cert_expiring': {
      if (peer.status !== 'active') return false
      const state = certExpiryState(peer, now)
      return state === 'expired' || state === 'soon'
    }
  }
}

export function peerIssues(peer: Peer, now = Date.now()): PeerIssue[] {
  return PEER_ISSUES.filter((issue) => peerMatchesIssue(peer, issue, now))
}

export function peerRoleMatches(peer: Peer, role: string, routes: Route[]): boolean {
  if (!role) return true
  if (role === 'lighthouse') return Boolean(peer.is_lighthouse)
  if (role === 'relay') return Boolean(peer.is_relay)
  if (role === 'exit_node') {
    return routes.some((r) => r.enabled && r.kind === 'exit' && r.via_peer_id === peer.id)
  }
  if (role === 'peer') {
    return !peer.is_lighthouse && !peer.is_relay
  }
  return true
}
