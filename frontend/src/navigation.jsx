import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'

const NavigationContext = createContext(null)
const sellerAliases = { '/products': '/seller', '/orders': '/seller/orders' }

function pageUrl(destination) {
  const url = new URL(destination, window.location.href)
  const pathname = url.pathname.replace(/\/$/, '') || '/'
  if (Object.hasOwn(sellerAliases, pathname)) url.pathname = sellerAliases[pathname]
  return url
}

function isAppLink(url) {
  return url.origin === window.location.origin
    && /^\/(?:$|(?:shop|seller)(?:\/|$)|(?:products|orders)\/?$)/.test(url.pathname)
}

export function NavigationProvider({ children }) {
  const [entry, setEntry] = useState(() => ({ url: pageUrl(window.location.href), scroll: null }))
  const positions = useRef(new Map())
  const activeId = useRef(window.history.state?.navigationId ?? 0)
  const nextId = useRef(activeId.current)

  const navigate = useCallback((destination, { replace = false } = {}) => {
    const url = pageUrl(destination)
    if (url.href === window.location.href) {
      if (url.hash) document.getElementById(url.hash.slice(1))?.scrollIntoView()
      return
    }

    const current = activeId.current
    if (!replace) positions.current.set(current, window.scrollY)
    const id = replace ? current : ++nextId.current
    window.history[replace ? 'replaceState' : 'pushState']({ navigationId: id }, '', url)
    activeId.current = id
    setEntry({ url, scroll: null })
  }, [])

  useEffect(() => {
    window.history.replaceState({ navigationId: activeId.current }, '', pageUrl(window.location.href))
    const originalRestoration = window.history.scrollRestoration
    window.history.scrollRestoration = 'manual'

    function pop(event) {
      positions.current.set(activeId.current, window.scrollY)
      const id = event.state?.navigationId
      activeId.current = id ?? ++nextId.current
      nextId.current = Math.max(nextId.current, activeId.current)
      setEntry({ url: pageUrl(window.location.href), scroll: positions.current.get(id) ?? null })
    }

    function follow(event) {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return
      const link = event.target?.closest?.('a[href]')
      if (!link || (link.target && link.target !== '_self') || link.hasAttribute('download')) return
      const url = new URL(link.href)
      if (!isAppLink(url)) return
      event.preventDefault()
      navigate(url)
    }

    window.addEventListener('popstate', pop)
    document.addEventListener('click', follow)
    return () => {
      window.history.scrollRestoration = originalRestoration
      window.removeEventListener('popstate', pop)
      document.removeEventListener('click', follow)
    }
  }, [navigate])

  useLayoutEffect(() => {
    const anchor = entry.url.hash && document.getElementById(entry.url.hash.slice(1))
    if (entry.scroll === null && anchor) {
      anchor.scrollIntoView()
      return
    }

    const top = entry.scroll ?? 0
    window.scrollTo(0, top)
    if (window.scrollY >= top) return

    // Returning to a list may require waiting for its rows or cards to render.
    const observer = new ResizeObserver(() => {
      window.scrollTo(0, top)
      if (window.scrollY >= top) observer.disconnect()
    })
    observer.observe(document.body)
    const timer = window.setTimeout(() => observer.disconnect(), 1800)
    return () => { window.clearTimeout(timer); observer.disconnect() }
  }, [entry])

  return <NavigationContext.Provider value={{ location: entry.url, navigate }}>{children}</NavigationContext.Provider>
}

export function useNavigation() {
  return useContext(NavigationContext)
}
