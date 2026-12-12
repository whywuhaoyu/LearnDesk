"""离线教师朗读；短句合成与有界播放分离，音频只驻留内存。"""
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path, PurePosixPath
import queue
import re
import threading
import time
from uuid import uuid4


from .paths import default_tts_dir


MODEL_ROOT = default_tts_dir()
MODEL_NAME = 'Kokoro v1.1 中英双语'
VOICES = {'zf_001': 3, 'zm_009': 58}
SAMPLE_RATE = 24000
SHUTDOWN_WAIT_SECONDS = 15.0
REQUIRED_FILES = ('model.onnx', 'voices.bin', 'tokens.txt', 'lexicon-us-en.txt',
                  'lexicon-zh.txt', 'espeak-ng-data/phondata',
                  'espeak-ng-data/phonindex', 'espeak-ng-data/phontab',
                  'date-zh.fst', 'phone-zh.fst', 'number-zh.fst')


@dataclass
class _Playback:
    playback_id: str = field(default_factory=lambda: str(uuid4()))
    status: str = 'synthesizing'
    error: str = ''
    message: str = '正在准备教师朗读'
    chunks: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=20))
    stopped: threading.Event = field(default_factory=threading.Event)
    synthesis_done: threading.Event = field(default_factory=threading.Event)
    output_done: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    output: object = None


def _sentences(text):
    """长句也限制单次推理长度，避免无标点材料形成无界合成任务。"""
    for sentence in re.findall(r'[^。！？!?；;\n]+[。！？!?；;\n]*|[。！？!?；;\n]+', text):
        sentence = sentence.strip()
        while len(sentence) > 100:
            # 优先沿逗号或词间空格切分；没有自然边界时仍限制本次长度。
            cut = max(sentence.rfind('，', 30, 100), sentence.rfind(',', 30, 100),
                      sentence.rfind(' ', 30, 100))
            cut = cut + 1 if cut >= 30 else 100
            yield sentence[:cut]
            sentence = sentence[cut:].strip()
        if sentence:
            yield sentence


