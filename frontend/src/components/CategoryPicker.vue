<script setup lang="ts">
/** 共用的分类路径选择器，弹层留在所属对话框内并进入浏览器顶层。
 * @author why
 */
import {computed,nextTick,onUnmounted,ref,watch} from 'vue'
import {Check,ChevronDown,Folder,Layers,Search} from 'lucide-vue-next'
import type {CategoryOption} from '../material_types'

const props=withDefaults(defineProps<{
  modelValue:string;options:CategoryOption[];label:string;disabled?:boolean
  roots?:{id:string;name:string;description?:string}[]
}>(),{disabled:false,roots:()=>[{id:'',name:'未分类'}]})
const emit=defineEmits<{'update:modelValue':[value:string]}>()
const trigger=ref<HTMLButtonElement|null>(null),panel=ref<HTMLDivElement|null>(null),search=ref<HTMLInputElement|null>(null)
const open=ref(false),query=ref(''),active=ref(0)
const keyboardActive=ref(false)
const rows=computed(()=>[
  ...props.roots.map(row=>({...row,path:row.name,depth:0,parentPath:row.description||'',root:true})),
  ...props.options.map(row=>({...row,parentPath:row.path.split(' / ').slice(0,-1).join(' / '),root:false}))
])
const chosen=computed(()=>rows.value.find(row=>row.id===props.modelValue))
const visible=computed(()=>rows.value.filter(row=>(row.path+' '+row.name).toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))
const uid='category-'+Math.random().toString(36).slice(2)
function position(){
  if(!trigger.value||!panel.value||!open.value)return
  const rect=trigger.value.getBoundingClientRect(),space=12,gap=8,scale=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale'))||1
  const width=Math.min(window.innerWidth-space*2,Math.max(rect.width,Math.min(360*scale,460)))
  const below=window.innerHeight-rect.bottom-gap-space,above=rect.top-gap-space,useAbove=below<Math.min(240,window.innerHeight*.4)&&above>below
  const maxHeight=Math.max(120,Math.min(440*scale,useAbove?above:below))
  Object.assign(panel.value.style,{width:width+'px',maxHeight:maxHeight+'px',left:Math.max(space,Math.min(rect.left,window.innerWidth-width-space))+'px',top:'0px'})
  const height=panel.value.getBoundingClientRect().height
  panel.value.style.top=(useAbove?Math.max(space,rect.top-gap-height):Math.min(rect.bottom+gap,window.innerHeight-height-space))+'px'
}
function close(restoreFocus=false){
  if(panel.value?.matches(':popover-open'))panel.value.hidePopover()
  open.value=false
  keyboardActive.value=false
  if(restoreFocus)trigger.value?.focus({preventScroll:true})
}
function outsideInteraction(event:Event){
  const target=event.target
  if(open.value&&target instanceof Node&&!trigger.value?.contains(target)&&!panel.value?.contains(target))close()
}
function windowBlur(){if(open.value)close()}
async function show(fromKeyboard=false){
  if(props.disabled)return
  query.value='';active.value=Math.max(0,rows.value.findIndex(row=>row.id===props.modelValue));open.value=true
  await nextTick();keyboardActive.value=fromKeyboard;panel.value?.showPopover();position();search.value?.focus({preventScroll:true});scrollActive()
}
function toggle(){if(open.value)close(true);else void show()}
function syncPopover(){open.value=!!panel.value?.matches(':popover-open')}
function scrollActive(){void nextTick(()=>panel.value?.querySelector('#'+uid+'-option-'+active.value)?.scrollIntoView({block:'nearest'}))}
function select(value:string){emit('update:modelValue',value);close(true)}
function keydown(event:KeyboardEvent){
  if(event.isComposing||event.ctrlKey||event.metaKey||event.altKey)return
  if(!open.value){if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){event.preventDefault();event.stopPropagation();void show(true).then(()=>{if(event.key==='Home'||event.key==='End'){active.value=event.key==='Home'?0:Math.max(0,visible.value.length-1);scrollActive()}})}return}
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close(true);return}
  if(event.key==='Tab'){close(true);return}
  if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
    event.preventDefault();event.stopPropagation()
    keyboardActive.value=true
    active.value=event.key==='Home'?0:event.key==='End'?Math.max(0,visible.value.length-1):Math.max(0,Math.min(visible.value.length-1,active.value+(event.key==='ArrowDown'?1:-1)))
    scrollActive()
  }else if(event.key==='Enter'){
    event.preventDefault();event.stopPropagation();const row=visible.value[active.value];if(row)select(row.id)
  }
}
watch(query,()=>{keyboardActive.value=false;active.value=0;void nextTick(position)})
watch(()=>props.disabled,value=>{if(value)close()})
watch(()=>props.modelValue,()=>{if(open.value){active.value=Math.max(0,visible.value.findIndex(row=>row.id===props.modelValue));scrollActive()}})
watch(visible,()=>{active.value=Math.min(active.value,Math.max(0,visible.value.length-1));void nextTick(position)})
window.addEventListener('resize',position)
window.addEventListener('scroll',position,true)
document.addEventListener('pointerdown',outsideInteraction,true)
document.addEventListener('focusin',outsideInteraction,true)
window.addEventListener('blur',windowBlur)
onUnmounted(()=>{close();window.removeEventListener('resize',position);window.removeEventListener('scroll',position,true);document.removeEventListener('pointerdown',outsideInteraction,true);document.removeEventListener('focusin',outsideInteraction,true);window.removeEventListener('blur',windowBlur)})
</script>

