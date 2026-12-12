<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import {computed,ref,watch} from 'vue'
import {ChevronLeft,ChevronRight,Download} from 'lucide-vue-next'
import {api} from '../api'
import {sourceRange,type Source} from '../types'
const props=defineProps<{source:Source;jobId?:string}>()
const text=ref(''),showText=ref(false),scale=ref(100)
const cursor=ref(1),error=ref(''),loading=ref(false),data=ref<{name:string;kind:string;sheet:string;total:number;blocks:{index:number;kind:string;text:string;rows:string[][];images:string[];warning:string}[]}|null>(null)
const pdf=computed(()=>!props.source.kind||props.source.kind==='pdf'),total=ref(1)
let sequence=0
async function load(){
  const seq=++sequence;error.value='';loading.value=true
  try{
    if(pdf.value){const info=await api('/documents/'+encodeURIComponent(props.source.document_id));if(seq===sequence)total.value=info.pages;if(props.jobId&&showText.value){const value=await api(`/imports/${props.jobId}/pages/${cursor.value}/text`);if(seq===sequence)text.value=value.text}}
    else{const result=await api(`/documents/${encodeURIComponent(props.source.document_id)}/preview?start=${cursor.value}&limit=30&sheet=${encodeURIComponent(props.source.sheet||'')}`);if(seq===sequence){data.value=result;total.value=result.total}}
  }catch(e){if(seq===sequence)error.value=e instanceof Error?e.message:String(e)}finally{if(seq===sequence)loading.value=false}
}
watch(()=>JSON.stringify(props.source),()=>{cursor.value=Number(sourceRange(props.source)[0]);data.value=null;void load()},{immediate:true})
function step(delta:number){cursor.value=Math.max(1,Math.min(total.value,cursor.value+delta*(pdf.value?1:30)));void load()}
function jump(){cursor.value=Math.max(1,Math.min(total.value,Number(cursor.value)||1));void load()}
watch(showText,()=>void load())
defineExpose({page:()=>cursor.value})
</script>
<template><div class="document-preview"><div class="document-preview-tools"><button class="icon" :disabled="cursor<=1||loading" aria-label="原文上一段" @click="step(-1)"><ChevronLeft/></button><input v-if="pdf" type="number" min="1" :max="total" v-model.number="cursor" aria-label="原文页码" @change="jump" style="width:70px"/><span>{{source.kind==='sheet'?source.sheet+' · ':''}}{{cursor}} / {{total}} {{pdf?'页':source.kind==='docx'?'块':'行'}}</span><button class="icon" :disabled="cursor+(pdf?0:29)>=total||loading" aria-label="原文下一段" @click="step(1)"><ChevronRight/></button><AppSelect v-model="scale" label="原文缩放" :options="[{'value':75,'label':'75%'},{'value':100,'label':'100%'},{'value':150,'label':'150%'}] as const" v-if="pdf"/><button v-if="pdf&&jobId" @click="showText=!showText">{{showText?'看原页':'提取文本'}}</button><a :href="`/api/documents/${encodeURIComponent(source.document_id)}/original`" download><Download/>原件</a></div><p v-if="error" role="alert" class="pad">{{error}}</p><div class="document-preview-scroll"><pre v-if="pdf&&showText" class="preserve">{{text}}</pre><img v-else-if="pdf&&!error" :style="{width:scale+'%'}" :key="source.document_id+cursor" class="document-page" :src="`/api/documents/${encodeURIComponent(source.document_id)}/pages/${cursor}`" :alt="'原文第 '+cursor+' 页'" @error="error='原页载入失败，请重新打开原文'"/><template v-else-if="data"><article v-for="block in data.blocks" :key="block.index" class="source-block" :class="{located:block.index>=Number(sourceRange(source)[0])&&block.index<=Number(sourceRange(source)[1])}"><small>{{block.index}}{{source.kind==='docx'?' · '+(block.kind==='table'?'表格':'段落'):''}}</small><div class="source-table-scroll" v-if="block.rows?.length"><table><tbody><tr v-for="(row,i) in block.rows" :key="i"><td v-for="(cell,j) in row" :key="j">{{cell}}</td></tr></tbody></table></div><p v-else class="preserve">{{block.text||'（空行）'}}</p><img v-for="path in block.images" :key="path" :src="'/api/'+path" alt="原文图片"/><p v-if="block.warning" class="source-warning">{{block.warning}}</p></article></template><p v-else-if="loading" class="pad">正在读取原文…</p></div></div></template>
