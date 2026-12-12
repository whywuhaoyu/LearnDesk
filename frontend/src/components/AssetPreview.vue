<script setup lang="ts">
import {ref} from 'vue'
const props=defineProps<{path:string;thumbnail?:boolean;label?:string}>()
const open=ref(false)
</script>
<template>
<button type="button" class="asset-open" @click="open=true"><img v-if="thumbnail&&!path.toLowerCase().endsWith('.pdf')" :src="'/api/'+path" alt="题目原文附件"/><span v-else>{{label||'查看 PDF 附件'}}</span></button>
<Teleport to="body"><div v-if="open" class="modal-backdrop" @click.self="open=false" @keydown.esc="open=false"><section class="modal asset-preview" role="dialog" aria-label="原文附件预览" aria-modal="true"><header><h2>原文附件</h2><button type="button" @click="open=false">关闭预览</button></header><iframe v-if="props.path.toLowerCase().endsWith('.pdf')" :src="'/api/'+path" title="PDF 附件"/><div v-else class="modal-scroll"><img :src="'/api/'+path" alt="题目原文附件完整预览"/></div></section></div></Teleport>
</template>
<style scoped>
.asset-open{white-space:normal}.asset-open:has(img){padding:0;border:0}.asset-preview{width:min(1100px,92vw);height:90vh}.asset-preview iframe{width:100%;flex:1;border:0}.asset-preview .modal-scroll{text-align:center;flex:1;background:var(--ui-page);padding:14px}.asset-preview img{max-width:100%;height:auto}
</style>
