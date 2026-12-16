import { useEffect, useRef } from 'react'
// Only the chart types and parts the pages use, so the application loads about a megabyte less script.
import * as echarts from 'echarts/core'
import { BarChart, GraphChart, LineChart, PieChart } from 'echarts/charts'
import { DatasetComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([BarChart, GraphChart, LineChart, PieChart, DatasetComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

export const palette = ['#2563eb', '#f59e0b', '#12b76a', '#7c3aed', '#ef6820', '#0ea5e9', '#e11d48', '#64748b', '#0d9488', '#a16207', '#db2777', '#4f46e5']

export function Chart({ option, className = 'chart', onClick }: { option: echarts.EChartsCoreOption; className?: string; onClick?: (p: unknown) => void }) {
  const el = useRef<HTMLDivElement>(null)
  const inst = useRef<echarts.ECharts | null>(null)
  useEffect(() => {
    if (!el.current) return
    const c = echarts.init(el.current, undefined, { renderer: 'canvas' })
    inst.current = c
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(el.current)
    return () => {
      ro.disconnect()
      c.dispose()
      inst.current = null
    }
  }, [])
  useEffect(() => {
    inst.current?.setOption({ color: palette, textStyle: { fontFamily: 'Inter Variable, Segoe UI, sans-serif' }, ...option }, true)
  }, [option])
  useEffect(() => {
    const c = inst.current
    if (!c || !onClick) return
    c.on('click', onClick)
    return () => {
      c.off('click', onClick)
    }
  }, [onClick])
  return <div ref={el} className={className} />
}
