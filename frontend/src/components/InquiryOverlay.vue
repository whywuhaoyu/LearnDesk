<script setup lang="ts">
import {onBeforeUnmount,onMounted,ref} from 'vue'
import {X} from 'lucide-vue-next'

defineProps<{title:string;wide?:boolean;locked?:boolean;besideLesson?:boolean}>()
const emit=defineEmits<{close:[];save:[]}>()
const dialog=ref<HTMLDialogElement>()
const composing=ref(false)
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
function key(event:KeyboardEvent){
  event.stopPropagation()
  if(composing.value||event.isComposing||event.keyCode===229)return
  if(event.key==='Escape'){event.preventDefault();if(!event.repeat)emit('close')}
  if(event.ctrlKey&&event.key.toLowerCase()==='s'){event.preventDefault();emit('save')}
}
</script>
<template>
  <Teleport to="body">
    <dialog ref="dialog" class="ui iq iq-dialog" :class="{'iq-wide':wide,'iq-lesson':besideLesson}" :aria-label="title"
      @keydown="key" @cancel.prevent @compositionstart="composing=true" @compositionend="composing=false">
      <header class="iq-line">
        <h2><slot name="icon"/>{{title}}</h2>
        <button class="compact" :disabled="locked" :aria-label="'关闭'+title" @click="emit('close')"><X/></button>
      </header>
      <section class="iq-dialog-body"><slot/></section>
      <footer v-if="$slots.actions" class="iq-row"><slot name="actions"/></footer>
    </dialog>
  </Teleport>
</template>
