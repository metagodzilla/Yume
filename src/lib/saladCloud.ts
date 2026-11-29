export const SALAD_API = 'https://api.salad.com/api/public';
export const SALAD_PORTAL_API_KEYS = 'https://portal.salad.com';
export const YUME_IMAGE = 'ghcr.io/metagodzilla/yume-server:latest';
export const YUME_ORGANIZATION = 'seeyeevang707';
export const YUME_PROJECT = 'default';
export const YUME_GROUP = 'yume-server';

export function normalizeSaladKey(value: string | null | undefined): string {
  let text = (value ?? '').replace(/^\uFEFF/, '').trim();
  text = text.replace(/^(?:salad-api-key|bearer)\s*:\s*/i, '');
  text = text.replace(/^bearer\s+/i, '');
  return text.replace(/\s+/g, '');
}

export function saladFailureMessage(status: number, url: string, detail?: string): string {
  const safe = detail?.replace(/salad_cloud_user_\S+/gi, 'salad_cloud_user_…') ?? '';
  const extra = safe && !/^salad returned\b/i.test(safe) ? ` ${safe}` : '';
  return `HTTP ${status} from ${url}.${extra}`.replace(/\s+/g, ' ').trim();
}

export type NamedResource = { name: string; displayName: string };

export type GpuChoice = {
  id: string;
  name: string;
  priority: 'low' | 'medium' | 'high' | 'batch';
  hourly: number;
};

export type DeployPhase = 'pending' | 'allocating' | 'pulling' | 'downloading' | 'ready' | 'stopped' | 'failed';

const PRIORITIES = ['low', 'medium', 'high', 'batch'] as const;

export function maskKey(key: string | null | undefined): string {
  const trimmed = key?.trim() ?? '';
  if (!trimmed) return 'No key saved';
  if (trimmed.length <= 4) return '••••';
  return `••••${trimmed.slice(-4)}`;
}

export function serverUrlFromLink(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed || /salad_cloud_user_/i.test(trimmed)) return null;
  if (!trimmed.includes('://') && !trimmed.includes('.')) return null;
  let url: URL;
  try {
    url = trimmed.includes('://') ? new URL(trimmed) : new URL(`https://${trimmed}`);
  } catch {
    return null;
  }
  if (url.protocol === 'yume:') {
    const nested = url.searchParams.get('url');
    if (!nested) return null;
    return serverUrlFromLink(nested);
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') return null;
  if (!url.hostname || url.hostname.includes('_') || (url.hostname !== 'localhost' && !url.hostname.includes('.'))) return null;
  for (const name of ['key', 'apiKey', 'api_key', 'token', 'apikey']) url.searchParams.delete(name);
  url.hash = '';
  const path = url.pathname === '/' ? '' : url.pathname.replace(/\/+$/, '');
  const query = url.searchParams.toString();
  return `${url.origin}${path}${query ? `?${query}` : ''}`;
}

export function costLine(hourly: number, name: string): string {
  const rate = Number.isFinite(hourly) ? hourly : 0;
  const day = rate * 24;
  return `${name} is $${rate.toFixed(3)} per hour while it is running, about $${day.toFixed(2)} per day if you leave it on. Stopped time is not billed.`;
}

export function readNamedItems(payload: unknown): NamedResource[] {
  const source = Array.isArray(payload) ? payload : isRecord(payload) ? payload.items : undefined;
  if (!Array.isArray(source)) return [];
  const items: NamedResource[] = [];
  for (const item of source) {
    if (!isRecord(item) || typeof item.name !== 'string' || !item.name.trim()) continue;
    const displayName = typeof item.display_name === 'string' && item.display_name.trim() ? item.display_name : item.name;
    items.push({ name: item.name, displayName });
  }
  return items;
}

export function choicesFromGpuClasses(payload: unknown): GpuChoice[] {
  const source = Array.isArray(payload) ? payload : isRecord(payload) ? payload.items : undefined;
  if (!Array.isArray(source)) return [];
  const choices: GpuChoice[] = [];
  for (const item of source) {
    if (!isRecord(item) || typeof item.id !== 'string' || typeof item.name !== 'string') continue;
    const prices = Array.isArray(item.prices) ? item.prices : [];
    const parsed = prices.flatMap((price) => {
      if (!isRecord(price) || typeof price.priority !== 'string') return [];
      const priority = PRIORITIES.find((entry) => entry === price.priority);
      const hourly = typeof price.price === 'string' || typeof price.price === 'number' ? Number(String(price.price).replace(/[^0-9.]/g, '')) : NaN;
      if (!priority || !Number.isFinite(hourly)) return [];
      return [{ priority, hourly }];
    });
    const low = parsed.find((price) => price.priority === 'low') ?? parsed.slice().sort((a, b) => a.hourly - b.hourly)[0];
    if (!low) continue;
    choices.push({ id: item.id, name: item.name, priority: low.priority, hourly: low.hourly });
  }
  return choices;
}

