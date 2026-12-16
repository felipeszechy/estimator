// Draws its content only once it scrolls into view: a page of many heavy charts opens at once.
import type { ReactNode } from 'react'
import { useEffect, useRef, useState } from 'react'

export function WhenSeen({ children, className }: { children: ReactNode; className?: string }) {
  const box = useRef<HTMLDivElement>(null)
  const [seen, setSeen] = useState(false)
  useEffect(() => {
    const el = box.current
    if (!el || seen) return
    const io = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) { setSeen(true); io.disconnect() } }, { rootMargin: '200px' })
    io.observe(el)
    return () => io.disconnect()
  }, [seen])
  return seen ? <>{children}</> : <div ref={box} className={className} />
}
