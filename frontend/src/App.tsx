import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  Bell,
  BookOpenCheck,
  Boxes,
  BrainCircuit,
  ChartCandlestick,
  ChevronDown,
  CircleHelp,
  FlaskConical,
  LayoutDashboard,
  Menu,
  Radio,
  RadioTower,
  RefreshCw,
  Settings2,
  ShieldCheck,
  WalletCards,
} from 'lucide-react'
import { MarketChart } from './components/MarketChart'
import { api } from './services/api'
import type {
  Backtest,
  Candle,
  ChronologicalHoldout,
  DataQuality,
  Health,
  ResearchSignal,
  RollingEvaluation,
} from './types/api'
import './App.css'

const navigation = [
  { label: 'Overview', icon: LayoutDashboard, active: true },
  { label: 'Live market', icon: ChartCandlestick, active: false },
  { label: 'Market intelligence', icon: Activity, active: false },
  { label: 'Strategy research', icon: FlaskConical, active: false },
  { label: 'ML models', icon: BrainCircuit, active: false },
  { label: 'Research signals', icon: Radio, active: false },
  { label: 'Backtesting', icon: BarChart3, active: false },
  { label: 'Paper trading', icon: WalletCards, active: false },
  { label: 'Performance', icon: Boxes, active: false },
]

