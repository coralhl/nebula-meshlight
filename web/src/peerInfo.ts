import type { Peer, Policy, Resource, ResourceGroup, Route } from './types'
import type { TFunction } from './i18n'

export interface PeerPolicyMatch {
  policy: Policy
  isSource: boolean
  isDest: boolean
}

export function peerInGroup(peer: Peer, groupId: number | null): boolean {
  return groupId === null || peer.group_ids.includes(groupId)
}

export function policiesForPeer(
  peer: Peer,
  policies: Policy[],
  resources: Resource[] = [],
  resourceGroups: ResourceGroup[] = [],
): PeerPolicyMatch[] {
  const result: PeerPolicyMatch[] = []
  for (const policy of policies) {
    const isSource = peerInGroup(peer, policy.source_group_id)
    let isDest = false
    if (policy.destination_type === 'resource') {
      const resource = resources.find((r) => r.id === policy.resource_id)
      isDest = resource?.via_peer_id === peer.id
    } else if (policy.destination_type === 'resource_group') {
      const group = resourceGroups.find((g) => g.id === policy.resource_group_id)
      const memberIds = new Set(
        resources
          .filter((r) => r.resource_group_ids.includes(policy.resource_group_id ?? -1))
          .map((r) => r.id),
      )
      isDest =
        (group?.resource_count === 0 || group === undefined ? false : memberIds.size > 0) &&
        resources.some(
          (r) => memberIds.has(r.id) && r.via_peer_id === peer.id,
        )
    } else {
      isDest = peerInGroup(peer, policy.dest_group_id)
    }
    if (isSource || isDest) result.push({ policy, isSource, isDest })
  }
  return result
}

export function policyDestinationLabel(
  policy: Policy,
  groups: { id: number; name: string }[],
  resources: Resource[],
  resourceGroups: ResourceGroup[],
  t: TFunction,
): string {
  if (policy.destination_type === 'resource') {
    return t('ресурс {name}', {
      name: resources.find((r) => r.id === policy.resource_id)?.name ?? `#${policy.resource_id}`,
    })
  }
  if (policy.destination_type === 'resource_group') {
    return t('группа ресурсов {name}', {
      name:
        resourceGroups.find((g) => g.id === policy.resource_group_id)?.name ??
        `#${policy.resource_group_id}`,
    })
  }
  if (policy.dest_group_id === null) return 'any'
  return groups.find((g) => g.id === policy.dest_group_id)?.name ?? `#${policy.dest_group_id}`
}

export function routesForPeer(peer: Peer, routes: Route[]) {
  const asGateway = routes.filter((r) => r.via_peer_id === peer.id)
  const receiving = routes.filter(
    (r) =>
      r.via_peer_id !== peer.id &&
      (r.group_ids.length === 0 || r.group_ids.some((id) => peer.group_ids.includes(id))),
  )
  return { asGateway, receiving }
}

export function routeDistributionLabel(
  route: Route,
  groups: { id: number; name: string }[],
  t: TFunction,
): string {
  if (route.group_ids.length === 0) return t('все peer’ы')
  return route.group_ids
    .map((id) => groups.find((g) => g.id === id)?.name ?? `#${id}`)
    .join(', ')
}
