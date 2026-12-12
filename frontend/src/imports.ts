/** 批次、候选、映射与预检的数据契约；未保存校对按数据代次隔离。
 * @author why
 */
import type {Question,Source} from './types'
export interface ImportFile{id:string;name:string;status:string;stage:string;paused:boolean;message:string;document_id:string;count:number;reviewed:number;committed:number;reviewed_pending:number;merged:number;completed:number;total:number;saved_bytes:number;total_bytes:number}
export interface ImportBatch{id:string;bank_id:string;bank_title:string;current_bank_title?:string;status:string;created_at:string;files:ImportFile[]}
export interface CandidateSummary{id:string;job_id:string;title:string;chapter:string;reviewed:boolean;committed_id:string|null;warning:string;source:Source|null}
export interface CandidateDetail{id:string;job_id:string;question:Question;warning:string;reviewed:boolean;allow_conflict:boolean;committed_id:string|null}
export interface CandidatePage{items:CandidateSummary[];total:number;page:number;page_size:number}
export interface Preflight{digest:string;selected:number;ready:number;duplicates:number;issues:{id:string;title:string;message:string}[]}
export interface SheetMapping{sheet:string;header_row:number;title:number;reference:number|null;explanation:number|null;chapter:number|null;number:number|null;question_type:number|null;options:number[]}
export interface MappingPreview{sheets:{name:string;total_rows:number;rows:string[][]}[];mapping:SheetMapping[]}
/**
 * 退出或恢复备份前只检查当前资料库的校对草稿，避免打开其他代次的同名候选。
 * @param generation 当前资料库代次
 * @return 未保存候选的标识，按首次编辑的顺序排列
 * @author why
 * @date 2026/12/10
 */
export function pendingCorrections(generation:string){
  const prefix=generation+':'
  return [...importDrafts.keys()].filter(key=>key.startsWith(prefix)).map(key=>key.slice(prefix.length))
}
export const importDrafts=new Map<string,{question:Question;reviewed:boolean;allow_conflict:boolean}>()

export function candidateStatus(value:Pick<CandidateSummary,'committed_id'|'reviewed'>){
  return value.committed_id?.startsWith('merged:')?'已合并':value.committed_id?'已入库':value.reviewed?'已校对待入库':'待校对'
}

export function importFileStatus(file:ImportFile,batchStatus?:string){
  if(file.paused||file.status==='paused'&&batchStatus==='paused')return '已暂停'
  if(file.status==='failed')return '解析失败'
  if(file.status==='running')return file.stage==='snapshot'?'保存原件':'正在解析'
  if(file.stage==='snapshot')return '等待保存原件'
  if(file.stage==='waiting')return '等待解析'
  if(file.stage==='mapping')return '待映射'
  if(file.count>0&&file.merged===file.count)return '已合并'
  if(file.count>0&&file.committed===file.count)return '已入库'
  if(file.reviewed_pending>0&&file.reviewed_pending===file.count-file.committed)return '已校对待入库'
  return file.count?'待校对':'没有候选'
}

/** 合并需要来自同一文件与原件，跨页选择仍使用已读取的来源信息。 */
export function mergeSelectionIssue(rows:CandidateSummary[],fileId:string){
  if(rows.length<2)return '至少选择两道候选题'
  if(!fileId||rows.some(row=>row.job_id!==fileId))return '请选择同一文件的候选'
  if(rows.some(row=>row.committed_id))return '已入库或已合并的候选不能再次合并'
  const first=rows[0].source
  if(rows.some(({source})=>!!source?.book_id)){
    const location=(source:Source|null)=>[source?.book_id,source?.book_version,source?.book_location,source?.book_location_unit,source?.book_offset].map(value=>value??null)
    const expected=location(first)
    if(rows.some(({source})=>location(source).some((value,index)=>value!==expected[index])))return '不同原书版本或位置的候选不能合并'
  }
  if(rows.some(({source})=>first?(!source||source.document_id!==first.document_id||(source.kind||'pdf')!==(first.kind||'pdf')||(source.sheet||'')!==(first.sheet||'')):!!source))return '不同原件或工作表的候选不能合并'
  return ''
}

export function importPathInfo(path:string){
  const name=path.split(/[\\/]/).pop()||path,suffix=name.includes('.')?name.split('.').pop()!.toLowerCase():''
  const supported=['pdf','json','zip','docx','xlsx','csv','txt','md','markdown'].includes(suffix)
  const issue=supported?'':['doc','xls'].includes(suffix)?'请先另存为 '+(suffix==='doc'?'DOCX':'XLSX'):'不支持此格式，请移出清单'
  return {path,name,suffix,supported,issue}
}

/** Windows 文件选择返回绝对路径，同一次确认清单按不区分大小写的路径去重。 */
export function appendImportPaths(current:string[],incoming:string[]){
  const paths=[...current],seen=new Set(current.map(path=>path.replaceAll('/','\\').toLocaleLowerCase()))
  let duplicates=0,overflow=0
  for(const path of incoming){
    const key=path.replaceAll('/','\\').toLocaleLowerCase()
    if(seen.has(key)){duplicates++;continue}
    seen.add(key)
    if(paths.length>=50){overflow++;continue}
    paths.push(path)
  }
  return {paths,duplicates,overflow}
}
