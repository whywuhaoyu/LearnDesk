<script setup lang="ts">
import {inject,nextTick,ref} from 'vue'
import {BookOpen,FileText} from 'lucide-vue-next'
import {api} from '../api'
import {bookSourceNavigationKey} from '../source_navigation'
import {verifyBookSource} from '../source_integrity'
import {sourceLabel,type Source} from '../types'
import DocumentPreview from './DocumentPreview.vue'
const props=withDefaults(defineProps<{source:Source;label?:string;beforeOpen?:()=>Promise<void>;allowBookNavigation?:boolean}>(),{allowBookNavigation:true})
const emit=defineEmits<{open:[]}>()
const opened=ref(false),closeButton=ref<HTMLButtonElement>(),trigger=ref<HTMLButtonElement>(),bookError=ref(''),bookBusy=ref(false)
const navigateBook=inject(bookSourceNavigationKey,null)
async function show(){try{if(props.beforeOpen)await props.beforeOpen()}catch{return}emit('open');opened.value=true;await nextTick();closeButton.value?.focus()}
function close(){opened.value=false;bookError.value='';void nextTick(()=>trigger.value?.focus())}
async function openBook(){
  if(bookBusy.value||!navigateBook)return
  const source=props.source
  if(!source.book_id||!source.book_version||!source.book_location||!['chapter','page'].includes(source.book_location_unit||'')){bookError.value='书籍来源定位不完整，请查看已保存的原文快照。';return}
  bookBusy.value=true;bookError.value=''
  try{
    const book=await api<{sha256:string;format:string;chapter_count:number}>('/books/'+encodeURIComponent(source.book_id))
    await verifyBookSource(source.book_id,source.book_version)
    if((book.format==='pdf')!==(source.book_location_unit==='page')||source.book_location>book.chapter_count){bookError.value='书籍来源位置无效，请查看已保存的原文快照。';return}
    await navigateBook(source.book_id,source.book_location,source.book_offset??null)
  }catch(e){bookError.value=e instanceof Error?e.message:'无法打开来源书籍，请确认书籍仍在书架中并稍后重试。'}finally{bookBusy.value=false}
}
</script>
<template>
<button ref="trigger" type="button" class="source-link" @click="show"><FileText/>{{label||'查看原文'}} · {{sourceLabel(source)}}</button>
<Teleport to="body"><div v-if="opened" class="modal-backdrop" @click.self="close" @keydown.esc.stop="close">
  <section class="modal source-preview" role="dialog" aria-modal="true" aria-label="资料原文">
    <header><h2>资料原文 · {{sourceLabel(source)}}</h2><button ref="closeButton" @click="close">关闭原文</button></header>
    <p class="source-notice">原文可能包含答案，练习中打开会记录本次看过参考内容。复杂版式请对照原件。</p>
    <div v-if="source.book_id" class="source-book-action">
      <button v-if="allowBookNavigation&&navigateBook" type="button" :disabled="bookBusy" @click="openBook"><BookOpen/>{{bookBusy?'正在核对来源…':'打开来源书籍'}}</button>
      <small v-else>请先保存当前编辑，再从题目来源打开书籍。</small>
      <span v-if="bookError" role="alert">{{bookError}}</span>
    </div>
    <DocumentPreview :source="source"/>
  </section>
</div></Teleport>
</template>
<style scoped>
.source-preview>header{padding-inline:24px}
.source-preview>.source-notice{margin:0;padding:12px 24px;border:0}
.source-book-action{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:0 24px 12px;border:0;color:var(--ui-muted)}
.source-preview :deep(.document-preview-tools){padding:12px 24px}
.source-preview :deep(.document-preview-scroll){padding:16px 24px}
.source-book-action button{display:inline-flex;align-items:center;gap:6px}
.source-book-action svg{width:15px;height:15px}
.source-book-action span{font-size:12px;color:var(--ui-ink)}
</style>