<template>
  <div class="category-picker" @keydown="keydown">
    <button ref="trigger" type="button" class="category-picker-trigger" role="combobox" :aria-label="label" aria-haspopup="listbox" :aria-controls="uid" :aria-expanded="open" :disabled="disabled" :title="chosen?.path" @click="toggle">
      <Folder aria-hidden="true"/><span class="category-picker-value"><span>{{chosen?.name||'选择分类'}}</span></span><ChevronDown class="category-picker-chevron" :class="{'is-open':open}" aria-hidden="true"/>
    </button>
    <div :id="uid" ref="panel" popover="auto" class="category-picker-menu" @toggle="syncPopover">
      <div class="category-picker-search"><Search aria-hidden="true"/><input ref="search" v-model="query" role="searchbox" :aria-label="label+'搜索'" placeholder="搜索分类名称或路径" :aria-controls="uid+'-list'" :aria-activedescendant="visible.length?uid+'-option-'+active:undefined" autocomplete="off"/></div>
      <div :id="uid+'-list'" class="category-picker-options" role="listbox" :aria-label="label+'选项'">
        <button v-for="(row,index) in visible" :id="uid+'-option-'+index" :key="row.id" type="button" role="option" tabindex="-1" class="category-picker-option" :class="{'is-selected':row.id===modelValue,'is-active':keyboardActive&&index===active}" :aria-selected="row.id===modelValue" :style="{'--category-depth':Math.min(row.depth,4)}" :title="row.path" @pointermove="keyboardActive=false;active=index" @click="select(row.id)">
          <component :is="row.root?Layers:Folder" class="category-picker-option-icon" aria-hidden="true"/><span class="category-picker-option-text"><strong>{{row.name}}</strong><small v-if="row.parentPath">{{row.parentPath}}</small></span><Check v-if="row.id===modelValue" class="category-picker-check" aria-hidden="true"/><span v-else class="category-picker-check-space"/>
        </button>
        <div v-if="!visible.length" class="category-picker-empty"><p>没有匹配的分类</p><button type="button" @click="query='';search?.focus()">清空搜索</button></div>
      </div>
      <div class="category-picker-hint">↑ ↓ 选择<span>Enter 确认 · Esc 关闭</span></div>
    </div>
  </div>
</template>

