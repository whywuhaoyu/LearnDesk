<script setup lang="ts">
import {onMounted,ref,watch} from 'vue'
import {playbackRate,playbackRates} from '../course'
import {dailyIndex} from '../daily'

const props=defineProps<{section:'classroom'|'privacy';generation:string;root:string}>()
const emit=defineEmits<{review:[filter:'recall'|'review'];source:[];data:[]}>()
const light=ref(localStorage.getItem('learndesk.class-light')==='1'),speed=ref(playbackRate())
watch(light,v=>localStorage.setItem('learndesk.class-light',v?'1':'0'))
watch(speed,v=>localStorage.setItem('learndesk.playback-rate',String(v)))
const source=ref(''),feedback=ref<boolean>(),message=ref('正在核对本机设置…')
onMounted(async()=>{
  if(props.section!=='privacy')return
  try{
    const index=await dailyIndex()
    if(index.generation&&index.generation!==props.generation){
      message.value='学习库已切换，重新加载后再核对。'
      return
    }
    source.value=index.source
    feedback.value=index.feedback
    message.value=index.notice
  }catch{message.value='暂时无法读取每日阅读设置，请在目录设置中核对。'}
})
</script>
<template>
  <section class="setting-paper" v-if="section==='classroom'">
    <h2>课堂播放</h2>
    <div class="option-row">
      <div>课堂明暗<small>用于视频和讲义。图文课堂初次跟随软件主题，可在课堂里单独切换。</small></div>
      <select aria-label="课堂明暗" v-model="light"><option :value="false">深色</option><option :value="true">浅色</option></select>
    </div>
    <div class="option-row">
      <div>默认倍速<small>在课堂里调整倍速，也会同步到这里。</small></div>
      <select aria-label="默认倍速" v-model.number="speed"><option v-for="rate in playbackRates" :key="rate" :value="rate">{{rate}}×</option></select>
    </div>
    <h2>复习</h2>
    <div class="option-row"><div>今天回想<small>先自己想一遍，再核对原来的笔记和解释。</small></div><button @click="emit('review','recall')">开始回想</button></div>
    <div class="option-row"><div>随堂复习<small>查看小节练习中标记为待复习的题目。</small></div><button @click="emit('review','review')">查看待复习</button></div>
  </section>
  <section v-else class="setting-paper">
    <h2>个人资料</h2>
    <div class="option-row"><div>本地学习库<small>{{root}}</small></div><button @click="emit('data')">管理备份</button></div>
    <div class="option-row">
      <div>每日阅读目录<small>{{source||(feedback===undefined?'尚未核实':'尚未连接目录')}}</small><small v-if="message" role="status">{{message}}</small></div>
      <button @click="emit('source')">{{source?'目录与反馈':'查看目录设置'}}</button>
    </div>
    <h2>答题反馈</h2>
    <div class="option-row">
      <div>交给本机每日写作任务<small>关闭期间的新作答不会补发。个人问题、笔记、解释和证据不随答题反馈交付。</small></div>
      <strong>{{feedback===undefined?'待核对':feedback?'已开启':'已关闭'}}</strong>
    </div>
    <p>开启后，写作任务可以读取允许交付的答题记录。若任务使用云端服务，这部分记录也会随任务处理。可在每日阅读目录设置中查看具体字段和调整授权。</p>
  </section>
</template>
<style scoped>
.setting-paper p{margin:16px 0 10px;line-height:1.85;font-size:14px;color:var(--ui-muted)}
.setting-paper .option-row+h2{margin-top:14px}
.setting-paper strong{white-space:nowrap;font-size:14px}
</style>