class LocalTts:
    """新启动不导入推理库；停止必须等合成线程和实际声卡输出均结束。"""

    def __init__(self, store=None):
        self.store = store
        self.on_before_disable = None
        self._lock = threading.RLock()
        self._phase = 'disabled'
        self._enabled = False
        self._message = '未启用'
        self._model = None
        self._loader = None
        self._playback = None
        self._epoch = 0
        self._closing = threading.Event()

    def _settle_locked(self):
        if (not self._enabled and self._loader is None
                and (not self._playback or self._playback.done.is_set())):
            self._model = None
            if self._phase == 'stopping':
                self._phase, self._message = 'disabled', '已停用，模型文件仍保留'

    def _status_locked(self):
        self._settle_locked()
        return {'phase': self._phase, 'ready': self._phase == 'ready' and self._enabled,
                'enabled': self._enabled, 'model': MODEL_NAME, 'message': self._message,
                'playback_id': self._playback.playback_id if self._playback else None}

    def status(self):
        with self._lock:
            return self._status_locked()

    def enable(self):
        with self._lock:
            self._settle_locked()
            if self._closing.is_set():
                raise ValueError('应用正在退出，无法启用语音朗读')
            if self._phase in ('loading', 'ready', 'stopping'):
                return self._status_locked()
            self._epoch += 1
            self._enabled, self._phase, self._message = True, 'loading', '正在校验并加载语音朗读模型'
            self._loader = threading.Thread(target=self._load, args=(self._epoch,),
                                            daemon=True, name='tts-model')
            self._loader.start()
            return self._status_locked()

    def _still_loading(self, epoch):
        with self._lock:
            return epoch == self._epoch and self._enabled and not self._closing.is_set()

    def _model_root(self):
        configured = default_tts_dir(self.store.root if self.store else None)
        return MODEL_ROOT if MODEL_ROOT.is_dir() else configured

    def _verify_resources(self, epoch, model_root):
        manifest = model_root / 'manifest.json'
        if not manifest.is_file():
            raise ValueError('语音朗读模型缺少安装校验清单，请修复本地模型安装')
        try:
            entries = json.loads(manifest.read_text(encoding='utf-8'))['files']
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError('语音朗读模型安装校验清单损坏，请修复本地模型安装') from None
        if (not isinstance(entries, dict) or not all(isinstance(name, str) for name in entries)
                or any(name not in entries for name in REQUIRED_FILES)):
            raise ValueError('语音朗读模型校验清单缺少必要资源，请修复本地模型安装')
        if not any(name.startswith('espeak-ng-data/lang/') for name in entries):
            raise ValueError('语音朗读模型缺少语言资源，请修复本地模型安装')
        for name, expected in entries.items():
            if not isinstance(name, str):
                raise ValueError('语音朗读模型安装校验清单格式无效，请修复本地模型安装')
            relative = PurePosixPath(name)
            if (relative.is_absolute() or '..' in relative.parts
                    or '\\' in name or ':' in name or not relative.parts
                    or not isinstance(expected, str) or not re.fullmatch(r'[a-f0-9]{64}', expected)):
                raise ValueError('语音朗读模型安装校验清单格式无效，请修复本地模型安装')
            path = model_root.joinpath(*relative.parts)
            if not path.is_file() or (name in REQUIRED_FILES and path.stat().st_size == 0):
                raise ValueError(f'语音朗读资源缺失或为空：{name}')
            with path.open('rb') as handle:
                actual = hashlib.file_digest(handle, 'sha256').hexdigest()
            if actual != expected:
                raise ValueError(f'语音朗读资源校验失败：{name}')
            if not self._still_loading(epoch):
                return False
        return True

    def _load(self, epoch):
        model = None
        failure = ''
        try:
            model_root = self._model_root()
            if not self._verify_resources(epoch, model_root):
                return
            import sherpa_onnx
            kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(model_root / 'model.onnx'), voices=str(model_root / 'voices.bin'),
                tokens=str(model_root / 'tokens.txt'), data_dir=str(model_root / 'espeak-ng-data'),
                lexicon=','.join(str(model_root / name) for name in ('lexicon-us-en.txt', 'lexicon-zh.txt')))
            config = sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(kokoro=kokoro, num_threads=2, provider='cpu'),
                # 日期、电话须先于通用数字规则，避免号码被读成普通数值。
                rule_fsts=','.join(str(model_root / name) for name in
                                   ('date-zh.fst', 'phone-zh.fst', 'number-zh.fst')),
                max_num_sentences=1)
            if not config.validate():
                raise ValueError('语音朗读模型配置无效，请修复本地模型安装')
            model = sherpa_onnx.OfflineTts(config)
            if model.sample_rate != SAMPLE_RATE or model.num_speakers <= max(VOICES.values()):
                raise ValueError('语音朗读模型版本或音色不匹配，请修复本地模型安装')
        except ImportError:
            failure = '语音朗读运行库缺失，请修复 LearnDesk 安装'
        except ValueError as error:
            failure = str(error)
        except Exception:
            failure = '语音朗读模型加载失败，请检查模型文件和本地运行库是否完整'
        finally:
            with self._lock:
                if self._still_loading(epoch):
                    if failure:
                        self._enabled, self._phase, self._message = False, 'failed', failure
                    else:
                        self._model = model
                        self._phase, self._message = 'ready', '已就绪，开始背诵教师后才会朗读'
                model = None
                self._loader = None
                self._settle_locked()

    @staticmethod
    def _view(playback):
        return {'playback_id': playback.playback_id, 'status': playback.status,
                'error': playback.error, 'message': playback.message}

    def speak(self, text, voice='zf_001', speed=1.0):
        if not isinstance(text, str) or not text.strip():
            raise ValueError('朗读内容不能为空')
        if voice not in VOICES or isinstance(speed, bool) or speed not in (0.85, 1.0, 1.15):
            raise ValueError('请选择支持的教师声音和语速')
        with self._lock:
            if not self._enabled or self._phase != 'ready':
                raise ValueError('请先启用语音朗读，并等待模型加载完成')
            if self._playback and not self._playback.done.is_set():
                raise ValueError('上一段朗读尚未结束，请等待停止完成')
            playback = _Playback()
            self._playback = playback
            threading.Thread(target=self._synthesize, args=(playback, self._model, text, voice, speed),
                             daemon=True, name='tts-synthesis').start()
            return playback.playback_id

    def poll(self, playback_id):
        with self._lock:
            playback = self._playback
            if not playback or playback.playback_id != playback_id:
                raise ValueError('朗读会话不存在或已经被新会话替换')
            return self._view(playback)

    def stop(self, playback_id=None):
        with self._lock:
            playback = self._playback
            if not playback:
                return None
            if playback_id and playback.playback_id != playback_id:
                raise ValueError('朗读会话不存在或已经被新会话替换')
            if playback.done.is_set():
                return self._view(playback)
            playback.stopped.set()
            playback.status, playback.message = 'stopping', '正在停止朗读并释放本次音频'
            output = playback.output
        if output is not None:
            try:
                output.abort()
            except Exception:
                # 输出线程仍负责 close；未真正退出前不会报告 stopped。
                pass
        with self._lock:
            return self._view(playback)

    def disable(self):
        if self.on_before_disable:
            self.on_before_disable()
        with self._lock:
            self._enabled = False
            self._epoch += 1
            self._phase, self._message = 'stopping', '正在停止朗读并释放语音合成资源'
        self.stop()
        return self.status()

    def shutdown(self):
        deadline = time.monotonic() + SHUTDOWN_WAIT_SECONDS
        self._closing.set()
        self.disable()
        with self._lock:
            loader, playback = self._loader, self._playback
        if loader and loader is not threading.current_thread():
            loader.join(timeout=max(0.0, deadline - time.monotonic()))
        if playback and not playback.done.is_set():
            playback.done.wait(max(0.0, deadline - time.monotonic()))
        with self._lock:
            result = self._status_locked()
            if (result['phase'] != 'disabled' or self._model is not None
                    or self._loader is not None or (playback and not playback.done.is_set())):
                raise RuntimeError('等待语音朗读关闭超时，应用暂未退出，请稍后重试')
            return result

    def _synthesize(self, playback, model, text, voice, speed):
        output_started = False
        received_samples = False
        try:
            threading.Thread(target=self._play, args=(playback,), daemon=True, name='tts-output').start()
            output_started = True

            def receive(samples, progress):
                nonlocal received_samples
                received_samples = received_samples or len(samples) > 0
                # sherpa-onnx 1.13.8 实现中 1 继续、0 停止；不重复播放 generate 返回的整段音频。
                for offset in range(0, len(samples), SAMPLE_RATE // 10):
                    while not playback.stopped.is_set():
                        try:
                            playback.chunks.put(samples[offset:offset + SAMPLE_RATE // 10].copy(), timeout=0.1)
                            break
                        except queue.Full:
                            continue
                    if playback.stopped.is_set():
                        return 0
                return 1

            for sentence in _sentences(text):
                if playback.stopped.is_set():
                    break
                # 最多保留一个短句的 GeneratedAudio；回调已经把可播放帧送到有界队列。
                generated = model.generate(sentence, sid=VOICES[voice], speed=speed, callback=receive)
                generated = None
            if not playback.stopped.is_set() and not received_samples:
                raise ValueError('当前内容未能生成可播放的声音')
        except Exception:
            if not playback.stopped.is_set():
                playback.error = '教师语音合成失败，请暂停后重新启用语音朗读'
            playback.stopped.set()
        finally:
            model = None
            playback.synthesis_done.set()
            if not output_started:
                playback.output_done.set()
            playback.output_done.wait()
            while not playback.chunks.empty():
                try:
                    playback.chunks.get_nowait()
                except queue.Empty:
                    break
            with self._lock:
                if playback.error:
                    playback.status, playback.message = 'failed', playback.error
                elif playback.stopped.is_set():
                    playback.status, playback.message = 'stopped', '朗读已停止'
                else:
                    playback.status, playback.message = 'done', '朗读已结束'
                playback.done.set()
                self._settle_locked()

    def _play(self, playback):
        output = None
        try:
            import sounddevice as sd
            while not playback.stopped.is_set():
                try:
                    samples = playback.chunks.get(timeout=0.1)
                except queue.Empty:
                    if playback.synthesis_done.is_set():
                        break
                    continue
                if output is None:
                    output = sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype='float32',
                                             blocksize=SAMPLE_RATE // 10)
                    with self._lock:
                        playback.output = output
                        if playback.stopped.is_set():
                            break
                        output.start()
                        playback.status, playback.message = 'playing', '教师正在朗读'
                if playback.stopped.is_set():
                    break
                output.write(samples)
        except Exception:
            if not playback.stopped.is_set():
                playback.error = '默认扬声器打开或播放失败，请检查输出设备和设备占用'
            playback.stopped.set()
        finally:
            if output is not None:
                try:
                    if playback.stopped.is_set():
                        output.abort()
                    else:
                        # 阻塞式 stop 会等待已写入声卡的音频播完；不能用合成完成冒充播放完成。
                        output.stop()
                except Exception:
                    playback.error = playback.error or '等待扬声器停止失败，请检查输出设备'
                    playback.stopped.set()
                finally:
                    try:
                        output.close()
                    except Exception:
                        playback.error = playback.error or '扬声器释放失败，请关闭应用后检查设备'
            with self._lock:
                playback.output = None
            playback.output_done.set()
