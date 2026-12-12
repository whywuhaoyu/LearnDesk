<script setup lang="ts">
import {nextTick,onMounted,onUnmounted,ref,watch} from 'vue'

const props=withDefaults(defineProps<{modelValue:string;disabled?:boolean;label?:string;compact?:boolean}>(),{disabled:false,label:'Markdown 笔记正文',compact:false})
const emit=defineEmits<{'update:modelValue':[value:string];save:[]}>()
const frame=ref<HTMLIFrameElement>(),ready=ref(false),error=ref('')
const channel=crypto.randomUUID(),src='/note-editor.html?channel='+encodeURIComponent(channel)
let observer:MutationObserver|undefined,disposed=false,receivedValue=props.modelValue,serial=0
const waiting=new Map<number,{resolve:()=>void;reject:(e:Error)=>void;timer:ReturnType<typeof setTimeout>}>()
function post(value:Record<string,unknown>){frame.value?.contentWindow?.postMessage({channel,...value},location.origin)}
function theme(){
  const style=getComputedStyle(document.documentElement),vars:Record<string,string>={}
  for(const key of ['--ui-page','--ui-control','--ui-surface','--ui-hover','--ui-ink','--ui-muted','--ui-line','--ui-accent','--ui-on-accent','--ui-focus','--font-scale','--font-ui'])vars[key]=style.getPropertyValue(key)
  post({type:'theme',vars,fontFamily:getComputedStyle(document.body).fontFamily})
}
function initialize(){post({type:'init',value:props.modelValue,disabled:props.disabled,label:props.label,compact:props.compact});theme()}
function receive(event:MessageEvent){
  if(event.origin!==location.origin||event.source!==frame.value?.contentWindow||event.data?.channel!==channel)return
  const data=event.data
  if(data.type==='loaded'){initialize();return}
  if(data.type==='ready'){ready.value=true;error.value='';return}
  if(data.type==='change'&&typeof data.value==='string'){receivedValue=data.value;emit('update:modelValue',data.value);return}
  if(data.type==='save'){emit('save');return}
  if(data.type==='error'){error.value=String(data.message||'编辑器尚未准备好，请稍后重试。');return}
  if(data.type==='flushed'){
    const item=waiting.get(data.id);if(!item)return
    clearTimeout(item.timer);waiting.delete(data.id)
    if(data.error)item.reject(new Error(String(data.error)));else{if(typeof data.value==='string'&&data.value!==receivedValue){receivedValue=data.value;emit('update:modelValue',data.value)}item.resolve()}
  }
}
async function flush(){
  if(disposed)throw new Error('笔记编辑器已关闭，当前保存没有完成。')
  if(!ready.value)throw new Error(error.value||'笔记编辑器正在准备，请稍候再保存或离开。')
  await new Promise<void>((resolve,reject)=>{const id=++serial,timer=setTimeout(()=>{waiting.delete(id);reject(new Error('笔记编辑器尚未回应，正文仍保留，请稍后重试保存。'))},5000);waiting.set(id,{resolve,reject,timer});post({type:'flush',id})})
  await nextTick()
}
watch(()=>props.modelValue,value=>{if(value!==receivedValue){receivedValue=value;post({type:'value',value})}})
watch(()=>props.disabled,value=>post({type:'disabled',value}))
onMounted(()=>{window.addEventListener('message',receive);observer=new MutationObserver(theme);observer.observe(document.documentElement,{attributes:true,attributeFilter:['style','class','data-palette']})})
onUnmounted(()=>{disposed=true;observer?.disconnect();window.removeEventListener('message',receive);for(const item of waiting.values()){clearTimeout(item.timer);item.reject(new Error('笔记编辑器已关闭，保存未完成。'))}waiting.clear()})
defineExpose({flush})
</script>
<template>
<section class="markdown-editor" :class="{'is-compact':compact}" :aria-label="label">
  <p v-if="!ready&&!error" class="markdown-editor-status" role="status">正在准备笔记编辑器…</p>
  <p v-if="error" class="markdown-editor-status" role="alert">{{error}}</p>
  <iframe ref="frame" :src="src" :title="label" sandbox="allow-scripts allow-same-origin" @load="initialize"/>
</section>
</template>
<style scoped>
.markdown-editor{display:flex;flex:1;flex-direction:column;min-width:0;min-height:420px;background:var(--ui-control);overflow:hidden}.markdown-editor iframe{display:block;flex:1;width:100%;min-height:420px;border:0;background:var(--ui-control)}.markdown-editor-status{flex:none;margin:0;padding:10px 16px;font-size:calc(12px * var(--font-scale,1));color:var(--ui-muted)}.markdown-editor.is-compact{min-height:320px;border:1px solid var(--ui-line);border-radius:6px}.markdown-editor.is-compact iframe{height:360px;min-height:320px;flex:auto}
</style>
