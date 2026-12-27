<script setup lang="ts">
import {ArrowRight,BookOpen,FolderInput,FolderOpen,MessageCircleQuestion,Newspaper} from 'lucide-vue-next'
import {captureInquiry} from '../inquiry'
defineProps<{today:string}>()
defineEmits<{collect:[];examples:[];read:[];library:[];import:[]}>()
</script>

<template>
  <main class="ui panel new-study" aria-label="开始使用知习">
    <div class="intro">
      <header>
        <div class="row wrap between"><h1>今天 · 书桌已就绪</h1><small>{{today}}</small></div>
        <p>从一份资料、一篇文章，或一个想弄明白的问题开始。</p>
      </header>
      <div class="starts">
        <section>
          <div class="row between"><b>01　建立课程</b><FolderOpen/></div>
          <h2>从已有资料建课</h2>
          <p>把视频、讲义和练习编排成课，原文件留在原处。</p>
          <button class="example" @click="$emit('examples')"><BookOpen/><span>先试试 AI 入门和 Java 实践示例</span><ArrowRight/></button>
          <button class="primary" @click="$emit('collect')">从已有资料建课</button>
        </section>
        <section>
          <div class="row between"><b>02　每日阅读</b><Newspaper/></div>
          <h2>读一篇每日文章</h2>
          <p>连接本机归档，按自己的节奏阅读、摘录和回想。</p>
          <small>选择归档里的「00-每日阅读.md」即可。</small>
          <button @click="$emit('read')">连接每日阅读</button>
        </section>
        <section>
          <div class="row between"><b>03　记下疑问</b><MessageCircleQuestion/></div>
          <h2>记下第一个问题</h2>
          <p>先留下一句疑问，等看到能解释它的材料，再补上证据。</p>
          <small>比如，平均分提高说明每个人都进步了吗？</small>
          <button @click="captureInquiry()">记下第一个问题</button>
        </section>
      </div>
      <footer class="row wrap">
        <button class="link" @click="$emit('library')"><FolderOpen/>添加自己的学习资料</button>
        <button class="link" @click="$emit('import')"><FolderInput/>导入课程包</button>
      </footer>
    </div>
  </main>
</template>

<style scoped>
.new-study{container-type:inline-size}
.intro{max-width:1120px;margin:0 auto}
header{padding-bottom:18px;border-bottom:1px solid var(--ui-line)}
header h1{font-size:clamp(24px,2.6cqw,32px);letter-spacing:.02em}
.intro p{font-size:15px;line-height:1.85;color:var(--ui-muted)}
header p{margin-top:10px}
.starts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:clamp(12px,1.65cqw,22px);margin:26px 0 18px}
.starts section{display:grid;grid-template-rows:auto auto 1fr auto auto;gap:13px;min-width:0;border:1px solid var(--ui-line);background:var(--ui-control);border-radius:8px;padding:clamp(17px,2cqw,25px)}
.starts section>.row{color:var(--ui-accent);font-size:13px}
.starts section:nth-child(2)>.row{color:var(--iq-brass,#955c35)}
.starts section:nth-child(3)>.row{color:var(--daily-positive,#287062)}
.starts h2{font-size:clamp(18px,1.8cqw,22px);line-height:1.5}
.starts small,.ui .example{color:var(--ui-muted);background:var(--ui-page);padding:12px 13px;display:flex;align-items:center;white-space:normal;line-height:1.7;font-size:13px;min-height:48px;border-radius:5px;text-align:left}
.ui .example{border-color:var(--ui-line);gap:8px;font-weight:400;color:var(--ui-accent)}
.ui .example:hover{background:var(--ui-hover)}
.example span{flex:1}
.starts section>button:last-child{min-height:40px}
@container(max-width:810px){
  .starts{gap:10px;margin:16px 0}
  .starts section{padding:14px;gap:10px}
  .starts small,.ui .example{min-height:74px;padding:8px}
  .example svg{display:none}
  .intro p{font-size:14px}
}
@container(max-width:630px){
  .starts{grid-template-columns:1fr}
  .starts section{grid-template-rows:auto;grid-template-columns:minmax(0,1fr) auto}
  .starts .row,.starts small{display:none}
  .starts p,.example{grid-column:1/-1}
  .starts section>button:last-child{grid-area:1/2}
  .starts section h2{align-self:center}
}
</style>
