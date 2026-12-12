<script setup lang="ts">
import {computed,ref,reactive,watch,type UnwrapNestedRefs} from 'vue'
import {Cpu,Mic,Volume2,Search,X,ArrowUpRight} from 'lucide-vue-next'
import type {Desk} from '../desk'
import {api} from '../api'
const props=defineProps<{d:UnwrapNestedRefs<Desk>}>()
const query=ref(''),filter=ref('all'),feedback=ref('')
const search=ref<HTMLInputElement>()
const speechPending=ref(''),aiPending=ref(''),ttsPending=ref('')
const requestErrors=reactive<Record<string,string>>({})
const phaseName=(phase:string)=>({disabled:'未启用',stopped:'未启用',starting:'启动中',loading:'加载中',ready:'已就绪',stopping:'停用中',failed:'失败'} as Record<string,string>)[phase]||'未启用'
const isRunning=(phase:string)=>['starting','loading','ready','stopping'].includes(phase)
const models=computed(()=>[
  {id:'speech',label:'语音识别',name:'Paraformer 中英双语',engine:'sherpa-onnx · int8',icon:Mic,
    purpose:'将背诵转成文字，用于练习、书面复习和考试。',
    phase:speechPending.value||props.d.speech.model.phase,enabled:props.d.speech.model.enabled,
    pending:!!speechPending.value,message:props.d.speech.model.message,action:toggleSpeech},
  {id:'ai',label:'AI 评阅',name:props.d.aiStatus.model||props.d.ai.model,engine:'Ollama · 本机文本模型',icon:Cpu,
    purpose:'对照参考答案检查要点，也可整理导入的题目。',
    phase:aiPending.value||props.d.aiStatus.phase||'disabled',enabled:!!props.d.aiStatus.enabled,
    pending:!!aiPending.value,message:props.d.aiStatus.message,action:toggleAi},
  {id:'tts',label:'语音朗读',name:'Kokoro 中英双语',engine:'sherpa-onnx · v1.1',icon:Volume2,
    purpose:'在背诵教师中朗读题目和反馈，朗读结束后才开始收音。',
    phase:ttsPending.value||props.d.ttsStatus.phase,enabled:props.d.ttsStatus.enabled,
    pending:!!ttsPending.value,message:props.d.ttsStatus.message,action:toggleTts}
])
const running=computed(()=>models.value.filter(model=>isRunning(model.phase)).length)
watch(()=>models.value.map(model=>model.phase),(phases,previous)=>{
  phases.forEach((phase,index)=>{
    if(phase===previous[index]||!['ready','disabled','failed'].includes(phase))return
    const model=models.value[index]
    feedback.value=phase==='failed'?model.label+'：'+(model.message||'操作失败，请重试。'):model.label+(phase==='ready'?'已就绪。':'已停用。')
  })
})
const filters=computed(()=>[
  {id:'all',label:'全部',count:models.value.length},
  {id:'running',label:'运行中',count:running.value},
  {id:'inactive',label:'未启用',count:models.value.length-running.value}
])
const results=computed(()=>models.value.filter(model=>{
  const matches=(model.label+' '+model.name+' '+model.engine+' '+model.purpose).toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())
  return matches&&(filter.value==='all'||(filter.value==='running'?isRunning(model.phase):!isRunning(model.phase)))
}))
async function toggleSpeech(){
  const d=props.d,turnOff=d.speech.model.enabled
  requestErrors.speech='';speechPending.value=turnOff?'stopping':'loading'
  feedback.value=turnOff?'正在停用语音识别，已收到的文字会保留。':'正在加载语音识别模型。'
  d.speech.state.modelChanging=true
  try{
    if(turnOff){await d.teacher.pauseAndFlush();await d.speech.stop()}
    Object.assign(d.speech.model,await api('/speech/'+(turnOff?'disable':'enable'),{}))
    if(turnOff){await d.examFlush();await d.reviewFlush();await d.flush()}
  }catch(error){requestErrors.speech=error instanceof Error?error.message:String(error);feedback.value=requestErrors.speech;await d.speech.refresh().catch(()=>{})}
  finally{speechPending.value='';d.speech.state.modelChanging=false}
}
async function toggleAi(){
  const d=props.d,turnOff=!!d.aiStatus.enabled
  requestErrors.ai='';aiPending.value=turnOff?'stopping':'starting'
  feedback.value=turnOff?'正在停用 AI 评阅，本应用未完成的评阅与整理任务将取消。':'正在启用 AI 评阅。'
  try{if(turnOff)await d.teacher.pauseAndFlush();d.aiStatus=await api('/ai/'+(turnOff?'disable':'enable'),{});await d.poll()}
  catch(error){requestErrors.ai=error instanceof Error?error.message:String(error);feedback.value=requestErrors.ai}
  finally{aiPending.value=''}
}
async function toggleTts(){
  const d=props.d,turnOff=d.ttsStatus.enabled
  requestErrors.tts='';ttsPending.value=turnOff?'stopping':'loading'
  feedback.value=turnOff?'正在停止朗读并释放模型。':'正在加载语音朗读模型。'
  try{if(turnOff)await d.teacher.pauseAndFlush();d.ttsStatus=await api('/tts/'+(turnOff?'disable':'enable'),{})}
  catch(error){requestErrors.tts=error instanceof Error?error.message:String(error);feedback.value=requestErrors.tts}
  finally{ttsPending.value=''}
}
</script>
<template>
  <div class="model-manager">
    <div class="model-manager-tools">
      <label class="model-manager-search"><Search aria-hidden="true"/><input ref="search" v-model="query" aria-label="搜索模型" placeholder="搜索名称或用途"/><button v-if="query" type="button" aria-label="清空模型搜索" @click="query='';search?.focus()"><X aria-hidden="true"/></button></label>
      <div class="model-manager-filters" role="group" aria-label="模型运行筛选"><button v-for="item in filters" :key="item.id" type="button" :class="{selected:filter===item.id}" :aria-pressed="filter===item.id" @click="filter=item.id">{{item.label}}<span>{{item.count}}</span></button></div>
    </div>
    <div class="model-manager-list">
      <article v-for="model in results" :key="model.id" class="managed-model" :aria-label="model.label">
        <div class="managed-model-main">
          <span class="managed-model-icon"><component :is="model.icon" aria-hidden="true"/></span>
          <div class="managed-model-copy">
            <div class="managed-model-title"><span class="managed-model-purpose">{{model.label}}</span><h3>{{model.name}}</h3></div>
            <p class="managed-model-description">{{model.purpose}}</p>
            <span class="managed-model-engine">{{model.engine}}</span>
          </div>
        </div>
        <div class="managed-model-actions">
          <span class="managed-model-phase" :class="model.phase"><i aria-hidden="true"/>{{phaseName(model.phase)}}</span>
          <button type="button" :class="{enable:!model.enabled}" :aria-label="(model.enabled?'停用':'启用')+model.label" :disabled="d.busy||model.pending||model.phase==='stopping'" @click="model.action">{{model.enabled?'停用':model.phase==='failed'?'重试启用':'启用'}}<ArrowUpRight v-if="!model.enabled" aria-hidden="true"/></button>
        </div>
        <p v-if="requestErrors[model.id]||model.phase==='failed'" class="managed-model-error" role="alert">{{requestErrors[model.id]||model.message||'操作失败，请重试。'}}</p>
        <p v-else-if="['starting','loading','stopping'].includes(model.phase)" class="managed-model-progress">{{model.message||phaseName(model.phase)}}</p>
      </article>
      <div v-if="!results.length" class="model-manager-empty"><Search aria-hidden="true"/><strong>{{query?'没有找到匹配的模型':filter==='running'?'暂无运行中的模型':'暂无未启用的模型'}}</strong><p>{{query?'试试模型名称或“语音”“评阅”等用途。':'可以切换到“全部”查看已安装的模型。'}}</p><button type="button" @click="query='';filter='all'">查看全部模型</button></div>
    </div>
    <footer class="model-manager-footer"><p v-if="feedback" role="status">{{feedback}}</p><span><i aria-hidden="true"/>仅在本机运行 · 每次启动默认关闭</span></footer>
  </div>
