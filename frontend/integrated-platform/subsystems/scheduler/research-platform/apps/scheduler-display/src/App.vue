<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { RouterView } from 'vue-router'
import { Network, Sun, Moon, Menu, X } from 'lucide-vue-next'
const dark = ref(false)
const menuOpen = ref(false)
onMounted(() => {
  try { dark.value = localStorage.getItem('snowapi-portal-theme') === 'dark' } catch {}
})
function toggleTheme() {
  dark.value = !dark.value
  try { localStorage.setItem('snowapi-portal-theme', dark.value ? 'dark' : 'light') } catch {}
}
</script>
<template>
  <div class="scheduler-shell" :class="{ 'scheduler-dark': dark }">
    <a class="scheduler-skip" href="#scheduler-content">跳到主要内容</a>
    <aside class="scheduler-sidebar" :class="{ 'scheduler-sidebar-open': menuOpen }" aria-label="智能调度导航">
      <div class="scheduler-brand"><span class="scheduler-brand-mark"><Network :size="23" aria-hidden="true" /></span><strong>智能调度<span>调度算法可视化系统</span></strong></div>
      <div class="scheduler-nav-space"></div>
      <div class="scheduler-sidebar-footer"><a href="http://10.166.33.36:5188/">返回首页</a><div>智能调度子系统</div><small>Hybrid Scheduler · Console</small></div>
    </aside>
    <div class="scheduler-workspace">
      <header class="scheduler-header">
        <button class="scheduler-menu" type="button" :aria-expanded="menuOpen" aria-label="切换导航" @click="menuOpen = !menuOpen"><X v-if="menuOpen" :size="18" /><Menu v-else :size="18" /></button>
        <strong class="scheduler-header-title">智能调度</strong><span class="scheduler-header-description">集群资源状态与任务调度过程可视化</span>
        <div class="scheduler-header-actions"><span class="scheduler-number">System 02</span><button type="button" :aria-label="dark ? '切换到浅色模式' : '切换到深色模式'" @click="toggleTheme"><Sun v-if="dark" :size="16" /><Moon v-else :size="16" /><span>{{ dark ? '浅色' : '深色' }}</span></button></div>
      </header>
      <div id="scheduler-content" class="scheduler-content" tabindex="-1"><div class="sd-standalone"><RouterView /></div></div>
    </div>
  </div>
</template>
