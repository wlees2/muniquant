import { Handle, Position } from '@xyflow/react'

const STATUS_STYLES = {
  ok:      { color: '#22c55e', label: 'Operational' },
  error:   { color: '#ef4444', label: 'Degraded' },
  loading: { color: '#6b7280', label: 'Checking…' },
  unknown: { color: '#3a3a5a', label: 'No check' },
}

export default function MuniNode({ data, selected }) {
  const s = STATUS_STYLES[data.status] ?? STATUS_STYLES.unknown

  return (
    <div style={{
      background: selected ? '#1e3a5f' : '#1a1a2e',
      border: `2px solid ${selected ? '#4a9eff' : '#2a2a4a'}`,
      borderRadius: 14,
      padding: '18px 26px',
      minWidth: 210,
      cursor: 'pointer',
      boxShadow: selected ? '0 0 0 3px rgba(74,158,255,0.3)' : '0 2px 8px rgba(0,0,0,0.4)',
      transition: 'all 0.2s',
      position: 'relative',
    }}>
      <Handle type="target" position={Position.Left} isConnectable={false} style={{ background: '#4a9eff', width: 10, height: 10, pointerEvents: 'none' }} />

      {/* Status dot */}
      <div title={s.label} style={{
        position: 'absolute', top: 12, right: 14,
        width: 9, height: 9, borderRadius: '50%',
        background: s.color,
        boxShadow: data.status === 'ok' ? `0 0 6px ${s.color}` : 'none',
      }} />

      <div style={{ fontSize: 16, fontWeight: 700, color: '#e8e8f0', letterSpacing: 0.3 }}>
        {data.label}
      </div>
      <div style={{ fontSize: 13, color: '#7a7a9a', marginTop: 5 }}>
        {data.subtitle}
      </div>
      <Handle type="source" position={Position.Right} isConnectable={false} style={{ background: '#4a9eff', width: 10, height: 10, pointerEvents: 'none' }} />
    </div>
  )
}
