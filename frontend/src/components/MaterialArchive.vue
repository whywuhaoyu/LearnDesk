<script setup lang="ts">
/** 归档前确认名称与分类，按文件展示真实保存结果。
 * @author why
 */
import {computed,nextTick,onUnmounted,ref,watch} from 'vue'
import {Check,FileText,Folder,Plus,Upload,Video,X} from 'lucide-vue-next'
import {native} from '../api'
import {categoryOptions,type Category} from '../material_types'
import {materialArchive,type ArchiveKind,type ArchiveFile} from '../material_archive'
import CategoryPicker from './CategoryPicker.vue'

const props=defineProps<{categories:Category[];generation:string;defaultCategory:string}>()
const emit=defineEmits<{changed:[];browse:[id?:string]}>()
const queue=materialArchive,state=queue.state,dialog=ref<HTMLDialogElement|null>(null),opened=ref(false),error=ref(''),picking=ref(false)
const options=computed(()=>categoryOptions(props.categories)),waiting=computed(()=>state.files.filter(row=>row.status==='waiting').length)
const saved=computed(()=>state.files.filter(row=>row.status==='saved').length)
const previousGeneration=computed(()=>state.files.some(row=>row.generation!==props.generation))
const editable=(row:ArchiveFile)=>!state.running&&['waiting','failed'].includes(row.status)
const statusNames={waiting:'等待保存',saving:'正在保存',saved:'已保存',failed:'保存失败',unknown:'结果未确认',stale:'需要重新确认'}
let previousFocus:HTMLElement|null=null
async function add(kind:ArchiveKind){
  if(picking.value||state.running)return
  picking.value=true;error.value=''
  try{const paths=await native<string[]>('pick_material_files',{kind});if(paths.length)queue.add(paths,kind,props.defaultCategory,props.generation)}catch(e){error.value=e instanceof Error?e.message:String(e)}finally{picking.value=false}
}
async function open(kind?:ArchiveKind){
  if(!opened.value){previousFocus=document.activeElement as HTMLElement;opened.value=true;await nextTick();dialog.value?.showModal()}
  if(kind)await add(kind)
}
async function close(refresh=true){await queue.stop();dialog.value?.close();opened.value=false;if(refresh)emit('changed');const target=previousFocus?.closest('details:not([open])')?.querySelector<HTMLElement>('summary')||previousFocus;if(target?.isConnected)target.focus({preventScroll:true})}
async function start(){await queue.start(props.generation);emit('changed')}
async function browse(id?:string){const row=state.files.find(item=>item.materialId===id);await close(false);emit('browse',row&&row.generation!==props.generation?undefined:id)}
async function flush(){await queue.stop();if(opened.value)await close(false)}
function outside(event:MouseEvent){const element=dialog.value;if(!element||event.target!==element||state.running)return;const rect=element.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)void close()}
watch(()=>props.generation,generation=>queue.invalidate(generation),{immediate:true})
onUnmounted(()=>{dialog.value?.close()})
defineExpose({open,flush})
</script>

<template>
  <Teleport to="body"><dialog v-if="opened" ref="dialog" class="archive-dialog" aria-labelledby="archive-title" @cancel.prevent="close()" @click="outside">
    <header class="archive-heading"><div><h2 id="archive-title">保存到学习资料</h2><p>确认名称与分类。PDF、笔记保存副本，视频引用本机原文件。</p></div><button class="icon" aria-label="收起资料清单" @click="close()"><X/></button></header>
    <div class="archive-toolbar"><strong>文件清单 <span>{{state.files.length}} / 50</span></strong><div class="archive-add-actions"><button :disabled="state.running||picking" @click="add('document')"><Plus/>PDF</button><button :disabled="state.running||picking" @click="add('note')"><Plus/>笔记</button><button :disabled="state.running||picking" @click="add('video')"><Plus/>视频</button></div></div>
    <p v-if="error||state.error" class="archive-error" role="alert">{{error||state.error}}</p>
    <p v-if="previousGeneration" class="archive-error" role="status">清单包含恢复前的处理记录，保存状态属于当时的数据。请在当前资料目录核对；未完成文件需移出后重新选择。</p>
    <div class="archive-scroll"><table v-if="state.files.length" class="archive-table"><thead><tr><th>文件与展示名称</th><th>目标分类</th><th>保存方式</th><th>状态</th><th><span class="archive-sr-only">操作</span></th></tr></thead><tbody><tr v-for="row in state.files" :key="row.key" :class="{'archive-row-error':['failed','unknown','stale'].includes(row.status)}"><td class="archive-file"><div><component :is="row.kind==='video'?Video:FileText"/><input v-if="editable(row)" v-model="row.title" :aria-label="row.name+'展示名称'" maxlength="200"/><strong v-else>{{row.title}}</strong></div><small :title="row.path">{{row.name}}</small></td><td><CategoryPicker v-if="editable(row)" v-model="row.categoryId" :options="options" :label="row.name+'目标分类'"/><span v-else class="archive-path">{{options.find(option=>option.id===row.categoryId)?.path||'未分类'}}</span></td><td class="archive-method">{{row.kind==='video'?'引用原文件':'保存副本'}}</td><td class="archive-status"><span><Check v-if="row.status==='saved'"/>{{statusNames[row.status]}}</span><small v-if="['failed','unknown','stale'].includes(row.status)">{{row.message}}</small></td><td class="archive-actions"><button v-if="row.status==='failed'" :disabled="state.running" @click="queue.retry(row,generation)">重新确认</button><button v-if="row.status==='saved'" :disabled="state.running" @click="browse(row.materialId)">查看资料</button><button v-if="row.status==='unknown'" :disabled="state.running" @click="browse()">查看资料</button><button v-if="row.status!=='saving'" class="icon" :disabled="state.running" :aria-label="'移出清单 '+row.name" @click="queue.remove(row.key)"><X/></button></td></tr></tbody></table>
      <div v-else class="archive-empty"><Folder/><h3>把学习资料放进清单</h3><p>可继续添加 PDF、Markdown、TXT 和视频；确认后才开始保存。</p></div>
    </div>
    <footer class="archive-footer"><div aria-live="polite"><strong v-if="state.running">正在处理 {{state.current}} / {{state.files.length}} 份</strong><strong v-else>已保存 {{saved}} 份<span v-if="waiting"> · 待保存 {{waiting}} 份</span></strong><p>{{state.stopping?'当前文件处理结束后停止后续文件。':'清单在本次应用会话中保留，保存成功的文件不会重复提交。'}}</p></div><div><button v-if="state.running" :disabled="state.stopping" @click="queue.stop()">{{state.stopping?'正在结束当前处理…':'处理完当前文件后停止'}}</button><template v-else><button @click="close()">收起清单</button><button class="primary" :disabled="!waiting||picking" @click="start"><Upload/>{{saved?'继续保存':'确认并保存'}}</button></template></div></footer>
  </dialog></Teleport>
