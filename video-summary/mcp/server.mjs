import { randomBytes } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { registerAppResource, registerAppTool, RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps/server';
import { z } from 'zod';

const server = new McpServer({ name: 'video-summary-progress', version: '1.0.0' });
const resourceUri = 'ui://video-summary/progress.html';
const sessions = new Map();
const progressId = z.string().regex(/^[a-f0-9]{32}$/);
const snapshot = z.object({
  stage: z.union([z.literal(0), z.literal(1), z.literal(2), z.literal(3)]),
  state: z.enum(['waiting', 'running', 'complete', 'failed']),
  detail: z.enum([
    'platform_captions', 'local_whisper', 'platform_manual', 'platform_automatic', 'whisper_local',
    'download_verify', 'subtitle_verify',
  ]).nullable(),
  percent: z.number().int().min(0).max(100).nullable().default(null),
  basis: z.enum(['bytes', 'estimated_bytes', 'audio', 'milestones']).nullable().default(null),
  checkpoint: z.enum(['highlights', 'visuals', 'draft']).optional(),
});
const waiting = { stage: 0, state: 'waiting', detail: null, percent: null, basis: null };

function errorResult(text) {
  return { isError: true, content: [{ type: 'text', text }] };
}

const [template, component] = await Promise.all([
  readFile(new URL('./progress.html', import.meta.url), 'utf8'),
  readFile(new URL('./dist/progress.js', import.meta.url), 'utf8'),
]);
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
  title: '显示视频总结进度',
  description: 'Open the live progress panel before running the video-summary skill in a local job directory. Pass the returned progress_id to the prepare command and the finish-progress command. This tool only opens the panel and does not start the download.',
  inputSchema: { job_dir: z.string().refine(isAbsolute, 'Use an absolute job directory path.') },
  outputSchema: { progress_id: progressId },
  annotations: { readOnlyHint: true, openWorldHint: false },
  _meta: { ui: { resourceUri, visibility: ['model'] } },
}, async ({ job_dir }) => {
  const id = randomBytes(16).toString('hex');
  sessions.set(id, join(job_dir, '.work', `progress-${id}`, 'state.json'));
  return {
    content: [{ type: 'text', text: `progress_id: ${id}` }],
    structuredContent: { progress_id: id },
  };
});

registerAppTool(server, 'read_video_summary_progress', {
  title: '读取视频总结进度',
  description: 'Read the current phase for an open video summary progress panel.',
  inputSchema: { progress_id: progressId },
  outputSchema: snapshot,
  annotations: { readOnlyHint: true, openWorldHint: false },
  _meta: { ui: { visibility: ['app'] } },
}, async ({ progress_id }) => {
  const path = sessions.get(progress_id);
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
