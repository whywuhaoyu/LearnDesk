<script setup lang="ts">
import {computed,type UnwrapNestedRefs} from 'vue'
import {Mic,Square} from 'lucide-vue-next'
import type {Desk} from '../desk'
import {speechKey,type SpeechContext} from '../speech'
const props=defineProps<{d:UnwrapNestedRefs<Desk>;context:SpeechContext;value:string;disabled?:boolean}>()
const emit=defineEmits<{text:[value:string]}>()
const active=computed(()=>props.d.speech.matches(props.context))
const preparing=computed(()=>active.value&&['confirming','loading'].includes(props.d.speech.state.status))
const buttonLabel=computed(()=>!active.value?'语音输入':preparing.value?'取消等待':props.d.speech.state.status==='starting'?'取消启动':props.d.speech.state.status==='stopping'?'停止中…':'停止录音')
const duration=computed(()=>String(Math.floor(props.d.speech.state.seconds/60)).padStart(2,'0')+':'+String(props.d.speech.state.seconds%60).padStart(2,'0'))
async function toggle(){
  if(active.value){await props.d.speech.stop();return}
  const context={...props.context},key=speechKey(context)
  await props.d.speech.start(context,props.value,text=>emit('text',text),()=>!props.disabled&&speechKey(props.context)===key)
}
</script>
<template>
  <div class="speech-input" :class="{recording:active}" @click.prevent.stop>
    <button type="button" :disabled="disabled||d.busy||(!active&&(d.speech.state.modelChanging||d.speech.model.phase==='stopping'))||(!!d.speech.state.key&&!active)||active&&d.speech.state.status==='stopping'" @click="toggle"><component :is="active?Square:Mic"/>{{buttonLabel}}</button>
    <span v-if="preparing" role="status">{{d.speech.state.status==='confirming'?'等待启用确认，取消后不会录音':'正在加载模型，准备好后开始录音'}}</span>
    <span v-else-if="active" role="status">{{d.speech.state.status==='starting'?'正在打开麦克风…':d.speech.state.status==='stopping'?'正在停止，已识别文字会保留。':duration+' · 边说边识别，停止后可编辑'}}</span>
    <span v-else-if="d.speech.model.phase==='stopping'">语音识别正在停用，请稍候</span>
    <span v-else-if="!d.speech.model.enabled">首次使用前会请你确认启用语音识别</span>
    <span v-else-if="!d.speech.model.ready">模型加载中，点击后等待就绪再开始</span>
    <span v-else>本机离线识别 · 停止后可编辑、继续追加</span>
  </div>
</template>