</template>

<style scoped>
.model-manager{display:flex;flex-direction:column;width:100%;max-width:none;height:auto;min-width:0;min-height:0;gap:16px;background:transparent;box-shadow:none;color:var(--ui-ink)}
.model-manager-tools{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;padding:0;border:0;min-width:0}
.model-manager-search{display:flex;flex-direction:row;align-items:center;gap:8px;flex:1 1 220px;max-width:360px;min-width:0;height:auto;min-height:36px;padding:3px 10px;border:0;background:var(--ui-control)}
.model-manager .model-manager-search:focus-within{border-color:var(--ui-focus);box-shadow:0 0 0 1px var(--ui-focus)}
.model-manager-search>svg{width:16px;height:16px;flex-shrink:0;color:var(--ui-muted)}
.model-manager-search input:not([type=checkbox]):not([type=radio]){flex:1;min-width:0;min-height:28px;font-size:calc(12px * var(--font-scale,1));line-height:1.5;padding:4px 0;border:0;border-radius:0!important;background:transparent;box-shadow:none;outline:0}
.model-manager-search button{flex-shrink:0;min-height:28px;height:28px;width:28px;padding:4px;border:0;line-height:1;color:var(--ui-muted)}
.model-manager-filters{display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin:0;padding:3px;background:var(--ui-surface);border-radius:var(--radius-control)}
.model-manager .model-manager-filters button{min-height:28px;padding:4px 10px;border:0;border-radius:var(--radius-control)!important;color:var(--ui-muted);font-size:calc(12px * var(--font-scale,1));line-height:1.5}
.model-manager .model-manager-filters button:hover{background:#e9eaec;color:var(--ui-accent)}
.model-manager .model-manager-filters button.selected{background:var(--ui-accent);color:var(--ui-on-accent);font-weight:600}
.model-manager-filters button>span{color:inherit;font-size:calc(11px * var(--font-scale,1));font-variant-numeric:tabular-nums}
.model-manager-list{flex:none;min-width:0;overflow:visible;padding:0 20px;background:var(--ui-control);border-radius:var(--radius-card)}
.managed-model{display:flex;align-items:center;flex-wrap:wrap;gap:12px 20px;padding:20px 0;border-bottom:1px solid var(--ui-surface)}
.managed-model:last-child{border-bottom:0}
.managed-model-main{display:flex;align-items:flex-start;gap:12px;flex:1 1 calc(280px * var(--font-scale,1));min-width:0}
.managed-model-icon{width:34px;height:34px;border:0;background:var(--ui-surface);color:#404247}
.managed-model-icon svg{width:17px;height:17px}
.managed-model-copy{flex:1;min-width:0}
.managed-model-title{display:flex;align-items:center;flex-wrap:wrap;gap:5px 8px;min-width:0}
.managed-model-purpose{padding:2px 7px;border-radius:var(--radius-control);background:#f2f3f5;color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1));line-height:1.5}
.managed-model h3{margin:0;color:var(--ui-ink);font-size:calc(14px * var(--font-scale,1));line-height:1.5;font-weight:600}
.managed-model-description{margin:6px 0 4px;color:var(--ui-muted);font-size:calc(12px * var(--font-scale,1));line-height:1.7;overflow-wrap:anywhere}
.managed-model-engine{color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1));line-height:1.6}
.managed-model-actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px;max-width:100%;margin-left:auto}
.managed-model-phase{min-height:26px;padding:4px 9px;border-radius:var(--radius-control);background:#f5f5f5;color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1));line-height:1.5}
.managed-model-phase.ready{color:var(--ui-ink)}
.managed-model-phase.failed{color:#dc2626}
.managed-model-phase.loading,.managed-model-phase.starting,.managed-model-phase.stopping{color:#b45309}
.managed-model-actions>button{min-width:72px;min-height:38px;max-width:100%;padding:8px 14px;border:1px solid var(--ui-line);background:var(--ui-control);color:var(--ui-ink);font-size:calc(13px * var(--font-scale,1));line-height:1.5;white-space:normal}
.managed-model-actions>button.enable{border-color:var(--ui-accent);background:var(--ui-accent);color:var(--ui-on-accent)}
.managed-model-actions>button.enable:hover:not(:disabled){background:var(--ui-accent);border-color:var(--ui-accent)}
.managed-model-actions>button svg{width:13px;height:13px}
.managed-model-error,.managed-model-progress{flex-basis:100%;min-width:0;margin:0;font-size:calc(12px * var(--font-scale,1));line-height:1.7}
.model-manager-empty{padding:36px 12px;gap:10px}
.model-manager-empty strong{color:var(--ui-ink);font-size:calc(13px * var(--font-scale,1))}
.model-manager-empty p{color:var(--ui-muted);font-size:calc(12px * var(--font-scale,1))}
.model-manager-empty button{font-size:calc(12px * var(--font-scale,1))}
.model-manager-footer{padding:0;border:0;background:transparent;color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1));line-height:1.7}
.model-manager-footer>p{margin:0 0 10px;color:var(--ui-ink);font-size:calc(12px * var(--font-scale,1))}
.model-manager-footer>span{align-items:baseline}
.model-manager-footer i{flex-shrink:0;background:var(--ui-muted)}
.model-manager .model-manager-search{min-height:36px;border:1px solid var(--ui-line);border-radius:min(var(--radius-control),6px)!important;background:var(--ui-control)}
.model-manager .model-manager-filters{min-height:36px;border:1px solid var(--ui-line);border-radius:min(var(--radius-control),6px);padding:3px;background:var(--ui-surface)}
.model-manager .model-manager-filters button{min-height:28px;border-radius:min(var(--radius-control),4px)!important}
.model-manager .model-manager-filters button.selected{background:var(--ui-control);color:var(--ui-ink);box-shadow:0 1px 2px #00000008}
.model-manager-list{padding:0;background:transparent;border-radius:0}.managed-model{padding:18px 0;border-color:var(--ui-line)}
.managed-model-icon{display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;width:32px;height:32px;border:1px solid var(--ui-line);border-radius:min(var(--radius-control),6px)!important;background:var(--ui-control);color:var(--ui-muted)}
.managed-model-actions>button{min-height:36px;border-radius:min(var(--radius-control),6px)!important;padding:6px 12px}.managed-model-actions>button svg{display:none}
.managed-model-phase,.managed-model-purpose{border-radius:min(var(--radius-control),4px);background:var(--ui-surface);color:var(--ui-muted)}
@media(max-width:650px){.model-manager-search{flex-basis:100%;max-width:none}.model-manager-filters{max-width:100%}.model-manager-list{padding:0 16px}.managed-model{padding:18px 0}.managed-model-main{flex-basis:100%}.managed-model-actions{width:100%;justify-content:space-between}}
</style>