</template>

<style scoped>
.archive-dialog{padding:0;margin:auto;width:min(1140px,calc(100vw - 48px));max-height:calc(100dvh - 64px);border:1px solid var(--ui-line);border-radius:var(--radius-control);background:var(--ui-control);color:var(--ui-ink);font-family:var(--font-ui);font-size:calc(13px * var(--font-scale));overflow:hidden;box-shadow:0 18px 60px #0003}
.archive-dialog[open]{display:flex;flex-direction:column}.archive-dialog::backdrop{background:#0006}
.archive-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;padding:24px 28px;border-bottom:1px solid var(--ui-line);flex-shrink:0}.archive-heading h2{font-size:calc(20px * var(--font-scale));margin:0}.archive-heading p{margin:6px 0 0;color:var(--ui-muted);line-height:1.6}
.archive-toolbar{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;padding:16px 28px;flex-shrink:0}.archive-toolbar strong span{font-weight:400;color:var(--ui-muted);margin-left:8px}.archive-add-actions{display:flex;gap:8px;flex-wrap:wrap}.archive-add-actions button{min-height:36px}
.archive-scroll{overflow:auto;min-height:180px;flex:1;overscroll-behavior:contain}.archive-table{border-collapse:collapse;text-align:left;width:100%;table-layout:fixed}.archive-table th{position:sticky;top:0;background:var(--ui-surface)!important;color:var(--ui-muted);font-weight:500;padding:12px 16px;z-index:1;white-space:nowrap}.archive-table th:first-child{width:29%;padding-left:28px}.archive-table th:nth-child(2){width:24%}.archive-table th:nth-child(3){width:12%}.archive-table th:nth-child(4){width:22%}.archive-table th:last-child{width:13%}.archive-table td{padding:16px;border-bottom:1px solid var(--ui-line);vertical-align:top;overflow-wrap:anywhere}.archive-table td:first-child{padding-left:28px}.archive-file>div{display:flex;gap:10px;align-items:center}.archive-file svg{width:18px;height:18px;flex-shrink:0;color:var(--ui-muted)}.archive-file input{min-width:0;width:100%;min-height:40px;padding:8px 10px;font:inherit}.archive-file small{display:block;color:var(--ui-muted);margin:6px 0 0 28px;font-size:calc(11px * var(--font-scale));overflow-wrap:anywhere}.archive-path{display:block;line-height:1.65}.archive-method{color:var(--ui-muted);font-size:calc(12px * var(--font-scale));padding-top:24px!important}.archive-status>span{display:flex;align-items:center;gap:5px;min-height:40px}.archive-status svg{height:14px;width:14px}.archive-status small{display:block;color:var(--ui-muted);line-height:1.6}.archive-row-error .archive-status>span{color:var(--ui-ink);font-weight:600}.archive-actions>button{margin-bottom:5px}.archive-actions>button:not(.icon){font-size:calc(11px * var(--font-scale));padding:5px 8px;white-space:normal}
.archive-footer{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:18px 28px;border-top:1px solid var(--ui-line);flex-shrink:0}.archive-footer>div:last-child{display:flex;gap:8px;flex-shrink:0}.archive-footer p{margin:5px 0 0;color:var(--ui-muted);font-size:calc(11px * var(--font-scale));line-height:1.6}.archive-empty{padding:55px 28px;text-align:center;color:var(--ui-muted)}.archive-empty>svg{width:32px;height:32px}.archive-empty h3{margin:12px 0;color:var(--ui-ink)}.archive-error{padding:12px 28px;margin:0;background:var(--ui-surface);flex-shrink:0}.archive-sr-only{position:absolute;clip:rect(0,0,0,0);width:1px;height:1px;overflow:hidden}
@media(max-width:900px){.archive-dialog{width:calc(100vw - 24px)}.archive-table{min-width:850px}.archive-heading,.archive-toolbar,.archive-footer{padding:16px}.archive-footer{flex-wrap:wrap}.archive-footer>div:last-child{margin-left:auto}.archive-table th:first-child,.archive-table td:first-child{padding-left:16px}}
</style>
