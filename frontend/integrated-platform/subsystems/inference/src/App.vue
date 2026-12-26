<script setup lang="ts">
const homeUrl = `http://${location.hostname}:${location.port === '15294' ? 15290 : 5190}/`
</script>

<template>
  <div class="inference-shell">
    <aside class="inference-sidebar">
      <a class="inference-brand" href="/"><span class="inference-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="m8 5 8 0 4 7-4 7H8l-4-7Z"/><circle cx="12" cy="12" r="3"/><path d="m8 5 2.5 4.5M16 5l-2.5 4.5M4 12h5m6 0h5m-12 7 2.5-4.5m5.5 4.5-2.5-4.5"/></svg></span><strong>模型推理</strong></a>
      <div class="inference-nav-label">工作区</div>
      <nav class="inference-nav" aria-label="模型推理导航"><a href="/" aria-current="page"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="3" y="5" width="13" height="14" rx="2"/><path d="m16 9 5-3v12l-5-3"/></svg>视频理解</a></nav>
      <footer class="sidebar-footer"><a class="research-home-link" :href="homeUrl">返回首页</a></footer>
    </aside>
    <div class="inference-workspace">
      <header class="inference-topbar"><div><h1>视频理解</h1><p>云边协同 · 多模态推理</p></div><div class="inference-actions"><span class="inference-system">System 03</span><button type="button" aria-label="切换为深色模式">深色</button></div></header>
      <main class="inference-content">
        <RouterView />
      </main>
    </div>
  </div>
</template>
