import { useEffect, useRef } from 'react'
import {
  CandlestickSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { Candle } from '../types/api'

export function MarketChart({ candles }: { candles: Candle[] }) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const hasFittedData = useRef(false)

  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const chart = createChart(container, {
      autoSize: true,
      layout: {
        background: { color: '#10151d' },
        textColor: '#778395',
        fontFamily: 'Inter, ui-sans-serif, system-ui, sans-serif',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: '#202733' },
        horzLines: { color: '#202733' },
      },
      rightPriceScale: { borderColor: '#28313d' },
      timeScale: { borderColor: '#28313d', timeVisible: true, secondsVisible: false },
      crosshair: {
        vertLine: { color: '#697588', labelBackgroundColor: '#343e4c' },
        horzLine: { color: '#697588', labelBackgroundColor: '#343e4c' },
      },
    })
    chartRef.current = chart
    seriesRef.current = chart.addSeries(CandlestickSeries, {
      upColor: '#29c78e',
      downColor: '#f16c73',
      borderUpColor: '#29c78e',
      borderDownColor: '#f16c73',
      wickUpColor: '#29c78e',
      wickDownColor: '#f16c73',
    })
    return () => {
      chartRef.current = null
      seriesRef.current = null
      chart.remove()
    }
  }, [])

  useEffect(() => {
    seriesRef.current?.setData(candles.map((candle) => ({
      time: Math.floor(new Date(candle.open_time).getTime() / 1000) as UTCTimestamp,
      open: Number(candle.open),
      high: Number(candle.high),
      low: Number(candle.low),
      close: Number(candle.close),
    })))
    if (candles.length > 0 && !hasFittedData.current) {
      chartRef.current?.timeScale().fitContent()
      hasFittedData.current = true
    }
  }, [candles])

  return <div aria-label="BTC USDT candlestick chart" className="market-chart" ref={containerRef} />
}
