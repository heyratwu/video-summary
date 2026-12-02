import { randomBytes } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import template from './progress.html?raw';
import component from './dist/progress.js?raw';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { registerAppResource, registerAppTool, RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps/server';
import { z } from 'zod';

const server = new McpServer({ name: 'video-summary-progress', version: '1.0.0' });
const resourceUri = 'ui://video-summary/progress.html';
const sessions = new Map();
const progressId = z.string().regex(/^[a-f0-9]{32}$/);
const mode = z.enum(['video', 'setup']);
const dependencyNames = z.enum(['yt-dlp', 'ffmpeg', 'ffprobe', 'whisper-cli', 'whisper-model', 'youtube-js']);
const dependency = z.object({
  state: z.enum(['pending', 'checking', 'ready', 'missing', 'downloading', 'installing', 'verifying', 'failed']),
  percent: z.number().int().min(0).max(100).nullish(),
  basis: z.enum(['bytes', 'file']).nullish(),
});
const snapshot = z.object({
  stage: z.union([z.literal(0), z.literal(1), z.literal(2)]),
  state: z.enum(['waiting', 'running', 'complete', 'failed']),
  detail: z.enum([
    'platform_captions', 'local_whisper', 'platform_manual', 'platform_automatic', 'whisper_local',
    'download_verify', 'subtitle_verify',
  ]).nullable(),
  percent: z.number().int().min(0).max(100).nullable().default(null),
  basis: z.enum(['bytes', 'estimated_bytes', 'audio']).nullable().default(null),
  setup: z.object({ items: z.record(dependencyNames, dependency) }).optional(),
});
const waiting = { stage: 0, state: 'waiting', detail: null, percent: null, basis: null };

function errorResult(text) {
  return { isError: true, content: [{ type: 'text', text }] };
}

const html = template.replace('<!-- APP_SCRIPT -->', () =>
  `<script type="module">${component.replace(/<\/script/gi, '<\\/script')}</script>`);

registerAppResource(server, 'video-summary-progress', resourceUri, {
  mimeType: RESOURCE_MIME_TYPE,
}, async () => ({
  contents: [{ uri: resourceUri, mimeType: RESOURCE_MIME_TYPE, text: html,
    _meta: { ui: { prefersBorder: false } },
  }],
}));

registerAppTool(server, 'open_video_summary_progress', {
  title: '显示视频处理进度',
  description: 'Open the live progress panel for video download and transcription (prepare), or for a dependency check or installation (check with --job-dir and --progress-id). Use mode setup for check. This tool only opens the panel.',
  inputSchema: { job_dir: z.string().refine(isAbsolute, 'Use an absolute job directory path.'),
    mode: mode.optional() },
  outputSchema: { progress_id: progressId, mode, job_dir: z.string() },
  annotations: { readOnlyHint: true, openWorldHint: false },
  _meta: { ui: { resourceUri, visibility: ['model'] } },
}, async ({ job_dir, mode = 'video' }) => {
  const id = randomBytes(16).toString('hex');
  sessions.set(id, join(job_dir, '.work', `progress-${id}`, 'state.json'));
  return {
    content: [{ type: 'text', text: `progress_id: ${id}` }],
    structuredContent: { progress_id: id, mode, job_dir },
  };
});

registerAppTool(server, 'read_video_summary_progress', {
  title: '读取视频处理进度',
  description: 'Read the current phase for an open video summary progress panel.',
  inputSchema: { progress_id: progressId,
    job_dir: z.string().refine(isAbsolute, 'Use an absolute job directory path.').optional() },
  outputSchema: snapshot,
  annotations: { readOnlyHint: true, openWorldHint: false },
  _meta: { ui: { visibility: ['app'] } },
}, async ({ progress_id, job_dir }) => {
  // The original tool result survives reopening a chat, but this process's map may not.
  const path = job_dir
    ? join(job_dir, '.work', `progress-${progress_id}`, 'state.json')
    : sessions.get(progress_id);
  if (!path) return errorResult('Progress session expired.');
  let state;
  try {
    state = snapshot.parse(JSON.parse(await readFile(path, 'utf8')));
  } catch (error) {
    if (error.code !== 'ENOENT') return errorResult('Unable to read progress.');
    state = waiting;
  }
  return { content: [], structuredContent: state };
});

await server.connect(new StdioServerTransport());
