import { App } from '@modelcontextprotocol/ext-apps';

const app = new App({ name: 'Video Summary Progress', version: '1.0.0' });
const videoSteps = document.querySelector('#video-steps');
const setupSteps = document.querySelector('#dependencies');
const title = document.querySelector('#progress-title');
const count = document.querySelector('#count');
const detail = document.querySelector('#detail');
const connection = document.querySelector('#connection');
const labels = { pending: '待开始', done: '已完成', failed: '失败' };
const sources = {
  platform_manual: '已获取平台人工字幕',
  platform_automatic: '已获取平台自动字幕',
  whisper_local: '已完成本地 Whisper 转写',
};
const dependencies = {
  'yt-dlp': ['yt-dlp', '用于下载视频'],
  ffmpeg: ['FFmpeg', '用于处理视频和截图'],
  ffprobe: ['ffprobe', '用于读取视频信息'],
  'whisper-cli': ['Whisper CLI', '用于将语音转换为文本'],
  'whisper-model': ['Whisper 模型', '语音转文本使用的模型'],
  'youtube-js': ['JS 运行时（Deno/Node）', '用于解析部分受保护视频'],
};
const setupLabels = {
  pending: '待检查', checking: '检查中', ready: '已就绪', missing: '待安装',
  downloading: '下载中', installing: '安装中', verifying: '验证中', failed: '失败',
};
const setupPhases = {
  pending: 'pending', checking: 'active', ready: 'done', missing: 'pending',
  downloading: 'active', installing: 'active', verifying: 'active', failed: 'failed',
};
const requiredDependencies = ['yt-dlp', 'ffmpeg', 'ffprobe'];
const stepParts = (step) => ({
  step,
  label: step.querySelector('strong'),
  rail: step.querySelector('.rail'),
  phase: step.querySelector('.phase'),
});
const bars = [...videoSteps.children].map(stepParts);
const setupBars = Object.entries(dependencies).map(([name, [label, description]]) => {
  const step = bars[0].step.cloneNode(true);
  const bar = stepParts(step);
  bar.label.id = `dependency-${name}`;
  bar.label.textContent = label;
  bar.rail.setAttribute('aria-labelledby', bar.label.id);
  const helper = document.createElement('span');
  helper.className = 'dependency-description';
  helper.textContent = description;
  bar.label.after(helper);
  setupSteps.append(step);
  return { ...bar, name };
});
let timer;
let stopped = false;
let mode = 'video';
let jobDir;
let progressId;
// Installing/verifying emit no fresh percentage. Remember the last one so a
// dependency bar keeps its progress instead of snapping back to 0.
const setupValues = new Map();

function describe(status) {
  if (status.state === 'complete') return '视频和字幕已就绪，正在整理内容总结。';
  if (status.state === 'failed') {
    const step = bars[Math.max(0, status.stage - 1)].label.textContent;
    return `「${step}」未完成，请在对话中查看原因。`;
  }
  if (status.stage === 0) return '解析中...';
  if (status.stage === 1) {
    if (status.detail === 'download_verify') return '传输已完成，正在校验视频。';
    return status.basis === 'estimated_bytes'
      ? '正在下载视频，百分比按预计总字节数计算。'
      : '正在解析链接并下载视频。';
  }
  if (status.stage === 2) {
    if (status.detail === 'subtitle_verify') return '转写已完成，正在校验字幕。';
    return status.detail === 'local_whisper'
      ? '正在用本地 Whisper 转写音频。'
      : '正在查找并校验平台字幕。';
  }
  return sources[status.detail] ?? '字幕已就绪。';
}

function renderBar(bar, phase, value, label, valueText = label) {
  const active = phase === 'active';
  bar.step.dataset.phase = phase;
  if (active || phase === 'failed') bar.step.setAttribute('aria-current', 'step');
  else bar.step.removeAttribute('aria-current');
  if (bar.phase.textContent !== label) bar.phase.textContent = label;
  bar.rail.style.setProperty('--fill', `${value}%`);
  bar.rail.setAttribute('aria-valuenow', String(value));
  bar.rail.setAttribute('aria-valuetext', valueText);
}

