import {captureInquiry,inquiryFocus,inquiryMessage,type CaptureMode,type InquirySource} from './inquiry'
import type {ReadingSource} from './workbench'

/** 只把用户选定的问题、回答或原始片段交给本机编辑器。不会调用问答接口。 */
export function captureReading(source:InquirySource,mode:CaptureMode='new',title='',nature?:string){
  if((source.quote?.length||0)>20000){
    inquiryMessage('这段内容超过 20000 字。请只选择需要保留的部分。');return
  }
  captureInquiry(source,mode,{title:title.slice(0,1000),nature,questionId:mode==='evidence'?inquiryFocus.value?.id:undefined})
}
export function keepCitation(item:ReadingSource){
  const local=item.kind!=='knowledge'||item.knowledge_base_id==='learndesk:learning:v1'
  captureReading({kind:local?item.book_id?'book':'material':'external',title:item.title,
    quote:item.quote,version:item.version,bookId:local?item.book_id||undefined:undefined,
    materialId:local&&!item.book_id?item.material_id||undefined:undefined,
    section:item.location_unit==='chapter'&&item.page?'第 '+item.page+' 章':undefined,
    page:local?item.page??undefined:undefined,offset:local?item.offset??undefined:undefined},'evidence')
}
export const studyPrompts={
  '简单解释':'用更简单的话解释这个概念，指出对应原文。',
  '举例':'用一个贴近日常生活的例子说明原理，区分例子与原文。',
  '前置知识':'理解这段内容前需要掌握哪些知识？请用简短例子补充。',
  '反例':'给出一个结论不再成立的反例，指出改变了哪个条件。',
  '关键条件':'列出这段论证成立的必要条件，并标注依据。',
  '比较观点':'比较两种解释的前提、证据和可能的局限。',
  '检查解释':'请检查我的解释，指出证据不足之处和可能的遗漏。我的解释是',
  '寻找证据':'从原文寻找支持或质疑这个判断的证据，说明原文位置。',
  '验证方法':'设计一个可操作的验证方法，说明哪些结果会推翻判断。',
  '只给提示':'只给一个思考提示，让我先独立判断。不要给出答案或完整解法。'
}