export function pickDefaultGpu(choices: GpuChoice[]): GpuChoice | null {
  return choices.find((choice) => /4090/i.test(choice.name) && choice.priority === 'low') ?? choices.find((choice) => /4090/i.test(choice.name)) ?? choices[0] ?? null;
}

export function describeDeploy(input: {
  groupStatus?: string;
  allocating?: number;
  downloading?: number;
  creating?: number;
  running?: number;
  ready?: boolean;
}): { phase: DeployPhase; title: string; progress: number } {
  if (input.groupStatus === 'failed') return { phase: 'failed', title: 'The server failed', progress: 0 };
  if (input.ready) return { phase: 'ready', title: 'Ready', progress: 1 };
  if ((input.downloading ?? 0) > 0) return { phase: 'pulling', title: 'Downloading server software (Salad)', progress: 0.45 };
  if ((input.running ?? 0) > 0 || input.groupStatus === 'running') {
    return { phase: 'downloading', title: 'Downloading the model', progress: 0.72 };
  }
  if ((input.creating ?? 0) > 0) return { phase: 'pulling', title: 'Pulling the image', progress: 0.45 };
  if ((input.allocating ?? 0) > 0 || input.groupStatus === 'deploying' || input.groupStatus === 'pending') {
    return { phase: 'allocating', title: 'Finding a GPU', progress: 0.2 };
  }
  if (input.groupStatus === 'stopped' || input.groupStatus === 'succeeded') return { phase: 'stopped', title: 'Stopped', progress: 0 };
  return { phase: 'pending', title: 'Starting', progress: 0.1 };
}

export function gatewayFromGroup(group: unknown): string {
  if (!isRecord(group) || !isRecord(group.networking) || typeof group.networking.dns !== 'string') return '';
  return serverUrlFromLink(group.networking.dns) ?? '';
}

export function groupStatusOf(group: unknown): {
  status: string;
  allocating: number;
  downloading: number;
  creating: number;
  running: number;
  startTime: string | null;
  priority: string;
} {
  const current = isRecord(group) && isRecord(group.current_state) ? group.current_state : {};
  const counts = isRecord(current.instance_status_counts) ? current.instance_status_counts : {};
  const instances = instanceCounts(group);
  return {
    status: typeof current.status === 'string' ? current.status : '',
    allocating: Math.max(numberField(counts.allocating_count), instances.allocating),
    downloading: Math.max(numberField(counts.downloading_count), instances.downloading),
    creating: Math.max(numberField(counts.creating_count), instances.creating),
    running: Math.max(numberField(counts.running_count), instances.running),
    startTime: typeof current.start_time === 'string' ? current.start_time : null,
    priority: isRecord(group) && typeof group.priority === 'string' ? group.priority : '',
  };
}

export type SaladInstance = {
  id: string;
  machineId: string;
  state: string;
  pullingPercent: number | null;
  ready: boolean;
  started: string | null;
  updateTime: string | null;
};

export function readSaladInstances(payload: unknown): SaladInstance[] {
  const list = Array.isArray(payload)
    ? payload
    : isRecord(payload) && Array.isArray(payload.instances)
      ? payload.instances
      : isRecord(payload) && Array.isArray(payload.items)
        ? payload.items
        : [];
  return list.filter(isRecord).map((item) => ({
    id: textField(item.id),
    machineId: textField(item.machine_id),
    state: textField(item.state || item.status).toLowerCase(),
    pullingPercent: percentField(item.pulling_progress),
    ready: item.ready === true,
    started: textField(item.started) || null,
    updateTime: textField(item.update_time) || null,
  }));
}

/** Reallocate needs the instance id. machine_id answers 404. */
export function reallocateTarget(instance: SaladInstance | null | undefined): string {
  return instance?.id.trim() || '';
}

export function pickActiveInstance(instances: SaladInstance[]): SaladInstance | null {
  const rank = (state: string) => (state.includes('download') || state.includes('pull') ? 0 : state.includes('creat') ? 1 : state.includes('run') ? 2 : state.includes('allocat') ? 3 : 4);
  return [...instances].sort((a, b) => rank(a.state) - rank(b.state))[0] ?? null;
}

export function pullPercent(payload: unknown): number | null {
  const reported = readSaladInstances(payload).find((item) => item.pullingPercent != null)?.pullingPercent;
  if (reported != null) return reported;
  let found: number | null = null;
  const visit = (value: unknown) => {
    if (found != null) return;
    if (typeof value === 'string') {
      const match = value.match(/pull(?:ing)?[^\d%]{0,40}(\d{1,3})\s*%/i);
      if (!match) return;
      const percent = Number(match[1]);
      if (percent >= 0 && percent <= 100) found = percent;
      return;
    }
    if (Array.isArray(value)) {
      value.forEach(visit);
      return;
    }
    if (isRecord(value)) Object.values(value).forEach(visit);
  };
  visit(payload);
  return found;
}

