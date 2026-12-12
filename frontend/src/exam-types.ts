/** 随机考试独立配置、题目快照和复盘报告的数据契约。
 * @author why
 */
import type {Answer,Question,Kind,Mastery} from './types'

export interface ExamConfig {
  bank_id:string;chapter_mode:'manual'|'random';chapters:string[];chapter_count:number;
  question_types:Kind[];count:number;distribution:'balanced'|'random';
  timing:{typing_speed:number;essay_characters:number;multiplier:number}
}
export interface ExamItem {
  question_id:string;question_snapshot:Question;answer:Answer;revision:number;suggested_seconds:number;
  active_ms:number;flagged:boolean;mastery:Mastery|null;correct:boolean|null;evaluation:any;
  evaluation_job_id:string|null;evaluation_notice:string;synced_mastery:Mastery|null;synced_at:string|null;recovery_available:boolean
}
export interface ExamRound {
  id:string;bank_id:string;paper_id:string;config:ExamConfig;status:'prepared'|'active'|'submitted'|'abandoned';
  created_at:string;started_at:string|null;deadline:string|null;finished_at:string|null;finish_reason:string;
  selected_chapters:string[];covered_chapters:string[];type_counts:Record<string,number>;chapter_counts:Record<string,number>;
  queue:string[];index:number;total_seconds:number;server_time:string;items:Record<string,ExamItem>
}
export interface ExamCatalog {rounds:ExamRound[];active_id:string|null;active_bank_id:string|null;config:ExamConfig|null}
export interface ExamStats {
  count:number;answered:number;objective_count:number;correct_count:number;objective_accuracy:number|null;
  unknown:number;learning:number;familiar:number;mastered:number;pending:number;overtime:number;active_seconds:number;characters:number;output_speed:number|null
}
export interface ExamReport {
  exam:ExamRound;total:ExamStats;by_chapter:Record<string,ExamStats>;by_type:Record<string,ExamStats>;
  elapsed_seconds:number;away_seconds:number;unanswered_parts:number;previous_same_paper:ExamStats|null
}
export interface ExamSyncPreview {state_token:string;entries:{question_id:string;title:string;current:Mastery|null;proposed:Mastery|null;eligible:boolean;reason:string}[]}
