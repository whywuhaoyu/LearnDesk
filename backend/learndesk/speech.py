"""本地麦克风流式转写；音频仅驻留内存，不使用 AI 重任务队列。"""
from dataclasses import dataclass, field
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import queue
import sqlite3
import threading
import time
from uuid import uuid4

from .models import SUBJECTIVE_TYPES
from .paths import default_speech_dir
from .speech_models import SpeechStart


MODEL_ROOT = default_speech_dir()
MODEL_NAME = 'Paraformer 中英双语 int8'
MODEL_HASHES = {
    'encoder.int8.onnx': '81a70226a8934e6ed92aa1d4fc486b428b5398e2f2619ed4897b7294cab90e9a',
    'decoder.int8.onnx': 'f3cca9f77bb9d93c8fcbfb63ae617b6b1ee96818df3aa3b151c40658fe38594f',
    'tokens.txt': '59aba8873a2ed1e122c25fee421e25f283b63290efbde85c1f01a853d83cb6e6',
}
LEASE_SECONDS = 5.0
STOP_WAIT_SECONDS = 4.0
SHUTDOWN_WAIT_SECONDS = 15.0


@dataclass
class _Recording:
    context: SpeechStart
    deadline: float | None
    session_id: str = field(default_factory=lambda: str(uuid4()))
    status: str = 'recording'
    text: str = ''
    revision: int = 0
    finalized_text: str = ''
    finalized_revision: int = 0
    message: str = '正在打开默认麦克风'
    last_poll: float = field(default_factory=time.monotonic)
    allow_results: bool = True
    failure: str = ''
    sample_rate: int = 16000
    last_audio: float = field(default_factory=time.monotonic)
    chunks: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=30))
    stop_capture: threading.Event = field(default_factory=threading.Event)
    capture_done: threading.Event = field(default_factory=threading.Event)
    opened: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)


