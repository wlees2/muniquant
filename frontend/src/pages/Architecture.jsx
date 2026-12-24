import { useCallback, useEffect, useState } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'

import MuniNode from '../components/MuniNode'
import { nodes as initialNodes, edges as initialEdges } from '../data/architecture'
import { useSystemStatus } from '../hooks/useSystemStatus'

const nodeTypes = { muniNode: MuniNode }

export default function Architecture() {
  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes)
  const [edges, , onEdgesChange] = useEdgesState(initialEdges)
  const statuses = useSystemStatus()

  useEffect(() => {
    setNodes(nds => nds.map(n => ({ ...n, data: { ...n.data, status: statuses[n.id] ?? 'unknown' } })))
  }, [statuses, setNodes])
  const [selected, setSelected] = useState(null)

  const onNodeClick = useCallback((_, node) => {
    setSelected(selected?.id === node.id ? null : node)
  }, [selected])

  const onPaneClick = useCallback(() => setSelected(null), [])

  const detail = selected?.data?.detail

  return (
    <div style={{ display: 'flex', height: '100vh', overflow: 'hidden', background: '#0f0f1a', fontFamily: 'system-ui, sans-serif' }}>

      {/* Header */}
      <div style={{
        position: 'absolute', top: 0, left: 0, right: 0, zIndex: 10,
        background: '#0f0f1a', borderBottom: '1px solid #2a2a4a',
        padding: '14px 24px', display: 'flex', alignItems: 'center', gap: 16,
      }}>
        <a href="/" style={{ color: '#7a7a9a', textDecoration: 'none', fontSize: 13 }}>← Dashboard</a>
        <span style={{ color: '#2a2a4a' }}>|</span>
        <span style={{ color: '#e8e8f0', fontWeight: 700, fontSize: 15 }}>MuniQuant — System Architecture</span>
        <span style={{ color: '#7a7a9a', fontSize: 12, marginLeft: 8 }}>Click any node to learn more</span>
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 14 }}>
          {[['#22c55e', 'Operational'], ['#ef4444', 'Degraded'], ['#6b7280', 'Checking'], ['#3a3a5a', 'No check']].map(([color, label]) => (
            <div key={label} style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
              <div style={{ width: 8, height: 8, borderRadius: '50%', background: color, boxShadow: color === '#22c55e' ? `0 0 5px ${color}` : 'none' }} />
              <span style={{ fontSize: 11, color: '#7a7a9a' }}>{label}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Flow canvas */}
      <div style={{ flex: 1, paddingTop: 56 }}>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={onNodeClick}
          onPaneClick={onPaneClick}
          nodeTypes={nodeTypes}
          nodesDraggable={false}
          nodesConnectable={false}
          edgesFocusable={false}
          edgesReconnectable={false}
          elementsSelectable={false}
          selectNodesOnDrag={false}
          fitView
          fitViewOptions={{ padding: 0.15, minZoom: 0.5 }}
          minZoom={0.3}
          maxZoom={1.5}
          defaultEdgeOptions={{
            style: { stroke: '#4a4a6a', strokeWidth: 2 },
            labelStyle: { fill: '#9a9ab8', fontSize: 11 },
            labelBgStyle: { fill: '#0f0f1a' },
          }}
        >
          <Background color="#2a2a4a" gap={24} />
          <Controls style={{ background: '#1a1a2e', border: '1px solid #2a2a4a' }} />
          <MiniMap
            nodeColor={() => '#1e3a5f'}
            maskColor="rgba(15,15,26,0.8)"
            style={{ background: '#1a1a2e', border: '1px solid #2a2a4a' }}
          />
        </ReactFlow>
      </div>

      {/* Detail panel */}
      <div style={{
        width: detail ? 380 : 0,
        minWidth: detail ? 380 : 0,
        overflow: 'hidden',
        transition: 'width 0.3s ease, min-width 0.3s ease',
        background: '#12122a',
        borderLeft: '1px solid #2a2a4a',
        paddingTop: 56,
        flexShrink: 0,
        boxSizing: 'border-box',
      }}>
        {detail && (
          <div style={{ padding: 24, width: 380, boxSizing: 'border-box', overflowY: 'auto', height: '100%' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20 }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 16, fontWeight: 700, color: '#e8e8f0', wordWrap: 'break-word' }}>{selected.data.label}</div>
                <div style={{ fontSize: 12, color: '#4a9eff', marginTop: 3 }}>{selected.data.subtitle}</div>
              </div>
              <button
                onClick={() => setSelected(null)}
                style={{ background: 'none', border: 'none', color: '#7a7a9a', cursor: 'pointer', fontSize: 18, lineHeight: 1, marginLeft: 12, flexShrink: 0 }}
              >×</button>
            </div>

            <Section title="What is this?" text={detail.what} />
            <Section title="Why did we choose this?" text={detail.why} color="#4a9eff" />
            <Section title="Trade-offs" text={detail.tradeoff} color="#f0a050" />
          </div>
        )}
      </div>
    </div>
  )
}

function Section({ title, text, color = '#7a9eff' }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <div style={{ fontSize: 11, fontWeight: 700, color, textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
        {title}
      </div>
      <div style={{ fontSize: 13, color: '#b8b8d0', lineHeight: 1.7, overflowWrap: 'break-word' }}>
        {text}
      </div>
    </div>
  )
}
