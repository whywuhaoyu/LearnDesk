<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {ExternalLink,Play,RotateCcw} from 'lucide-vue-next'
import {native} from '../api'
import type {Resource} from '../course'
const props=defineProps<{resource:Resource;slotName:'primary'|'companion';visible:boolean;resume:number;page?:number}>()
const emit=defineEmits<{time:[seconds:number];error:[message:string]}>()
const surface=ref<HTMLDivElement>()
const open=ref(false),loading=ref(false),error=ref(''),activeUrl=ref('')
const desktop=!!window.__TAURI__
let observer:ResizeObserver|undefined,timer:ReturnType<typeof setInterval>|undefined
let disposed=false,requested=false,polling=false,loadedKey='',seek:number|undefined,writer=Promise.resolve()
function original(){
  const url=new URL(props.resource.url!)
  if(url.protocol!=='https:'&&url.protocol!=='http:')throw Error('不支持这个地址')
  if(props.resource.kind==='pdf'&&props.page)url.hash='page='+props.page
  return url
}
const host=computed(()=>{try{return original().host}catch{return ''}})
function mediaKey(u:URL){
  if(u.hostname.endsWith('youtube.com')&&u.pathname==='/watch')return 'yt-'+u.searchParams.get('v')
  const bv=u.pathname.match(/\/video\/(BV[0-9A-Za-z]+)/)?.[1]||u.searchParams.get('bvid')
  return bv?'bv-'+bv+'-'+(u.searchParams.get('p')||'1'):''
}
function bounds(){
  const r=surface.value?.getBoundingClientRect()
  if(!props.visible||!r||r.width<5||r.height<5)return {x:0,y:0,width:0,height:0,pixelRatio:window.devicePixelRatio}
  return {x:r.left,y:r.top,width:r.width,height:r.height,pixelRatio:window.devicePixelRatio}
}
function serialize(work:()=>Promise<void>){
  writer=writer.catch(()=>{}).then(work).catch(e=>{if(!disposed){error.value=String(e);emit('error',String(e))}})
  return writer
}
function resize(){
  if(!desktop)return
  void serialize(async()=>{
    if(disposed||!open.value)return
    await native('reader_resize',{...bounds(),slot:props.slotName})
  })
}
async function start(){
  if(!desktop){await external();return}
  requested=true
  loading.value=true;error.value=''
  await nextTick()
  await serialize(async()=>{
    const box=bounds()
    if(disposed||!box.width)return
    const url=original()
    loadedKey=mediaKey(url)
    seek=props.resume?Math.round(props.resume):undefined
    await native('reader_open',{...box,slot:props.slotName,url:url.href})
    activeUrl.value=url.href
    open.value=true
  })
  loading.value=false
  if(!props.visible)resize()
}
async function status(){
  if(!desktop||!open.value||disposed||polling||!props.visible)return
  polling=true
  try{
    const info=await native<{error:string;media?:{key:string;seconds:number}}>('reader_status',{
      slot:props.slotName,mediaKey:loadedKey||null,resumeSeconds:seek??null})
    if(disposed)return
    if(info.error){
      error.value=info.error
      await hideNative()
      return
    }
    if(info.media&&info.media.key===loadedKey){seek=undefined;emit('time',info.media.seconds)}
  }catch(e){if(!disposed){error.value=String(e);await hideNative()}}
  finally{polling=false}
}
async function external(){
  const url=original()
  if(desktop){await native('open_web_link',{url:url.href}).catch(e=>emit('error',String(e)))}
  else window.open(url.href,'_blank','noopener,noreferrer')
}
async function hideNative(){
  if(!desktop)return
  await serialize(async()=>{
    if(open.value)await native('reader_close',{slot:props.slotName})
    open.value=false
  })
}
watch(()=>props.visible,async shown=>{
  await nextTick()
  if(shown&&requested&&!open.value&&!error.value){await start();return}
  resize()
})
function seekTo(seconds:number){
  seek=Math.round(seconds)
  void status()
}
async function toPage(){if(open.value&&original().href!==activeUrl.value)await start()}
onMounted(()=>{
  observer=new ResizeObserver(resize)
  if(surface.value)observer.observe(surface.value)
  window.addEventListener('resize',resize)
  timer=setInterval(()=>void status(),1800)
})
onUnmounted(()=>{
  disposed=true;observer?.disconnect();clearInterval(timer)
  window.removeEventListener('resize',resize)
  void hideNative()
})
defineExpose({hideNative,seekTo,toPage,resize,status})
</script>

<template>
  <div class="web-surface" ref="surface">
    <div v-if="!open" class="web-wait">
      <h3>{{resource.title}}</h3>
      <small>{{[resource.author,host,resource.access].filter(Boolean).join(' · ')}}</small>
      <p v-if="error" role="alert">{{error}}</p>
      <div class="row wrap">
        <button v-if="desktop" class="primary" :disabled="loading" @click="start">
          <component :is="error?RotateCcw:Play"/>{{loading?'正在连接…':error?'重试':resource.kind==='video'?'播放原课':'查看原文'}}
        </button>
        <button class="plain" @click="external"><ExternalLink/>在浏览器打开</button>
      </div>
      <small v-if="!desktop">桌面版可在课堂内打开原站。</small>
    </div>
  </div>
</template>
<style scoped>
.web-surface{width:100%;height:100%;position:relative;display:grid;align-items:center;justify-items:center;overflow:auto;min-height:0;min-width:0}
.web-wait{max-width:42em;padding:20px;display:flex;flex-direction:column;align-items:center;gap:15px;text-align:center;overflow-wrap:anywhere}
.web-wait .row{justify-content:center}
.web-wait h3{font-size:18px}
</style>
