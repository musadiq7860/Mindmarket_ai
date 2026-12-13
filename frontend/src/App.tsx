import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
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
  FuturesSetup,
  Health,
  MarketTicker,
  PaperAccount,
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
  const lastSignalKey = useRef<string | null>(null)
  const tickerRequestInFlight = useRef(false)
  const futuresTickerRequestInFlight = useRef(false)
  const [health, setHealth] = useState<Health | null>(null)
  const [candles, setCandles] = useState<Candle[]>([])
  const [ticker, setTicker] = useState<MarketTicker | null>(null)
  const [tickerError, setTickerError] = useState<string | null>(null)
  const [futuresSetup, setFuturesSetup] = useState<FuturesSetup | null>(null)
  const [futuresTicker, setFuturesTicker] = useState<MarketTicker | null>(null)
  const [futuresError, setFuturesError] = useState<string | null>(null)
  const [futuresTickerError, setFuturesTickerError] = useState<string | null>(null)
  const [quality, setQuality] = useState<DataQuality | null>(null)
  const [signal, setSignal] = useState<ResearchSignal | null>(null)
  const [paperAccount, setPaperAccount] = useState<PaperAccount | null>(null)
  const [paperBuyBudget, setPaperBuyBudget] = useState('1000')
  const [paperResetBalance, setPaperResetBalance] = useState('10000')
  const [paperBusy, setPaperBusy] = useState(false)
  const [signalNotices, setSignalNotices] = useState<Array<{ id: string; direction: string; candleTime: string | null }>>([])
  const [notificationsOpen, setNotificationsOpen] = useState(false)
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
      const [nextHealth, nextCandles, nextQuality, nextSignal, nextPaperAccount] = await Promise.all([
        api.health(),
        api.candles(),
        api.quality(),
        api.latestSignal(),
        api.paperAccount(),
      ])
      setHealth(nextHealth)
      setCandles(nextCandles)
      setQuality(nextQuality)
      setSignal(nextSignal)
      setPaperAccount(nextPaperAccount)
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

  useEffect(() => {
    if (!signal) return
    const key = signal.direction
    if (lastSignalKey.current === null) {
      lastSignalKey.current = key
      return
    }
    if (lastSignalKey.current !== key) {
      lastSignalKey.current = key
      setSignalNotices((notices) => [
        { id: `${key}:${signal.candle_time ?? signal.generated_at}`, direction: signal.direction, candleTime: signal.candle_time },
        ...notices,
      ].slice(0, 20))
    }
  }, [signal])

  const refreshTicker = useCallback(async () => {
    if (tickerRequestInFlight.current) return
    tickerRequestInFlight.current = true
    try {
      setTicker(await api.ticker())
      setTickerError(null)
    } catch (reason) {
      setTickerError(reason instanceof Error ? reason.message : 'Live ticker is unavailable.')
    } finally {
      tickerRequestInFlight.current = false
    }
  }, [])

  useEffect(() => {
    void refreshTicker()
    const timer = window.setInterval(() => void refreshTicker(), 5_000)
    return () => window.clearInterval(timer)
  }, [refreshTicker])

  const refreshFuturesSetup = useCallback(async () => {
    try {
      setFuturesSetup(await api.latestFuturesSetup())
      setFuturesError(null)
    } catch (reason) {
      setFuturesSetup(null)
      setFuturesError(reason instanceof Error ? reason.message : 'Futures setup is unavailable.')
    }
  }, [])

  useEffect(() => {
    void refreshFuturesSetup()
    const timer = window.setInterval(() => void refreshFuturesSetup(), 30_000)
    return () => window.clearInterval(timer)
  }, [refreshFuturesSetup])

  const refreshFuturesTicker = useCallback(async () => {
    if (futuresTickerRequestInFlight.current) return
    futuresTickerRequestInFlight.current = true
    try {
      setFuturesTicker(await api.futuresTicker())
      setFuturesTickerError(null)
    } catch (reason) {
      setFuturesTicker(null)
      setFuturesTickerError(reason instanceof Error ? reason.message : 'Futures quote is unavailable.')
    } finally {
      futuresTickerRequestInFlight.current = false
    }
  }, [])

  useEffect(() => {
    if (!futuresSetup) return
    void refreshFuturesTicker()
    const timer = window.setInterval(() => void refreshFuturesTicker(), 5_000)
    return () => window.clearInterval(timer)
  }, [futuresSetup, refreshFuturesTicker])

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

  const paperBuy = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setPaperBusy(true)
    setError(null)
    try {
      const result = await api.paperBuy(paperBuyBudget)
      setPaperAccount(result.account)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Paper buy failed.')
    } finally {
      setPaperBusy(false)
    }
  }

  const paperSell = async () => {
    setPaperBusy(true)
    setError(null)
    try {
      const result = await api.paperSell()
      setPaperAccount(result.account)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Paper sell failed.')
    } finally {
      setPaperBusy(false)
    }
  }

  const resetPaperAccount = async () => {
    const confirmation = window.prompt(
      'Resetting erases the entire local paper-trade history. Type RESET_PAPER_ACCOUNT to confirm.',
    )
    if (confirmation === null) return
    if (confirmation !== 'RESET_PAPER_ACCOUNT') {
      setError('Paper account reset cancelled because the confirmation did not match.')
      return
    }
    setPaperBusy(true)
    setError(null)
    try {
      setPaperAccount(await api.resetPaperAccount(paperResetBalance))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Paper account reset failed.')
    } finally {
      setPaperBusy(false)
    }
  }

  const latest = candles[candles.length - 1]
  const previous = candles[candles.length - 2]
  const tickerFresh = ticker !== null && Date.now() - Date.parse(ticker.observed_at) <= 15_000
  const futuresTickerFresh = futuresTicker !== null
    && Date.now() - Date.parse(futuresTicker.observed_at) <= 15_000
  const displayPrice = tickerFresh ? ticker?.price : latest?.close
  const change = displayPrice && previous ? Number(displayPrice) - Number(previous.close) : null
  const changePercent =
    displayPrice && previous && Number(previous.close) !== 0
      ? (Number(displayPrice) / Number(previous.close) - 1) * 100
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
              onClick={label === 'Paper trading' ? () => document.getElementById('paper-trading')?.scrollIntoView({ behavior: 'smooth' }) : undefined}
              disabled={!active && label !== 'Paper trading'}
              key={label}
              title={active || label === 'Paper trading' ? label : `${label} — planned after Phase 1`}
              type="button"
            >
              <Icon size={17} strokeWidth={1.8} />
              <span>{label}</span>
              {!active && label !== 'Paper trading' && <span className="nav-soon">SOON</span>}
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
            <div className="notification-menu">
              <button
                aria-expanded={notificationsOpen}
                aria-label={`Signal notifications${signalNotices.length ? `, ${signalNotices.length} updates` : ''}`}
                className="icon-button notification-button"
                onClick={() => setNotificationsOpen((open) => !open)}
                title="Signal updates observed in this session"
                type="button"
              >
                <Bell size={17} />
                {signalNotices.length > 0 && <span className="notification-count">{signalNotices.length}</span>}
              </button>
              {notificationsOpen && (
                <div className="notification-popover">
                  <div className="notification-heading">
                    <strong>Signal updates</strong>
                    <span>Current session</span>
                  </div>
                  {signalNotices.length > 0 ? (
                    <ul>
                      {signalNotices.map((notice) => (
                        <li key={notice.id}>
                          <span className={`signal-pill signal-${notice.direction.replace('_', '-').toLowerCase()}`}>{notice.direction}</span>
                          <span>
                            Signal changed to experimental {notice.direction}
                            <small>{notice.candleTime ? new Date(notice.candleTime).toLocaleString() : 'No candle timestamp'}</small>
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : <p>No signal changes observed yet. The dashboard checks for updates every 30 seconds.</p>}
                  <div className="notification-foot">In-app notices only; no push or exchange alerts are sent.</div>
                </div>
              )}
            </div>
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
              <div className="metric-value">{displayPrice ? formatPrice(displayPrice) : '—'}</div>
              <div className="metric-foot">
                {change !== null && changePercent !== null ? (
                  <span className={`price-change ${change >= 0 ? 'positive' : 'negative'}`}>
                    {change >= 0 ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
                    {change >= 0 ? '+' : ''}{changePercent.toFixed(2)}%
                  </span>
                ) : <span className="metric-unavailable">Waiting for BTC market data</span>}
                <span className="metric-caption" title={tickerError ?? undefined}>
                  {tickerFresh && ticker ? `live exchange price · ${new Date(ticker.observed_at).toLocaleTimeString()}` : 'latest closed candle'}
                </span>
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
                  <span className={`live-indicator ${tickerFresh ? 'quote-live' : 'quote-stale'}`} title={tickerError ?? undefined}>
                    <span className="live-dot" /> {tickerFresh && ticker
                      ? `LIVE PRICE · ${new Date(ticker.observed_at).toLocaleTimeString()}`
                      : tickerError ? 'QUOTE DELAYED' : sourceStatus}
                  </span>
                </div>
              </div>
              <div className="chart-price-line">
                <strong>{displayPrice ? formatPrice(displayPrice) : '—'}</strong>
                {change !== null && changePercent !== null && (
                  <span className={`price-change ${change >= 0 ? 'positive' : 'negative'}`}>
                    {change >= 0 ? '+' : ''}{formatPrice(change)} ({changePercent.toFixed(2)}%)
                  </span>
                )}
              </div>
              <div className="chart-wrap">
                {candles.length > 0 ? (
                  <MarketChart candles={candles} livePrice={tickerFresh && ticker ? Number(ticker.price) : null} />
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

          <section aria-labelledby="futures-setup-title" className="panel futures-setup-panel">
            <div className="panel-header compact">
              <div>
                <h2 id="futures-setup-title">BTCUSDT perpetual research setup</h2>
                <p className="panel-subtitle">Binance USDⓈ-M · 5-minute candles · demo/research only</p>
              </div>
              <span className={`signal-pill signal-${(futuresSetup?.direction ?? 'NO_TRADE').toLowerCase()}`}>
                {futuresSetup?.direction ?? 'DATA GATE'}
              </span>
            </div>

            {futuresError ? (
              <div className="futures-gate-message" role="status">
                {futuresError}
                <span>The gate defaults to off. Review the provider terms before enabling futures market data in the backend .env.</span>
              </div>
            ) : futuresSetup ? (
              <>
                <div className="futures-quote">
                  <span>Latest futures price</span>
                  <strong>{futuresTickerFresh && futuresTicker
                    ? formatPrice(futuresTicker.price)
                    : futuresSetup.reference_price ? formatPrice(futuresSetup.reference_price) : '—'}</strong>
                  <small>{futuresTickerFresh && futuresTicker
                    ? `Live last trade · ${formatPktTime(futuresTicker.observed_at)} PKT`
                    : futuresTickerError ? 'Live futures quote delayed' : 'Latest closed 5m candle'}</small>
                </div>
                <div className="futures-signal-template">
                  <div><span>TRADE</span><strong>{futuresSetup.direction === 'NO_TRADE' ? 'NO TRADE' : `${futuresSetup.direction} SETUP`}</strong></div>
                  <div><span>TYPE</span><strong>{futuresSetup.setup_type}{futuresSetup.setup_type === 'DAY TRADE' ? ` · ${futuresSetup.interval}` : ''}</strong></div>
                  <div><span>AMOUNT</span><strong>Not calculated · demo sizing only</strong></div>
                  <div><span>LEVERAGE</span><strong>Not set or recommended</strong></div>
                  {futuresSetup.direction !== 'NO_TRADE'
                    && futuresSetup.entry_low !== null
                    && futuresSetup.entry_high !== null
                    && futuresSetup.target_1 !== null
                    && futuresSetup.target_2 !== null
                    && futuresSetup.target_3 !== null
                    && futuresSetup.stop_loss !== null && (
                    <>
                      <div><span>ENTRY ZONE</span><strong>{formatPrice(futuresSetup.entry_low)} – {formatPrice(futuresSetup.entry_high)}</strong></div>
                      <div><span>TARGETS</span><strong>{formatPrice(futuresSetup.target_1)} · {formatPrice(futuresSetup.target_2)} · {formatPrice(futuresSetup.target_3)}</strong></div>
                      <div><span>STOP LOSS</span><strong className="negative">{formatPrice(futuresSetup.stop_loss)}</strong></div>
                    </>
                  )}
                  <div><span>SIGNAL TIME</span><strong>{formatPktTime(futuresSetup.generated_at)} PKT</strong></div>
                  <div><span>VALID UNTIL</span><strong>{futuresSetup.valid_until ? `${formatPktTime(futuresSetup.valid_until)} PKT` : 'Not applicable'}</strong></div>
                </div>
                <p className="futures-reason">{futuresSetup.reason}</p>
                <div className="futures-disclaimer">
                  {futuresSetup.leverage_notice} {futuresSetup.sizing_notice} {futuresSetup.disclaimer}
                </div>
              </>
            ) : <p className="futures-gate-message">Waiting for the futures research feed.</p>}
          </section>

          <section aria-labelledby="paper-trading-title" className="panel paper-panel" id="paper-trading">
            <div className="panel-header compact">
              <div>
                <h2 id="paper-trading-title">Virtual paper portfolio</h2>
                <p className="panel-subtitle">Manual simulation only · no exchange orders</p>
              </div>
              <span className={`health-pill ${paperAccount?.market_data_fresh ? 'health-ok' : 'health-warn'}`}>
                <span className="health-dot" />
                {paperAccount?.market_data_fresh ? 'Fresh market data' : 'Stale or missing data'}
              </span>
            </div>

            <div className="paper-notice" role="note">
              <ShieldCheck size={14} />
              Virtual fills use the latest closed candle with estimated fees and slippage. This is not a real-money account.
              {paperAccount?.live_orders_enabled === false && ' Live orders are disabled.'}
            </div>

            <div className="paper-metrics">
              <PaperMetric label="Portfolio equity" value={paperAccount?.equity ? formatPrice(paperAccount.equity) : '—'} />
              <PaperMetric label="Available cash" value={paperAccount ? formatPrice(paperAccount.cash_balance) : '—'} />
              <PaperMetric
                label="Total return"
                value={paperAccount?.total_return_pct !== null && paperAccount?.total_return_pct !== undefined
                  ? `${Number(paperAccount.total_return_pct).toFixed(2)}%`
                  : '—'}
                tone={paperAccount?.total_return_pct === null || paperAccount?.total_return_pct === undefined
                  ? undefined
                  : Number(paperAccount.total_return_pct) >= 0 ? 'positive' : 'negative'}
              />
              <PaperMetric
                label="Realized / unrealized P&L"
                value={paperAccount?.unrealized_pnl !== null && paperAccount?.unrealized_pnl !== undefined
                  ? `${formatPrice(paperAccount.realized_pnl)} / ${formatPrice(paperAccount.unrealized_pnl)}`
                  : `${paperAccount ? formatPrice(paperAccount.realized_pnl) : '—'} / —`}
              />
            </div>

            <div className="paper-detail-grid">
              <div className="paper-position">
                <div className="paper-subheading">Open position</div>
                {paperAccount?.position ? (
                  <div className="paper-position-values">
                    <span>Quantity<strong>{Number(paperAccount.position.quantity).toFixed(8)} XBT</strong></span>
                    <span>Average entry<strong>{formatPrice(paperAccount.position.average_entry_price)}</strong></span>
                    <span>Estimated liquidation<strong>{paperAccount.position.liquidation_value ? formatPrice(paperAccount.position.liquidation_value) : '—'}</strong></span>
                    <span>Unrealized P&L<strong className={Number(paperAccount.position.unrealized_pnl ?? 0) >= 0 ? 'positive' : 'negative'}>
                      {paperAccount.position.unrealized_pnl ? formatPrice(paperAccount.position.unrealized_pnl) : '—'}
                    </strong></span>
                  </div>
                ) : <p className="paper-empty">No open virtual position.</p>}
                <p className="paper-data-time">
                  {paperAccount?.market_data_as_of
                    ? `Market data as of ${new Date(paperAccount.market_data_as_of).toLocaleString()}`
                    : 'No closed market candle is available.'}
                </p>
              </div>

              <div className="paper-controls">
                <div className="paper-subheading">Simulated actions</div>
                <form className="paper-buy-form" onSubmit={(event) => void paperBuy(event)}>
                  <label htmlFor="paper-buy-budget">Buy budget · USD</label>
                  <div className="paper-buy-controls">
                    <input
                      id="paper-buy-budget"
                      min="0.01"
                      onChange={(event) => setPaperBuyBudget(event.target.value)}
                      required
                      step="0.01"
                      type="number"
                      value={paperBuyBudget}
                    />
                    <button className="button button-primary" disabled={!providerEnabled || !paperAccount?.market_data_fresh || paperBusy} type="submit">
                      {paperBusy ? 'Working…' : 'Paper buy'}
                    </button>
                  </div>
                </form>
                <button
                  className="button button-secondary paper-sell-button"
                  disabled={!providerEnabled || !paperAccount?.market_data_fresh || !paperAccount?.position || paperBusy}
                  onClick={() => void paperSell()}
                  type="button"
                >
                  Sell entire virtual position
                </button>
                <div className="paper-costs">
                  Estimated costs: {paperAccount?.fee_bps_per_side ?? '10'} bps fee + {paperAccount?.slippage_bps_per_side ?? '5'} bps slippage per side.
                </div>
              </div>
            </div>

            <div className="paper-history-header">
              <div className="paper-subheading">Recent simulated trades</div>
              <div className="paper-reset-control">
                <label htmlFor="paper-reset-balance">Reset balance</label>
                <input
                  id="paper-reset-balance"
                  min="0.01"
                  onChange={(event) => setPaperResetBalance(event.target.value)}
                  step="0.01"
                  type="number"
                  value={paperResetBalance}
                />
                <button className="button button-secondary" disabled={paperBusy} onClick={() => void resetPaperAccount()} type="button">
                  Reset history
                </button>
              </div>
            </div>
            {paperAccount?.recent_trades.length ? (
              <div className="paper-trade-list">
                {paperAccount.recent_trades.slice(0, 10).map((trade) => (
                  <div className="paper-trade-row" key={trade.id}>
                    <span className={`paper-trade-side ${trade.side.toLowerCase()}`}>{trade.side}</span>
                    <span>{new Date(trade.created_at).toLocaleString()}</span>
                    <span>{Number(trade.quantity).toFixed(8)} XBT</span>
                    <span>{formatPrice(trade.execution_price)}</span>
                    <span className="paper-trade-signal">{trade.signal_direction ? `Signal: ${trade.signal_direction}` : 'No matching signal'}</span>
                    <strong className={trade.realized_pnl === '0' ? '' : Number(trade.realized_pnl) >= 0 ? 'positive' : 'negative'}>
                      {trade.side === 'SELL' ? formatPrice(trade.realized_pnl) : '—'}
                    </strong>
                  </div>
                ))}
              </div>
            ) : <p className="paper-empty">No simulated trades yet.</p>}
            <p className="paper-disclaimer">
              Research simulator only. Candle-close prices are not executable quotes; estimated costs and fills may differ materially from exchange trading.
              Signals and historical tests remain unvalidated and do not establish profitability.
            </p>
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

function PaperMetric({ label, value, tone }: { label: string; value: string; tone?: 'positive' | 'negative' }) {
  return (
    <div className="paper-metric">
      <span>{label}</span>
      <strong className={tone ?? ''}>{value}</strong>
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

function formatPktTime(value: string) {
  return new Intl.DateTimeFormat('en-PK', {
    timeZone: 'Asia/Karachi',
    dateStyle: 'medium',
    timeStyle: 'medium',
  }).format(new Date(value))
}

export default App
