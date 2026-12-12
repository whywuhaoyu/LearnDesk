<script setup lang="ts">
/** 四档自评共用文字、语义色与键盘状态；保存和切题由调用方负责。
 * @author why
 */
import {Check} from 'lucide-vue-next'
import {ratings,ratingHints,type Mastery} from '../types'
defineProps<{value:Mastery|null;disabled?:boolean;hint?:string}>()
defineEmits<{choose:[value:Mastery]}>()
</script>

<template>
  <div class="mastery-picker" role="group" aria-label="自评等级">
    <div class="mastery-caption"><strong>掌握程度</strong><small>{{hint||'对照答案，按实际掌握选择'}}</small></div>
    <div class="mastery-options">
      <button v-for="(label,key) in ratings" :key="key" type="button" class="mastery-option" :data-mastery="key" :aria-label="label+'：'+ratingHints[key]" :aria-pressed="value===key" :disabled="disabled" :data-tooltip="label+'：'+ratingHints[key]" @click="$emit('choose',key)">
        <span class="mastery-option-label">{{label}}<Check v-if="value===key" aria-hidden="true"/></span>
        <small>{{ratingHints[key]}}</small>
      </button>
    </div>
  </div>
</template>