class LocalSpeech:
    """运行开关只存在内存；新启动时不导入识别库，也不打开麦克风。"""

    def __init__(self, store, teacher_context_validator=None):
        self.store = store
        self.teacher_context_validator = teacher_context_validator
        self.before_start = None
        self.on_before_disable = None
        self._lock = threading.RLock()
        self._phase = 'disabled'
        self._enabled = False
        self._message = '未启用'
        self._recognizer = None
        self._loader = None
        self._epoch = 0
        self._session = None
        self._closing = threading.Event()
        self._monitor = None

    def _settle_locked(self):
        if not self._enabled and self._loader is None and (not self._session or self._session.done.is_set()):
            self._recognizer = None
            if self._phase == 'stopping':
                self._phase, self._message = 'disabled', '已停用，模型文件仍保留'

    def _status_locked(self):
        self._settle_locked()
        return {'phase': self._phase, 'ready': self._phase == 'ready' and self._enabled,
                'enabled': self._enabled, 'model': MODEL_NAME, 'message': self._message,
                'session_id': self._session.session_id if self._session else None}

    def status(self):
        with self._lock:
            return self._status_locked()

    def enable(self):
        with self._lock:
            self._settle_locked()
            if self._closing.is_set():
                raise ValueError('应用正在退出，无法启用语音识别')
            if self._phase in ('loading', 'ready', 'stopping'):
                return self._status_locked()
            self._epoch += 1
            self._enabled, self._phase, self._message = True, 'loading', '正在加载语音识别模型'
            self._loader = threading.Thread(target=self._load, args=(self._epoch,), daemon=True, name='speech-model')
            self._loader.start()
            if not self._monitor:
                self._monitor = threading.Thread(target=self._watch, daemon=True, name='speech-watchdog')
                self._monitor.start()
            return self._status_locked()

    def _model_root(self):
        configured = default_speech_dir(self.store.root if self.store else None)
        return MODEL_ROOT if MODEL_ROOT.is_dir() else configured

    def _load(self, epoch):
        recognizer = None
        failure = ''
        try:
            model_root = self._model_root()
            for name, expected in MODEL_HASHES.items():
                path = model_root / name
                if not path.is_file() or not path.stat().st_size:
                    raise ValueError(f'语音模型缺失或为空：{name}，请修复本地模型安装')
                with path.open('rb') as handle:
                    actual = hashlib.file_digest(handle, 'sha256').hexdigest()
                if actual != expected:
                    raise ValueError(f'语音模型校验失败：{name}，请修复本地模型安装')
                with self._lock:
                    if epoch != self._epoch or not self._enabled:
                        return
            import sherpa_onnx
            recognizer = sherpa_onnx.OnlineRecognizer.from_paraformer(
                encoder=str(model_root / 'encoder.int8.onnx'),
                decoder=str(model_root / 'decoder.int8.onnx'), tokens=str(model_root / 'tokens.txt'),
                num_threads=2, provider='cpu', sample_rate=16000, feature_dim=80,
                decoding_method='greedy_search', enable_endpoint_detection=True,
                rule1_min_trailing_silence=2.4, rule2_min_trailing_silence=1.2,
                rule3_min_utterance_length=300.0)
        except ImportError:
            failure = '语音识别运行库缺失，请修复 LearnDesk 安装'
        except ValueError as error:
            failure = str(error)
        except Exception:
            failure = '语音模型加载失败，请检查模型文件是否完整、可读以及运行库是否匹配'
        finally:
            with self._lock:
                if epoch == self._epoch and self._enabled and not self._closing.is_set():
                    if failure:
                        self._enabled, self._phase, self._message = False, 'failed', failure
                    else:
                        self._recognizer = recognizer
                        self._phase, self._message = 'ready', '已就绪，点击答案框的开始背诵后才会收音'
                # 停用期间仍等待本轮加载退出，避免重复加载和释放竞态。
                recognizer = None
                self._loader = None
                self._settle_locked()

    def disable(self):
        if self.on_before_disable:
            self.on_before_disable()
        with self._lock:
            self._enabled = False
            self._epoch += 1
            self._phase, self._message = 'stopping', '正在停止收音并释放语音识别资源'
            session = self._session
            if session and not session.done.is_set():
                self._request_stop_locked(session, '语音识别已停用，正在保留已采集内容')
            self._settle_locked()
        if session and not session.done.is_set():
            session.done.wait(STOP_WAIT_SECONDS)
        return self.status()

    def shutdown(self):
        deadline = time.monotonic() + SHUTDOWN_WAIT_SECONDS
        self._closing.set()
        self.disable()
        with self._lock:
            loader, session, monitor = self._loader, self._session, self._monitor
        # 退出必须等到本轮加载及麦克风、尾音清理完成；普通停用仍可返回 stopping。
        if loader and loader is not threading.current_thread():
            loader.join(timeout=max(0.0, deadline - time.monotonic()))
        if session and not session.done.is_set():
            session.done.wait(max(0.0, deadline - time.monotonic()))
        if monitor and monitor is not threading.current_thread():
            monitor.join(timeout=max(0.0, deadline - time.monotonic()))
        with self._lock:
            result = self._status_locked()
            if (result['phase'] != 'disabled' or self._recognizer is not None
                    or self._loader is not None or (session and not session.done.is_set())
                    or (monitor and monitor.is_alive())):
                raise RuntimeError('等待语音识别关闭超时，应用暂未退出，请稍后重试')
            return result

    def _validate_context(self, context):
        """使用短只读事务；数据库忙时不让看门狗等待写锁。"""
        if context.mode == 'teacher':
            if not self.teacher_context_validator:
                raise ValueError('背诵教师会话尚未就绪')
            # 教师控制器负责完整快照和修订校验，避免重新读取普通练习进度。
            self.teacher_context_validator(context)
            return None
        if not self.store.lock.acquire(timeout=0.1):
            raise ValueError('学习数据正在处理中，请稍后重新开始背诵')
        try:
            if self.store.maintenance:
                raise ValueError('正在恢复数据，已停止背诵')
            with closing(sqlite3.connect(self.store.database, timeout=0.1)) as db:
                db.row_factory = sqlite3.Row
                db.execute('BEGIN')
                if self.store.meta(db, 'generation') != context.generation:
                    raise ValueError('学习数据已重新载入，已停止背诵')
                deadline = None
                if context.mode == 'exam':
                    row = db.execute('SELECT data FROM exam_rounds WHERE id=?', (context.exam_id,)).fetchone()
                    if not row:
                        raise ValueError('考试不存在，无法背诵')
                    exam = json.loads(row[0])
                    deadline = datetime.fromisoformat(exam['deadline']).timestamp() if exam.get('deadline') else None
                    if exam['status'] != 'active' or deadline is None or time.time() >= deadline:
                        raise ValueError('考试已结束或已到截止时间，已停止背诵')
                    row = db.execute('SELECT data FROM exam_items WHERE exam_id=? AND question_id=?',
                                     (context.exam_id, context.question_id)).fetchone()
                    if not row:
                        raise ValueError('本题不属于当前考试')
                    question = json.loads(row[0])['question_snapshot']
                else:
                    question = self.store.question(db, context.question_id)
                    if question.get('archived'):
                        raise ValueError('本题已归档，无法背诵')
                    if context.mode == 'practice':
                        if not self.store.progress(db, context.question_id)['editing']:
                            raise ValueError('本题已经提交，请开始再练后背诵')
                    else:
                        row = db.execute('SELECT data FROM review_rounds WHERE id=?', (context.round_id,)).fetchone()
                        if not row:
                            raise ValueError('复习轮次不存在')
                        review = json.loads(row[0])
                        if review['status'] != 'active' or review['method'] != 'written':
                            raise ValueError('仅正在进行的书面复习支持背诵输入')
                        row = db.execute('SELECT data FROM review_items WHERE round_id=? AND question_id=?',
                                         (context.round_id, context.question_id)).fetchone()
                        if not row or json.loads(row[0]).get('attempt_id'):
                            raise ValueError('本题不属于当前复习或已经提交')
                if question['question_type'] not in SUBJECTIVE_TYPES:
                    raise ValueError('语音输入仅支持简答、论文和案例小问')
                if question['question_type'] == 'case_analysis':
                    if not context.part_id or context.part_id not in {part['id'] for part in question.get('parts', [])}:
                        raise ValueError('请在有效的案例小问中开始背诵')
                elif context.part_id:
                    raise ValueError('只有案例小问可以携带小问标识')
                return deadline
        except sqlite3.Error:
            raise ValueError('学习数据暂时无法读取，已停止背诵，请稍后重试') from None
        finally:
            self.store.lock.release()

    def start(self, request):
        context = request if isinstance(request, SpeechStart) else SpeechStart.model_validate(request)
        deadline = self._validate_context(context)
        if self.before_start:
            self.before_start(context)
        with self._lock:
            if not self._enabled or self._phase != 'ready':
                raise ValueError('请先启用语音识别，并等待模型加载完成')
            if self._session and not self._session.done.is_set():
                raise ValueError('已有录音尚未停止，请先停止当前背诵')
            session = _Recording(context=context, deadline=deadline)
            self._session = session
            worker = threading.Thread(target=self._decode, args=(session, self._recognizer),
                                      daemon=True, name='speech-decode')
            worker.start()
        session.opened.wait(2.0)
        with self._lock:
            return self._session_view_locked(session)

    @staticmethod
    def _session_view_locked(session):
        return {'session_id': session.session_id, 'status': session.status, 'text': session.text,
                'revision': session.revision, 'message': session.message,
                'finalized_text': session.finalized_text,
                'finalized_revision': session.finalized_revision}

    def _require_session_locked(self, session_id):
        if not self._session or self._session.session_id != session_id:
            raise ValueError('录音会话不存在或已经被新会话替换')
        return self._session

    def _request_stop_locked(self, session, message, *, discard=False):
        if session.done.is_set():
            return
        if discard:
            session.allow_results = False
        session.stop_capture.set()
        session.status, session.message = 'stopping', message

    def poll(self, session_id):
        with self._lock:
            session = self._require_session_locked(session_id)
            active = not session.done.is_set()
        if active:
            try:
                self._validate_context(session.context)
            except ValueError as error:
                with self._lock:
                    self._request_stop_locked(session, str(error), discard=True)
            else:
                with self._lock:
                    if self._session is session and not session.stop_capture.is_set():
                        session.last_poll = time.monotonic()
        with self._lock:
            return self._session_view_locked(session)

    def stop(self, session_id):
        with self._lock:
            session = self._require_session_locked(session_id)
            if session.status == 'recording':
                self._request_stop_locked(session, '正在保留尾音，请稍候')
        session.done.wait(STOP_WAIT_SECONDS)
        with self._lock:
            return self._session_view_locked(session)

    def _watch(self):
        while not self._closing.wait(0.2):
            with self._lock:
                session = self._session
                if not session or session.done.is_set():
                    continue
                if session.deadline is not None and time.time() >= session.deadline:
                    self._request_stop_locked(session, '考试已到截止时间，已停止背诵', discard=True)
                elif not session.stop_capture.is_set() and time.monotonic() - session.last_poll >= LEASE_SECONDS:
                    self._request_stop_locked(session, '已与答题页面失去连接，录音自动停止')
                if not session.allow_results:
                    continue
            try:
                self._validate_context(session.context)
            except ValueError as error:
                with self._lock:
                    self._request_stop_locked(session, str(error), discard=True)

    def _capture(self, session):
        capture = None
        try:
            import sounddevice as sd
            if session.stop_capture.is_set():
                return
            try:
                device = sd.query_devices(kind='input')
            except sd.PortAudioError:
                raise ValueError('没有可用的默认麦克风，请连接设备并检查 Windows 麦克风权限') from None
            if device['max_input_channels'] < 1:
                raise ValueError('默认设备不支持录音，请在 Windows 中选择可用麦克风')
            session.sample_rate = int(device['default_samplerate'])

            def callback(samples, frames, timing, status):
                if session.stop_capture.is_set():
                    raise sd.CallbackStop
                if session.deadline is not None and time.time() >= session.deadline:
                    session.allow_results = False
                    session.stop_capture.set()
                    raise sd.CallbackStop
                if status:
                    session.failure = '麦克风采集出现中断，已有文字保留，请检查设备后重新开始'
                    session.stop_capture.set()
                    raise sd.CallbackStop
                try:
                    session.chunks.put_nowait(samples[:, 0].copy())
                    session.last_audio = time.monotonic()
                except queue.Full:
                    session.failure = '当前识别速度跟不上收音，已停止录音，请保留文字后重新开始'
                    session.stop_capture.set()
                    raise sd.CallbackStop

            capture = sd.InputStream(samplerate=session.sample_rate, channels=1, dtype='float32',
                                     blocksize=max(1, int(session.sample_rate * 0.1)), callback=callback)
            if session.stop_capture.is_set():
                return
            capture.start()
            session.last_audio = time.monotonic()
            with self._lock:
                if not session.stop_capture.is_set():
                    session.message = '正在背诵，文字会持续更新'
            session.opened.set()
            while not session.stop_capture.wait(0.1):
                if not capture.active or time.monotonic() - session.last_audio > 2.0:
                    raise ValueError('麦克风已断开或停止采集，已有文字保留')
        except ImportError:
            session.failure = '麦克风运行库缺失，请修复 LearnDesk 安装'
        except ValueError as error:
            session.failure = str(error)
        except Exception:
            session.failure = '麦克风打开或采集失败，请检查 Windows 麦克风权限、默认设备和设备占用'
        finally:
            session.stop_capture.set()
            with self._lock:
                if session.status == 'recording':
                    session.status = 'stopping'
                    session.message = session.failure or '正在保留尾音，请稍候'
            if capture is not None:
                try:
                    try:
                        capture.abort()
                    finally:
                        capture.close()
                except Exception:
                    session.failure = '麦克风释放失败，请关闭应用后检查设备，已有文字保留'
            session.capture_done.set()
            session.opened.set()

    def _publish(self, session, segments, current):
        finalized = '\n'.join(segments)
        value = '\n'.join(segments + ([current.strip()] if current.strip() else []))
        with self._lock:
            if session.deadline is not None and time.time() >= session.deadline:
                self._request_stop_locked(session, '考试已到截止时间，尾音不再写入答卷', discard=True)
            if self._session is not session or not session.allow_results:
                return
            limit = 20000 if session.context.part_id else 60000
            if len(value) > limit:
                value = value[:limit]
                self._request_stop_locked(session, '本次转写已达到答案长度上限，请停止并整理文字')
            if value != session.text:
                session.text, session.revision = value, session.revision + 1
            finalized = finalized[:limit]
            if finalized != session.finalized_text:
                session.finalized_text = finalized
                session.finalized_revision += 1

    def _decode(self, session, recognizer):
        stream = None
        segments = []
        capture_started = False
        received_audio = False
        try:
            stream = recognizer.create_stream()
            capture = threading.Thread(target=self._capture, args=(session,), daemon=True, name='speech-microphone')
            capture.start()
            capture_started = True
            while not session.capture_done.is_set() or not session.chunks.empty():
                try:
                    samples = session.chunks.get(timeout=0.1)
                except queue.Empty:
                    continue
                received_audio = True
                stream.accept_waveform(session.sample_rate, samples)
                while recognizer.is_ready(stream):
                    recognizer.decode_stream(stream)
                current = recognizer.get_result(stream).strip()
                self._publish(session, segments, current)
                if recognizer.is_endpoint(stream):
                    if current:
                        segments.append(current)
                    self._publish(session, segments, '')
                    recognizer.reset(stream)
            # Paraformer 需要 final 标志排空不足一块的特征，并保留右侧上下文尾音。
            if received_audio:
                import numpy as np
                stream.accept_waveform(session.sample_rate, np.zeros(int(session.sample_rate * 0.66), dtype=np.float32))
                stream.set_option('is_final', '1')
                stream.input_finished()
                while recognizer.is_ready(stream):
                    recognizer.decode_stream(stream)
                try:
                    self._validate_context(session.context)
                except ValueError as error:
                    with self._lock:
                        self._request_stop_locked(session, str(error), discard=True)
                current = recognizer.get_result(stream).strip()
                if current:
                    segments.append(current)
                self._publish(session, segments, '')
        except Exception:
            if not session.failure:
                session.failure = '语音识别中断，已有文字保留，请停止后重新启用语音识别'
            session.stop_capture.set()
            # 创建识别流失败时，采音线程尚未启动。
            if not capture_started:
                session.capture_done.set()
            session.opened.set()
        finally:
            session.stop_capture.set()
            # 麦克风真正关闭之前保持 stopping，不能提前报 stopped 或允许新录音。
            with self._lock:
                if session.status == 'recording':
                    session.status = 'stopping'
            session.capture_done.wait()
            stream = None
            recognizer = None
            while not session.chunks.empty():
                try:
                    session.chunks.get_nowait()
                except queue.Empty:
                    break
            with self._lock:
                session.status = 'failed' if session.failure else 'stopped'
                if session.failure:
                    session.message = session.failure
                elif session.message in ('正在打开默认麦克风', '正在背诵，文字会持续更新', '正在保留尾音，请稍候'):
                    session.message = '背诵已停止，可以修改识别文字后提交'
                elif session.message == '语音识别已停用，正在保留已采集内容':
                    session.message = '语音识别已停用，已保留转写文字'
                session.done.set()
                self._settle_locked()
