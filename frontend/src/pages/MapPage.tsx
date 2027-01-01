import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type WheelEvent as ReactWheelEvent } from 'react'
import { Link, useLocation, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { Group, Peer, Policy, PolicyPreview, PolicyPreviewLink, Resource, ResourceGroup, Route } from '../types'
import type { LayoutContext } from '../layout'
import {
  ErrorBox,
  Loading,
  NoNetwork,
  agentStateLabel,
  hostStateLabel,
  useAsync,
} from '../components/ui'
import { PeerCardContent } from '../components/PeerCard'
import { useI18n } from '../i18n'

interface Point {
  x: number
  y: number
}

interface MapData {
  peers: Peer[]
  groups: Group[]
  policies: Policy[]
  routes: Route[]
  resources: Resource[]
  resourceGroups: ResourceGroup[]
}

interface DragState {
  kind: 'node' | 'pan'
  pointerId: number
  startClientX: number
  startClientY: number
  startPoint: Point
  startView: { x: number; y: number; k: number }
  nodeId?: number
  moved: boolean
}

const NODE_W = 220
const NODE_H = 76
const RES_W = 212
const RES_H = 58
const ROUTE_W = 212
const ROUTE_H = 58
const MAP_W = 1120

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value))
}

function truncate(text: string, max: number) {
  if (text.length <= max) return text
  return text.slice(0, max - 1) + '…'
}

function initials(name: string) {
  const cleaned = name.replace(/[^a-zA-Zа-яА-Я0-9]+/g, ' ').trim()
  if (!cleaned) return '?'
  const parts = cleaned.split(/\s+/)
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase()
  return cleaned.slice(0, 2).toUpperCase()
}

function rectEdge(from: Point, to: Point, halfW: number, halfH: number): Point {
  const dx = to.x - from.x
  const dy = to.y - from.y
  if (dx === 0 && dy === 0) return from
  const tx = dx === 0 ? Number.POSITIVE_INFINITY : halfW / Math.abs(dx)
  const ty = dy === 0 ? Number.POSITIVE_INFINITY : halfH / Math.abs(dy)
  const t = Math.min(tx, ty)
  return { x: from.x + dx * t, y: from.y + dy * t }
}

function curvePath(from: Point, to: Point, side = 1, labelT = 0.5) {
  const dx = to.x - from.x
  const dy = to.y - from.y
  const len = Math.hypot(dx, dy) || 1
  const nx = -dy / len
  const ny = dx / len
  const offset = clamp(len * 0.1, 22, 52) * side
  const c1x = from.x + dx * 0.33 + nx * offset
  const c1y = from.y + dy * 0.33 + ny * offset
  const c2x = from.x + dx * 0.67 + nx * offset
  const c2y = from.y + dy * 0.67 + ny * offset
  const t = labelT
  const omt = 1 - t
  const lx =
    omt * omt * omt * from.x +
    3 * omt * omt * t * c1x +
    3 * omt * t * t * c2x +
    t * t * t * to.x
  const ly =
    omt * omt * omt * from.y +
    3 * omt * omt * t * c1y +
    3 * omt * t * t * c2y +
    t * t * t * to.y
  return {
    d: `M ${from.x} ${from.y} C ${c1x} ${c1y} ${c2x} ${c2y} ${to.x} ${to.y}`,
    lx,
    ly,
  }
}

function peerRoleClass(peer: Peer) {
  if (peer.is_lighthouse) return 'node-lighthouse'
  if (peer.is_relay) return 'node-relay'
  return 'node-peer'
}

