import type { Group, Network, Peer, Policy, Resource, ResourceGroup, Route } from '../types'
import { useI18n } from '../i18n'
import {
  agentStateBadgeClass,
  agentStateLabel,
  formatDate,
  hostStateBadgeClass,
  hostStateLabel,
} from './ui'
import {
  policiesForPeer,
  policyDestinationLabel,
  routeDistributionLabel,
  routesForPeer,
} from '../peerInfo'

export function PeerCardContent({
  peer,
  groups,
  policies,
  routes,
  resources = [],
  resourceGroups = [],
  network,
  compact = false,
}: {
  peer: Peer
  groups: Group[]
  policies: Policy[]
  routes: Route[]
  resources?: Resource[]
  resourceGroups?: ResourceGroup[]
  network?: Network | null
  compact?: boolean
}) {
  const { t } = useI18n()
  const peerPolicies = policiesForPeer(peer, policies, resources, resourceGroups)
  const { asGateway, receiving } = routesForPeer(peer, routes)
  const groupNames = groups.map((g) => ({ id: g.id, name: g.name }))
  const gatewayResources = resources.filter((r) => r.via_peer_id === peer.id)

  if (compact) {
    const hasRelations =
      peerPolicies.length > 0 ||
      gatewayResources.length > 0 ||
      asGateway.length > 0 ||
      receiving.length > 0
    const agentState = peer.agent_state ?? peer.presence
    const hostState = peer.host_state ?? 'unknown'
    const statusText =
      peer.status === 'disabled'
        ? t('Отключён')
        : peer.status === 'revoked'
          ? t('Отозван')
          : `${t('Агент')}: ${agentStateLabel(agentState, t)}`
    const osText = peer.os
      ? `${peer.os}${peer.arch ? ` / ${peer.arch}` : ''}${peer.os_version ? ` · ${peer.os_version}` : ''}${peer.kernel_version ? ` · ${t('ядро')} ${peer.kernel_version}` : ''}`
      : '—'
    const dnsText = peer.dns_name || '—'
    const agentText = `${peer.agent_status || '—'}${peer.agent_version ? ` · v${peer.agent_version}` : ''}`
    const groupsContent =
      peer.group_ids.length === 0
        ? '—'
        : peer.group_ids.map((id) => (
            <span className="badge" key={id}>
              {groups.find((g) => g.id === id)?.name ?? `#${id}`}
            </span>
          ))

    return (
      <div className="peer-card peer-card-compact">
        <div className="peer-card-head">
          <div>
            <h3 className="peer-card-name">{peer.name}</h3>
            <div className="muted mono">{peer.ip}</div>
          </div>
          <div>
            <span
              className={`badge ${
                peer.status === 'active'
                  ? agentStateBadgeClass(agentState)
                  : 'badge-off'
              }`}
            >
              {statusText}
            </span>
            {peer.is_lighthouse ? <span className="badge">lighthouse</span> : null}
            {peer.is_relay ? <span className="badge">relay</span> : null}
          </div>
        </div>

        {peer.last_error ? (
          <div className="error-box small">
            {peer.agent_status || 'error'}: {peer.last_error}
          </div>
        ) : null}
        {peer.drift_detected ? (
          <div className="warn-box small">
            <strong>{t('Дрейф конфигурации')}</strong>
            {peer.drift_files && peer.drift_files.length > 0
              ? `: ${peer.drift_files.join(', ')}`
              : ''}
          </div>
        ) : null}

        <div className="peer-info-grid">
          <div className="peer-info-item">
            <span className="peer-info-label">{t('Сеть')}</span>
            <span>
              {network ? `${network.name} (${network.cidr})` : '—'}
            </span>
          </div>
          <div className="peer-info-item">
            <span className="peer-info-label">DNS</span>
            <span className="mono">{dnsText}</span>
          </div>
          <div className="peer-info-item">
            <span className="peer-info-label">Hostname</span>
            <span>{peer.hostname || '—'}</span>
          </div>
          <div className="peer-info-item">
            <span className="peer-info-label">{t('Группы')}</span>
            <span>{groupsContent}</span>
          </div>
          <div className="peer-info-item">
            <span className="peer-info-label">{t('Агент')}</span>
            <span>{agentText}</span>
          </div>
          <div className="peer-info-item">
            <span className="peer-info-label">{t('Сеть Nebula')}</span>
            <span>
              <span className={`badge ${hostStateBadgeClass(hostState)}`}>
                {hostStateLabel(hostState, t)}
              </span>
              {peer.lighthouse_checked_at ? (
                <span className="muted small"> · {formatDate(peer.lighthouse_checked_at)}</span>
              ) : null}
            </span>
          </div>
          <div className="peer-info-item wide">
            <span className="peer-info-label">{t('ОС')}</span>
            <span>{osText}</span>
          </div>
          <div className="peer-info-item">
            <span className="peer-info-label">{t('Сертификат до')}</span>
            <span>{formatDate(peer.valid_until)}</span>
          </div>
          <div className="peer-info-item">
            <span className="peer-info-label">{t('Автопродление')}</span>
            <span>{formatDate(peer.cert_renew_at)}</span>
          </div>
        </div>

        {peerPolicies.length > 0 ? (
          <>
            <h4>{t('Политики ({count})', { count: peerPolicies.length })}</h4>
            <ul className="simple-list">
              {peerPolicies.map(({ policy, isSource, isDest }) => (
                <li key={policy.id}>
                  <div className="policy-line">
                    <strong>{policy.name}</strong>{' '}
                    <span className={policy.enabled ? 'badge badge-ok' : 'badge badge-off'}>
                      {policy.enabled ? 'enabled' : 'disabled'}
                    </span>
                    <span className="badge">
                      {isSource && isDest ? 'source + dest' : isSource ? 'source' : 'dest'}
                    </span>
                  </div>
                  <div className="muted small">
                    {policy.source_group_id === null
                      ? 'any'
                      : groupNames.find((g) => g.id === policy.source_group_id)?.name ??
                        `#${policy.source_group_id}`}{' '}
                    → {policyDestinationLabel(policy, groupNames, resources, resourceGroups, t)} ·{' '}
                    {policy.proto} {policy.proto === 'icmp' ? '' : policy.ports.join(', ')}
                  </div>
                </li>
              ))}
            </ul>
          </>
        ) : null}

        {gatewayResources.length > 0 ? (
          <>
            <h4>{t('Ресурсы через peer ({count})', { count: gatewayResources.length })}</h4>
            <ul className="simple-list">
              {gatewayResources.map((resource) => (
                <li key={resource.id}>
                  <strong>{resource.name}</strong> · {resource.kind}{' '}
                  <span className="mono">{resource.value}</span>
                </li>
              ))}
            </ul>
          </>
        ) : null}

        {asGateway.length > 0 || receiving.length > 0 ? (
          <>
            <h4>
              {t('Маршруты через peer ({count})', { count: asGateway.length + receiving.length })}
            </h4>
            <ul className="simple-list">
              {asGateway.map((route) => (
                <li key={`gw-${route.id}`}>
                  <strong>{route.name}</strong>{' '}
                  <span className="mono">
                    {route.kind === 'exit' ? '0.0.0.0/0' : route.cidr}
                  </span>
                </li>
              ))}
              {receiving.map((route) => (
                <li key={`rcv-${route.id}`}>
                  <strong>{route.name}</strong>{' '}
                  <span className="mono">
                    {route.kind === 'exit' ? '0.0.0.0/0' : route.cidr}
                  </span>
                </li>
              ))}
            </ul>
          </>
        ) : null}

        {!hasRelations ? (
          <p className="muted small peer-empty-note">
            {t('Нет политик, ресурсов и маршрутов, связанных с peer.')}
          </p>
        ) : null}
      </div>
    )
  }

  return (
    <div className="peer-card">
      <div className="peer-card-head">
        <div>
          <h3 className="peer-card-name">{peer.name}</h3>
          <div className="muted mono">{peer.ip}</div>
        </div>
        <div>
          {peer.status !== 'active' ? (
            <span className="badge badge-off">
              {peer.status === 'disabled'
                ? t('Отключён')
                : peer.status === 'revoked'
                  ? t('Отозван')
                  : peer.status}
            </span>
          ) : (
            <span
              className={`badge ${agentStateBadgeClass(peer.agent_state ?? peer.presence)}`}
            >
              {`${t('Агент')}: ${agentStateLabel(peer.agent_state ?? peer.presence, t)}`}
            </span>
          )}
          {peer.is_lighthouse ? <span className="badge">lighthouse</span> : null}
          {peer.is_relay ? <span className="badge">relay</span> : null}
        </div>
      </div>

      {peer.last_error ? (
        <div className="error-box small">
          {peer.agent_status || 'error'}: {peer.last_error}
        </div>
      ) : null}

      <dl className="kv-grid">
        <dt>{t('Сеть')}</dt>
        <dd>
          {network ? (
            <>
              {network.name} <span className="muted mono">({network.cidr})</span>
            </>
          ) : (
            '—'
          )}
        </dd>
        <dt>DNS</dt>
        <dd className="mono">{peer.dns_name}</dd>
        <dt>Hostname</dt>
        <dd>{peer.hostname || '—'}</dd>
        <dt>{t('Группы')}</dt>
        <dd>
          {peer.group_ids.length === 0
            ? '—'
            : peer.group_ids.map((id) => (
                <span className="badge" key={id}>
                  {groups.find((g) => g.id === id)?.name ?? `#${id}`}
                </span>
              ))}
        </dd>
        <dt>{t('Агент')}</dt>
        <dd>
          {peer.agent_status || '—'}
          {peer.agent_version ? ` · v${peer.agent_version}` : ''}
        </dd>
        <dt>{t('ОС')}</dt>
        <dd>
          {peer.os ? `${peer.os}${peer.arch ? ` / ${peer.arch}` : ''}` : '—'}
          {peer.os_version ? ` · ${peer.os_version}` : ''}
          {peer.kernel_version ? ` · ${t('ядро')} ${peer.kernel_version}` : ''}
        </dd>
        <dt>{t('Сеть Nebula')}</dt>
        <dd>
          <span className={`badge ${hostStateBadgeClass(peer.host_state ?? 'unknown')}`}>
            {hostStateLabel(peer.host_state ?? 'unknown', t)}
          </span>
          {peer.lighthouse_checked_at ? (
            <span className="muted small"> · {formatDate(peer.lighthouse_checked_at)}</span>
          ) : null}
        </dd>
        <dt>Last seen</dt>
        <dd>{formatDate(peer.last_seen)}</dd>
        {peer.lighthouse_reachable !== null ? (
          <>
            <dt>{t('Проверка lighthouse')}</dt>
            <dd>
              {peer.lighthouse_reachable ? t('доступен') : t('недоступен')}
              {peer.lighthouse_checked_at ? ` · ${formatDate(peer.lighthouse_checked_at)}` : ''}
            </dd>
          </>
        ) : null}
        <dt>State version</dt>
        <dd>{peer.applied_state_version ?? '—'}</dd>
        <dt>Lighthouse endpoint</dt>
        <dd className="mono">{peer.lighthouse_endpoint || '—'}</dd>
        <dt>{t('Сертификат до')}</dt>
        <dd>{formatDate(peer.valid_until)}</dd>
        <dt>{t('Автопродление')}</dt>
        <dd>{formatDate(peer.cert_renew_at)}</dd>
        <dt>Fingerprint</dt>
        <dd className="mono small break-all">{peer.cert_fingerprint || '—'}</dd>
      </dl>

      {peer.drift_detected ? (
        <div className="warn-box small">
          <strong>{t('Дрейф конфигурации')}</strong>
          {peer.drift_files && peer.drift_files.length > 0
            ? `: ${peer.drift_files.join(', ')}`
            : ''}
          {peer.last_drift_at ? ` · ${formatDate(peer.last_drift_at)}` : ''}
        </div>
      ) : null}

      <h4>{t('Политики ({count})', { count: peerPolicies.length })}</h4>
      {peerPolicies.length === 0 ? (
        <p className="muted">{t('Нет политик, затрагивающих этот peer.')}</p>
      ) : (
        <ul className="simple-list">
          {peerPolicies.map(({ policy, isSource, isDest }) => (
            <li key={policy.id}>
              <div className="policy-line">
                <strong>{policy.name}</strong>{' '}
                <span className={policy.enabled ? 'badge badge-ok' : 'badge badge-off'}>
                  {policy.enabled ? 'enabled' : 'disabled'}
                </span>
                <span className="badge">
                  {isSource && isDest
                    ? 'source + dest'
                    : isSource
                      ? 'source'
                      : 'dest'}
                </span>
              </div>
              <div className="muted small">
                {policy.source_group_id === null
                  ? 'any'
                  : groupNames.find((g) => g.id === policy.source_group_id)?.name ??
                    `#${policy.source_group_id}`}{' '}
                → {policyDestinationLabel(policy, groupNames, resources, resourceGroups, t)} ·{' '}
                {policy.proto} {policy.proto === 'icmp' ? '' : policy.ports.join(', ')}
              </div>
            </li>
          ))}
        </ul>
      )}

      <h4>{t('Ресурсы через peer ({count})', { count: gatewayResources.length })}</h4>
      {gatewayResources.length === 0 ? (
        <p className="muted">{t('Peer не является routing peer для ресурсов.')}</p>
      ) : (
        <ul className="simple-list">
          {gatewayResources.map((resource) => (
            <li key={resource.id}>
              <strong>{resource.name}</strong> · {resource.kind}{' '}
              <span className="mono">{resource.value}</span>
            </li>
          ))}
        </ul>
      )}

      <h4>{t('Маршруты через peer ({count})', { count: asGateway.length })}</h4>
      {asGateway.length === 0 ? (
        <p className="muted">{t('Peer не является gateway.')}</p>
      ) : (
        <ul className="simple-list">
          {asGateway.map((route) => (
            <li key={route.id}>
              <strong>{route.name}</strong> · {route.kind}{' '}
              <span className="mono">{route.kind === 'exit' ? '0.0.0.0/0' : route.cidr}</span>
              <div className="muted small">
                {t('Группы: {groups}', { groups: routeDistributionLabel(route, groupNames, t) })}
              </div>
            </li>
          ))}
        </ul>
      )}

      <h4>{t('Получает маршруты ({count})', { count: receiving.length })}</h4>
      {receiving.length === 0 ? (
        <p className="muted">{t('Маршруты этому peer\'у не раздаются.')}</p>
      ) : (
        <ul className="simple-list">
          {receiving.map((route) => (
            <li key={route.id}>
              <strong>{route.name}</strong> ·{' '}
              <span className="mono">{route.kind === 'exit' ? '0.0.0.0/0' : route.cidr}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
