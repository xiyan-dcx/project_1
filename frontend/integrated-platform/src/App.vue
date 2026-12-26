<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { IconTopologyStar3 } from '@tabler/icons-vue'
const dark = ref(localStorage.getItem('snowapi-portal-theme') === 'dark')
function syncTheme() { dark.value = localStorage.getItem('snowapi-portal-theme') === 'dark'; document.documentElement.classList.toggle('dark', dark.value); document.documentElement.style.colorScheme = dark.value ? 'dark' : 'light' }
function toggleTheme() { localStorage.setItem('snowapi-portal-theme', dark.value ? 'light' : 'dark'); syncTheme() }
onMounted(() => { syncTheme(); window.addEventListener('storage', syncTheme) })
onUnmounted(() => window.removeEventListener('storage', syncTheme))
import './styles/reference.css'
onMounted(() => {
 const routes: Record<string,string> = {'故障诊断':`http://${location.hostname}:${(Number(location.port)||5190)+1}/overview`,'智能调度':`http://${location.hostname}:${(Number(location.port)||5190)+2}/`,'模型推理':`http://${location.hostname}:${(Number(location.port)||5190)+4}/`,'存算分离':`http://${location.hostname}:${(Number(location.port)||5190)+3}/system-3/`}
 document.querySelectorAll<HTMLAnchorElement>('.d-card a').forEach(a => {a.href=routes[a.closest('article')!.querySelector('h3')!.textContent!];a.setAttribute('aria-label','进入'+a.closest('article')!.querySelector('h3')!.textContent)})
 const scroll = () => document.querySelector('#systems')?.scrollIntoView({behavior:'smooth'})
 document.querySelector('.d-primary')?.addEventListener('click',scroll)
 document.querySelector('.d-link')?.addEventListener('click',e=>{e.preventDefault();document.querySelector('.d-visual')?.scrollIntoView({behavior:'smooth',block:'center'})})
 document.querySelectorAll('.d-nav span').forEach(n=>n.addEventListener('click',scroll))
 const nodes=[...document.querySelectorAll<HTMLButtonElement>('.orbit-node')];let i=0
 const select=(n:HTMLButtonElement)=>{nodes.forEach(x=>x.classList.toggle('active',x===n));document.querySelector('#orbitCoreLabel')!.textContent=n.dataset.system!}
 nodes.forEach(n=>{n.addEventListener('click',()=>{select(n);window.open(routes[n.dataset.system!],'_blank','noopener,noreferrer')})})
 document.querySelector('#orbitDisc')?.addEventListener('click',()=>select(nodes[++i%nodes.length]))
 document.title='云边端协同科研平台'
})
</script>
<template><div class="page d-page">
<div class="top d-top"><div class="brand d-brand"><span class="mark d-mark"><IconTopologyStar3 :size="23" stroke="1.5" aria-hidden="true" /></span><span class="platform-brand-name">云边端协同科研平台</span></div><div class="nav d-nav"><b>首页</b><span>研究系统</span><span>协同框架</span><button class="porcelain-theme-toggle" type="button" :aria-label="dark ? '切换为浅色模式' : '切换为深色模式'" :aria-pressed="dark" @click="toggleTheme"><span aria-hidden="true">{{ dark ? '☀' : '☾' }}</span>{{ dark ? '浅色' : '深色' }}</button></div></div>
<main class="d-frame"><section class="d-hero"><div class="d-copy"><div class="d-eyebrow">CLOUD · EDGE · DEVICE / RESEARCH PLATFORM</div><h1>云边端协同的<span>内生智能决策系统</span></h1><p>让感知发生在设备，让判断靠近数据，让知识汇聚云端。</p><div class="d-actions"><button class="d-primary">进入研究系统</button><a class="d-link" href="#">查看协同架构</a></div><div class="d-notes"><span>端侧感知</span><span>边缘调度</span><span>云端推理</span><span>存算支撑</span></div></div><div class="d-visual"><div class="porcelain-orbit"><div class="orbit-aura"></div><div class="orbit-ring ring-a"></div><div class="orbit-ring ring-b"></div><div class="orbit-ring ring-c"></div><div class="orbit-ring ring-d"></div><button class="orbit-disc" type="button" id="orbitDisc" aria-label="旋转青花决策盘并切换研究方向"><span class="orbit-core" aria-live="polite"><span><b id="orbitCoreLabel">决策</b><small>内生决策核心</small></span></span></button><button class="orbit-node north active" type="button" data-system="故障诊断">故障诊断 · 设备层</button><button class="orbit-node east" type="button" data-system="模型推理">模型推理 · 服务层</button><button class="orbit-node south" type="button" data-system="存算分离">存算分离 · 架构层</button><button class="orbit-node west" type="button" data-system="智能调度">智能调度 · 网络层</button></div></div></section><section id="systems" class="d-section"><div class="d-head"><div><div class="label">FOUR RESEARCH SYSTEMS</div><h2>基于云边端协作的决策子系统</h2><p>面向不同计算层面，最终汇聚成同一个智能系统。</p></div><div class="seal">研究<br>入口</div></div><div class="d-grid">
<article class="d-card"><span class="no">壹 / 01</span><div class="d-glyph">诊</div><h3>故障诊断</h3><p>基于智能大模型，定位系统异常原因，辅助维护决策。</p><a href="#" class="enter-button" aria-label="进入系统"><span>进入系统</span><span class="arrow" aria-hidden="true">↗</span></a></article>
<article class="d-card"><span class="no">贰 / 02</span><div class="d-glyph">调</div><h3>智能调度</h3><p>围绕云边端资源特性进行智能调度，协调任务与节点执行。</p><a href="#" class="enter-button" aria-label="进入系统"><span>进入系统</span><span class="arrow" aria-hidden="true">↗</span></a></article>
<article class="d-card"><span class="no">叁 / 03</span><div class="d-glyph">推</div><h3>模型推理</h3><p>云边协同支撑智能算法，完成多模态推理任务。</p><a href="#" class="enter-button" aria-label="进入系统"><span>进入系统</span><span class="arrow" aria-hidden="true">↗</span></a></article>
<article class="d-card"><span class="no">肆 / 04</span><div class="d-glyph">存</div><h3>存算分离</h3><p>让存算独立扩展，为高性能数据处理提供支撑。</p><a href="#" class="enter-button" aria-label="进入系统"><span>进入系统</span><span class="arrow" aria-hidden="true">↗</span></a></article>
</div></section></main><footer class="d-frame d-footer"><span>云边端协同 · 科研成果入口</span><span>感知 · 调度 · 推理 · 存算</span></footer></div></template>