export function instanceCounts(payload: unknown): { allocating: number; downloading: number; creating: number; running: number } {
  let allocating = 0;
  let downloading = 0;
  let creating = 0;
  let running = 0;
  for (const item of readSaladInstances(payload)) {
    const state = item.state;
    if (state.includes('allocat')) allocating += 1;
    else if (state.includes('download') || state.includes('pull')) downloading += 1;
    else if (state.includes('creat')) creating += 1;
    else if (state.includes('run')) running += 1;
  }
  return { allocating, downloading, creating, running };
}

export function buildYumeContainerGroup(input: { apiKey: string; gpuClassId: string; image?: string; name?: string; adminToken?: string }): Record<string, unknown> {
  const key = input.apiKey.trim();
  const adminToken = input.adminToken?.trim() ?? '';
  return {
    name: input.name ?? YUME_GROUP,
    display_name: 'Yume Server',
    autostart_policy: false,
    restart_policy: 'always',
    replicas: 1,
    // Salad rejects unknown fields under container (e.g. priority). Priority belongs here.
    priority: 'low',
    container: {
      image: input.image ?? YUME_IMAGE,
      image_caching: true,
      environment_variables: {
        YUME_API_KEY: key,
        YUME_MODEL_ID: 'cagliostrolab/animagine-xl-4.0',
        YUME_MODEL_DIR: '/models',
        YUME_LORA_DIR: '/loras',
        HF_HOME: '/models',
        YUME_SERVER_REF: 'latest',
        ...(adminToken ? { YUME_ADMIN_TOKEN: adminToken } : {}),
      },
      resources: {
        cpu: 4,
        memory: 24576,
        storage_amount: 53687091200,
        shm_size: 64,
        gpu_classes: [input.gpuClassId],
      },
    },
    networking: {
      protocol: 'http',
      auth: true,
      port: 8080,
      load_balancer: 'least_number_of_connections',
      client_request_timeout: 100000,
      server_response_timeout: 100000,
      single_connection_limit: false,
    },
    startup_probe: httpProbe('/ready', 600, 60, 10, 20),
    readiness_probe: httpProbe('/ready', 0, 10, 5, 3),
    liveness_probe: httpProbe('/health', 30, 30, 5, 3),
  };
}

export function idleRemainingMs(input: { idleMinutes: number; lastActivityMs: number; now: number; activeJobs: number; running: boolean }): number | null {
  if (input.idleMinutes <= 0 || !input.running || input.activeJobs > 0 || !input.lastActivityMs) return null;
  return input.lastActivityMs + input.idleMinutes * 60_000 - input.now;
}

export function shouldIdleWarn(input: { idleMinutes: number; lastActivityMs: number; now: number; activeJobs: number; running: boolean }): boolean {
  const left = idleRemainingMs(input);
  return left != null && left > 0 && left <= 60_000;
}

export function shouldIdleStop(input: { idleMinutes: number; lastActivityMs: number; now: number; activeJobs: number; running: boolean }): boolean {
  const left = idleRemainingMs(input);
  return left != null && left <= 0;
}

export class SaladApiError extends Error {
  status: number;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

export async function saladRequest(input: {
  apiKey: string;
  path: string;
  method?: string;
  body?: unknown;
  fetchImpl?: typeof fetch;
}): Promise<unknown> {
  const url = `${SALAD_API}${input.path}`;
  const response = await (input.fetchImpl ?? fetch)(url, {
    method: input.method ?? 'GET',
    headers: {
      'Salad-Api-Key': normalizeSaladKey(input.apiKey),
      accept: 'application/json',
      ...(input.body === undefined ? {} : { 'content-type': 'application/json' }),
    },
    body: input.body === undefined ? undefined : JSON.stringify(input.body),
  });
  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text) as unknown;
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    const detail = isRecord(payload) && typeof payload.detail === 'string' ? payload.detail : '';
    throw new SaladApiError(response.status, saladFailureMessage(response.status, url, detail));
  }
  return payload;
}

function httpProbe(path: string, initialDelay: number, period: number, timeout: number, failureThreshold: number) {
  return {
    http: { path, port: 8080, scheme: 'http', headers: [] },
    initial_delay_seconds: initialDelay,
    period_seconds: period,
    timeout_seconds: timeout,
    success_threshold: 1,
    failure_threshold: failureThreshold,
  };
}

function textField(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function percentField(value: unknown): number | null {
  const number = typeof value === 'number' ? value : typeof value === 'string' && value.trim() ? Number(value) : NaN;
  if (!Number.isFinite(number) || number < 0) return null;
  const percent = number <= 1 ? number * 100 : number;
  if (percent > 100) return null;
  return Math.round(percent * 10) / 10;
}

function numberField(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}