export default function MapPage() {
  const { network } = useOutletContext<LayoutContext>()
  const location = useLocation()
  const { t } = useI18n()
  const incomingPreview =
    (location.state as { policyPreview?: PolicyPreview } | null)?.policyPreview ?? null
  const { data, error, loading, reload } = useAsync<MapData | null>(
    async () => {
      if (!network) return null
      const [peers, groups, policies, routes, resources, resourceGroups] =
        await Promise.all([
          api.listPeers(network.id),
          api.listGroups(network.id),
          api.listPolicies(network.id),
          api.listRoutes(network.id),
          api.listResources(network.id),
          api.listResourceGroups(network.id),
        ])
      return {
        peers: peers.items,
        groups: groups.items,
        policies: policies.items,
        routes: routes.items,
        resources: resources.items,
        resourceGroups: resourceGroups.items,
      }
    },
    [network?.id],
  )
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [showPolicies, setShowPolicies] = useState(true)
  const [showRoutes, setShowRoutes] = useState(true)
  const [showResources, setShowResources] = useState(true)
  const [showDiscovery, setShowDiscovery] = useState(true)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [showLegend, setShowLegend] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [preview, setPreview] = useState<PolicyPreview | null>(incomingPreview)
  const filtersRef = useRef<HTMLDivElement | null>(null)
  const searchRef = useRef<HTMLInputElement | null>(null)
  const [selectedEdge, setSelectedEdge] = useState<{
    id: string
    from: string
    to: string
    labels: string[]
  } | null>(null)
  const [view, setView] = useState({ x: 0, y: 0, k: 1 })
  const [overrides, setOverrides] = useState<Record<number, Point>>({})
  const svgRef = useRef<SVGSVGElement | null>(null)
  const dragRef = useRef<DragState | null>(null)
  const suppressClickRef = useRef(false)

  useEffect(() => {
    setView({ x: 0, y: 0, k: 1 })
    setOverrides({})
    setSelectedId(null)
    setSelectedEdge(null)
    setSearchQuery('')
    setPreview(null)
  }, [network?.id])

  useEffect(() => {
    if (incomingPreview) setPreview(incomingPreview)
  }, [incomingPreview])

  useEffect(() => {
    if (!filtersOpen) return
    const onPointerDown = (event: PointerEvent) => {
      if (filtersRef.current && !filtersRef.current.contains(event.target as Node)) {
        setFiltersOpen(false)
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [filtersOpen])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      if (filtersOpen) setFiltersOpen(false)
      if (selectedId !== null) setSelectedId(null)
      if (selectedEdge !== null) setSelectedEdge(null)
      if (preview !== null) setPreview(null)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [filtersOpen, selectedId, selectedEdge, preview])

  const map = useMemo(() => {
    if (!data) return null
    const activePeers = data.peers.filter((p) => p.status !== 'revoked')
    const lighthouses = activePeers.filter((p) => p.is_lighthouse)
    const others = activePeers.filter((p) => !p.is_lighthouse)
    const width = MAP_W
    const positions = new Map<number, Point>()

    const placeRow = (items: { id: number }[], y: number, cols: number, map: Map<number, Point>) => {
      items.forEach((item, i) => {
        map.set(item.id, {
          x: ((i % cols) + 0.5) * (width / cols),
          y: y + Math.floor(i / cols) * 150,
        })
      })
    }

    const lhCols = Math.max(1, lighthouses.length)
    placeRow(lighthouses, 90, lhCols, positions)
    const peerStartY = lighthouses.length > 0 ? 255 : 100
    const peerCols = Math.min(4, Math.max(1, others.length))
    placeRow(others, peerStartY, peerCols, positions)

    const peerRows = Math.ceil(others.length / peerCols)
    const peerBottom = others.length
      ? peerStartY + (peerRows - 1) * 150 + NODE_H / 2
      : lighthouses.length
        ? 90 + NODE_H / 2
        : 70

    const resourcePositions = new Map<number, Point>()
    const resCols = Math.min(4, Math.max(1, data.resources.length))
    const resStartY = peerBottom + 105
    if (data.resources.length > 0) placeRow(data.resources, resStartY, resCols, resourcePositions)
    const resRows = Math.ceil(data.resources.length / resCols)
    const resBottom = data.resources.length
      ? resStartY + (resRows - 1) * 100 + RES_H / 2
      : peerBottom

    const routePositions = new Map<number, Point>()
    const routeCols = Math.min(4, Math.max(1, data.routes.length))
    const routeStartY = resBottom + (data.resources.length ? 105 : 95)
    if (data.routes.length > 0) placeRow(data.routes, routeStartY, routeCols, routePositions)
    const routeRows = Math.ceil(data.routes.length / routeCols)
    const routeBottom = data.routes.length
      ? routeStartY + (routeRows - 1) * 100 + ROUTE_H / 2
      : resBottom

    const height = Math.max(400, routeBottom + 70)

    const policyEdges = new Map<string, { from: Peer; to: Peer; labels: string[] }>()
    const resourcePolicyEdges = new Map<
      string,
      { from: Peer; to: Resource; labels: string[] }
    >()
    if (showPolicies && showResources) {
      for (const policy of data.policies) {
        if (!policy.enabled) continue
        if (policy.destination_type === 'peer_group') continue
        const targets =
          policy.destination_type === 'resource'
            ? data.resources.filter((r) => r.id === policy.resource_id && r.enabled)
            : data.resources.filter(
                (r) =>
                  r.enabled &&
                  r.resource_group_ids.includes(policy.resource_group_id ?? -1),
              )
        const sources = activePeers.filter(
          (peer) =>
            policy.source_group_id === null ||
            peer.group_ids.includes(policy.source_group_id),
        )
        const label = `${policy.name} (${policy.proto}${
          policy.proto === 'tcp' || policy.proto === 'udp'
            ? ' ' + policy.ports.join(',')
            : ''
        })`
        for (const source of sources) {
          for (const target of targets) {
            if (source.id === target.via_peer_id) continue
            const key = `${source.id}->res${target.id}`
            const existing = resourcePolicyEdges.get(key)
            if (existing) existing.labels.push(label)
            else resourcePolicyEdges.set(key, { from: source, to: target, labels: [label] })
          }
        }
      }
    }
    if (showPolicies) {
      for (const policy of data.policies) {
        if (!policy.enabled || policy.destination_type !== 'peer_group') continue
        const sources = activePeers.filter(
          (peer) => policy.source_group_id === null || peer.group_ids.includes(policy.source_group_id),
        )
        const dests = activePeers.filter(
          (peer) => policy.dest_group_id === null || peer.group_ids.includes(policy.dest_group_id),
        )
        const label = `${policy.name} (${policy.proto}${
          policy.proto === 'tcp' || policy.proto === 'udp'
            ? ' ' + policy.ports.join(',')
            : ''
        })`
        for (const source of sources) {
          for (const dest of dests) {
            if (source.id === dest.id) continue
            const key = `${source.id}->${dest.id}`
            const existing = policyEdges.get(key)
            if (existing) existing.labels.push(label)
            else policyEdges.set(key, { from: source, to: dest, labels: [label] })
          }
        }
      }
    }

    return {
      activePeers,
      lighthouses,
      others,
      positions,
      routePositions,
      resourcePositions,
      width,
      height,
      policyEdges,
      resourcePolicyEdges,
    }
  }, [data, showPolicies, showResources])

  const effectivePositions = useMemo(() => {
    const merged = new Map<number, Point>(map?.positions ?? [])
    for (const [key, point] of Object.entries(overrides)) {
      merged.set(Number(key), point)
    }
    return merged
  }, [map, overrides])

  useEffect(() => {
    const svg = svgRef.current
    if (!svg || !map) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const ctm = svg.getScreenCTM()
      if (!ctm) return
      const pt = svg.createSVGPoint()
      pt.x = e.clientX
      pt.y = e.clientY
      const local = pt.matrixTransform(ctm.inverse())
      setView((prev) => {
        const nextK = clamp(prev.k * (e.deltaY < 0 ? 1.12 : 1 / 1.12), 0.45, 2.6)
        if (nextK === prev.k) return prev
        const cx = (local.x - prev.x) / prev.k
        const cy = (local.y - prev.y) / prev.k
        return { x: local.x - cx * nextK, y: local.y - cy * nextK, k: nextK }
      })
    }
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  }, [map])

  const zoomBy = (factor: number) => {
    if (!map) return
    setView((prev) => {
      const nextK = clamp(prev.k * factor, 0.45, 2.6)
      const cx = map.width / 2
      const cy = map.height / 2
      const px = (cx - prev.x) / prev.k
      const py = (cy - prev.y) / prev.k
      return { x: cx - px * nextK, y: cy - py * nextK, k: nextK }
    })
  }

  const resetView = () => {
    setView({ x: 0, y: 0, k: 1 })
    setOverrides({})
    setSelectedEdge(null)
  }

  function startNodeDrag(peerId: number, e: ReactPointerEvent<SVGGElement>) {
    if (e.button !== 0) return
    e.stopPropagation()
    const svg = svgRef.current
    const pos = effectivePositions.get(peerId)
    if (!svg || !pos) return
    try {
      svg.setPointerCapture(e.pointerId)
    } catch {
      /* pointer capture is best-effort */
    }
    dragRef.current = {
      kind: 'node',
      pointerId: e.pointerId,
      nodeId: peerId,
      startClientX: e.clientX,
      startClientY: e.clientY,
      startPoint: pos,
      startView: view,
      moved: false,
    }
  }

  function onSvgPointerDown(e: ReactPointerEvent<SVGSVGElement>) {
    if (e.button !== 0) return
    const target = e.target as Element
    if (target.closest('.map-node-card, .map-edge-interactive')) return
    const svg = svgRef.current
    if (!svg) return
    try {
      svg.setPointerCapture(e.pointerId)
    } catch {
      /* ignore */
    }
    dragRef.current = {
      kind: 'pan',
      pointerId: e.pointerId,
      startClientX: e.clientX,
      startClientY: e.clientY,
      startPoint: { x: 0, y: 0 },
      startView: view,
      moved: false,
    }
  }

  function onSvgPointerMove(e: ReactPointerEvent<SVGSVGElement>) {
    const drag = dragRef.current
    if (!drag || drag.pointerId !== e.pointerId) return
    const svg = svgRef.current
    if (!svg || !map) return
    const rect = svg.getBoundingClientRect()
    if (!rect.width) return
    const dxPx = e.clientX - drag.startClientX
    const dyPx = e.clientY - drag.startClientY
    if (Math.abs(dxPx) + Math.abs(dyPx) > 3) drag.moved = true
    const viewScale = map.width / rect.width
    if (drag.kind === 'pan') {
      setView({
        k: drag.startView.k,
        x: drag.startView.x + dxPx * viewScale,
        y: drag.startView.y + dyPx * viewScale,
      })
    } else if (drag.nodeId !== undefined) {
      const contentScale = viewScale / drag.startView.k
      const point = {
        x: drag.startPoint.x + dxPx * contentScale,
        y: drag.startPoint.y + dyPx * contentScale,
      }
      const id = drag.nodeId
      setOverrides((prev) => ({ ...prev, [id]: point }))
    }
  }

  function onSvgPointerUp(e: ReactPointerEvent<SVGSVGElement>) {
    const drag = dragRef.current
    if (!drag || drag.pointerId !== e.pointerId) return
    dragRef.current = null
    if (drag.moved) {
      suppressClickRef.current = true
      window.setTimeout(() => {
        suppressClickRef.current = false
      }, 80)
      return
    }
    if (drag.kind === 'pan') {
      setSelectedId(null)
      setSelectedEdge(null)
      setPreview(null)
    } else if (drag.nodeId !== undefined) {
      setSelectedEdge(null)
      setPreview(null)
      setSelectedId(drag.nodeId)
    }
  }

  function handleNodeClick(peerId: number) {
    if (suppressClickRef.current) {
      suppressClickRef.current = false
      return
    }
    setSelectedEdge(null)
    setPreview(null)
    setSelectedId(peerId)
  }

  if (!network) return <NoNetwork />

  const selectedPeer = data?.peers.find((p) => p.id === selectedId) ?? null
  const peerById = new Map((map?.activePeers ?? []).map((peer) => [peer.id, peer]))
  const agentActive = (peer: Peer | undefined) =>
    Boolean(peer) && (peer!.agent_state ?? peer!.presence) === 'active'
  const hostReachable = (peer: Peer | undefined) =>
    Boolean(peer) &&
    (peer!.host_state === 'reachable' ||
      (peer!.is_lighthouse && peer!.host_state === 'unknown' && agentActive(peer)))
  const policyEdgeStatus = (fromId: number, toId?: number | null) => {
    const from = peerById.get(fromId)
    const to = toId != null ? peerById.get(toId) : undefined
    if (!from) return 'unknown'
    if (from.host_state === 'unreachable' || (to && to.host_state === 'unreachable')) {
      return 'unconfirmed'
    }
    if (!agentActive(from) || (to && !agentActive(to))) return 'unconfirmed'
    if (to) {
      return hostReachable(from) && hostReachable(to) ? 'confirmed' : 'unknown'
    }
    return hostReachable(from) ? 'confirmed' : 'unknown'
  }
  const onlineCount =
    map?.activePeers.filter((peer) => (peer.agent_state ?? peer.presence) === 'active').length ?? 0
  const hostReachableCount =
    map?.activePeers.filter((peer) => peer.host_state === 'reachable').length ?? 0
  const enabledPolicies = data?.policies.filter((p) => p.enabled).length ?? 0
  const normalizedQuery = searchQuery.trim().toLowerCase()
  const searchMatches = useMemo(() => {
    if (!map || !normalizedQuery) return []
    return map.activePeers.filter((peer) => {
      return (
        peer.name.toLowerCase().includes(normalizedQuery) ||
        peer.ip.includes(normalizedQuery) ||
        (peer.dns_name ?? '').toLowerCase().includes(normalizedQuery) ||
        (peer.hostname ?? '').toLowerCase().includes(normalizedQuery)
      )
    })
  }, [map, normalizedQuery])
  const searchMatchIds = useMemo(
    () => new Set(searchMatches.map((peer) => peer.id)),
    [searchMatches],
  )
  const affectedPeerIds = useMemo(
    () => new Set((preview?.affected_peers ?? []).map((peer) => peer.id)),
    [preview],
  )

  function focusPeer(peerId: number) {
    if (!map) return
    const pos = effectivePositions.get(peerId)
    if (!pos) return
    const k = clamp(Math.max(view.k, 1.15), 0.45, 2.6)
    setView({
      k,
      x: map.width / 2 - pos.x * k,
      y: map.height / 2 - pos.y * k,
    })
    setSelectedEdge(null)
    setPreview(null)
    setSelectedId(peerId)
    setSearchQuery('')
    setFiltersOpen(false)
    searchRef.current?.blur()
  }

  function previewLinkPoints(link: PolicyPreviewLink): { start: Point; end: Point } | null {
    if (!map) return null
    const from = effectivePositions.get(link.source_peer_id)
    const isRes = link.target_type === 'resource'
    const to = isRes
      ? map.resourcePositions.get(link.target_id)
      : effectivePositions.get(link.target_id)
    if (!from || !to) return null
    const start = rectEdge(from, to, NODE_W / 2 + 4, NODE_H / 2 + 4)
    const end = rectEdge(
      to,
      from,
      (isRes ? RES_W : NODE_W) / 2 + 8,
      (isRes ? RES_H : NODE_H) / 2 + 8,
    )
    return { start, end }
  }

  const previewModeLabel = preview
    ? preview.mode === 'create'
      ? t('Создание политики')
      : preview.mode === 'update'
        ? t('Изменение политики')
        : t('Удаление политики')
    : ''

  const edgeState = (a: number, b: number) => {
    if (selectedId === null) return ''
    return selectedId === a || selectedId === b ? ' highlighted' : ' dimmed'
  }

  return (
    <div className="page map-page">
      <div className="page-head">
        <div>
          <h1>{t('Карта сети')}</h1>
          <p className="muted">
            {t('Настроенный доступ и маршруты (не замер живого трафика). Клик по узлу открывает карточку.')}
          </p>
        </div>
        <div className="head-actions">
          <button className="btn" onClick={() => void reload()}>
            {t('Обновить')}
          </button>
        </div>
      </div>
      <ErrorBox error={error} />

      {loading && !data ? (
        <Loading />
      ) : data && map ? (
        <div className="map-stage card">
            {map.activePeers.length === 0 ? (
              <div className="empty-state">
                <h2>{t("В сети пока нет peer'ов")}</h2>
                <p>{t('Подключите первый peer через «Ключи установки» — он появится на карте.')}</p>
              </div>
            ) : (
              <>
                <div className="map-left-rail">
                  <div className="map-overlay-panel" ref={filtersRef}>
                    <div className="map-overlay-top">
                      <button
                        className="map-filters-toggle"
                        type="button"
                        aria-expanded={filtersOpen}
                        onClick={() => setFiltersOpen((open) => !open)}
                      >
                        <span>{t('Фильтры')}</span>
                        <span aria-hidden="true">{filtersOpen ? '▴' : '▾'}</span>
                      </button>
                      <div className="map-search-wrap">
                        <input
                          ref={searchRef}
                          type="search"
                          className="map-peer-search"
                          aria-label={t('Поиск peer на карте')}
                          placeholder={t('Найти peer по имени или IP')}
                          value={searchQuery}
                          onChange={(e) => setSearchQuery(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' && searchMatches[0]) {
                              e.preventDefault()
                              focusPeer(searchMatches[0].id)
                            } else if (e.key === 'Escape') {
                              e.stopPropagation()
                              if (searchQuery) setSearchQuery('')
                              else e.currentTarget.blur()
                            }
                          }}
                        />
                        {normalizedQuery ? (
                          <div className="map-search-results" role="listbox" aria-label={t('Результаты поиска peer')}>
                            {searchMatches.length > 0 ? (
                              searchMatches.slice(0, 8).map((peer) => (
                                <button
                                  key={peer.id}
                                  type="button"
                                  role="option"
                                  aria-selected={false}
                                  className="map-search-result"
                                  onClick={() => focusPeer(peer.id)}
                                >
                                  <strong>{peer.name}</strong>
                                  <span className="mono muted small">{peer.ip}</span>
                                </button>
                              ))
                            ) : (
                              <div className="map-search-empty muted small">{t('Peer не найден')}</div>
                            )}
                          </div>
                        ) : null}
                      </div>
                    </div>
                    {filtersOpen ? (
                      <div className="map-filters-dropdown">
                        <div className="map-filter-group">
                          <label className="map-chip-toggle">
                            <input
                              type="checkbox"
                              checked={showDiscovery}
                              onChange={(e) => setShowDiscovery(e.target.checked)}
                            />
                            {t('Связи discovery')}
                          </label>
                          <label className="map-chip-toggle">
                            <input
                              type="checkbox"
                              checked={showPolicies}
                              onChange={(e) => setShowPolicies(e.target.checked)}
                            />
                            {t('Политики')}
                          </label>
                          <label className="map-chip-toggle">
                            <input
                              type="checkbox"
                              checked={showResources}
                              onChange={(e) => setShowResources(e.target.checked)}
                            />
                            {t('Ресурсы')}
                          </label>
                          <label className="map-chip-toggle">
                            <input
                              type="checkbox"
                              checked={showRoutes}
                              onChange={(e) => setShowRoutes(e.target.checked)}
                            />
                            {t('Exit-узлы')}
                          </label>
                          <label className="map-chip-toggle">
                            <input
                              type="checkbox"
                              checked={showLegend}
                              onChange={(e) => setShowLegend(e.target.checked)}
                            />
                            {t('Легенда')}
                          </label>
                        </div>
                      </div>
                    ) : null}
                  </div>
                  {showLegend ? (
                    <aside className="map-legend-panel" aria-label={t('Легенда')}>
                      <span className="map-legend-row">
                        <span className="legend-dot dot-peer" /> Peer
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-dot dot-lighthouse" /> Lighthouse
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-dot dot-relay" /> Relay
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-item legend-dash" /> Discovery
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-status">
                          <span className="legend-ring legend-ring-active" />
                          <span className="legend-core legend-core-reachable" />
                        </span>
                        {t('Агент активен · Nebula доступна')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-status">
                          <span className="legend-ring legend-ring-warn" />
                          <span className="legend-core legend-core-reachable" />
                        </span>
                        {t('Агент: деградация/простой')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-status">
                          <span className="legend-ring legend-ring-error" />
                          <span className="legend-core legend-core-reachable" />
                        </span>
                        {t('Агент: ошибка')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-status">
                          <span className="legend-ring legend-ring-offline" />
                          <span className="legend-core legend-core-unknown" />
                        </span>
                        {t('Агент офлайн')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-status">
                          <span className="legend-ring legend-ring-active" />
                          <span className="legend-core legend-core-unreachable" />
                        </span>
                        {t('Nebula недоступна')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-status">
                          <span className="legend-ring legend-ring-active" />
                          <span className="legend-core legend-core-unknown" />
                        </span>
                        {t('Nebula: нет данных')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-item legend-policy legend-policy-confirmed" /> {t('Политика подтверждена')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-item legend-policy legend-policy-unconfirmed" /> {t('Политика не подтверждена')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-item legend-policy legend-policy-unknown" /> {t('Политика без данных')}
                      </span>
                      <span className="map-legend-row">
                        <span className="legend-item legend-route" /> {t('Маршрут')}
                      </span>
                      <p className="map-legend-note muted small">
                        {t('Внешнее кольцо индикатора — статус агента, внутренний круг — доступность хоста в сети Nebula. Цвет и пунктир policy-рёбер показывают, подтверждена ли связность.')}
                      </p>
                    </aside>
                  ) : null}
                </div>

                <div className="map-summary">
                  <span className="map-stat">
                    <span className="legend-dot dot-online" />{' '}
                    {t('{online} агентов активно из {total}', {
                      online: onlineCount,
                      total: map.activePeers.length,
                    })}
                  </span>
                  <span className="map-stat">
                    <span className="legend-dot dot-host-ok" />{' '}
                    {t('{online} хостов доступно из {total}', {
                      online: hostReachableCount,
                      total: map.activePeers.length,
                    })}
                  </span>
                  <span className="map-stat">
                    <span className="legend-dot dot-lighthouse" /> {t('Lighthouse: {count}', { count: map.lighthouses.length })}
                  </span>
                  <span className="map-stat">
                    <span className="legend-dot dot-policy" />{' '}
                    {t('{count} политик', { count: enabledPolicies })}
                  </span>
                  <span className="map-stat">
                    <span className="legend-dot dot-route" />{' '}
                    {t('{resources} ресурсов, {routes} маршрутов', {
                      resources: data.resources.length,
                      routes: data.routes.length,
                    })}
                  </span>
                </div>
                <div className="map-tools">
                  <button className="map-tool-btn" type="button" onClick={() => zoomBy(1.2)} title={t('Приблизить')}>
                    +
                  </button>
                  <span className="map-zoom-value">{Math.round(view.k * 100)}%</span>
                  <button className="map-tool-btn" type="button" onClick={() => zoomBy(1 / 1.2)} title={t('Отдалить')}>
                    −
                  </button>
                  <button className="map-tool-btn map-tool-reset" type="button" onClick={resetView} title={t('Сбросить вид и раскладку')}>
                    {t('Сброс')}
                  </button>
                </div>
                <svg
                  ref={svgRef}
                  viewBox={`0 0 ${map.width} ${map.height}`}
                  className="network-map"
                  role="img"
                  aria-label={t('Карта сети')}
                  onPointerDown={onSvgPointerDown}
                  onPointerMove={onSvgPointerMove}
                  onPointerUp={onSvgPointerUp}
                  onPointerCancel={onSvgPointerUp}
                >
                  <defs>
                    <marker
                      id="arrow-policy-confirmed"
                      markerWidth="8"
                      markerHeight="8"
                      refX="7"
                      refY="4"
                      orient="auto"
                    >
                      <path d="M0,0 L8,4 L0,8 Z" fill="#3b82f6" />
                    </marker>
                    <marker
                      id="arrow-policy-unconfirmed"
                      markerWidth="8"
                      markerHeight="8"
                      refX="7"
                      refY="4"
                      orient="auto"
                    >
                      <path d="M0,0 L8,4 L0,8 Z" fill="#ef4444" />
                    </marker>
                    <marker
                      id="arrow-policy-unknown"
                      markerWidth="8"
                      markerHeight="8"
                      refX="7"
                      refY="4"
                      orient="auto"
                    >
                      <path d="M0,0 L8,4 L0,8 Z" fill="#98a2b3" />
                    </marker>
                    <marker
                      id="arrow-route"
                      markerWidth="9"
                      markerHeight="9"
                      refX="8"
                      refY="4.5"
                      orient="auto"
                    >
                      <path d="M0,0 L9,4.5 L0,9 Z" fill="#d68910" />
                    </marker>
                    <marker
                      id="arrow-preview-add"
                      markerWidth="10"
                      markerHeight="10"
                      refX="8"
                      refY="4.5"
                      orient="auto"
                    >
                      <path d="M0,0 L9,4.5 L0,9 Z" fill="#15803d" />
                    </marker>
                    <marker
                      id="arrow-preview-remove"
                      markerWidth="10"
                      markerHeight="10"
                      refX="8"
                      refY="4.5"
                      orient="auto"
                    >
                      <path d="M0,0 L9,4.5 L0,9 Z" fill="#d92d20" />
                    </marker>
                    <filter id="node-shadow" x="-20%" y="-20%" width="140%" height="160%">
                      <feDropShadow dx="0" dy="3" stdDeviation="4" floodColor="#101828" floodOpacity="0.12" />
                    </filter>
                  </defs>

                  <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
                    {/* Discovery mesh: every non-lighthouse peer connects to lighthouses */}
                    {showDiscovery && map.lighthouses.length > 0
                      ? map.others.flatMap((peer) => {
                          const to = effectivePositions.get(peer.id)
                          if (!to) return []
                          return map.lighthouses.map((lh) => {
                            const from = effectivePositions.get(lh.id)
                            if (!from) return null
                            const start = rectEdge(from, to, NODE_W / 2 + 4, NODE_H / 2 + 4)
                            const end = rectEdge(to, from, NODE_W / 2 + 4, NODE_H / 2 + 4)
                            const state =
                              selectedId === null
                                ? ''
                                : selectedId === peer.id || selectedId === lh.id
                                  ? ' highlighted'
                                  : ' dimmed'
                            return (
                              <line
                                key={`disc-${lh.id}-${peer.id}`}
                                x1={start.x}
                                y1={start.y}
                                x2={end.x}
                                y2={end.y}
                                className={`edge-discovery${state}`}
                              />
                            )
                          })
                        })
                      : null}

                    {/* Peer-to-peer policy edges */}
                    {showPolicies
                      ? Array.from(map.policyEdges.values()).map((edge) => {
                          const from = effectivePositions.get(edge.from.id)
                          const to = effectivePositions.get(edge.to.id)
                          if (!from || !to) return null
                          const start = rectEdge(from, to, NODE_W / 2 + 4, NODE_H / 2 + 4)
                          const end = rectEdge(to, from, NODE_W / 2 + 9, NODE_H / 2 + 9)
                          const path = curvePath(start, end, 1, 0.5)
                          const availability = policyEdgeStatus(edge.from.id, edge.to.id)
                          const state = edgeState(edge.from.id, edge.to.id)
                          const edgeId = `pol-${edge.from.id}-${edge.to.id}`
                          const selectEdge = (event: { stopPropagation: () => void }) => {
                            if (suppressClickRef.current) {
                              suppressClickRef.current = false
                              return
                            }
                            event.stopPropagation()
                            setSelectedId(null)
                            setPreview(null)
                            setSelectedEdge({
                              id: edgeId,
                              from: edge.from.name,
                              to: edge.to.name,
                              labels: edge.labels,
                            })
                          }
                          const countWidth = edge.labels.length > 9 ? 28 : 22
                          return (
                            <g key={edgeId} className="map-edge-interactive">
                              <path
                                d={path.d}
                                className={`edge-policy edge-policy-${availability}${state}${selectedEdge?.id === edgeId ? ' edge-selected' : ''}`}
                                markerEnd={`url(#arrow-policy-${availability})`}
                                onClick={selectEdge}
                              >
                                <title>{edge.labels.join('\n')}</title>
                              </path>
                              <g
                                transform={`translate(${path.lx},${path.ly})`}
                                className="map-edge-count-group"
                                role="button"
                                tabIndex={0}
                                aria-label={`${t('Политики на связи')}: ${edge.labels.length}`}
                                onClick={selectEdge}
                                onKeyDown={(event) => {
                                  if (event.key === 'Enter' || event.key === ' ') {
                                    event.preventDefault()
                                    event.stopPropagation()
                                    selectEdge(event)
                                  }
                                }}
                              >
                              <rect
                                x={-countWidth / 2}
                                y={-10}
                                width={countWidth}
                                height={20}
                                rx={10}
                                className={`map-edge-count-bg map-edge-count-bg-${availability}`}
                              />
                              <text y={3.5} textAnchor="middle" className="map-edge-count-text">
                                {edge.labels.length}
                              </text>
                              <title>{edge.labels.join('\n')}</title>
                            </g>
                            </g>
                          )
                        })
                      : null}

                    {/* Peer-to-resource policy edges */}
                    {showPolicies && showResources
                      ? Array.from(map.resourcePolicyEdges.values()).map((edge) => {
                          const from = effectivePositions.get(edge.from.id)
                          const to = map.resourcePositions.get(edge.to.id)
                          if (!from || !to) return null
                          const start = rectEdge(from, to, NODE_W / 2 + 4, NODE_H / 2 + 4)
                          const end = rectEdge(to, from, RES_W / 2 + 8, RES_H / 2 + 8)
                          const path = curvePath(start, end, 1, 0.5)
                          const availability = policyEdgeStatus(edge.from.id, edge.to.via_peer_id)
                          const state = edgeState(edge.from.id, edge.to.via_peer_id)
                          const edgeId = `respol-${edge.from.id}-${edge.to.id}`
                          const selectEdge = (event: { stopPropagation: () => void }) => {
                            if (suppressClickRef.current) {
                              suppressClickRef.current = false
                              return
                            }
                            event.stopPropagation()
                            setSelectedId(null)
                            setPreview(null)
                            setSelectedEdge({
                              id: edgeId,
                              from: edge.from.name,
                              to: edge.to.name,
                              labels: edge.labels,
                            })
                          }
                          const countWidth = edge.labels.length > 9 ? 28 : 22
                          return (
                            <g key={edgeId} className="map-edge-interactive">
                              <path
                                d={path.d}
                                className={`edge-policy edge-policy-${availability}${state}${selectedEdge?.id === edgeId ? ' edge-selected' : ''}`}
                                markerEnd={`url(#arrow-policy-${availability})`}
                                onClick={selectEdge}
                              >
                                <title>{edge.labels.join('\n')}</title>
                              </path>
                              <g
                                transform={`translate(${path.lx},${path.ly})`}
                                className="map-edge-count-group"
                                role="button"
                                tabIndex={0}
                                aria-label={`${t('Политики на связи')}: ${edge.labels.length}`}
                                onClick={selectEdge}
                                onKeyDown={(event) => {
                                  if (event.key === 'Enter' || event.key === ' ') {
                                    event.preventDefault()
                                    event.stopPropagation()
                                    selectEdge(event)
                                  }
                                }}
                              >
                              <rect
                                x={-countWidth / 2}
                                y={-10}
                                width={countWidth}
                                height={20}
                                rx={10}
                                className={`map-edge-count-bg map-edge-count-bg-${availability}`}
                              />
                              <text y={3.5} textAnchor="middle" className="map-edge-count-text">
                                {edge.labels.length}
                              </text>
                              <title>{edge.labels.join('\n')}</title>
                            </g>
                            </g>
                          )
                        })
                      : null}

                    {/* Resource gateway associations */}
                    {showResources
                      ? data.resources.map((resource) => {
                          const from = effectivePositions.get(resource.via_peer_id)
                          const to = map.resourcePositions.get(resource.id)
                          if (!from || !to) return null
                          const start = rectEdge(from, to, NODE_W / 2 + 4, NODE_H / 2 + 4)
                          const end = rectEdge(to, from, RES_W / 2 + 4, RES_H / 2 + 6)
                          const state = selectedId === null ? '' : selectedId === resource.via_peer_id ? ' highlighted' : ' dimmed'
                          return (
                            <g key={`resource-edge-${resource.id}`}>
                              <line
                                x1={start.x}
                                y1={start.y}
                                x2={end.x}
                                y2={end.y}
                                className={`edge-route${state}`}
                                markerEnd="url(#arrow-route)"
                              />
                              <g
                                transform={`translate(${to.x},${to.y})`}
                                className={resource.enabled ? '' : 'node-disabled'}
                              >
                                <rect
                                  x={-RES_W / 2}
                                  y={-RES_H / 2}
                                  width={RES_W}
                                  height={RES_H}
                                  rx={14}
                                  className="map-resource-card"
                                >
                                  <title>
                                    {resource.name}: {resource.value}
                                  </title>
                                </rect>
                                <rect
                                  x={-RES_W / 2 + 12}
                                  y={-15}
                                  width={30}
                                  height={30}
                                  rx={8}
                                  className="map-card-icon map-card-icon-resource"
                                />
                                <path
                                  d={`M ${-RES_W / 2 + 19} -6 h16 M ${-RES_W / 2 + 19} 0 h16 M ${-RES_W / 2 + 19} 6 h16`}
                                  className="map-card-icon-line"
                                />
                                <text x={-RES_W / 2 + 52} y={-3} className="map-node-name">
                                  {truncate(resource.name, 17)}
                                </text>
                                <text x={-RES_W / 2 + 52} y={14} className="map-node-ip">
                                  {truncate(resource.value, 20)}
                                </text>
                              </g>
                            </g>
                          )
                        })
                      : null}

                    {/* Exit node / route associations */}
                    {showRoutes
                      ? data.routes.map((route) => {
                          const from = effectivePositions.get(route.via_peer_id)
                          const to = map.routePositions.get(route.id)
                          if (!from || !to) return null
                          const start = rectEdge(from, to, NODE_W / 2 + 4, NODE_H / 2 + 4)
                          const end = rectEdge(to, from, ROUTE_W / 2 + 4, ROUTE_H / 2 + 6)
                          const state = selectedId === null ? '' : selectedId === route.via_peer_id ? ' highlighted' : ' dimmed'
                          const label = route.kind === 'exit' ? 'exit 0.0.0.0/0' : route.cidr || route.kind
                          return (
                            <g key={`route-${route.id}`}>
                              <line
                                x1={start.x}
                                y1={start.y}
                                x2={end.x}
                                y2={end.y}
                                className={`edge-route${state}`}
                                markerEnd="url(#arrow-route)"
                              />
                              <g
                                transform={`translate(${to.x},${to.y})`}
                                className={route.enabled ? '' : 'node-disabled'}
                              >
                                <rect
                                  x={-ROUTE_W / 2}
                                  y={-ROUTE_H / 2}
                                  width={ROUTE_W}
                                  height={ROUTE_H}
                                  rx={14}
                                  className="map-route-card"
                                >
                                  <title>
                                    {route.name}: {label}
                                  </title>
                                </rect>
                                <rect
                                  x={-ROUTE_W / 2 + 12}
                                  y={-15}
                                  width={30}
                                  height={30}
                                  rx={8}
                                  className="map-card-icon map-card-icon-route"
                                />
                                <path
                                  d={`M ${-ROUTE_W / 2 + 20} 0 h12 M ${-ROUTE_W / 2 + 28} -6 l6 6 -6 6`}
                                  className="map-card-icon-line"
                                />
                                <text x={-ROUTE_W / 2 + 52} y={-3} className="map-node-name">
                                  {truncate(route.name, 17)}
                                </text>
                                <text x={-ROUTE_W / 2 + 52} y={14} className="map-node-ip">
                                  {truncate(label, 20)}
                                </text>
                              </g>
                            </g>
                          )
                        })
                      : null}

                    {/* Policy impact preview overlay */}
                    {preview ? (
                      <g className="map-preview-links" pointerEvents="none">
                        {preview.removed_links.slice(0, 2000).map((link, index) => {
                          const pts = previewLinkPoints(link)
                          if (!pts) return null
                          return (
                            <line
                              key={`prev-rm-${link.source_peer_id}-${link.target_type}-${link.target_id}-${index}`}
                              x1={pts.start.x}
                              y1={pts.start.y}
                              x2={pts.end.x}
                              y2={pts.end.y}
                              className="edge-preview edge-preview-removed"
                              markerEnd="url(#arrow-preview-remove)"
                            />
                          )
                        })}
                        {preview.added_links.slice(0, 2000).map((link, index) => {
                          const pts = previewLinkPoints(link)
                          if (!pts) return null
                          return (
                            <line
                              key={`prev-add-${link.source_peer_id}-${link.target_type}-${link.target_id}-${index}`}
                              x1={pts.start.x}
                              y1={pts.start.y}
                              x2={pts.end.x}
                              y2={pts.end.y}
                              className="edge-preview edge-preview-added"
                              markerEnd="url(#arrow-preview-add)"
                            />
                          )
                        })}
                      </g>
                    ) : null}

                    {/* Peer cards */}
                    {map.activePeers.map((peer) => {
                      const pos = effectivePositions.get(peer.id)
                      if (!pos) return null
                      const roleClass = peerRoleClass(peer)
                      const selected = selectedId === peer.id
                      const agentState = peer.agent_state ?? peer.presence
                      const hostState = peer.host_state ?? 'unknown'
                      const meta = peer.is_lighthouse
                        ? 'lighthouse'
                        : peer.is_relay
                          ? 'relay'
                          : peer.dns_name
                      return (
                        <g
                          key={peer.id}
                          transform={`translate(${pos.x},${pos.y})`}
                          className={`map-node map-node-card ${peer.status !== 'active' ? 'node-disabled' : ''} ${
                            selected ? 'node-selected' : ''
                          }${normalizedQuery && !searchMatchIds.has(peer.id) ? ' node-search-dim' : ''}${
                            normalizedQuery && searchMatchIds.has(peer.id) ? ' node-search-match' : ''
                          }${preview && affectedPeerIds.has(peer.id) ? ' node-preview-affected' : ''}`}
                          onPointerDown={(e) => startNodeDrag(peer.id, e)}
                          onClick={() => handleNodeClick(peer.id)}
                        >
                          <rect
                            x={-NODE_W / 2}
                            y={-NODE_H / 2}
                            width={NODE_W}
                            height={NODE_H}
                            rx={16}
                            className="map-card-bg"
                            filter="url(#node-shadow)"
                          />
                          <circle cx={-NODE_W / 2 + 33} cy={0} r={19} className={`map-avatar ${roleClass}`} />
                          <text
                            x={-NODE_W / 2 + 33}
                            y={4.5}
                            textAnchor="middle"
                            className="map-avatar-text"
                          >
                            {initials(peer.name)}
                          </text>
                          <text x={-NODE_W / 2 + 60} y={-12} className="map-node-name">
                            {truncate(peer.name, 17)}
                          </text>
                          <text x={-NODE_W / 2 + 60} y={6} className="map-node-ip">
                            {peer.ip}
                          </text>
                          <text x={-NODE_W / 2 + 60} y={23} className="map-node-meta">
                            {truncate(meta, 22)}
                          </text>
                          <g
                            transform={`translate(${NODE_W / 2 - 18} ${-NODE_H / 2 + 18})`}
                            className="node-status-indicator"
                          >
                            <circle r={9} className={`agent-ring agent-ring-${agentState}`} />
                            <circle r={4.2} className={`host-core host-${hostState}`} />
                          </g>
                          <title>
                            {peer.name} · {peer.ip}
                            {peer.is_lighthouse ? ' · lighthouse' : ''}
                            {peer.is_relay ? ' · relay' : ''}
                            {!peer.is_lighthouse && !peer.is_relay && peer.dns_name
                              ? ` · ${peer.dns_name}`
                              : ''}
                            {` · ${t('Агент')}: ${agentStateLabel(agentState, t)}`}
                            {` · ${t('Сеть Nebula')}: ${hostStateLabel(hostState, t)}`}{' '}
                            {peer.hostname ? `· ${peer.hostname}` : ''}
                          </title>
                        </g>
                      )
                    })}
                  </g>
                </svg>
              </>
            )}
          {preview ? (
            <aside className="map-popup map-preview-popup card" aria-label={previewModeLabel}>
              <div className="map-side-head">
                <h2>{previewModeLabel}</h2>
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => setPreview(null)}
                  aria-label={t('Закрыть предпросмотр')}
                >
                  ×
                </button>
              </div>
              <p className="small map-edge-pair">
                <strong>{preview.source_label}</strong> → <strong>{preview.destination_label}</strong>
              </p>
              <div className="preview-legend">
                <span>
                  <span className="preview-swatch preview-swatch-add" />
                  {t('Новые связи: {count}', { count: preview.added_links.length })}
                </span>
                <span>
                  <span className="preview-swatch preview-swatch-remove" />
                  {t('Удаляемые связи: {count}', { count: preview.removed_links.length })}
                </span>
              </div>
              <p className="muted small" style={{ margin: '8px 0' }}>
                {t('Затронуто peer: {count}. Связей после изменения: {total}.', {
                  count: preview.affected_peers.length,
                  total: preview.total_links_after,
                })}
              </p>
              {preview.added_links.length > 0 ? (
                <>
                  <h3 className="preview-list-title">{t('Добавятся')}</h3>
                  <ul className="simple-list preview-link-list">
                    {preview.added_links.slice(0, 20).map((link, index) => (
                      <li key={`pa-${link.source_peer_id}-${link.target_id}-${index}`} className="preview-added-text">
                        {link.source_peer_name} → {link.target_name}
                        {link.target_type === 'resource' ? ` (${t('ресурс')})` : ''}
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {preview.removed_links.length > 0 ? (
                <>
                  <h3 className="preview-list-title">{t('Исчезнут')}</h3>
                  <ul className="simple-list preview-link-list">
                    {preview.removed_links.slice(0, 20).map((link, index) => (
                      <li key={`pr-${link.source_peer_id}-${link.target_id}-${index}`} className="preview-removed-text">
                        {link.source_peer_name} → {link.target_name}
                        {link.target_type === 'resource' ? ` (${t('ресурс')})` : ''}
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {preview.added_links.length > 20 || preview.removed_links.length > 20 ? (
                <p className="muted small">{t('В списке показаны первые 20 связей каждого типа.')}</p>
              ) : null}
              {preview.added_links.length > 2000 || preview.removed_links.length > 2000 ? (
                <p className="muted small">
                  {t('На схеме рисуются первые 2000 связей каждого типа; полный список — в окне подтверждения.')}
                </p>
              ) : null}
              <div className="form-actions" style={{ marginTop: 12 }}>
                <Link className="btn btn-sm" to="/policies">
                  {t('Вернуться к политикам')}
                </Link>
              </div>
            </aside>
          ) : selectedEdge || selectedPeer ? (
          <aside className="map-popup card">
            {selectedEdge ? (
              <>
                <div className="map-side-head">
                  <h2>{t('Политики на связи')}</h2>
                  <button
                    className="icon-btn"
                    onClick={() => setSelectedEdge(null)}
                    aria-label={t('Закрыть')}
                  >
                    ×
                  </button>
                </div>
                <p className="muted small map-edge-pair">
                  {selectedEdge.from} → {selectedEdge.to}
                </p>
                <ul className="simple-list">
                  {selectedEdge.labels.map((label, index) => (
                    <li key={index}>{label}</li>
                  ))}
                </ul>
                <p className="muted small" style={{ marginBottom: 0 }}>
                  {t('Показано настроенное разрешение доступа. Фактический трафик по этой связи здесь не проверяется.')}
                </p>
              </>
            ) : selectedPeer ? (
              <>
                <div className="map-side-head">
                  <h2>{t("Карточка peer'а")}</h2>
                  <button className="icon-btn" onClick={() => setSelectedId(null)} aria-label={t('Закрыть карточку')}>
                    ×
                  </button>
                </div>
                <PeerCardContent
                  peer={selectedPeer}
                  groups={data.groups}
                  policies={data.policies}
                  routes={data.routes}
                  resources={data.resources}
                  resourceGroups={data.resourceGroups}
                  network={network}
                  compact
                />
              </>
            ) : null}
          </aside>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
