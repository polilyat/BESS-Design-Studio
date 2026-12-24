import { invoke, isTauri } from '@tauri-apps/api/core';
import type { WorkspaceCall, WorkspaceCalls } from './contracts';

export const localBrowser = !isTauri() && (['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
  || !!document.querySelector('meta[name="bess-workspace"][content="local"]'));

export async function localRequest<T>(path: string, body?: unknown): Promise<T> {
  if (isTauri()) {
    if (path === '/api/workspaces') {
      return invoke<T>('bess_request',{method:body===undefined?'studio_local_workspaces':'studio_local_create_workspace',params:body??{}});
    }
    const match=/^\/api\/workspaces\/([^/]+)\/(rpc|notes)$/.exec(path);
    if(!match)throw Error('Đường dẫn workspace không hợp lệ.');
    return invoke<T>('bess_request',{method:match[2]==='notes'?'studio_local_notes':'studio_local_workspace_rpc',
      params:{projectId:decodeURIComponent(match[1]),...body as object}});
  }
  const response = await fetch(path, body === undefined ? {cache: 'no-store'} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  if (!response.headers.get('content-type')?.includes('json')) {
    throw new Error('Dịch vụ workspace chưa kết nối (' + response.status + ').');
  }
  const result = await response.json();
  if (!response.ok) {
    const detail = result.detail ?? result.error;
    throw new Error(typeof detail === 'string' ? detail : detail?.message ?? 'Yêu cầu thất bại (' + response.status + ').');
  }
  return result as T;
}

export const projectPath = (id: string) => '/api/workspaces/' + encodeURIComponent(id);
export function workspaceCall(projectId:string, personal:boolean): WorkspaceCall {
  return <K extends keyof WorkspaceCalls>(method:K, params:WorkspaceCalls[K]['params']) => personal
    ? localRequest<WorkspaceCalls[K]['result']>(projectPath(projectId) + '/rpc',{method,params})
    : invoke<WorkspaceCalls[K]['result']>('bess_request',{method,params:{...params,projectId}});
}
export const problem = (exception:unknown) => exception instanceof Error ? exception.message
  : typeof exception === 'object' && exception && 'message' in exception ? String(exception.message) : String(exception);
