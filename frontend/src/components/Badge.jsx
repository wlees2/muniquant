export default function Badge({ color, bg, label, title }) {
  return (
    <span
      title={title}
      style={{
        background: bg, color, border: `1px solid ${color}`,
        borderRadius: 4, padding: '1px 6px', fontSize: 10, fontWeight: 700, letterSpacing: '0.08em',
        whiteSpace: 'nowrap',
      }}
    >
      {label}
    </span>
  )
}