function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [candles, setCandles] = useState<Candle[]>([])
  const [quality, setQuality] = useState<DataQuality | null>(null)
  const [signal, setSignal] = useState<ResearchSignal | null>(null)
  const [backtest, setBacktest] = useState<Backtest | null>(null)
  const [backtestBusy, setBacktestBusy] = useState(false)
  const [holdout, setHoldout] = useState<ChronologicalHoldout | null>(null)
  const [holdoutBusy, setHoldoutBusy] = useState(false)
  const [rollingEvaluation, setRollingEvaluation] = useState<RollingEvaluation | null>(null)
  const [rollingEvaluationBusy, setRollingEvaluationBusy] = useState(false)
  const [researchInterval, setResearchInterval] = useState<'1m' | '1d'>('1m')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [menuOpen, setMenuOpen] = useState(false)

  const refresh = useCallback(async () => {
    setBusy(true)
    setError(null)
    try {
      const [nextHealth, nextCandles, nextQuality, nextSignal] = await Promise.all([
        api.health(),
        api.candles(),
        api.quality(),
        api.latestSignal(),
      ])
      setHealth(nextHealth)
      setCandles(nextCandles)
      setQuality(nextQuality)
      setSignal(nextSignal)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to reach the research API.')
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
    const timer = window.setInterval(() => void refresh(), 30_000)
    return () => window.clearInterval(timer)
  }, [refresh])

  const ingest = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.ingest(researchInterval, researchInterval === '1d' ? 720 : 500)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Market-data ingestion failed.')
      setBusy(false)
    }
  }

  const runResearchBacktest = async () => {
    setBacktestBusy(true)
    setError(null)
    try {
      setBacktest(await api.backtest(researchInterval))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Backtest failed.')
      setBacktest(null)
    } finally {
      setBacktestBusy(false)
    }
  }

  const runChronologicalHoldout = async () => {
    setHoldoutBusy(true)
    setError(null)
    try {
      setHoldout(await api.holdout(researchInterval))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Holdout evaluation failed.')
      setHoldout(null)
    } finally {
      setHoldoutBusy(false)
    }
  }

  const runRollingEvaluation = async () => {
    setRollingEvaluationBusy(true)
    setError(null)
    try {
      setRollingEvaluation(await api.rollingEvaluation(researchInterval))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Rolling evaluation failed.')
      setRollingEvaluation(null)
    } finally {
      setRollingEvaluationBusy(false)
    }
  }

  const latest = candles[candles.length - 1]
  const previous = candles[candles.length - 2]
  const change = latest && previous ? Number(latest.close) - Number(previous.close) : null
  const changePercent =
    latest && previous && Number(previous.close) !== 0
      ? (Number(latest.close) / Number(previous.close) - 1) * 100
      : null
  const providerEnabled =
    health?.market_data_provider === 'kraken_spot' && health.research_only
      ? true
      : health?.market_data.status === 'available' && health.license_confirmed
  const sourceStatus =
    !health
      ? 'CHECKING SOURCE'
      : health.market_data.status === 'available'
        ? 'SOURCE CONNECTED'
        : health.market_data.status === 'unavailable'
          ? 'SOURCE UNAVAILABLE'
          : health.market_data_provider === 'kraken_spot' && health.research_only
            ? 'RESEARCH MODE'
            : 'SOURCE BLOCKED'

  return (
    <div className="app-shell">
      <aside className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
        <a className="brand" href="/" aria-label="Mindmarket home">
          <span className="brand-mark"><ChartCandlestick size={20} /></span>
          <span className="brand-name">mindmarket<span>_ai</span></span>
        </a>

        <div className="workspace-switcher">
          <span className="workspace-avatar">M</span>
          <span className="workspace-copy"><strong>Research desk</strong><small>Personal workspace</small></span>
          <ChevronDown size={15} className="muted-icon" />
        </div>

        <div className="nav-section-label">WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          {navigation.map(({ label, icon: Icon, active }) => (
            <button
              aria-current={active ? 'page' : undefined}
              className={`nav-item ${active ? 'nav-item-active' : ''}`}
              disabled={!active}
              key={label}
              title={active ? label : `${label} — planned after Phase 1`}
              type="button"
            >
              <Icon size={17} strokeWidth={1.8} />
              <span>{label}</span>
              {!active && <span className="nav-soon">SOON</span>}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="phase-note">
            <div className="phase-note-icon"><ShieldCheck size={16} /></div>
            <div><strong>Research mode</strong><span>Paper only · no orders</span></div>
          </div>
          <button className="nav-item settings-link" type="button" disabled title="Settings — planned after Phase 1">
            <Settings2 size={17} strokeWidth={1.8} /><span>Settings</span>
          </button>
          <div className="user-profile">
            <div className="user-avatar">MF</div>
            <div className="workspace-copy"><strong>Researcher</strong><small>Local environment</small></div>
            <CircleHelp size={17} className="muted-icon" />
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button
            aria-label="Toggle navigation"
            className="mobile-menu icon-button"
            onClick={() => setMenuOpen((open) => !open)}
            type="button"
          >
            <Menu size={19} />
          </button>
          <div className="breadcrumb">Workspace <span>/</span> <strong>Overview</strong></div>
          <div className="topbar-actions">
            <span className="market-mode"><span className="mode-dot" /> SPOT RESEARCH</span>
            <button aria-label="Notifications" className="icon-button" disabled title="Notifications are not configured in Phase 1" type="button">
              <Bell size={17} />
            </button>
            <div className="topbar-divider" />
            <div className="exchange-chip"><span className="exchange-glyph">K</span> Kraken Spot <ChevronDown size={14} /></div>
          </div>
        </header>

        <div className="page-content">
          <section className="page-heading">
            <div>
              <div className="eyebrow"><span className="eyebrow-line" /> RESEARCH OVERVIEW</div>
              <h1>Market overview</h1>
              <p className="page-description">A clear view of your market data and research infrastructure.</p>
            </div>
            <button className="button button-secondary refresh-button" disabled={busy} onClick={() => void refresh()} type="button">
              <RefreshCw className={busy ? 'spin' : ''} size={15} /> Refresh data
            </button>
          </section>

          {error && (
            <div className="error-banner" role="alert">
              <span className="error-dot" />
              <span>{error}</span>
              <button onClick={() => setError(null)} type="button">Dismiss</button>
            </div>
          )}

          <section className="metric-grid" aria-label="Market summary">
            <article className="metric-card price-card">
              <div className="metric-heading"><span>BTC / USD</span><span className="metric-icon"><ChartCandlestick size={16} /></span></div>
              <div className="metric-value">{latest ? formatPrice(latest.close) : '—'}</div>
              <div className="metric-foot">
                {change !== null && changePercent !== null ? (
                  <span className={`price-change ${change >= 0 ? 'positive' : 'negative'}`}>
                    {change >= 0 ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
                    {change >= 0 ? '+' : ''}{changePercent.toFixed(2)}%
                  </span>
                ) : <span className="metric-unavailable">Waiting for BTC market data</span>}
                <span className="metric-caption">latest stored candle</span>
              </div>
            </article>
            <article className="metric-card">
              <div className="metric-heading"><span>LATEST SIGNAL</span><span className="metric-icon blue"><Activity size={16} /></span></div>
              <div className={`metric-value metric-signal metric-signal-${(signal?.direction ?? 'NO_TRADE').replace('_', '-').toLowerCase()}`}>
                {signal?.direction.replace('_', ' ') ?? 'NO TRADE'}
              </div>
              <div className="metric-foot"><span className="metric-unavailable">Experimental · unvalidated</span></div>
            </article>
            <article className="metric-card">
              <div className="metric-heading"><span>MARKET REGIME</span><span className="metric-icon violet"><FlaskConical size={16} /></span></div>
              <div className="metric-value metric-placeholder">—</div>
              <div className="metric-foot"><span className="metric-unavailable">Research module not configured</span></div>
            </article>
            <article className="metric-card">
              <div className="metric-heading"><span>DATA QUALITY</span><span className="metric-icon amber"><BookOpenCheck size={16} /></span></div>
              <div className="metric-value metric-value-small">
                {quality && quality.inspected_candles > 0
                  ? (quality.missing_intervals === 0 ? 'No gaps' : `${quality.missing_intervals} gaps`)
                  : '—'}
              </div>
              <div className="metric-foot">
                <span className={quality && quality.missing_intervals === 0 ? 'quality-good' : 'metric-unavailable'}>
                  {quality ? `${quality.inspected_candles} candles checked` : 'No stored candles to inspect'}
                </span>
              </div>
            </article>
          </section>

          <section className="content-grid">
            <article className="panel chart-panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title-row"><h2>BTC / USD</h2><span className="pair-pill">KRAKEN SPOT</span></div>
                  <p className="panel-subtitle">Bitcoin · US Dollar · {candles.length} candles loaded</p>
                </div>
                <div className="chart-controls">
                  <span className="timeframe-select">1m <ChevronDown size={13} /></span>
                  <span className="live-indicator"><span className="live-dot" /> {sourceStatus}</span>
                </div>
              </div>
              <div className="chart-price-line">
                <strong>{latest ? formatPrice(latest.close) : '—'}</strong>
                {change !== null && changePercent !== null && (
                  <span className={`price-change ${change >= 0 ? 'positive' : 'negative'}`}>
                    {change >= 0 ? '+' : ''}{formatPrice(change)} ({changePercent.toFixed(2)}%)
                  </span>
                )}
              </div>
              <div className="chart-wrap">
                {candles.length > 0 ? (
                  <MarketChart candles={candles} />
                ) : (
                  <div className="chart-empty">
                    <div className="chart-empty-icon"><Radio size={20} /></div>
                    <strong>No market data available</strong>
                    <span>Start the research API and connect to the configured public market-data source.</span>
                    {health?.market_data.detail && <span className="license-caption">{health.market_data.detail}</span>}
                  </div>
                )}
              </div>
              <div className="chart-legend"><span><i className="legend-candle" /> XBTUSD / Kraken</span><span>UTC · 1 minute</span></div>
            </article>

            <div className="side-panels">
              <article className="panel status-panel">
                <div className="panel-header compact">
                  <div><h2>System health</h2><p className="panel-subtitle">Core service availability</p></div>
                  <span className={`health-pill ${health?.status === 'healthy' ? 'health-ok' : 'health-warn'}`}>
                    <span className="health-dot" /> {health?.status ?? 'connecting'}
                  </span>
                </div>
                <div className="health-list">
                  <HealthRow label="Research API" state={error ? 'unavailable' : 'available'} detail={error ? 'Connection failed' : 'Connected'} />
                  <HealthRow label="Database" state={health?.database.status ?? 'unavailable'} detail={health?.database.detail ?? 'Checking connection'} />
                  <HealthRow label="Market data" state={health?.market_data.status ?? 'unavailable'} detail={health?.market_data.detail ?? 'Checking source'} />
                </div>
                {health && <div className="checked-at">Last checked {new Date(health.checked_at).toLocaleTimeString()}</div>}
              </article>

              <article className="panel setup-panel">
                <div className="setup-icon"><ShieldCheck size={17} /></div>
                <div className="setup-copy">
                  <h3>{providerEnabled ? 'Research source configured' : 'Data licensing required'}</h3>
                  <p>{health?.market_data.detail ?? 'Checking market-data source status.'}</p>
                  {providerEnabled && (
                    <button className="button button-primary ingest-button" disabled={busy} onClick={() => void ingest()} type="button">
                      <RefreshCw className={busy ? 'spin' : ''} size={14} /> Ingest latest {researchInterval} candles
                    </button>
                  )}
                  {!candles.length && <span className="setup-footnote">No data is generated or substituted.</span>}
                </div>
              </article>

              <article className="panel signal-panel">
                <div className="panel-header compact">
                  <div><h2>Latest research signal</h2><p className="panel-subtitle">EMA trend + 5-candle momentum</p></div>
                  <span className={`signal-pill signal-${(signal?.direction ?? 'NO_TRADE').replace('_', '-').toLowerCase()}`}>
                    {signal?.direction ?? 'NO TRADE'}
                  </span>
                </div>
                <p className="signal-reason">{signal?.reason ?? 'No signal evaluation available yet.'}</p>
                {signal?.entry_price && (
                  <div className="signal-entry">
                    <span>Reference close</span><strong>{formatPrice(signal.entry_price)}</strong>
                  </div>
                )}
                {signal?.evidence.momentum_pct !== undefined && (
                  <div className="signal-evidence">
                    <span>Trend spread <strong>{signal.evidence.trend_spread_pct}%</strong></span>
                    <span>5-bar momentum <strong>{signal.evidence.momentum_pct}%</strong></span>
                  </div>
                )}
                <div className="signal-disclaimer">
                  <RadioTower size={13} />
                  Experimental rule only; unvalidated. SELL means exit/avoid, not short.
                  No validated result or profit claim.
                </div>
                <label className="backtest-interval-control" htmlFor="backtest-interval">
                  Research timeframe
                  <select
                    id="backtest-interval"
                    onChange={(event) => {
                      setResearchInterval(event.target.value === '1d' ? '1d' : '1m')
                      setBacktest(null)
                      setHoldout(null)
                      setRollingEvaluation(null)
                    }}
                    value={researchInterval}
                  >
                    <option value="1m">1 minute · recent</option>
                    <option value="1d">1 day · historical</option>
                  </select>
                </label>
                <button
                  className="button button-secondary backtest-button"
                  disabled={backtestBusy}
                  onClick={() => void runResearchBacktest()}
                  type="button"
                >
                  <FlaskConical size={13} />
                  {backtestBusy ? 'Running…' : 'Run local backtest'}
                </button>
                <button
                  className="button button-secondary backtest-button"
                  disabled={holdoutBusy}
                  onClick={() => void runChronologicalHoldout()}
                  type="button"
                >
                  <FlaskConical size={13} />
                  {holdoutBusy ? 'Evaluating…' : 'Run 70/30 chronological holdout'}
                </button>
                <button
                  className="button button-secondary backtest-button"
                  disabled={rollingEvaluationBusy}
                  onClick={() => void runRollingEvaluation()}
                  type="button"
                >
                  <FlaskConical size={13} />
                  {rollingEvaluationBusy ? 'Evaluating…' : 'Run 5 chronological windows'}
                </button>
                {backtest && (
                  <div className="backtest-results">
                    <div className="backtest-title">
                      In-sample simulation · {backtest.interval} · {backtest.evaluation_candle_count} evaluated candles
                      ({backtest.warmup_candle_count} warmup)
                      {backtest.excluded_candles > 0 && ` · ${backtest.excluded_candles} earlier candles skipped at data gap`}
                      {' · '}{new Date(backtest.start_time).toLocaleDateString()}–{new Date(backtest.end_time).toLocaleDateString()}
                    </div>
                    <div className="backtest-metrics">
                      <span>Simulated return<strong className={backtest.total_return_pct >= 0 ? 'positive' : 'negative'}>{backtest.total_return_pct.toFixed(2)}%</strong></span>
                      <span>Buy & hold<strong className={backtest.buy_and_hold_return_pct >= 0 ? 'positive' : 'negative'}>{backtest.buy_and_hold_return_pct.toFixed(2)}%</strong></span>
                      <span>Max drawdown<strong className="negative">{backtest.max_drawdown_pct.toFixed(2)}%</strong></span>
                      <span>Trades / win rate<strong>{backtest.completed_trades} / {backtest.win_rate_pct.toFixed(1)}%</strong></span>
                      <span>Estimated fees<strong>{formatPrice(backtest.fees_paid)}</strong></span>
                      <span>Estimated slippage<strong>{formatPrice(backtest.slippage_paid)}</strong></span>
                    </div>
                    <div className="backtest-assumptions">
                      Assumed {backtest.fee_bps} bps fee and {backtest.slippage_bps} bps slippage per side.
                      Stored history only; this in-sample simulation is not validation or a forecast.
                    </div>
                  </div>
                )}
                {holdout && (
                  <div className="backtest-results">
                    <div className="backtest-title">
                      Chronological holdout · {holdout.interval} · {holdout.split_percent}% development / {100 - holdout.split_percent}% holdout
                      {holdout.excluded_candles > 0 && ` · ${holdout.excluded_candles} earlier candles skipped at data gap`}
                    </div>
                    <div className="holdout-segments">
                      {[
                        { label: 'Development', result: holdout.development },
                        { label: 'Holdout', result: holdout.holdout },
                      ].map(({ label, result }) => {
                        return (
                          <div className="holdout-segment" key={label}>
                            <strong>{label}</strong>
                            <span>{new Date(result.start_time).toLocaleDateString()}–{new Date(result.end_time).toLocaleDateString()}</span>
                            <span>Return <b className={result.total_return_pct >= 0 ? 'positive' : 'negative'}>{result.total_return_pct.toFixed(2)}%</b></span>
                            <span>Buy & hold <b>{result.buy_and_hold_return_pct.toFixed(2)}%</b></span>
                            <span>Trades <b>{result.completed_trades}</b></span>
                          </div>
                        )
                      })}
                    </div>
                    <div className="backtest-assumptions">{holdout.disclaimer}</div>
                  </div>
                )}
                {rollingEvaluation && (
                  <div className="backtest-results">
                    <div className="backtest-title">
                      Repeated chronological evaluation · {rollingEvaluation.interval} · {rollingEvaluation.total_candles} candles
                      {rollingEvaluation.excluded_candles > 0 && ` · ${rollingEvaluation.excluded_candles} earlier candles skipped at data gap`}
                    </div>
                    <div className="backtest-metrics">
                      <span>Mean window return<strong className={rollingEvaluation.mean_return_pct >= 0 ? 'positive' : 'negative'}>{rollingEvaluation.mean_return_pct.toFixed(2)}%</strong></span>
                      <span>Median window return<strong className={rollingEvaluation.median_return_pct >= 0 ? 'positive' : 'negative'}>{rollingEvaluation.median_return_pct.toFixed(2)}%</strong></span>
                      <span>Mean buy & hold<strong>{rollingEvaluation.mean_buy_and_hold_return_pct.toFixed(2)}%</strong></span>
                      <span>Positive windows<strong>{rollingEvaluation.positive_windows} / {rollingEvaluation.window_count}</strong></span>
                    </div>
                    <div className="rolling-windows">
                      {rollingEvaluation.windows.map((window, index) => (
                        <div className="rolling-window" key={`${window.start_time}-${index}`}>
                          <strong>Window {index + 1}</strong>
                          <span>{new Date(window.start_time).toLocaleDateString()}–{new Date(window.end_time).toLocaleDateString()}</span>
                          <b className={window.total_return_pct >= 0 ? 'positive' : 'negative'}>
                            {window.total_return_pct.toFixed(2)}%
                          </b>
                          <span>{window.completed_trades} trades</span>
                        </div>
                      ))}
                    </div>
                    <div className="backtest-assumptions">{rollingEvaluation.disclaimer}</div>
                  </div>
                )}
              </article>

              <article className="panel milestones-panel">
                <div className="panel-header compact">
                  <div><h2>Phase 1 progress</h2><p className="panel-subtitle">Data foundation</p></div>
                  <span className="progress-count">FOUNDATION</span>
                </div>
                <div className="milestone-row"><span className="milestone-check">✓</span><span>API and database foundation</span><span className="milestone-state complete">READY</span></div>
                <div className="milestone-row"><span className="milestone-pending" /><span>Commercial data rights</span><span className="milestone-state pending">UNCONFIRMED</span></div>
                <div className="milestone-row"><span className={health?.market_data.status === 'available' ? 'milestone-check' : 'milestone-pending'}>{health?.market_data.status === 'available' ? '✓' : ''}</span><span>Live data connectivity</span><span className={`milestone-state ${health?.market_data.status === 'available' ? 'complete' : 'pending'}`}>{health?.market_data.status === 'available' ? 'CONNECTED' : 'WAITING'}</span></div>
                <div className="milestone-row"><span className="milestone-check">✓</span><span>Experimental signal baseline</span><span className="milestone-state complete">UNVALIDATED</span></div>
              </article>
            </div>
          </section>

          <footer className="page-footer">
            <span><ShieldCheck size={14} /> Research environment · no real-money execution</span>
            <span><span className="footer-dot" /> {health?.market_data.status === 'available' ? 'All configured systems operational' : 'Awaiting live market data'}</span>
          </footer>
        </div>
      </main>
    </div>
  )
}

function HealthRow({ label, state, detail }: { label: string; state: string; detail: string }) {
  const available = state === 'available'
  return (
    <div className="health-row">
      <span className={`service-icon ${available ? 'service-ok' : 'service-warn'}`}><span /></span>
      <span className="health-copy"><strong>{label}</strong><small>{detail}</small></span>
      <span className={`service-state ${available ? 'state-ok' : 'state-warn'}`}>{state}</span>
    </div>
  )
}

function formatPrice(value: string | number) {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(value))
}

export default App
