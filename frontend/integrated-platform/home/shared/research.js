/* Presentation only. Cookies bridge localhost ports; no business requests are issued. */
(() => {
  if (window.__researchThemeInstalled) return
  window.__researchThemeInstalled = true
  const keys = ['snowapi-portal-theme','oms-theme','scalafusion-ui-theme']
  const system = ({5191:'oms',5192:'scheduler',5193:'storage',15291:'oms',15292:'scheduler',15293:'storage'})[location.port] || 'home'
  const homePort=Number(location.port)>=15290&&Number(location.port)<=15293?15290:5190
  const systemName=({oms:'故障诊断',scheduler:'智能调度',storage:'存算分离'})[system]
  function syncPageTitle(){
    const title=systemName?`${systemName} · 云边端协同科研平台`:'云边端协同科研平台'
    if(document.title!==title)document.title=title
  }
  const cookieTheme = () => document.cookie.split('; ').find(x=>x.startsWith('research_theme='))?.split('=')[1]
  let mode = cookieTheme() || localStorage.getItem('snowapi-portal-theme') || 'light'
  function apply(value, publish = true) {
    mode = value === 'dark' ? 'dark' : 'light'
    keys.forEach(key => localStorage.setItem(key,mode))
    if (publish) document.cookie = `research_theme=${mode}; Path=/; SameSite=Lax; Max-Age=31536000`
    document.documentElement.classList.toggle('dark',mode==='dark')
    document.documentElement.style.colorScheme=mode
    document.querySelector('.scheduler-shell')?.classList.toggle('scheduler-dark',mode==='dark')
    window.dispatchEvent(new StorageEvent('storage',{key:'oms-theme',newValue:mode}))
    window.dispatchEvent(new StorageEvent('storage',{key:'snowapi-portal-theme',newValue:mode}))
    window.dispatchEvent(new CustomEvent('research-theme-change',{detail:mode}))
    for(const button of document.querySelectorAll('button[aria-label*="切换"]')) {
      if (!/深色|浅色|日夜/.test(button.getAttribute('aria-label'))) continue
      button.setAttribute('aria-label',mode==='dark'?'切换为浅色模式':'切换为深色模式')
      button.setAttribute('aria-pressed',String(mode==='dark'))
      if(window.matchMedia('(min-width:901px)').matches) {
        button.classList.add('research-theme-button')
        for(const node of [...button.childNodes]) {
          if(node.nodeType===Node.TEXT_NODE && /^(深色|浅色)$/.test(node.textContent.trim()))node.remove()
        }
        if(!button.querySelector('.research-theme-label')) {
          const label=document.createElement('span');label.className='research-theme-label';button.append(label)
        }
        const label=button.querySelector('.research-theme-label')
        const text=mode==='dark'?'浅色':'深色'
        if(label.textContent!==text)label.textContent=text
        if(!button.querySelector('.research-theme-icon')) {
          const icon=document.createElement('span');icon.className='research-theme-icon';icon.setAttribute('aria-hidden','true');button.prepend(icon)
        }
        const icon=button.querySelector('.research-theme-icon')
        if(icon.dataset.mode!==mode) {
          icon.dataset.mode=mode
          icon.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5">'+(mode==='dark'?'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>':'<path d="M20 15A8.5 8.5 0 019 4a8.5 8.5 0 1011 11z"/>')+'</svg>'
        }
      }
      const label=button.querySelector('span:last-child')
      if(label && /^(浅色|深色|日间|夜间)$/.test(label.textContent.trim())) label.textContent=mode==='dark'?'浅色':'深色'
    }
  }
  // Set storage before the Vue applications initialize their theme modules.
  keys.forEach(key=>localStorage.setItem(key,mode))
  document.documentElement.classList.toggle('dark',mode==='dark')
  document.addEventListener('click',event=>{
    const button=event.target.closest?.('button[aria-label*="切换"]')
    if(button && /深色|浅色|日夜/.test(button.getAttribute('aria-label'))) {
      event.preventDefault();event.stopImmediatePropagation()
      apply(mode==='dark'?'light':'dark')
    }
  },true)
  function decorate() {
    syncPageTitle()
    document.body.classList.add('research-unified')
    document.body.dataset.system=system
    if(system!=='home') {
      let home=document.getElementById('research-floating-home')
      if(!home) {
        home=document.querySelector('a.research-home-link') || document.createElement('a')
        home.id='research-floating-home'
        home.className='research-home-link'
        home.href=`http://${location.hostname}:${homePort}/`
        home.setAttribute('aria-label','返回首页')
        home.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="m12 5-7 7 7 7M5 12h14"/></svg><span>返回首页</span>'
        document.body.append(home)
      }
      const originalSlot=system==='oms'
        ? document.querySelector('.sidebar-footer')
        : system==='scheduler' ? document.querySelector('.scheduler-sidebar-footer')
        : document.querySelector('.snow-sidebar .sidebar-footer')
      if(originalSlot && home.parentElement!==originalSlot) originalSlot.prepend(home)
      if(originalSlot) {
        originalSlot.classList.add('research-footer')
        if(!originalSlot.querySelector('.research-footer-caption')) {
          const caption=document.createElement('p');caption.className='research-footer-caption'
          caption.textContent=({oms:'故障诊断',scheduler:'智能调度',storage:'存算分离'})[system]+'子系统'
          const description=document.createElement('small');description.className='research-footer-description'
          description.textContent='云边端协同 · 科研成果展示'
          originalSlot.append(caption,description)
        }
      }
      document.querySelectorAll('a').forEach(a=>{
        if(a!==home && a.textContent.trim()==='返回首页' && !a.classList.contains('research-legacy-home')) {
          a.classList.add('research-legacy-home')
          a.setAttribute('aria-hidden','true');a.setAttribute('tabindex','-1')
        }
      })
    }
    document.querySelectorAll('a[href*="10.166.33.36:5188"]').forEach(a=>a.href='http://127.0.0.1:5190/')
    if(system==='storage') {
      document.querySelectorAll('.measure-panel').forEach(card=>{
        const label=card.querySelector('.panel-heading h3')?.textContent || ''
        const kind=/耗时|时间/.test(label)?'latency':/读写|接口/.test(label)?'capacity':/网络|发送/.test(label)?'throughput':'info'
        if(card.dataset.chartTone!==kind)card.dataset.chartTone=kind
      })
      document.querySelectorAll('.resource-gains strong,.score-throughput dl>div:last-child dd').forEach(value=>{
        const text=value.textContent
        const throughput=!!value.closest('.score-throughput')
        const trend=/减少/.test(text)?(throughput?'worse':'better'):/增加/.test(text)?(throughput?'better':'worse'):'neutral'
        if(value.dataset.valueTrend!==trend)value.dataset.valueTrend=trend
      })
      document.querySelectorAll('.metric-card:has(.metric-label)').forEach(card=>{
        const label=card.querySelector('.metric-label').textContent
        const tone=/延迟|耗时|时延/.test(label)?'latency':/吞吐|带宽/.test(label)?'throughput':/容量|内存/.test(label)?'capacity':'info'
        if(card.dataset.visualTone!==tone)card.dataset.visualTone=tone
      })
      const name=document.querySelector('.snow-sidebar .brand strong')
      if(name && name.textContent!=='存算分离') name.textContent='存算分离'
      document.querySelectorAll('.snow-topbar [data-slot=badge]').forEach(b=>{if(b.textContent==='System 03')b.textContent='System 04'})
    }
    if(system==='oms') {
      const name=document.querySelector('.brand-text')
      if(name && name.textContent!=='故障诊断')name.textContent='故障诊断'
      const table=document.querySelector('.events-table-card')
      if(table) {
        const heads=[...table.querySelectorAll('.el-table__header th')]
        const column=heads.findIndex(th=>th.textContent.trim()==='置信度')
        if(column>=0)table.querySelectorAll('.el-table__body tbody tr').forEach(row=>{
          const badge=row.children[column]?.querySelector('[data-slot="badge"]')
          if(badge){const kind=({'高':'high','中':'medium','低':'low'})[badge.textContent.trim()]||'unknown';if(badge.dataset.confidence!==kind)badge.dataset.confidence=kind}
        })
        table.querySelectorAll('[data-slot="badge"]').forEach(badge=>{
          const origin=({'真实事件':'real','模拟事件':'mock'})[badge.textContent.trim()]
          if(origin && badge.dataset.origin!==origin)badge.dataset.origin=origin
        })
      }
    }
    if(window.matchMedia('(min-width:901px)').matches && ['scheduler','storage'].includes(system)) {
      const selector=system==='scheduler'?'.sd-panel':'[data-slot="card"],.optimization-score,.experiment-config,.glass'
      const cards=[...document.querySelectorAll(selector)].filter(card=>{const box=card.getBoundingClientRect();return box.width>150&&box.height>70})
      const top=Math.min(...cards.map(card=>card.getBoundingClientRect().top))
      cards.forEach(card=>{const first=Math.abs(card.getBoundingClientRect().top-top)<8;if(card.hasAttribute('data-research-first-row')!==first)card.toggleAttribute('data-research-first-row',first)})
    }
  }
  document.addEventListener('click',event=>{
    if(event.target.closest?.('#research-floating-home')) {
      event.preventDefault();event.stopImmediatePropagation()
      window.location.assign(`http://${location.hostname}:${homePort}/`)
    }
  },true)
  function ready() {
    decorate();apply(mode)
    new MutationObserver(syncPageTitle).observe(document.head,{childList:true,subtree:true,characterData:true})
    let pending=false
    new MutationObserver(()=>{if(!pending){pending=true;requestAnimationFrame(()=>{pending=false;decorate()})}}).observe(document.body,{childList:true,subtree:true})
  }
  let resizePending=false
  window.addEventListener('resize',()=>{if(!resizePending){resizePending=true;requestAnimationFrame(()=>{resizePending=false;decorate()})}})
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready()
  const sync=()=>{const value=cookieTheme();if(value && value!==mode)apply(value,false)}
  window.addEventListener('focus',sync)
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)sync()})
  setInterval(sync,1000)
})()
