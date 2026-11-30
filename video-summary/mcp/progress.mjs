import { App } from '@modelcontextprotocol/ext-apps';

const app = new App({ name: 'Video Summary Progress', version: '1.0.0' });
const steps = [...document.querySelectorAll('ol li')];
const count = document.querySelector('#count');
const detail = document.querySelector('#detail');
const connection = document.querySelector('#connection');
const labels = { pending: '待开始', done: '已完成', failed: '失败' };
const sources = {
  platform_manual: '已获取平台人工字幕',
  platform_automatic: '已获取平台自动字幕',
  whisper_local: '已完成本地 Whisper 转写',
};
const checkpoints = {
  highlights: '已提炼要点，正在检查配图。',
  visuals: '已完成配图检查，正在撰写总结。',
  draft: '总结已写入，正在检查交付文件。',
};
const bars = steps.map((step) => ({
  rail: step.querySelector('.rail'),
  phase: step.querySelector('.phase'),
}));
let timer;
let stopped = false;

function describe(status) {
  if (status.state === 'complete') return '总结和字幕已就绪，请在对话中查看交付文件。';
  if (status.state === 'failed') {
    const step = steps[status.stage - 1].querySelector('strong').textContent;
    return `「${step}」未完成，请在对话中查看原因。`;
  }
  if (status.stage === 0) return '等待任务开始。';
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
  const activity = checkpoints[status.checkpoint]
    ?? `${sources[status.detail] ?? '字幕已就绪'}，正在从字幕中提炼要点。`;
  return `${activity} 百分比按已完成的检查点计算。`;
}

function render(status) {
  const completed = status.state === 'complete' ? 3 : Math.max(0, status.stage - 1);
  const total = `已完成 ${completed} / 3 步`;
  if (count.textContent !== total) count.textContent = total;
  steps.forEach((step, index) => {
    const current = index + 1 === status.stage && status.state !== 'complete';
    let phase = index < completed ? 'done' : 'pending';
    if (current) phase = status.state === 'failed' ? 'failed' : 'active';
    const bar = bars[index];
    if (step.dataset.phase !== phase) {
      step.dataset.phase = phase;
      if (current) step.setAttribute('aria-current', 'step');
      else step.removeAttribute('aria-current');
    }

    const value = current ? status.percent ?? null : phase === 'done' ? 100 : 0;
    const active = phase === 'active';
    let label = labels[phase];
    if (active) {
      const prefix = status.basis === 'estimated_bytes' ? '约 ' : '';
      label = value === null ? '—' : `${prefix}${value}%`;
    }
    if (bar.phase.textContent !== label) bar.phase.textContent = label;
    bar.rail.style.setProperty('--fill', `${value ?? 0}%`);
    bar.rail.classList.toggle('indeterminate', active && value === null);
    if (value === null) bar.rail.removeAttribute('aria-valuenow');
    else bar.rail.setAttribute('aria-valuenow', String(value));
    const valueText = active && value === null ? '等待进度数据' : label;
    bar.rail.setAttribute('aria-valuetext', valueText);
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
      arguments: { progress_id: id },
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

app.ontoolresult = (result) => {
  const id = result.structuredContent?.progress_id;
  if (!id || result.isError) {
    detail.textContent = '进度面板未能打开，请在对话中查看任务状态。';
    return;
  }
  clearTimeout(timer);
  void poll(id);
};
app.onteardown = async () => {
  stopped = true;
  clearTimeout(timer);
  return {};
};
app.connect().catch(() => {
  detail.textContent = '当前无法连接进度面板，请在对话中查看任务状态。';
});