<style scoped>
.category-picker{--category-radius:min(var(--radius-control),6px);width:100%;min-width:0;position:relative}
.category-picker .category-picker-trigger{display:flex;align-items:center;justify-content:flex-start;gap:9px;width:100%;min-height:36px;height:auto;padding:6px 10px;border:1px solid var(--ui-line);border-radius:var(--category-radius)!important;background:var(--ui-control);color:var(--ui-ink);font-size:calc(13px * var(--font-scale));line-height:1.5;text-align:left;font-weight:400}
.category-picker-trigger>svg{width:16px;height:16px;flex-shrink:0;color:var(--ui-muted)}.category-picker-trigger>span{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.category-picker .category-picker-trigger:hover,.category-picker-trigger[aria-expanded=true]{border-color:var(--ui-line);background:var(--ui-surface)}.category-picker-trigger .category-picker-chevron{width:14px;height:14px;transition:transform .12s}.category-picker-chevron.is-open{transform:rotate(180deg)}
.category-picker-value{display:block}.category-picker-value>span{display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;min-width:0}.category-picker-empty>button{margin-top:10px;font-size:inherit}
.category-picker-menu{position:fixed;inset:auto;margin:0;padding:0;box-sizing:border-box;min-width:0;overflow:hidden;flex-direction:column;border:1px solid var(--ui-line);border-radius:var(--category-radius)!important;background:var(--ui-control);color:var(--ui-ink);font-family:var(--font-ui);font-size:calc(13px * var(--font-scale));box-shadow:0 3px 10px color-mix(in srgb,var(--ui-ink) 10%,transparent)}
.category-picker-menu:popover-open{display:flex}.category-picker-menu:not(:popover-open){display:none}.category-picker-menu::backdrop{background:transparent}
.category-picker-search{display:flex;align-items:center;gap:9px;padding:11px 14px;border-bottom:1px solid var(--ui-line);flex-shrink:0}.category-picker-search>svg{width:16px;height:16px;color:var(--ui-muted);flex-shrink:0}.category-picker-search input{border:0!important;border-radius:0!important;outline:none!important;box-shadow:none!important;padding:0!important;min-height:24px;width:100%;background:transparent;color:var(--ui-ink);font-size:inherit}
.category-picker-options{overflow:auto;overscroll-behavior:contain;min-height:0;padding:6px;flex:1}
.category-picker-options .category-picker-option{display:flex;align-items:center;justify-content:flex-start;gap:10px;width:100%;min-width:0;min-height:42px;padding:10px 10px 10px calc(10px + var(--category-depth,0)*10px);border:1px solid transparent;border-radius:min(var(--radius-control),4px)!important;box-shadow:none!important;background:transparent;color:var(--ui-ink);white-space:normal;text-align:left;font-size:inherit;line-height:1.5}
.category-picker-options .category-picker-option:hover,.category-picker-options .category-picker-option.is-active{background:var(--ui-hover);border-color:var(--ui-line)}.category-picker-options .category-picker-option.is-selected{color:var(--ui-ink);border-color:transparent;background:var(--ui-surface)}.category-picker-options .category-picker-option.is-active{outline:2px solid var(--ui-focus);outline-offset:-3px}
.category-picker-option-icon{width:15px;height:15px;flex-shrink:0;color:var(--ui-muted)}.category-picker-option-text{display:flex;flex-direction:column;gap:2px;flex:1;min-width:0;overflow:hidden}.category-picker-option-text strong{overflow:hidden;white-space:nowrap;text-overflow:ellipsis;font-weight:500}.category-picker-option.is-selected strong{font-weight:600}.category-picker-option-text small{overflow:hidden;white-space:nowrap;text-overflow:ellipsis;font-size:calc(11px * var(--font-scale));line-height:1.5;color:var(--ui-muted)}.category-picker-check,.category-picker-check-space{width:16px;height:16px;flex-shrink:0}.category-picker-check{color:var(--ui-accent)}
.category-picker-empty{padding:24px 12px;text-align:center;color:var(--ui-muted)}.category-picker-hint{display:flex;justify-content:space-between;gap:12px;padding:9px 14px;border-top:1px solid var(--ui-line);font-size:calc(10px * var(--font-scale));color:var(--ui-muted);flex-shrink:0;flex-wrap:wrap}
@media(prefers-reduced-motion:reduce){.category-picker-chevron{transition:none}}
</style>
