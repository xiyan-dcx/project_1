(() => {
  const systems = [
    ['故障诊断', '/overview', 'oms'],
    ['智能调度', '/scheduler/', 'scheduler'],
    ['模型推理', '/inference/', 'inference'],
    ['存算分离', '/system-3/', 'storage'],
    ['集群监控', '/monitor/', 'monitor']
  ];
  const host = document.createElement('details');
  host.className = 'platform-system-switch';
  const trigger = document.createElement('summary');
  trigger.textContent = '切换系统 ▾';
  const menu = document.createElement('nav');
  menu.setAttribute('aria-label','切换子系统');
  host.append(trigger,menu);
  const current = systems.find(([,path]) => location.pathname.startsWith(path)) || systems[0];
  for (const system of systems) {
    const link = document.createElement('a');
    link.href = system[1];
    link.textContent = system[0];
    if(system === current) link.setAttribute('aria-current','true');
    menu.append(link);
  }
  function mount() {
    const button = document.querySelector('button.research-theme-button, button[aria-label*="深色"], button[aria-label*="浅色"]');
    if (!button) return;
    if (host.nextElementSibling !== button) button.before(host);
    const bar = button.closest('header, .snow-topbar, .topbar') || button.parentElement;
    for (const badge of bar.querySelectorAll('span, small, div, [data-slot="badge"]')) {
      if (/^system\s*0[1-4]$/i.test(badge.textContent.trim())) {
        badge.setAttribute('data-platform-system-number', '');
      }
    }
  }
  document.addEventListener('pointerdown', event => { if(!host.contains(event.target)) host.open = false; });
  document.addEventListener('keydown', event => { if(event.key === 'Escape' && host.open){host.open=false;trigger.focus();} });
  host.addEventListener('focusout',event=>{if(!host.contains(event.relatedTarget))host.open=false;});
  new MutationObserver(mount).observe(document.body,{childList:true,subtree:true});
  mount();
})();