function renderSetup(status) {
  const items = status.setup?.items ?? {};
  const ready = setupBars.filter(({ name }) => items[name]?.state === 'ready').length;
  count.textContent = `已就绪 ${ready} / ${setupBars.length} 项`;
  let active;
  for (const bar of setupBars) {
    const item = items[bar.name] ?? { state: 'pending' };
    const phase = setupPhases[item.state];
    let label = setupLabels[item.state];
    if (item.state === 'missing' && !requiredDependencies.includes(bar.name)) {
      label = '按需安装';
    }
    let value;
    if (phase === 'done') {
      value = 100;
    } else if (phase === 'pending') {
      value = 0;
    } else {
      value = item.percent ?? setupValues.get(bar.name) ?? 0;
    }
    setupValues.set(bar.name, value);
    if (item.state === 'downloading' && item.percent != null) {
      const measurement = item.basis === 'file' ? '当前文件 ' : '';
      label = `${label} · ${measurement}${item.percent}%`;
    } else if (phase === 'active' && value > 0) {
      label = `${label} · ${value}%`;
    }
    renderBar(bar, phase, value, label);
    if (phase === 'active' && !active) active = `${bar.label.textContent} ${label}`;
  }
  const missing = requiredDependencies.some((name) => items[name]?.state === 'missing');
  const failed = Object.values(items).some((item) => item.state === 'failed');
  let message = '等待检查开始。';
  if (status.state === 'failed' && (failed || !missing)) {
    message = '依赖检查或安装遇到错误，请在对话中查看原因。';
  } else if (missing && status.state !== 'running') {
    message = '有必需依赖待安装，请在对话中查看安装方式。';
  } else if (status.state === 'complete') {
    message = '必需依赖已就绪，可以处理视频。';
  } else if (status.state === 'running') {
    message = active ?? '正在检查本地依赖。';
  }
  if (detail.textContent !== message) detail.textContent = message;
}

function render(status) {
  const setup = status.setup || (mode === 'setup' && status.stage === 0);
  title.textContent = setup ? '依赖检查与安装' : '视频处理进度';
  videoSteps.hidden = Boolean(setup);
  setupSteps.hidden = !setup;
  if (setup) {
    renderSetup(status);
    return;
  }
  const completed = status.state === 'complete' ? 2 : Math.max(0, Math.min(2, status.stage - 1));
  const total = `已完成 ${completed} / 2 步`;
  if (count.textContent !== total) count.textContent = total;
  bars.forEach((bar, index) => {
    const current = index + 1 === status.stage && status.state !== 'complete';
    let phase = index < completed ? 'done' : 'pending';
    if (current) phase = status.state === 'failed' ? 'failed' : 'active';
    const value = current ? status.percent ?? 0 : phase === 'done' ? 100 : 0;
    const active = phase === 'active';
    let label = labels[phase];
    if (active) {
      const prefix = status.basis === 'estimated_bytes' ? '约 ' : '';
      label = status.percent === null ? '解析中...' : `${prefix}${value}%`;
    }
    renderBar(bar, phase, value, label);
  });
  const message = describe(status);
  if (detail.textContent !== message) detail.textContent = message;
}

function showConnection(message) {
  connection.hidden = !message;
  if (connection.textContent !== message) connection.textContent = message;
}

async function poll(id) {
  let delay = 1500;
  try {
    const result = await app.callServerTool({
      name: 'read_video_summary_progress',
      arguments: { progress_id: id, ...(jobDir ? { job_dir: jobDir } : {}) },
    }, { timeout: 8000 });
    if (stopped) return;
    if (result.isError && result.content?.[0]?.text === 'Progress session expired.') {
      showConnection('进度连接已结束，请在对话中查看任务结果。');
      return;
    }
    const status = result.structuredContent;
    if (result.isError || !status) throw new Error('Progress is unavailable');
    render(status);
    showConnection('');
    if (status.state === 'complete' || status.state === 'failed') return;
  } catch {
    if (stopped) return;
    showConnection('进度暂时无法刷新，正在重试。');
    delay = 4000;
  }
  timer = setTimeout(() => void poll(id), delay);
}

app.ontoolinput = (input) => {
  jobDir = input.arguments?.job_dir;
  if (input.arguments?.mode === 'setup') setupValues.clear();
  if (jobDir && progressId) {
    clearTimeout(timer);
    void poll(progressId);
  }
};
app.ontoolresult = (result) => {
  const id = result.structuredContent?.progress_id;
  if (!id || result.isError) {
    detail.textContent = '进度面板未能打开，请在对话中查看任务状态。';
    return;
  }
  mode = result.structuredContent?.mode ?? 'video';
  jobDir = result.structuredContent?.job_dir ?? jobDir;
  progressId = id;
  if (mode === 'setup') {
    setupValues.clear();
    render({ stage: 0, state: 'waiting' });
  }
  clearTimeout(timer);
  void poll(progressId);
};
app.onteardown = async () => {
  stopped = true;
  clearTimeout(timer);
  return {};
};
app.connect().catch(() => {
  detail.textContent = '当前无法连接进度面板，请在对话中查看任务状态。';
});
